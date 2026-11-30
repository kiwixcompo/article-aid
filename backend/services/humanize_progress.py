"""
services/humanize_progress.py — Thread-safe real-time progress tracking & background job registry
for humanization pipelines.

Emits structured stage updates (`percent`, `stage`, `detail`, `phase`, `metrics`) from
long-running humanizer pipelines without breaking synchronous callers or existing function signatures.
"""
from __future__ import annotations

from contextlib import contextmanager
import threading
import time
import uuid
from typing import Any, Callable, Dict, Iterator, List, Optional

ProgressCallback = Callable[[int, str, str, str, Optional[Dict[str, Any]]], None]

_tls = threading.local()
_jobs_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}
_JOB_TTL_SECONDS = 900.0
_MAX_HISTORY = 14


def current_progress_callback() -> Optional[ProgressCallback]:
    """Return the active progress callback bound to the current thread, if any."""
    return getattr(_tls, "callback", None)


def is_job_cancelled() -> bool:
    """Return True if the active thread's humanization job has been requested to stop."""
    ev = getattr(_tls, "cancel_event", None)
    return bool(ev is not None and ev.is_set())


@contextmanager
def progress_scope(
    callback: Optional[ProgressCallback],
    cancel_event: Optional[threading.Event] = None,
) -> Iterator[None]:
    """Bind a progress callback (and optional cancel event) for the current thread's execution scope."""
    prev = getattr(_tls, "callback", None)
    prev_cancel = getattr(_tls, "cancel_event", None)
    _tls.callback = callback
    _tls.cancel_event = cancel_event
    try:
        yield
    finally:
        _tls.callback = prev
        _tls.cancel_event = prev_cancel


def emit_progress(
    percent: int,
    stage: str,
    detail: str = "",
    phase: str = "",
    metrics: Optional[Dict[str, Any]] = None,
) -> None:
    """Publish a real pipeline state transition to the active job, if bound."""
    cb = current_progress_callback()
    if cb is None:
        return
    try:
        clamped = max(0, min(100, int(percent)))
        cb(clamped, str(stage or "").strip(), str(detail or "").strip(), str(phase or "").strip(), metrics)
    except Exception:
        # Never allow UI telemetry updates to crash a humanization pipeline
        pass


def _purge_expired_jobs(now: float) -> None:
    expired = [
        jid
        for jid, job in _jobs.items()
        if job.get("status") != "running" and (now - float(job.get("updated_at") or now)) > _JOB_TTL_SECONDS
    ]
    for jid in expired:
        _jobs.pop(jid, None)


def start_humanize_job(
    target: Callable[..., Any],
    *,
    kwargs: Dict[str, Any],
    initial_stage: str = "Protecting citations & key terms",
    initial_detail: str = "Preparing text pipeline...",
    initial_phase: str = "protect",
    usage_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Launch a humanization callable in a background daemon thread and return its initial job state."""
    job_id = uuid.uuid4().hex
    now = time.time()
    mono_start = time.monotonic()
    cancel_ev = threading.Event()

    job_record: Dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "percent": 2,
        "stage": initial_stage,
        "detail": initial_detail,
        "phase": initial_phase,
        "metrics": {},
        "history": [
            {
                "percent": 2,
                "stage": initial_stage,
                "detail": initial_detail,
                "phase": initial_phase,
                "at_s": 0.0,
            }
        ],
        "started_at": now,
        "updated_at": now,
        "elapsed_s": 0.0,
        "result": None,
        "error": None,
        "usage_meta": usage_meta,
        "usage_recorded": False,
        "cancel_event": cancel_ev,
        "cancelled": False,
    }

    with _jobs_lock:
        _purge_expired_jobs(now)
        _jobs[job_id] = job_record

    def _on_progress(
        pct: int,
        stage: str,
        detail: str,
        phase: str,
        metrics: Optional[Dict[str, Any]],
    ) -> None:
        now_t = time.time()
        elapsed = round(time.monotonic() - mono_start, 1)
        with _jobs_lock:
            rec = _jobs.get(job_id)
            if not rec or rec["status"] != "running":
                return
            next_pct = max(int(rec["percent"]), min(99, pct))
            rec["percent"] = next_pct
            if stage:
                rec["stage"] = stage
            rec["detail"] = detail
            if phase:
                rec["phase"] = phase
            if metrics:
                rec["metrics"] = {**rec["metrics"], **{k: v for k, v in metrics.items() if v is not None}}
            rec["elapsed_s"] = elapsed
            rec["updated_at"] = now_t
            hist: List[Dict[str, Any]] = rec["history"]
            if not hist or hist[-1]["stage"] != rec["stage"] or hist[-1]["detail"] != rec["detail"]:
                hist.append({
                    "percent": next_pct,
                    "stage": rec["stage"],
                    "detail": rec["detail"],
                    "phase": rec["phase"],
                    "at_s": elapsed,
                })
                if len(hist) > _MAX_HISTORY:
                    del hist[: len(hist) - _MAX_HISTORY]

    def _worker() -> None:
        try:
            with progress_scope(_on_progress, cancel_event=cancel_ev):
                res = target(**kwargs)
            elapsed = round(time.monotonic() - mono_start, 1)
            now_t = time.time()
            with _jobs_lock:
                rec = _jobs.get(job_id)
                if not rec:
                    return
                if cancel_ev.is_set() and isinstance(res, dict):
                    res = {**res, "cancelled": True}
                rec["result"] = res
                rec["elapsed_s"] = elapsed
                rec["updated_at"] = now_t
                if isinstance(res, dict) and res.get("success") is False:
                    rec["status"] = "failed"
                    rec["error"] = res.get("error") or "Humanization failed."
                    rec["stage"] = "Humanization failed"
                    rec["detail"] = rec["error"]
                else:
                    rec["status"] = "completed"
                    rec["percent"] = 100
                    rec["phase"] = "finalize"
                    rec["stage"] = "Stopped — kept best result" if cancel_ev.is_set() else "Complete"
                    ai_pct = res.get("finalAiPercent") if isinstance(res, dict) else None
                    rec["detail"] = (
                        f"Finished in {elapsed}s · ZeroGPT {ai_pct}% AI"
                        if ai_pct is not None
                        else f"Finished in {elapsed}s"
                    )
                    rec["history"].append({
                        "percent": 100,
                        "stage": rec["stage"],
                        "detail": rec["detail"],
                        "phase": "finalize",
                        "at_s": elapsed,
                    })
        except Exception as exc:
            elapsed = round(time.monotonic() - mono_start, 1)
            now_t = time.time()
            with _jobs_lock:
                rec = _jobs.get(job_id)
                if not rec:
                    return
                rec["status"] = "failed"
                rec["error"] = str(exc)
                rec["stage"] = "Humanization failed"
                rec["detail"] = str(exc)
                rec["elapsed_s"] = elapsed
                rec["updated_at"] = now_t

    t = threading.Thread(target=_worker, name=f"humanize-{job_id[:8]}", daemon=True)
    t.start()
    return get_humanize_job(job_id) or {}


def get_humanize_job(job_id: str, include_internal: bool = False) -> Optional[Dict[str, Any]]:
    """Return a clean JSON-serializable snapshot of a humanization job."""
    with _jobs_lock:
        rec = _jobs.get(job_id)
        if not rec:
            return None
        elapsed = rec["elapsed_s"]
        if rec["status"] == "running":
            elapsed = round(max(0.0, time.time() - float(rec["started_at"])), 1)
        snap: Dict[str, Any] = {
            "job_id": rec["job_id"],
            "status": rec["status"],
            "percent": rec["percent"],
            "stage": rec["stage"],
            "detail": rec["detail"],
            "phase": rec["phase"],
            "metrics": dict(rec["metrics"]),
            "history": list(rec["history"]),
            "elapsed_s": elapsed,
            "result": rec["result"] if rec["status"] == "completed" else None,
            "error": rec["error"],
            "cancelled": bool(rec.get("cancelled", False)),
        }
        if include_internal:
            snap["usage_meta"] = rec.get("usage_meta")
            snap["usage_recorded"] = rec.get("usage_recorded", False)
        return snap


def cancel_humanize_job(job_id: str) -> Optional[Dict[str, Any]]:
    """Signal a running humanization job to stop gracefully and keep its best result so far."""
    with _jobs_lock:
        rec = _jobs.get(job_id)
        if not rec:
            return None
        ev = rec.get("cancel_event")
        if ev is not None and rec["status"] == "running":
            ev.set()
            rec["cancelled"] = True
            rec["stage"] = "Stopping after current pass — keeping best score..."
            rec["detail"] = "Waiting for active detector/LLM step to finish cleanly"
    return get_humanize_job(job_id)


def claim_usage_recording(job_id: str) -> Optional[Dict[str, Any]]:
    """Atomically claim one-time usage recording rights for a completed job."""
    with _jobs_lock:
        rec = _jobs.get(job_id)
        if not rec or rec["status"] != "completed" or rec.get("usage_recorded") or not rec.get("usage_meta"):
            return None
        rec["usage_recorded"] = True
        return {"result": rec["result"], **rec["usage_meta"]}
