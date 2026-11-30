"""
models/humanizer_usage.py — Tracking table for AI humanizer consumption and provider usage metrics.
Privacy-conscious: Never stores user raw input/output text.
"""
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime
from database import Base


class HumanizerUsage(Base):
    __tablename__ = "humanizer_usage"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    provider = Column(String(50), nullable=False, index=True)
    model = Column(String(100), nullable=False)
    mode = Column(String(50), default="standard", nullable=False)
    tone = Column(String(50), default="natural", nullable=True)
    words_in = Column(Integer, default=0, nullable=False)
    words_out = Column(Integer, default=0, nullable=False)
    duration_ms = Column(Integer, default=0, nullable=False)
    status = Column(String(20), default="success", nullable=False)
    error_message = Column(String(255), nullable=True)
