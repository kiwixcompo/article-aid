"""
schemas/section.py — Pydantic schemas for Section CRUD.
"""
from __future__ import annotations
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class SectionBase(BaseModel):
    name: str
    order_index: int = 0
    content: Optional[str] = None
    word_limit: Optional[int] = None
    notes: Optional[str] = None
    is_committed: Optional[bool] = False


class SectionCreate(SectionBase):
    project_id: int


class SectionUpdate(BaseModel):
    name: Optional[str] = None
    order_index: Optional[int] = None
    content: Optional[str] = None
    word_limit: Optional[int] = None
    notes: Optional[str] = None
    is_committed: Optional[bool] = None


class SectionRead(SectionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    created_at: datetime
    updated_at: datetime
