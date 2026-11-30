"""
Router: /api/topics
  GET    /           — list all saved researched topics
  POST   /           — save a researched topic for later use
  PATCH  /{topic_id} — update a saved topic (notes, status, title, project_id)
  DELETE /{topic_id} — delete a saved topic
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.saved_topic import SavedTopic

router = APIRouter(prefix="/topics", tags=["topics"])


class SavedTopicCreate(BaseModel):
    title: str
    keywords: Optional[str] = None
    topic_type: Optional[str] = None
    target_focus: Optional[str] = None
    archetype: Optional[str] = None
    benefit_summary: Optional[str] = None
    trend_source: Optional[str] = "manual"
    notes: Optional[str] = None
    status: str = "saved"


class SavedTopicUpdate(BaseModel):
    title: Optional[str] = None
    keywords: Optional[str] = None
    topic_type: Optional[str] = None
    target_focus: Optional[str] = None
    archetype: Optional[str] = None
    benefit_summary: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    project_id: Optional[int] = None


class SavedTopicOut(BaseModel):
    id: int
    title: str
    keywords: Optional[str] = None
    topic_type: Optional[str] = None
    target_focus: Optional[str] = None
    archetype: Optional[str] = None
    benefit_summary: Optional[str] = None
    trend_source: Optional[str] = None
    notes: Optional[str] = None
    status: str
    project_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


@router.get("/", response_model=list[SavedTopicOut])
async def list_saved_topics(
    status: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """List all saved researched topics, ordered newest first."""
    stmt = select(SavedTopic).order_by(desc(SavedTopic.created_at))
    if status:
        stmt = stmt.where(SavedTopic.status == status)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/", response_model=SavedTopicOut, status_code=201)
async def save_topic(payload: SavedTopicCreate, db: AsyncSession = Depends(get_db)):
    """Save a researched topic for later use."""
    clean_title = payload.title.strip()
    if not clean_title:
        raise HTTPException(status_code=422, detail="Topic title cannot be empty.")

    # Avoid exact duplicate titles in saved topics
    existing_stmt = select(SavedTopic).where(SavedTopic.title == clean_title)
    existing = (await db.execute(existing_stmt)).scalars().first()
    if existing:
        # Update metadata if re-saved
        if payload.keywords:
            existing.keywords = payload.keywords
        if payload.benefit_summary:
            existing.benefit_summary = payload.benefit_summary
        if payload.notes:
            existing.notes = payload.notes
        if payload.trend_source:
            existing.trend_source = payload.trend_source
        await db.commit()
        await db.refresh(existing)
        return existing

    topic = SavedTopic(
        title=clean_title,
        keywords=payload.keywords,
        topic_type=payload.topic_type,
        target_focus=payload.target_focus,
        archetype=payload.archetype,
        benefit_summary=payload.benefit_summary,
        trend_source=payload.trend_source or "manual",
        notes=payload.notes,
        status=payload.status or "saved",
    )
    db.add(topic)
    await db.commit()
    await db.refresh(topic)
    return topic


@router.patch("/{topic_id}", response_model=SavedTopicOut)
async def update_saved_topic(
    topic_id: int,
    payload: SavedTopicUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update notes, status, title, or linked project_id of a saved topic."""
    topic = await db.get(SavedTopic, topic_id)
    if not topic:
        raise HTTPException(status_code=404, detail=f"Saved topic {topic_id} not found.")

    update_data = payload.model_dump(exclude_unset=True)
    if "title" in update_data and update_data["title"] is not None:
        update_data["title"] = update_data["title"].strip()
        if not update_data["title"]:
            raise HTTPException(status_code=422, detail="Topic title cannot be empty.")

    for field, value in update_data.items():
        setattr(topic, field, value)

    await db.commit()
    await db.refresh(topic)
    return topic


@router.delete("/{topic_id}")
async def delete_saved_topic(topic_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a saved topic."""
    topic = await db.get(SavedTopic, topic_id)
    if not topic:
        raise HTTPException(status_code=404, detail=f"Saved topic {topic_id} not found.")
    await db.delete(topic)
    await db.commit()
    return {"deleted": True, "id": topic_id}
