from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class OpeningInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    type: str
    offset_m: float = Field(ge=0, le=10000)
    width_m: float = Field(gt=0.1, le=20)
    height_m: float = Field(gt=0.1, le=20)
    sill_height_m: float = Field(default=0, ge=0, le=20)

    @field_validator("type")
    @classmethod
    def supported_opening_type(cls, value: str) -> str:
        if value not in {"door", "window"}:
            raise ValueError("Opening type must be door or window")
        return value


class WallInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    side: str
    height_m: float = Field(gt=0.1, le=1000)
    thickness_m: float = Field(gt=0.03, le=2)
    material: str = Field(default="Masonry", min_length=1, max_length=80)
    openings: list[OpeningInput] = Field(default_factory=list, max_length=20)

    @field_validator("side")
    @classmethod
    def supported_side(cls, value: str) -> str:
        if value not in {"north", "east", "south", "west"}:
            raise ValueError("Wall side must be north, east, south, or west")
        return value


class RoofInput(BaseModel):
    type: str = "flat"
    thickness_m: float = Field(default=0.15, gt=0.03, le=2)
    overhang_m: float = Field(default=0.3, ge=0, le=5)
    pitch_deg: float = Field(default=25, ge=5, le=60)
    material: str = Field(default="Concrete", min_length=1, max_length=80)

    @field_validator("type")
    @classmethod
    def supported_roof_type(cls, value: str) -> str:
        if value not in {"flat", "gable"}:
            raise ValueError("Roof type must be flat or gable")
        return value


class FurnitureInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    kind: str = Field(default="furniture", min_length=1, max_length=40)
    x_m: float = Field(ge=0, le=10000)
    z_m: float = Field(ge=0, le=10000)
    width_m: float = Field(gt=0.05, le=20)
    depth_m: float = Field(gt=0.05, le=20)
    height_m: float = Field(gt=0.05, le=10)
    color: str = Field(default="#9a7358", pattern=r"^#[0-9A-Fa-f]{6}$")


class RoomInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    length_m: float = Field(gt=0, le=10000)
    width_m: float = Field(gt=0, le=10000)
    walls: list[WallInput] = Field(default_factory=list, max_length=4)
    roof: RoofInput | None = None
    furniture: list[FurnitureInput] = Field(default_factory=list, max_length=100)

    @property
    def area_m2(self) -> float:
        return self.length_m * self.width_m

    @model_validator(mode="after")
    def validate_walls_and_openings(self):
        sides = [wall.side for wall in self.walls]
        if len(sides) != len(set(sides)):
            raise ValueError("A room can have only one wall per side")
        for wall in self.walls:
            side_length = self.length_m if wall.side in {"north", "south"} else self.width_m
            for opening in wall.openings:
                if opening.offset_m + opening.width_m > side_length + 1e-6:
                    raise ValueError(f"The {wall.side} wall {opening.type} must fit within the wall length")
                if opening.sill_height_m + opening.height_m > wall.height_m + 1e-6:
                    raise ValueError(f"The {wall.side} wall {opening.type} must fit within the wall height")
                if opening.type == "door" and opening.sill_height_m != 0:
                    raise ValueError("Doors must start at floor level")
            for index, opening in enumerate(wall.openings):
                for other in wall.openings[index + 1:]:
                    horizontal_overlap = min(opening.offset_m + opening.width_m, other.offset_m + other.width_m) - max(opening.offset_m, other.offset_m)
                    vertical_overlap = min(opening.sill_height_m + opening.height_m, other.sill_height_m + other.height_m) - max(opening.sill_height_m, other.sill_height_m)
                    if horizontal_overlap > 1e-6 and vertical_overlap > 1e-6:
                        raise ValueError("Openings on the same wall cannot overlap")
        for item in self.furniture:
            if item.x_m + item.width_m > self.length_m + 1e-6 or item.z_m + item.depth_m > self.width_m + 1e-6:
                raise ValueError(f"Furniture '{item.name}' must fit within the room")
        return self


class LevelInput(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    elevation_m: float = Field(default=0, ge=-1000, le=10000)
    height_m: float = Field(default=3, gt=0, le=1000)
    order: int = Field(default=0, ge=0)
    rooms: list[RoomInput] = Field(default_factory=list)


class BuildingModelInput(BaseModel):
    schema_version: str = Field(default="1.0", min_length=1, max_length=16)
    units: str = "metric"
    metadata: dict[str, Any] = Field(default_factory=dict)
    levels: list[LevelInput] = Field(default_factory=list)

    @field_validator("units")
    @classmethod
    def supported_units(cls, value: str) -> str:
        if value != "metric":
            raise ValueError("Only metric units are supported in this release")
        return value

    @model_validator(mode="after")
    def unique_entity_ids(self):
        level_ids = [level.id for level in self.levels]
        room_ids = [room.id for level in self.levels for room in level.rooms]
        if len(level_ids) != len(set(level_ids)):
            raise ValueError("Level ids must be unique within a building model")
        if len(room_ids) != len(set(room_ids)):
            raise ValueError("Room ids must be unique within a building model")
        return self


class ProjectCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    budget: float | None = Field(default=None, ge=0)
    units: str = "metric"
    model: BuildingModelInput | None = None

    @field_validator("units")
    @classmethod
    def supported_units(cls, value: str) -> str:
        if value != "metric":
            raise ValueError("Only metric units are supported in this release")
        return value


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    budget: float | None = Field(default=None, ge=0)


class ProjectOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    location: str | None
    currency: str
    budget: float | None
    units: str
    created_at: datetime
    updated_at: datetime


class BoqItemCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=64)
    room_id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=200)
    unit: str = "m2"
    unit_rate: float = Field(ge=0, le=1_000_000_000)

    @field_validator("unit")
    @classmethod
    def supported_quantity_unit(cls, value: str) -> str:
        if value != "m2":
            raise ValueError("Only area-based BOQ items in m2 are supported in this release")
        return value


class BoqItemUpdate(BaseModel):
    description: str | None = Field(default=None, min_length=1, max_length=200)
    unit_rate: float | None = Field(default=None, ge=0, le=1_000_000_000)


class BoqImportRequest(BaseModel):
    items: list[BoqItemCreate] = Field(min_length=1, max_length=1000)


class WidthChangePreview(BaseModel):
    room_id: str = Field(min_length=1, max_length=64)
    width_m: float = Field(gt=0, le=10000)


class ChangeApproval(BaseModel):
    confirmed: bool


class ChangeTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class DocumentReview(BaseModel):
    reviewed_data: dict[str, Any]


class ConversationTurnRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ScheduleTaskCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=64)
    room_id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    duration_days: float = Field(gt=0, le=36500)
    width_change_days_per_m: float | None = Field(default=None, ge=0, le=36500)
    status: str = "planned"

    @field_validator("status")
    @classmethod
    def supported_status(cls, value: str) -> str:
        if value not in {"planned", "in_progress", "complete"}:
            raise ValueError("status must be planned, in_progress, or complete")
        return value


class ScheduleTaskUpdate(BaseModel):
    room_id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    duration_days: float | None = Field(default=None, gt=0, le=36500)
    width_change_days_per_m: float | None = Field(default=None, ge=0, le=36500)
    status: str | None = None

    @field_validator("status")
    @classmethod
    def supported_update_status(cls, value: str | None) -> str | None:
        if value is not None and value not in {"planned", "in_progress", "complete"}:
            raise ValueError("status must be planned, in_progress, or complete")
        return value


class ScheduleTaskImport(BaseModel):
    items: list[ScheduleTaskCreate] = Field(min_length=1, max_length=1000)


class ProcurementItemCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=64)
    room_id: str | None = Field(default=None, max_length=64)
    description: str = Field(min_length=1, max_length=200)
    unit: str = "m2"
    quantity_per_m2: float = Field(ge=0, le=1000000)
    unit_rate: float | None = Field(default=None, ge=0, le=1000000000)
    lead_time_days: int | None = Field(default=None, ge=0, le=36500)

    @field_validator("unit")
    @classmethod
    def supported_procurement_unit(cls, value: str) -> str:
        if value != "m2":
            raise ValueError("Only area-based m2 procurement items are supported")
        return value


class ProcurementItemUpdate(BaseModel):
    room_id: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, min_length=1, max_length=200)
    quantity_per_m2: float | None = Field(default=None, ge=0, le=1000000)
    unit_rate: float | None = Field(default=None, ge=0, le=1000000000)
    lead_time_days: int | None = Field(default=None, ge=0, le=36500)
    unit: str | None = None

    @field_validator("unit")
    @classmethod
    def supported_update_unit(cls, value: str | None) -> str | None:
        if value is not None and value != "m2":
            raise ValueError("Only area-based m2 procurement items are supported")
        return value


class ProcurementImportRequest(BaseModel):
    items: list[ProcurementItemCreate] = Field(min_length=1, max_length=1000)


class ReportRequest(BaseModel):
    change_id: str | None = None


class BuildingBriefRequest(BaseModel):
    brief: str = Field(min_length=8, max_length=3000)
