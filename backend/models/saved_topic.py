"""
models/saved_topic.py — SavedTopic ORM model for persisting researched topics for later use.
"""
from datetime import datetime
from sqlalchemy import Integer, String, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from database import Base


class SavedTopic(Base):
    __tablename__ = "saved_topics"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    keywords: Mapped[str | None] = mapped_column(Text, nullable=True)
    topic_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_focus: Mapped[str | None] = mapped_column(String(255), nullable=True)
    archetype: Mapped[str | None] = mapped_column(String(128), nullable=True)
    benefit_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    trend_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="saved", nullable=False)
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
