"""
schemas/project.py — Pydantic schemas for Project CRUD.
"""
from __future__ import annotations
from datetime import datetime
from typing import Optional, Any, List
from pydantic import BaseModel, ConfigDict


class ProjectBase(BaseModel):
    title: str
    journal_name: Optional[str] = None
    journal_url: Optional[str] = None
    journal_profile_json: Optional[str] = None


class SectionInput(BaseModel):
    name: str
    word_limit: Optional[int] = None
    order_index: Optional[int] = 0
    content: Optional[str] = ""
    notes: Optional[str] = None


class ProjectCreate(ProjectBase):
    author_name: Optional[str] = None
    author_affiliation: Optional[str] = None
    keywords: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    sections: Optional[List[Any]] = None


class ProjectUpdate(BaseModel):
    title: Optional[str] = None
    journal_name: Optional[str] = None
    journal_url: Optional[str] = None
    journal_profile_json: Optional[str] = None


class ProjectRead(ProjectBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
