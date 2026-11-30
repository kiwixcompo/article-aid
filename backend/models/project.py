"""
models/project.py — Project ORM model.
"""
from datetime import datetime
from sqlalchemy import String, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    journal_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    journal_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    journal_profile_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    sections: Mapped[list["Section"]] = relationship(
        "Section", back_populates="project", cascade="all, delete-orphan"
    )
    references: Mapped[list["Reference"]] = relationship(
        "Reference", back_populates="project", cascade="all, delete-orphan"
    )
