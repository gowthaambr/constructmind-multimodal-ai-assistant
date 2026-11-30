from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import event

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str | None] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    budget: Mapped[float | None] = mapped_column(Float)
    units: Mapped[str] = mapped_column(String(16), default="metric", nullable=False)
    context_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    building_model: Mapped["BuildingModel | None"] = relationship(back_populates="project", cascade="all, delete-orphan", uselist=False)
    boq_items: Mapped[list["BoqItem"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    changes: Mapped[list["ChangeRecord"]] = relationship(back_populates="project", cascade="all, delete-orphan", foreign_keys="ChangeRecord.project_id")
    documents: Mapped[list["ProjectDocument"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    conversation_turns: Mapped[list["ConversationTurn"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    schedule_tasks: Mapped[list["ScheduleTask"]] = relationship(cascade="all, delete-orphan")
    procurement_items: Mapped[list["ProcurementItem"]] = relationship(cascade="all, delete-orphan")
    reports: Mapped[list["ImpactReport"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class BuildingModel(Base):
    __tablename__ = "building_models"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    units: Mapped[str] = mapped_column(String(16), default="metric", nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict, nullable=False)
    project: Mapped[Project] = relationship(back_populates="building_model")
    levels: Mapped[list["Level"]] = relationship(back_populates="building_model", cascade="all, delete-orphan", order_by="Level.order")


class Level(Base):
    __tablename__ = "levels"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    building_model_id: Mapped[str] = mapped_column(ForeignKey("building_models.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    elevation_m: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    height_m: Mapped[float] = mapped_column(Float, default=3, nullable=False)
    order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    building_model: Mapped[BuildingModel] = relationship(back_populates="levels")
    rooms: Mapped[list["Room"]] = relationship(back_populates="level", cascade="all, delete-orphan")


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    level_id: Mapped[str] = mapped_column(ForeignKey("levels.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    length_m: Mapped[float] = mapped_column(Float, nullable=False)
    width_m: Mapped[float] = mapped_column(Float, nullable=False)
    walls_json: Mapped[list[dict]] = mapped_column("walls", JSON, default=list, nullable=False)
    roof_json: Mapped[dict | None] = mapped_column("roof", JSON)
    furniture_json: Mapped[list[dict]] = mapped_column("furniture", JSON, default=list, nullable=False)
    level: Mapped[Level] = relationship(back_populates="rooms")


class BoqItem(Base):
    __tablename__ = "boq_items"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(8), default="m2", nullable=False)
    unit_rate: Mapped[float] = mapped_column(Float, nullable=False)
    project: Mapped[Project] = relationship(back_populates="boq_items")
    room: Mapped[Room] = relationship()


class ChangeRecord(Base):
    __tablename__ = "change_records"
    project: Mapped[Project] = relationship(back_populates="changes", foreign_keys="[ChangeRecord.project_id]")
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    parent_change_id: Mapped[str | None] = mapped_column(ForeignKey("change_records.id"))
    action: Mapped[str] = mapped_column(String(16), default="change", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="previewed", nullable=False)
    room_id: Mapped[str] = mapped_column(String(64), nullable=False)
    before_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    after_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    area_delta_m2: Mapped[float] = mapped_column(Float, nullable=False)
    cost_delta: Mapped[float | None] = mapped_column(Float)
    model_version_before: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version_after: Mapped[int | None] = mapped_column(Integer)
    context_version_before: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    context_version_after: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ProjectDocument(Base):
    __tablename__ = "project_documents"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="needs_review", nullable=False)
    extraction_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    reviewed_json: Mapped[dict | None] = mapped_column(JSON)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    project: Mapped[Project] = relationship(back_populates="documents")


@event.listens_for(ProjectDocument, "before_delete")
def delete_document_file(_mapper, _connection, document: ProjectDocument):
    backend_root = Path(__file__).resolve().parents[2]
    target = (backend_root / document.storage_key).resolve()
    uploads_root = (backend_root / "uploads").resolve()
    if target.is_relative_to(uploads_root):
        target.unlink(missing_ok=True)


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    request_text: Mapped[str] = mapped_column(String(2000), nullable=False)
    assistant_text: Mapped[str] = mapped_column(String(2000), nullable=False)
    interpretation_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    project: Mapped[Project] = relationship(back_populates="conversation_turns")


class ScheduleTask(Base):
    __tablename__ = "schedule_tasks"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    room_id: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_days: Mapped[float] = mapped_column(Float, nullable=False)
    width_change_days_per_m: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="planned", nullable=False)


class ProcurementItem(Base):
    __tablename__ = "procurement_items"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    room_id: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), default="m2", nullable=False)
    quantity_per_m2: Mapped[float] = mapped_column(Float, nullable=False)
    unit_rate: Mapped[float | None] = mapped_column(Float)
    lead_time_days: Mapped[int | None] = mapped_column(Integer)


class ImpactReport(Base):
    __tablename__ = "impact_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    model_version: Mapped[int | None] = mapped_column(Integer)
    context_version: Mapped[int] = mapped_column(Integer, nullable=False)
    report_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    project: Mapped[Project] = relationship(back_populates="reports")
