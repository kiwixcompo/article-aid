"""
services/usage_manager.py — Usage Tracking and Free-Tier Quota Enforcement
for the Multi-Provider Humanization Engine.

Tracks daily word count, request volume, provider distribution, and latency.
Enforces free-tier daily quotas without auto-billing or paid upgrades.
"""

from datetime import datetime, date
from typing import Optional, Dict, Any, Tuple
import sqlite3
import os

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from models.humanizer_usage import HumanizerUsage
from config import get_settings


class UsageManager:
    """
    Manages usage logging, free-tier quotas, and provider metrics.
    """

    @classmethod
    async def record_usage(
        cls,
        db: AsyncSession,
        provider: str,
        model: str,
        mode: str,
        tone: str,
        words_in: int,
        words_out: int,
        duration_ms: int,
        status: str = "success",
        error_message: Optional[str] = None,
    ) -> None:
        """
        Record a humanizer transaction in the database asynchronously.
        Never logs raw user input or output text.
        """
        try:
            entry = HumanizerUsage(
                timestamp=datetime.utcnow(),
                provider=provider,
                model=model,
                mode=mode,
                tone=tone,
                words_in=words_in,
                words_out=words_out,
                duration_ms=duration_ms,
                status=status,
                error_message=error_message,
            )
            db.add(entry)
            await db.commit()
        except Exception:
            # Usage tracking should never crash the main operation
            await db.rollback()

    @classmethod
    def record_usage_sync(
        cls,
        provider: str,
        model: str,
        mode: str,
        tone: str,
        words_in: int,
        words_out: int,
        duration_ms: int,
        status: str = "success",
        error_message: Optional[str] = None,
        db_path: str = "articleaid.db",
    ) -> None:
        """
        Synchronous fallback logging using sqlite3 for synchronous contexts.
        """
        try:
            # If database_url is sqlite, extract path
            db_url = settings.database_url
            if "sqlite" in db_url:
                clean_path = db_url.split("///")[-1].replace("./", "")
                if not os.path.isabs(clean_path):
                    # Check cwd first, then backend dir, then workspace root
                    candidates = [
                        clean_path,
                        os.path.join(os.getcwd(), clean_path),
                        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), clean_path),
                        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), clean_path),
                    ]
                    for c in candidates:
                        if os.path.exists(c) and os.path.getsize(c) > 0:
                            db_path = c
                            break
                        elif os.path.exists(c):
                            db_path = c

            conn = sqlite3.connect(db_path, timeout=5.0)
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO humanizer_usage 
                (timestamp, provider, model, mode, tone, words_in, words_out, duration_ms, status, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.utcnow().isoformat(),
                    provider,
                    model,
                    mode,
                    tone,
                    words_in,
                    words_out,
                    duration_ms,
                    status,
                    error_message,
                ),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    @classmethod
    async def get_daily_usage(
        cls,
        db: AsyncSession,
        target_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Returns today's cumulative word counts, request totals, provider distribution,
        and free-limit status.
        """
        settings = get_settings()
        today = target_date or datetime.utcnow().date()
        start_of_day = datetime.combine(today, datetime.min.time())
        end_of_day = datetime.combine(today, datetime.max.time())

        # Query counts and word sums
        q = select(
            func.count(HumanizerUsage.id).label("total_requests"),
            func.sum(HumanizerUsage.words_in).label("total_words_in"),
            func.sum(HumanizerUsage.words_out).label("total_words_out"),
            func.avg(HumanizerUsage.duration_ms).label("avg_latency_ms"),
        ).where(
            HumanizerUsage.timestamp >= start_of_day,
            HumanizerUsage.timestamp <= end_of_day,
        )

        res = await db.execute(q)
        row = res.one_or_none()

        total_requests = row[0] or 0 if row else 0
        total_words_in = row[1] or 0 if row else 0
        total_words_out = row[2] or 0 if row else 0
        avg_latency = round(row[3] or 0, 1) if row else 0

        # Query provider breakdown
        pq = select(
            HumanizerUsage.provider,
            func.count(HumanizerUsage.id).label("provider_count"),
            func.sum(HumanizerUsage.words_out).label("provider_words"),
        ).where(
            HumanizerUsage.timestamp >= start_of_day,
            HumanizerUsage.timestamp <= end_of_day,
        ).group_by(HumanizerUsage.provider)

        pres = await db.execute(pq)
        providers_breakdown = {}
        for p_row in pres.all():
            providers_breakdown[p_row[0]] = {
                "requests": p_row[1] or 0,
                "words_out": p_row[2] or 0,
            }

        daily_limit = settings.humanizer_daily_limit
        free_only = settings.humanizer_free_only

        words_remaining = max(0, daily_limit - total_words_out) if free_only else -1
        limit_reached = (total_words_out >= daily_limit) if free_only else False

        return {
            "date": today.isoformat(),
            "total_requests": total_requests,
            "total_words_in": total_words_in,
            "total_words_out": total_words_out,
            "avg_latency_ms": avg_latency,
            "providers": providers_breakdown,
            "free_only_mode": free_only,
            "daily_word_limit": daily_limit,
            "words_remaining": words_remaining,
            "limit_reached": limit_reached,
        }

    @classmethod
    async def check_daily_limit(cls, db: AsyncSession, expected_words: int = 500) -> Tuple[bool, str]:
        """
        Verify if a new request is permitted under free-only limits.
        """
        settings = get_settings()
        if not settings.humanizer_free_only:
            return True, "Paid/unlimited mode active."

        today = datetime.utcnow().date()
        start_of_day = datetime.combine(today, datetime.min.time())

        q = select(func.sum(HumanizerUsage.words_out)).where(
            HumanizerUsage.timestamp >= start_of_day,
            HumanizerUsage.status == "success",
        )
        res = await db.execute(q)
        current_words = res.scalar() or 0

        if (current_words + expected_words) > settings.humanizer_daily_limit:
            return False, (
                f"Free-tier daily limit reached ({current_words}/{settings.humanizer_daily_limit} words today). "
                "Requests are paused until tomorrow to prevent any accidental paid usage."
            )

        return True, "Within free daily allocation."
