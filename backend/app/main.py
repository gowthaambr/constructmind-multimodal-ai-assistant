from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import re
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.database import SessionLocal, engine, get_db
from app.models.entities import BoqItem, BuildingModel, ChangeRecord, ConversationTurn, ImpactReport, Level, ProcurementItem, Project, ProjectDocument, Room, ScheduleTask
from app.schemas.project import BoqImportRequest, BoqItemCreate, BoqItemUpdate, BuildingBriefRequest, BuildingModelInput, ChangeApproval, ChangeTextRequest, ConversationTurnRequest, DocumentReview, ProjectCreate, ProjectOutput, ProjectUpdate, ProcurementImportRequest, ProcurementItemCreate, ProcurementItemUpdate, ReportRequest, ScheduleTaskCreate, ScheduleTaskImport, ScheduleTaskUpdate, WidthChangePreview
from app.services.llm.change_parser import RoomContext, parse_change, runtime_status
from app.services.documents.extraction import extract_document
from app.services.reporting.impact_report import build_impact_report
from app.services.reporting.pdf_report import build_report_pdf
from app.services.building_generator import generate_building_model
from app.services.documents.floor_plan_model import model_from_floor_plan
from app.services.verification.checks import verify_project


class FloorPlanBuildRequest(BaseModel):
    footprint_length_m: float | None = Field(default=None, ge=2, le=100)
    footprint_width_m: float | None = Field(default=None, ge=2, le=100)


def model_payload(model: BuildingModel) -> dict:
    levels = []
    for level in model.levels:
        levels.append({
            "id": level.id, "name": level.name, "elevation_m": level.elevation_m,
            "height_m": level.height_m, "order": level.order,
            "rooms": [{"id": room.id, "name": room.name, "length_m": room.length_m,
                       "width_m": room.width_m, "area_m2": room.length_m * room.width_m,
                       "walls": [{**wall, "openings": wall.get("openings", [])} for wall in (room.walls_json or [])],
                       "roof": room.roof_json, "furniture": room.furniture_json or []}
                      for room in level.rooms],
        })
    return {"id": model.id, "project_id": model.project_id, "version": model.version,
            "schema_version": model.schema_version, "units": model.units,
            "metadata": model.metadata_json, "levels": levels}


def project_payload(project: Project) -> dict:
    data = ProjectOutput.model_validate(project).model_dump(mode="json")
    data["context_version"] = project.context_version
    data["context_version"] = project.context_version
    data["model"] = model_payload(project.building_model) if project.building_model else None
    room_index = {}
    if project.building_model:
        room_index = {room.id: room for level in project.building_model.levels for room in level.rooms}
    data["boq"] = [boq_payload(item, room_index.get(item.room_id)) for item in project.boq_items]
    return data


def remove_stored_document(storage_key: str) -> None:
    backend_root = Path(__file__).resolve().parents[1]
    upload_root = (backend_root / "uploads").resolve()
    target = (backend_root / storage_key).resolve()
    if target.is_relative_to(upload_root):
        target.unlink(missing_ok=True)


def boq_payload(item: BoqItem, room: Room | None) -> dict:
    quantity = room.length_m * room.width_m if room else None
    return {"id": item.id, "room_id": item.room_id, "description": item.description,
            "unit": item.unit, "unit_rate": item.unit_rate, "quantity": quantity,
            "amount": quantity * item.unit_rate if quantity is not None else None}


def install_model(db: Session, project: Project, data: BuildingModelInput, *, increment: bool) -> BuildingModel:
    model = project.building_model
    if model is None:
        model = BuildingModel(id=str(uuid4()), project_id=project.id, version=1)
        project.building_model = model
        db.add(model)
    elif increment:
        model.version += 1
    model.schema_version = data.schema_version
    model.units = data.units
    model.metadata_json = data.metadata

    existing_levels = {level.id: level for level in model.levels}
    existing_rooms = {room.id: room for level in model.levels for room in level.rooms}
    incoming_level_ids = {item.id for item in data.levels}
    incoming_room_ids = {room.id for level in data.levels for room in level.rooms}
    for old_level in list(model.levels):
        if old_level.id not in incoming_level_ids:
            model.levels.remove(old_level)

    for level_input in data.levels:
        level = existing_levels.get(level_input.id)
        if level is None:
            level = Level(id=level_input.id, name=level_input.name)
            model.levels.append(level)
        level.name = level_input.name
        level.elevation_m = level_input.elevation_m
        level.height_m = level_input.height_m
        level.order = level_input.order
        target_room_ids = {room.id for room in level_input.rooms}
        for existing in list(level.rooms):
            if existing.id not in target_room_ids:
                level.rooms.remove(existing)
        for room_input in level_input.rooms:
            room = existing_rooms.get(room_input.id)
            if room is None:
                room = Room(id=room_input.id, name=room_input.name,
                            length_m=room_input.length_m, width_m=room_input.width_m,
                            walls_json=[wall.model_dump() for wall in room_input.walls],
                            roof_json=room_input.roof.model_dump() if room_input.roof else None,
                            furniture_json=[item.model_dump() for item in room_input.furniture])
                level.rooms.append(room)
            elif room.level_id != level.id:
                raise HTTPException(status_code=409, detail="Moving an existing room between levels is not supported")
            else:
                room.name = room_input.name
                room.length_m = room_input.length_m
                room.width_m = room_input.width_m
                room.walls_json = [wall.model_dump() for wall in room_input.walls]
                room.roof_json = room_input.roof.model_dump() if room_input.roof else None
                room.furniture_json = [item.model_dump() for item in room_input.furniture]
    # Duplicate room ids are rejected by Pydantic; the project-level reference guard prevents deleting referenced rooms.
    return model


def seed_demo() -> None:
    with SessionLocal() as db:
        if db.get(Project, "demo-project"):
            return
        project = Project(id="demo-project", name="ConstructMind Demo", currency="INR", units="metric")
        db.add(project)
        install_model(db, project, BuildingModelInput(levels=[{
            "id": "ground-floor", "name": "Ground Floor", "elevation_m": 0, "height_m": 3, "order": 0,
            "rooms": [{"id": "living-room", "name": "Living Room", "length_m": 5, "width_m": 4}],
        }]), increment=False)
        project.boq_items.append(BoqItem(id="demo-flooring", room_id="living-room", description="Living Room floor finish (sample rate)", unit="m2", unit_rate=1500))
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    alembic_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_config.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False).replace("%", "%%"))
    command.upgrade(alembic_config, "head")
    seed_demo()
    yield


app = FastAPI(title="ConstructMind", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/projects")
def list_projects(db: Session = Depends(get_db)):
    projects = db.scalars(select(Project).options(selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)).order_by(Project.created_at)).all()
    return [project_payload(project) for project in projects]


@app.post("/api/projects", status_code=status.HTTP_201_CREATED)
def create_project(request: ProjectCreate, db: Session = Depends(get_db)):
    project_id = request.id or str(uuid4())
    if db.get(Project, project_id):
        raise HTTPException(status_code=409, detail="Project id already exists")
    project = Project(id=project_id, name=request.name, location=request.location, currency=request.currency.upper(),
                      budget=request.budget, units=request.units)
    db.add(project)
    if request.model:
        install_model(db, project, request.model, increment=False)
    db.commit()
    project = db.scalar(select(Project).where(Project.id == project_id).options(selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    return project_payload(project)


@app.get("/api/projects/{project_id}")
def get_project_by_id(project_id: str, db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id).options(selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project_payload(project)


@app.patch("/api/projects/{project_id}")
def update_project(project_id: str, request: ProjectUpdate, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    updates = request.model_dump(exclude_unset=True)
    for key, value in updates.items():
        setattr(project, key, value.upper() if key == "currency" and value else value)
    if updates:
        project.context_version += 1
    db.commit()
    db.refresh(project)
    return project_payload(project)


@app.delete("/api/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    storage_keys = db.scalars(select(ProjectDocument.storage_key).where(ProjectDocument.project_id == project_id)).all()
    db.delete(project)
    db.commit()
    for storage_key in storage_keys:
        remove_stored_document(storage_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/projects/{project_id}/model")
def get_building_model(project_id: str, db: Session = Depends(get_db)):
    model = db.scalar(select(BuildingModel).where(BuildingModel.project_id == project_id).options(selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if model is None:
        if db.get(Project, project_id) is None:
            raise HTTPException(status_code=404, detail="Project not found")
        raise HTTPException(status_code=404, detail="Building model not found")
    return model_payload(model)


@app.put("/api/projects/{project_id}/model")
def replace_building_model(project_id: str, request: BuildingModelInput, db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id).options(selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    requested_room_ids = {room.id for level in request.levels for room in level.rooms}
    referenced_room_ids = set(db.scalars(select(BoqItem.room_id).where(BoqItem.project_id == project_id)).all())
    referenced_room_ids.update(room_id for room_id in db.scalars(select(ScheduleTask.room_id).where(ScheduleTask.project_id == project_id)).all() if room_id)
    referenced_room_ids.update(room_id for room_id in db.scalars(select(ProcurementItem.room_id).where(ProcurementItem.project_id == project_id)).all() if room_id)
    if not referenced_room_ids.issubset(requested_room_ids):
        raise HTTPException(status_code=409, detail="Model replacement would remove a room referenced by a BOQ item")
    install_model(db, project, request, increment=project.building_model is not None)
    db.commit()
    db.refresh(project)
    return model_payload(project.building_model)


@app.post("/api/projects/{project_id}/building-brief")
def build_from_brief(project_id: str, request: BuildingBriefRequest, db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id).options(
        selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    referenced_room_ids = set(db.scalars(select(BoqItem.room_id).where(BoqItem.project_id == project_id)).all())
    referenced_room_ids.update(room_id for room_id in db.scalars(select(ScheduleTask.room_id).where(ScheduleTask.project_id == project_id)).all() if room_id)
    referenced_room_ids.update(room_id for room_id in db.scalars(select(ProcurementItem.room_id).where(ProcurementItem.project_id == project_id)).all() if room_id)
    existing_levels = model_payload(project.building_model)["levels"] if project.building_model else []
    try:
        model_data, summary = generate_building_model(request.brief, existing_levels, referenced_room_ids)
        validated_model = BuildingModelInput.model_validate(model_data)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    install_model(db, project, validated_model, increment=project.building_model is not None)
    db.commit()
    db.refresh(project)
    return {"summary": summary, "model": model_payload(project.building_model)}


@app.get("/api/projects/{project_id}/boq")
def list_boq_items(project_id: str, db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id).options(selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    rooms = {room.id: room for level in project.building_model.levels for room in level.rooms} if project.building_model else {}
    return [boq_payload(item, rooms.get(item.room_id)) for item in project.boq_items]


@app.post("/api/projects/{project_id}/boq", status_code=status.HTTP_201_CREATED)
def create_boq_item(project_id: str, request: BoqItemCreate, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    room = db.scalar(select(Room).join(Level).join(BuildingModel).where(Room.id == request.room_id, BuildingModel.project_id == project_id))
    if room is None:
        raise HTTPException(status_code=422, detail="room_id must identify a room in this project")
    item = BoqItem(id=request.id or str(uuid4()), project_id=project_id, room_id=request.room_id,
                   description=request.description, unit=request.unit, unit_rate=request.unit_rate)
    if db.get(BoqItem, item.id):
        raise HTTPException(status_code=409, detail="BOQ item id already exists")
    db.add(item)
    project.context_version += 1
    db.commit()
    db.refresh(item)
    return boq_payload(item, room)


@app.post("/api/projects/{project_id}/boq/import", status_code=status.HTTP_201_CREATED)
def import_boq_items(project_id: str, request: BoqImportRequest, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    requested_ids = [item.id for item in request.items if item.id is not None]
    if len(requested_ids) != len(set(requested_ids)):
        raise HTTPException(status_code=409, detail="Imported BOQ item ids must be unique")
    if requested_ids and db.scalars(select(BoqItem.id).where(BoqItem.id.in_(requested_ids))).all():
        raise HTTPException(status_code=409, detail="An imported BOQ item id already exists")
    rooms = {}
    for item in request.items:
        room = db.scalar(select(Room).join(Level).join(BuildingModel).where(
            Room.id == item.room_id, BuildingModel.project_id == project_id))
        if room is None:
            raise HTTPException(status_code=422, detail=f"Room {item.room_id} does not belong to this project")
        rooms[item.room_id] = room
    created = [BoqItem(id=item.id or str(uuid4()), project_id=project_id, room_id=item.room_id,
                       description=item.description, unit=item.unit, unit_rate=item.unit_rate)
               for item in request.items]
    db.add_all(created)
    project.context_version += 1
    db.commit()
    for item in created:
        db.refresh(item)
    return [boq_payload(item, rooms[item.room_id]) for item in created]


@app.patch("/api/projects/{project_id}/boq/{item_id}")
def update_boq_item(project_id: str, item_id: str, request: BoqItemUpdate, db: Session = Depends(get_db)):
    item = db.scalar(select(BoqItem).where(BoqItem.id == item_id, BoqItem.project_id == project_id))
    if item is None:
        raise HTTPException(status_code=404, detail="BOQ item not found")
    for key, value in request.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    item.project.context_version += 1
    db.commit()
    return boq_payload(item, item.room)


@app.delete("/api/projects/{project_id}/boq/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_boq_item(project_id: str, item_id: str, db: Session = Depends(get_db)):
    item = db.scalar(select(BoqItem).where(BoqItem.id == item_id, BoqItem.project_id == project_id))
    if item is None:
        raise HTTPException(status_code=404, detail="BOQ item not found")
    item.project.context_version += 1
    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/projects/{project_id}/schedule/tasks")
def list_schedule_tasks(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    tasks = db.scalars(select(ScheduleTask).where(ScheduleTask.project_id == project_id).order_by(ScheduleTask.name)).all()
    return [{"id": task.id, "room_id": task.room_id, "name": task.name, "duration_days": task.duration_days,
             "width_change_days_per_m": task.width_change_days_per_m, "status": task.status} for task in tasks]


@app.post("/api/projects/{project_id}/schedule/tasks", status_code=status.HTTP_201_CREATED)
def create_schedule_task(project_id: str, request: ScheduleTaskCreate, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    project = db.get(Project, project_id)
    validate_room_reference(db, project_id, request.room_id)
    task = ScheduleTask(id=request.id or str(uuid4()), project_id=project_id, **request.model_dump(exclude={"id"}))
    if db.get(ScheduleTask, task.id):
        raise HTTPException(status_code=409, detail="Schedule task id already exists")
    db.add(task); project.context_version += 1; db.commit(); db.refresh(task)
    return {"id": task.id, "room_id": task.room_id, "name": task.name, "duration_days": task.duration_days,
            "width_change_days_per_m": task.width_change_days_per_m, "status": task.status}


@app.post("/api/projects/{project_id}/schedule/tasks/import", status_code=status.HTTP_201_CREATED)
def import_schedule_tasks(project_id: str, request: ScheduleTaskImport, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    ids = [item.id for item in request.items if item.id is not None]
    if len(ids) != len(set(ids)) or (ids and db.scalars(select(ScheduleTask.id).where(ScheduleTask.id.in_(ids))).all()):
        raise HTTPException(status_code=409, detail="Imported schedule task ids must be unique")
    for item in request.items:
        validate_room_reference(db, project_id, item.room_id)
    tasks = [ScheduleTask(id=item.id or str(uuid4()), project_id=project_id, **item.model_dump(exclude={"id"}))
             for item in request.items]
    db.add_all(tasks); project.context_version += 1; db.commit()
    return [{"id": task.id, "room_id": task.room_id, "name": task.name, "duration_days": task.duration_days,
             "width_change_days_per_m": task.width_change_days_per_m, "status": task.status} for task in tasks]


@app.patch("/api/projects/{project_id}/schedule/tasks/{task_id}")
def update_schedule_task(project_id: str, task_id: str, request: ScheduleTaskUpdate, db: Session = Depends(get_db)):
    task = db.scalar(select(ScheduleTask).where(ScheduleTask.id == task_id, ScheduleTask.project_id == project_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    values = request.model_dump(exclude_unset=True)
    if "room_id" in values:
        validate_room_reference(db, project_id, values["room_id"])
    for key, value in values.items():
        if value is not None or key in {"room_id", "width_change_days_per_m"}:
            setattr(task, key, value)
    db.get(Project, project_id).context_version += 1
    db.commit(); db.refresh(task)
    return {"id": task.id, "room_id": task.room_id, "name": task.name, "duration_days": task.duration_days,
            "width_change_days_per_m": task.width_change_days_per_m, "status": task.status}


@app.delete("/api/projects/{project_id}/schedule/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule_task(project_id: str, task_id: str, db: Session = Depends(get_db)):
    task = db.scalar(select(ScheduleTask).where(ScheduleTask.id == task_id, ScheduleTask.project_id == project_id))
    if task is None:
        raise HTTPException(status_code=404, detail="Schedule task not found")
    db.get(Project, project_id).context_version += 1
    db.delete(task); db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/projects/{project_id}/procurement")
def list_procurement_items(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    items = db.scalars(select(ProcurementItem).where(ProcurementItem.project_id == project_id).order_by(ProcurementItem.description)).all()
    return [{"id": item.id, "room_id": item.room_id, "description": item.description, "unit": item.unit,
             "quantity_per_m2": item.quantity_per_m2, "unit_rate": item.unit_rate, "lead_time_days": item.lead_time_days} for item in items]


@app.post("/api/projects/{project_id}/procurement", status_code=status.HTTP_201_CREATED)
def create_procurement_item(project_id: str, request: ProcurementItemCreate, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    project = db.get(Project, project_id)
    validate_room_reference(db, project_id, request.room_id)
    item = ProcurementItem(id=request.id or str(uuid4()), project_id=project_id, **request.model_dump(exclude={"id"}))
    if db.get(ProcurementItem, item.id):
        raise HTTPException(status_code=409, detail="Procurement item id already exists")
    db.add(item); project.context_version += 1; db.commit(); db.refresh(item)
    return {"id": item.id, "room_id": item.room_id, "description": item.description, "unit": item.unit,
            "quantity_per_m2": item.quantity_per_m2, "unit_rate": item.unit_rate, "lead_time_days": item.lead_time_days}


@app.post("/api/projects/{project_id}/procurement/import", status_code=status.HTTP_201_CREATED)
def import_procurement_items(project_id: str, request: ProcurementImportRequest, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    ids = [item.id for item in request.items if item.id is not None]
    if len(ids) != len(set(ids)) or (ids and db.scalars(select(ProcurementItem.id).where(ProcurementItem.id.in_(ids))).all()):
        raise HTTPException(status_code=409, detail="Imported procurement item ids must be unique")
    for item in request.items:
        validate_room_reference(db, project_id, item.room_id)
    items = [ProcurementItem(id=item.id or str(uuid4()), project_id=project_id, **item.model_dump(exclude={"id"}))
             for item in request.items]
    db.add_all(items); project.context_version += 1; db.commit()
    return [{"id": item.id, "room_id": item.room_id, "description": item.description, "unit": item.unit,
             "quantity_per_m2": item.quantity_per_m2, "unit_rate": item.unit_rate, "lead_time_days": item.lead_time_days} for item in items]


@app.patch("/api/projects/{project_id}/procurement/{item_id}")
def update_procurement_item(project_id: str, item_id: str, request: ProcurementItemUpdate, db: Session = Depends(get_db)):
    item = db.scalar(select(ProcurementItem).where(ProcurementItem.id == item_id, ProcurementItem.project_id == project_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Procurement item not found")
    values = request.model_dump(exclude_unset=True)
    if "room_id" in values:
        validate_room_reference(db, project_id, values["room_id"])
    for key, value in values.items():
        if value is not None or key in {"room_id", "unit_rate", "lead_time_days"}:
            setattr(item, key, value)
    db.get(Project, project_id).context_version += 1
    db.commit(); db.refresh(item)
    return {"id": item.id, "room_id": item.room_id, "description": item.description, "unit": item.unit,
            "quantity_per_m2": item.quantity_per_m2, "unit_rate": item.unit_rate, "lead_time_days": item.lead_time_days}


@app.delete("/api/projects/{project_id}/procurement/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_procurement_item(project_id: str, item_id: str, db: Session = Depends(get_db)):
    item = db.scalar(select(ProcurementItem).where(ProcurementItem.id == item_id, ProcurementItem.project_id == project_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Procurement item not found")
    db.get(Project, project_id).context_version += 1
    db.delete(item); db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/project")
def get_demo_project(db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == "demo-project").options(selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if project is None:
        raise HTTPException(status_code=404, detail="Demo project not found")
    data = project_payload(project)
    room = next((room for level in project.building_model.levels for room in level.rooms if room.id == "living-room"), None)
    data["room"] = {"id": room.id, "name": room.name, "length_m": room.length_m,
                    "width_m": room.width_m, "area_m2": room.length_m * room.width_m} if room else None
    data["boq"] = [boq_payload(item, room if room and item.room_id == room.id else None) for item in project.boq_items]
    return data


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_DOCUMENT_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".csv", ".xlsx"}


def document_payload(document: ProjectDocument) -> dict:
    return {"id": document.id, "project_id": document.project_id,
            "original_name": document.original_name, "content_type": document.content_type,
            "status": document.status, "extraction": document.extraction_json,
            "reviewed_data": document.reviewed_json,
            "created_at": document.created_at.isoformat() if document.created_at else None,
            "reviewed_at": document.reviewed_at.isoformat() if document.reviewed_at else None}


def change_payload(record: ChangeRecord) -> dict:
    return {"id": record.id, "project_id": record.project_id, "parent_change_id": record.parent_change_id,
            "action": record.action, "status": record.status, "room_id": record.room_id,
            "before": record.before_json, "after": record.after_json,
            "area_delta_m2": record.area_delta_m2, "cost_delta": record.cost_delta,
            "model_version_before": record.model_version_before,
            "model_version_after": record.model_version_after,
            "context_version_before": record.context_version_before,
            "context_version_after": record.context_version_after,
            "created_at": record.created_at.isoformat() if record.created_at else None}


def load_project_and_room(db: Session, project_id: str, room_id: str):
    project = db.scalar(select(Project).where(Project.id == project_id).options(
        selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms),
        selectinload(Project.boq_items)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    room = next((room for level in project.building_model.levels for room in level.rooms if room.id == room_id), None) if project.building_model else None
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found in the project model")
    return project, room


def room_snapshot(room: Room) -> dict:
    return {"id": room.id, "name": room.name, "length_m": room.length_m,
            "width_m": room.width_m, "area_m2": room.length_m * room.width_m}


def cost_for_room(project: Project, room_id: str, area: float) -> float | None:
    items = [item for item in project.boq_items if item.room_id == room_id]
    return sum(area * item.unit_rate for item in items) if items else None


def validate_room_reference(db: Session, project_id: str, room_id: str | None) -> None:
    if room_id is None:
        return
    exists = db.scalar(select(Room.id).join(Level).join(BuildingModel).where(
        Room.id == room_id, BuildingModel.project_id == project_id))
    if exists is None:
        raise HTTPException(status_code=422, detail="room_id must identify a room in this project")


def schedule_impacts(db: Session, project_id: str, room_id: str, width_delta: float) -> list[dict]:
    tasks = db.scalars(select(ScheduleTask).where(ScheduleTask.project_id == project_id, ScheduleTask.room_id == room_id)).all()
    return [{"task_id": task.id, "name": task.name, "status": task.status,
             "impact": "unknown" if task.width_change_days_per_m is None else "rule_based",
             "duration_delta_days": width_delta * task.width_change_days_per_m if task.width_change_days_per_m is not None else None}
            for task in tasks]


def procurement_impacts(db: Session, project_id: str, room_id: str, area_delta: float) -> list[dict]:
    items = db.scalars(select(ProcurementItem).where(ProcurementItem.project_id == project_id, ProcurementItem.room_id == room_id)).all()
    result = []
    for item in items:
        quantity_delta = area_delta * item.quantity_per_m2
        result.append({"item_id": item.id, "description": item.description,
                       "quantity_delta": quantity_delta, "unit": item.unit,
                       "cost_delta": quantity_delta * item.unit_rate if item.unit_rate is not None else None,
                       "lead_time_days": item.lead_time_days,
                       "lead_time_status": "provided" if item.lead_time_days is not None else "unknown"})
    return result


@app.get("/api/projects/{project_id}/documents")
def list_documents(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    documents = db.scalars(select(ProjectDocument).where(ProjectDocument.project_id == project_id).order_by(ProjectDocument.created_at)).all()
    return [document_payload(document) for document in documents]


@app.post("/api/projects/{project_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(project_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    original_name = Path(file.filename or "upload").name[:255]
    suffix = Path(original_name).suffix.lower()
    if suffix not in ALLOWED_DOCUMENT_SUFFIXES:
        raise HTTPException(status_code=415, detail="Supported document types are PDF, PNG, JPG, TIFF, CSV, and XLSX")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploads are limited to 20 MB")
    try:
        extraction = extract_document(original_name, content)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not read this document: {type(exc).__name__}") from exc
    document_id = str(uuid4())
    storage_key = f"uploads/{project_id}/{document_id}{suffix}"
    backend_root = Path(__file__).resolve().parents[1]
    target = (backend_root / storage_key).resolve()
    upload_root = (backend_root / "uploads").resolve()
    if not target.is_relative_to(upload_root):
        raise HTTPException(status_code=400, detail="Invalid upload path")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    document = ProjectDocument(id=document_id, project_id=project_id, original_name=original_name,
                               content_type=file.content_type or "application/octet-stream", storage_key=storage_key,
                               status=extraction["status"], extraction_json=extraction)
    db.add(document)
    db.commit()
    db.refresh(document)
    return document_payload(document)


@app.post("/api/projects/{project_id}/documents/{document_id}/reanalyze")
def reanalyze_document(project_id: str, document_id: str, db: Session = Depends(get_db)):
    """Run the current local floor-plan reader on an earlier upload."""
    document = db.scalar(select(ProjectDocument).where(
        ProjectDocument.id == document_id, ProjectDocument.project_id == project_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    backend_root = Path(__file__).resolve().parents[1]
    source = (backend_root / document.storage_key).resolve()
    uploads_root = (backend_root / "uploads").resolve()
    if not source.is_relative_to(uploads_root) or not source.is_file():
        raise HTTPException(status_code=404, detail="The original uploaded file is no longer available")
    try:
        extraction = extract_document(document.original_name, source.read_bytes())
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not re-read this document: {type(exc).__name__}") from exc
    document.extraction_json = extraction
    document.reviewed_json = None
    document.reviewed_at = None
    if document.status != "model_built":
        document.status = extraction.get("status", "needs_review")
    db.commit()
    db.refresh(document)
    return document_payload(document)


@app.post("/api/projects/{project_id}/documents/{document_id}/build-model")
def build_model_from_document(project_id: str, document_id: str, request: FloorPlanBuildRequest,
                              db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id).options(
        selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    document = db.scalar(select(ProjectDocument).where(
        ProjectDocument.id == document_id, ProjectDocument.project_id == project_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    source = document.reviewed_json or document.extraction_json
    if source.get("document_type") != "floor_plan":
        raise HTTPException(status_code=422, detail="This upload does not contain a detected floor plan.")
    try:
        raw_model, summary = model_from_floor_plan(
            source, document.id, footprint_length_m=request.footprint_length_m,
            footprint_width_m=request.footprint_width_m,
            existing_model=model_payload(project.building_model) if project.building_model else None)
        model_input = BuildingModelInput.model_validate(raw_model)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    requested_ids = {room.id for level in model_input.levels for room in level.rooms}
    referenced_ids = set(db.scalars(select(BoqItem.room_id).where(BoqItem.project_id == project_id)).all())
    referenced_ids.update(room_id for room_id in db.scalars(
        select(ScheduleTask.room_id).where(ScheduleTask.project_id == project_id)).all() if room_id)
    referenced_ids.update(room_id for room_id in db.scalars(
        select(ProcurementItem.room_id).where(ProcurementItem.project_id == project_id)).all() if room_id)
    missing_ids = referenced_ids - requested_ids
    mapped_references: list[str] = []
    if missing_ids:
        # Retain existing room IDs for project records. A scanned drawing may
        # detect unlabeled “Room 1” regions where the model already has named
        # rooms; keeping the ID prevents BOQ rows from being deleted by the
        # room foreign key when the imported model replaces the old layout.
        old_rooms = {}
        old_orders = {}
        if project.building_model:
            for old_level in project.building_model.levels:
                for old_room in old_level.rooms:
                    old_rooms[old_room.id] = old_room
                    old_orders[old_room.id] = old_level.order

        def room_key(name: str) -> str:
            value = re.sub(r"[^a-z0-9 ]", " ", name.lower()).strip()
            value = re.sub(r"\s+", " ", value)
            if value in {"living", "lounge", "family lounge", "family room", "living room"}: return "living room"
            if value in {"bed", "bed room", "bedroom"}: return "bedroom"
            if value in {"bath", "bath room", "wc", "toilet", "washroom"}: return "bathroom"
            if value.startswith("room ") or value == "room": return ""
            return value

        assignments: set[tuple[int, int]] = set()
        for reference_id in sorted(missing_ids):
            old_room = old_rooms.get(reference_id)
            old_order = old_orders.get(reference_id, 0)
            old_key = room_key(old_room.name) if old_room else ""
            candidates = []
            for level_index, level_input in enumerate(model_input.levels):
                if level_index != old_order:
                    continue  # Never move a referenced room across floors implicitly.
                for room_index, new_room in enumerate(level_input.rooms):
                    if new_room.id in referenced_ids or (level_index, room_index) in assignments:
                        continue
                    new_key = room_key(new_room.name)
                    same_label = bool(old_key and new_key == old_key)
                    generic_label = not new_key
                    old_area = old_room.length_m * old_room.width_m if old_room else 0
                    new_area = new_room.length_m * new_room.width_m
                    area_delta = abs(new_area - old_area) / max(old_area, 1) if old_area else 0
                    # Prefer an actual semantic match. When OCR only found
                    # generic room numbers, use the closest sized region on the
                    # same floor and mark that association for review.
                    score = (0 if same_label else 2 if generic_label else 8) + area_delta
                    candidates.append((score, level_index, room_index, new_room))
            if not candidates:
                continue
            _, level_index, room_index, target = min(candidates, key=lambda item: item[0])
            old_name = old_room.name if old_room else "existing room"
            target.id = reference_id
            assignments.add((level_index, room_index))
            mapped_references.append(f"{old_name} → {target.name}")
        requested_ids = {room.id for level in model_input.levels for room in level.rooms}
        if not referenced_ids.issubset(requested_ids):
            raise HTTPException(status_code=409, detail=(
                "Some existing project records reference rooms on floors not present in this plan. "
                "Add those floor pages to the intake or move the records to a room on an imported floor."))
        if mapped_references:
            notes = list(model_input.metadata.get("review_notes", []))
            notes.append("Some existing project records were kept by matching them to the closest imported room area. Review these room links: " + "; ".join(mapped_references) + ".")
            model_input.metadata["review_notes"] = notes
            summary += " Existing project records were retained and mapped to imported room areas; review the room links."
    model = install_model(db, project, model_input, increment=project.building_model is not None)
    document.status = "model_built"
    document.extraction_json = {**document.extraction_json, "built_model_version": model.version}
    db.commit()
    db.refresh(project)
    return {"summary": summary, "model": model_payload(project.building_model), "document": document_payload(document)}


@app.get("/api/projects/{project_id}/documents/{document_id}")
def get_document(project_id: str, document_id: str, db: Session = Depends(get_db)):
    document = db.scalar(select(ProjectDocument).where(ProjectDocument.id == document_id, ProjectDocument.project_id == project_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document_payload(document)


@app.put("/api/projects/{project_id}/documents/{document_id}/review")
def review_document(project_id: str, document_id: str, request: DocumentReview, db: Session = Depends(get_db)):
    document = db.scalar(select(ProjectDocument).where(ProjectDocument.id == document_id, ProjectDocument.project_id == project_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    document.reviewed_json = request.reviewed_data
    document.reviewed_at = datetime.now(timezone.utc)
    document.status = "reviewed"
    db.commit()
    db.refresh(document)
    return document_payload(document)


@app.delete("/api/projects/{project_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(project_id: str, document_id: str, db: Session = Depends(get_db)):
    document = db.scalar(select(ProjectDocument).where(ProjectDocument.id == document_id, ProjectDocument.project_id == project_id))
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    storage_key = document.storage_key
    db.delete(document)
    db.commit()
    remove_stored_document(storage_key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def load_report_project(db: Session, project_id: str):
    project = db.scalar(select(Project).where(Project.id == project_id).options(
        selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms),
        selectinload(Project.boq_items), selectinload(Project.schedule_tasks),
        selectinload(Project.procurement_items), selectinload(Project.documents)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@app.get("/api/projects/{project_id}/verification")
def run_verification(project_id: str, db: Session = Depends(get_db)):
    return verify_project(load_report_project(db, project_id))


@app.post("/api/projects/{project_id}/reports", status_code=status.HTTP_201_CREATED)
def create_impact_report(project_id: str, request: ReportRequest, db: Session = Depends(get_db)):
    project = load_report_project(db, project_id)
    if request.change_id:
        change = db.scalar(select(ChangeRecord).where(ChangeRecord.id == request.change_id,
                                                     ChangeRecord.project_id == project_id,
                                                     ChangeRecord.status.in_(["applied", "undone"])))
        if change is None:
            raise HTTPException(status_code=404, detail="Applied change record not found")
    else:
        change = db.scalar(select(ChangeRecord).where(ChangeRecord.project_id == project_id,
                                                     ChangeRecord.status == "applied")
                           .order_by(ChangeRecord.created_at.desc()).limit(1))
    report_data = build_impact_report(project, change)
    record = ImpactReport(id=str(uuid4()), project_id=project_id,
                          model_version=project.building_model.version if project.building_model else None,
                          context_version=project.context_version, report_json=report_data)
    db.add(record)
    db.commit()
    return {"id": record.id, **report_data}


@app.get("/api/projects/{project_id}/reports")
def list_impact_reports(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    records = db.scalars(select(ImpactReport).where(ImpactReport.project_id == project_id).order_by(ImpactReport.generated_at.desc())).all()
    return [{"id": item.id, "model_version": item.model_version, "context_version": item.context_version,
             "generated_at": item.generated_at.isoformat()} for item in records]


@app.get("/api/projects/{project_id}/reports/{report_id}")
def get_impact_report(project_id: str, report_id: str, db: Session = Depends(get_db)):
    record = db.scalar(select(ImpactReport).where(ImpactReport.id == report_id, ImpactReport.project_id == project_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return {"id": record.id, **record.report_json}


@app.get("/api/projects/{project_id}/reports/{report_id}/download")
def download_impact_report(project_id: str, report_id: str, db: Session = Depends(get_db)):
    record = db.scalar(select(ImpactReport).where(ImpactReport.id == report_id, ImpactReport.project_id == project_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Report not found")
    pdf = build_report_pdf({"id": record.id, **record.report_json})
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="ConstructMind-project-report.pdf"',
    })


@app.get("/api/capabilities")
def capabilities():
    return {"deterministic_width_changes": True, "llm": runtime_status()}


def interpret_project_request(project: Project, text: str) -> dict:
    rooms = [RoomContext(id=room.id, name=room.name, width_m=room.width_m)
             for level in project.building_model.levels for room in level.rooms] if project.building_model else []
    parsed = parse_change(text, rooms)
    result = parsed.model_dump()
    result["preview"] = None
    if parsed.room_id and parsed.width_m is not None:
        room = next(room for level in project.building_model.levels for room in level.rooms if room.id == parsed.room_id)
        before_area = room.length_m * room.width_m
        after_area = room.length_m * parsed.width_m
        before_cost = cost_for_room(project, parsed.room_id, before_area)
        after_cost = cost_for_room(project, parsed.room_id, after_area)
        result["preview"] = {"room_name": room.name, "before_area_m2": before_area,
                             "after_area_m2": after_area, "area_delta_m2": after_area - before_area,
                             "cost_delta": after_cost - before_cost if before_cost is not None else None}
    return result


def load_conversation_project(db: Session, project_id: str):
    project = db.scalar(select(Project).where(Project.id == project_id).options(
        selectinload(Project.building_model).selectinload(BuildingModel.levels).selectinload(Level.rooms),
        selectinload(Project.boq_items)))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def conversation_payload(turn: ConversationTurn) -> dict:
    return {"id": turn.id, "request_text": turn.request_text, "assistant_text": turn.assistant_text,
            "interpretation": turn.interpretation_json,
            "created_at": turn.created_at.isoformat() if turn.created_at else None}


@app.post("/api/projects/{project_id}/requests/parse")
def parse_change_request(project_id: str, request: ChangeTextRequest, db: Session = Depends(get_db)):
    return interpret_project_request(load_conversation_project(db, project_id), request.text)


@app.get("/api/projects/{project_id}/conversation")
def get_conversation(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    turns = db.scalars(select(ConversationTurn).where(ConversationTurn.project_id == project_id).order_by(ConversationTurn.created_at, ConversationTurn.id)).all()
    return [conversation_payload(turn) for turn in turns]


@app.post("/api/projects/{project_id}/conversation", status_code=status.HTTP_201_CREATED)
def add_conversation_turn(project_id: str, request: ConversationTurnRequest, db: Session = Depends(get_db)):
    project = load_conversation_project(db, project_id)
    interpretation = interpret_project_request(project, request.text)
    proposal = interpretation.get("preview")
    if interpretation.get("width_m") is not None:
        summary = f"Interpreted as setting {proposal['room_name']} width to {interpretation['width_m']} m. Area change: {proposal['area_delta_m2']:+g} m². "
        if proposal["cost_delta"] is None:
            summary += "Cost impact is unknown because no rate is configured. "
        else:
            summary += f"Cost impact: {proposal['cost_delta']:+g} in project currency at the configured rate. "
        summary += "This is a proposal only; preview and confirm before applying."
    else:
        summary = "I could not form a supported change. " + " ".join(interpretation.get("ambiguities", []))
    turn = ConversationTurn(id=str(uuid4()), project_id=project_id, request_text=request.text,
                            assistant_text=summary, interpretation_json=interpretation)
    db.add(turn)
    db.commit()
    db.refresh(turn)
    return conversation_payload(turn)


@app.post("/api/projects/{project_id}/changes/preview", status_code=status.HTTP_201_CREATED)
def preview_width_change(project_id: str, request: WidthChangePreview, db: Session = Depends(get_db)):
    project, room = load_project_and_room(db, project_id, request.room_id)
    before = room_snapshot(room)
    if room.width_m == request.width_m:
        raise HTTPException(status_code=422, detail="The requested width matches the current width")
    after = {**before, "width_m": request.width_m,
             "area_m2": room.length_m * request.width_m}
    rate_cost_before = cost_for_room(project, room.id, before["area_m2"])
    rate_cost_after = cost_for_room(project, room.id, after["area_m2"])
    width_delta = request.width_m - room.width_m
    area_delta = after["area_m2"] - before["area_m2"]
    after["schedule_impacts"] = schedule_impacts(db, project.id, room.id, width_delta)
    after["procurement_impacts"] = procurement_impacts(db, project.id, room.id, area_delta)
    record = ChangeRecord(id=str(uuid4()), project_id=project.id, action="change", status="previewed",
                          room_id=room.id, before_json=before, after_json=after,
                          area_delta_m2=area_delta,
                          cost_delta=rate_cost_after - rate_cost_before if rate_cost_before is not None else None,
                          model_version_before=project.building_model.version,
                          context_version_before=project.context_version)
    db.add(record)
    db.commit()
    db.refresh(record)
    return change_payload(record)


@app.post("/api/projects/{project_id}/changes/{change_id}/apply")
def apply_change(project_id: str, change_id: str, request: ChangeApproval, db: Session = Depends(get_db)):
    record = db.scalar(select(ChangeRecord).where(ChangeRecord.id == change_id, ChangeRecord.project_id == project_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Change preview not found")
    if not request.confirmed:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required to apply a change")
    if record.status != "previewed":
        raise HTTPException(status_code=409, detail="Change preview is no longer pending")
    project, room = load_project_and_room(db, project_id, record.room_id)
    if (project.building_model.version != record.model_version_before
            or project.context_version != record.context_version_before
            or room_snapshot(room) != record.before_json):
        raise HTTPException(status_code=409, detail="The model changed after preview; create a new preview")
    room.width_m = record.after_json["width_m"]
    project.building_model.version += 1
    record.status = "applied"
    record.model_version_after = project.building_model.version
    record.context_version_after = project.context_version
    db.commit()
    db.refresh(record)
    return change_payload(record)


@app.post("/api/projects/{project_id}/changes/{change_id}/reject")
def reject_change(project_id: str, change_id: str, db: Session = Depends(get_db)):
    record = db.scalar(select(ChangeRecord).where(ChangeRecord.id == change_id, ChangeRecord.project_id == project_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Change preview not found")
    if record.status != "previewed":
        raise HTTPException(status_code=409, detail="Only a pending preview can be rejected")
    record.status = "rejected"
    db.commit()
    return change_payload(record)


@app.get("/api/projects/{project_id}/changes")
def list_changes(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    records = db.scalars(select(ChangeRecord).where(ChangeRecord.project_id == project_id).order_by(ChangeRecord.created_at, ChangeRecord.id)).all()
    return [change_payload(record) for record in records]


@app.post("/api/projects/{project_id}/changes/{change_id}/undo")
def undo_change(project_id: str, change_id: str, db: Session = Depends(get_db)):
    original = db.scalar(select(ChangeRecord).where(ChangeRecord.id == change_id, ChangeRecord.project_id == project_id))
    if original is None:
        raise HTTPException(status_code=404, detail="Change record not found")
    if original.action != "change" or original.status != "applied":
        raise HTTPException(status_code=409, detail="Only an applied change can be undone once")
    project, room = load_project_and_room(db, project_id, original.room_id)
    after_room = {key: original.after_json[key] for key in ("id", "name", "length_m", "width_m", "area_m2")}
    if (project.building_model.version != original.model_version_after
            or project.context_version != original.context_version_after
            or room_snapshot(room) != after_room):
        raise HTTPException(status_code=409, detail="The model has changed since this change; undo is no longer safe")
    before = room_snapshot(room)
    room.width_m = original.before_json["width_m"]
    project.building_model.version += 1
    after = room_snapshot(room)
    original.status = "undone"
    undo_record = ChangeRecord(id=str(uuid4()), project_id=project_id, parent_change_id=original.id,
                               action="undo", status="applied", room_id=room.id,
                               before_json=before, after_json=after,
                               area_delta_m2=after["area_m2"] - before["area_m2"],
                               cost_delta=(cost_for_room(project, room.id, after["area_m2"]) - cost_for_room(project, room.id, before["area_m2"])) if cost_for_room(project, room.id, before["area_m2"]) is not None else None,
                               model_version_before=project.building_model.version - 1,
                               model_version_after=project.building_model.version,
                               context_version_before=project.context_version,
                               context_version_after=project.context_version)
    db.add(undo_record)
    db.commit()
    db.refresh(undo_record)
    return change_payload(undo_record)
