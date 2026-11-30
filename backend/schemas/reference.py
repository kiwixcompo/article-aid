"""
schemas/reference.py — Pydantic schemas for Reference CRUD.
"""
from __future__ import annotations
from typing import Optional, Union, List
from pydantic import BaseModel, ConfigDict


class ReferenceBase(BaseModel):
    doi: Optional[str] = None
    raw_text: Optional[str] = None
    formatted_apa: Optional[str] = None
    formatted_mla: Optional[str] = None
    formatted_vancouver: Optional[str] = None
    metadata_json: Optional[str] = None
    # Convenient structured fields
    title: Optional[str] = None
    authors: Optional[Union[List[str], str]] = None
    year: Optional[Union[int, str]] = None
    journal: Optional[str] = None
    url: Optional[str] = None


class ReferenceCreate(ReferenceBase):
    project_id: Optional[int] = None


class ReferenceUpdate(ReferenceBase):
    pass


class ReferenceRead(ReferenceBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
