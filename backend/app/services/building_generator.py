"""Offline, rules-based starter building layouts from a natural-language brief."""
from __future__ import annotations

import math
import re
from uuid import uuid4


NUMBER_WORDS = {
    "one": 1, "single": 1, "a": 1, "an": 1, "two": 2, "three": 3,
    "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
}


def _count(text: str, pattern: str, default: int, minimum: int, maximum: int) -> int:
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return default
    value = match.group(1).lower()
    try:
        count = int(value)
    except ValueError:
        count = NUMBER_WORDS.get(value, default)
    return max(minimum, min(maximum, count))


def _dimension(text: str, labels: str, fallback: float | None) -> float | None:
    number = r"(\d+(?:\.\d+)?)"
    units = r"\s*(?:m|meter(?:s)?|metre(?:s)?)?"
    patterns = [
        rf"{number}{units}\s*(?:{labels})\b",
        rf"\b(?:{labels})\s*(?:(?:is|of)\s*)?{number}{units}",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = float(match.group(1))
            if 2 <= value <= 100:
                return value
    return fallback


def _furnishings(room_name: str, length: float, width: float, wall_height: float = 3.0) -> list[dict]:
    label = room_name.lower()
    items: list[dict] = []

    def add(name: str, kind: str, w: float, d: float, h: float, cx: float, cz: float, color: str):
        w = min(w, length * 0.72)
        d = min(d, width * 0.72)
        if w <= 0.08 or d <= 0.08:
            return
        # Keep rounded geometry strictly inside the room boundaries.
        x = min(max(cx * length - w / 2, 0), max(0, length - w - 0.01))
        z = min(max(cz * width - d / 2, 0), max(0, width - d - 0.01))
        items.append({"id": str(uuid4()), "name": name, "kind": kind, "x_m": round(x, 3), "z_m": round(z, 3),
                      "width_m": round(w, 3), "depth_m": round(d, 3), "height_m": h, "color": color})

    if "bath" in label or "washroom" in label or "toilet" in label or "ensuite" in label or label == "wc":
        add("Shower enclosure", "shower", 0.9, 0.9, 2.0, 0.76, 0.76, "#7fbac6")
        add("Wash basin", "vanity", 0.72, 0.48, 0.88, 0.22, 0.22, "#b99b7b")
        add("Toilet", "toilet", 0.42, 0.68, 0.75, 0.76, 0.2, "#f2f1eb")
        add("Bathroom mirror", "mirror", 0.65, 0.08, 0.8, 0.22, 0.35, "#8fc5ce")
    elif label == "stair hall":
        add("Stair flight", "stairs", 1.15, min(3.5, width * 0.74), max(2.7, wall_height), 0.5, 0.5, "#9b8064")
    elif "landing" in label:
        add("Stair landing", "stair_landing", min(1.5, length * 0.5), min(1.5, width * 0.5), 0.18, 0.5, 0.5, "#9b8064")
    elif "storage" in label or "study" in label:
        add("Storage cabinet", "wardrobe", 1.1, 0.55, 1.9, 0.5, 0.3, "#876b50")
    elif "utility" in label or "laundry" in label:
        add("Utility counter", "counter", 1.4, 0.6, 0.9, 0.55, 0.78, "#a88f74")
        add("Washing machine", "fridge", 0.65, 0.65, 0.9, 0.25, 0.25, "#d9ded9")
    elif "garage" in label:
        add("Garage storage cabinet", "wardrobe", 1.4, 0.55, 1.8, 0.18, 0.2, "#80654c")
    elif "hall" in label or "corridor" in label or "passage" in label:
        add("Hall console", "console", min(1.1, length * 0.32), 0.35, 0.72, 0.5, 0.18, "#9b8064")
    elif "kitchen" in label:
        add("Kitchen counter", "counter", 2.7, 0.62, 0.92, 0.5, 0.84, "#9a8065")
        add("Island", "island", 1.55, 0.78, 0.9, 0.5, 0.46, "#d2c4aa")
        add("Refrigerator", "fridge", 0.7, 0.68, 1.85, 0.15, 0.2, "#c8d0ce")
        add("Stove", "stove", 0.7, 0.62, 0.9, 0.82, 0.84, "#565d59")
    elif "bed" in label:
        add("Bed", "bed", 2.05, 1.65, 0.62, 0.5, 0.64, "#d5c3a7")
        add("Wardrobe", "wardrobe", 1.65, 0.58, 2.05, 0.5, 0.12, "#876b50")
        add("Bedside table", "nightstand", 0.48, 0.44, 0.52, 0.14, 0.63, "#a78361")
        add("Bedside table", "nightstand", 0.48, 0.44, 0.52, 0.86, 0.63, "#a78361")
        add("Desk", "desk", 1.15, 0.55, 0.76, 0.84, 0.15, "#b79572")
    elif "dining" in label:
        add("Dining table", "dining_table", 1.8, 1.05, 0.76, 0.5, 0.54, "#9b7654")
        for cx, cz in [(0.2, 0.54), (0.8, 0.54), (0.5, 0.22), (0.5, 0.86)]:
            add("Dining chair", "chair", 0.48, 0.48, 0.9, cx, cz, "#735b48")
    elif "living" in label or "lounge" in label or "family" in label:
        add("Sofa", "sofa", 2.35, 0.9, 0.82, 0.5, 0.77, "#718878")
        add("Coffee table", "coffee_table", 1.1, 0.62, 0.42, 0.5, 0.48, "#9c7656")
        add("TV console", "console", 1.7, 0.42, 0.58, 0.5, 0.15, "#745a42")
        add("Armchair", "chair", 0.82, 0.82, 0.78, 0.16, 0.5, "#9a806c")
    else:
        add("Bed", "bed", 1.95, 1.55, 0.62, 0.5, 0.65, "#d5c3a7")
        add("Wardrobe", "wardrobe", 1.45, 0.55, 1.95, 0.5, 0.14, "#876b50")
        add("Desk", "desk", 1.15, 0.55, 0.76, 0.84, 0.16, "#b79572")
    return items


def _room(room_name: str, level_id: str, length: float, width: float, wall_height: float,
          *, room_id: str | None = None, roof_type: str | None = None,
          door_sides: set[str] | None = None, window_sides: set[str] | None = None) -> dict:
    walls = []
    for side, side_length in (("north", length), ("east", width), ("south", length), ("west", width)):
        openings = []
        if side in (door_sides or set()):
            door_width = min(0.9, max(0.4, side_length - 0.2))
            openings.append({"id": str(uuid4()), "type": "door", "offset_m": round((side_length - door_width) / 2, 3),
                             "width_m": round(door_width, 3), "height_m": min(2.05, wall_height - 0.1), "sill_height_m": 0})
        if side in (window_sides or set()):
            window_width = min(1.4, side_length * 0.34)
            openings.append({"id": str(uuid4()), "type": "window", "offset_m": round((side_length - window_width) / 2, 3),
                             "width_m": round(window_width, 3), "height_m": 1.2, "sill_height_m": 0.9})
        walls.append({"id": str(uuid4()), "side": side, "height_m": wall_height, "thickness_m": 0.15,
                      "material": "Concrete block", "openings": openings})
    roof = {"type": roof_type or "flat", "thickness_m": 0.15, "overhang_m": 0.3,
            "pitch_deg": 25, "material": "Concrete"} if roof_type else None
    return {"id": room_id or str(uuid4()), "name": room_name, "length_m": round(length, 2), "width_m": round(width, 2),
            "walls": walls, "roof": roof,
            "furniture": _furnishings(room_name, length, width, wall_height)}


def generate_building_model(brief: str, existing_levels: list[dict], existing_room_ids: set[str]) -> tuple[dict, str]:
    text = brief.lower()
    length = _dimension(text, r"(?:long|length)", None)
    width = _dimension(text, r"(?:wide|width)", None)
    if length is None or width is None:
        raise ValueError("Include both the building width and length in metres, for example: 10 m wide by 15 m long.")
    floors = _count(text, r"\b(\d+|one|single|a|an|two|three|four|five)\s*(?:[- ]?storey|[- ]?story|[- ]?floor)s?\b", 1, 1, 5)
    shape = "circular" if re.search(r"\b(circle|circular|round)\b", text) else "square" if re.search(r"\bsquare\b", text) else "rectangular"
    if shape in {"square", "circular"}:
        length = width = max(length, width)
    bedrooms = _count(text, r"\b(\d+|one|two|three|four|five|six|seven|eight)\s*bedrooms?\b", 3, 1, 12)
    bathrooms = _count(text, r"\b(\d+|one|two|three|four|five|six)\s*bathrooms?\b", 2 if floors > 1 else 1, 1, 8)
    height = _dimension(text, r"(?:wall )?height", 3.0)
    roof_type = "gable" if "gable" in text or "pitched roof" in text else "flat"
    old_by_name = {}
    old_ordered_levels = sorted(existing_levels, key=lambda level: level.get("order", 0))
    for level in existing_levels:
        for room in level.get("rooms", []):
            old_by_name.setdefault(room["name"].strip().lower(), (level, room))

    def choose_rooms(floor_index: int) -> list[str]:
        if floors == 1:
            names = ["Living Room", "Kitchen", "Dining Room", "Hallway"]
            names += [f"Bedroom {index}" for index in range(1, bedrooms + 1)]
            names += [f"Bathroom {index}" for index in range(1, bathrooms + 1)]
            return names
        if floor_index == 0:
            return ["Living Room", "Stair Hall", "Kitchen", "Dining Room", "Bedroom 1", "Bathroom 1", "Utility", "Hallway"]
        upper_levels = max(1, floors - 1)
        bedroom_slots = math.ceil(max(0, bedrooms - 1) / upper_levels)
        bathroom_slots = math.ceil(max(0, bathrooms - 1) / upper_levels)
        prior_bedrooms = (floor_index - 1) * bedroom_slots
        prior_bathrooms = (floor_index - 1) * bathroom_slots
        names = ["Family Lounge", "Stair Landing" if floor_index == floors - 1 else "Stair Hall"]
        names += [f"Bedroom {index}" for index in range(2 + prior_bedrooms, 2 + min(bedrooms - 1, prior_bedrooms + bedroom_slots))]
        names += [f"Bathroom {index}" for index in range(2 + prior_bathrooms, 2 + min(bathrooms - 1, prior_bathrooms + bathroom_slots))]
        names += ["Hallway"]
        # Keep the stair core in the same grid position on every level so its flights align.
        while len(names) < 8:
            names.append(f"Storage {len(names) - 5}")
        return names

    levels = []
    all_names = []
    room_placements: dict[str, dict[str, float]] = {}
    for floor_index in range(floors):
        level_id = old_ordered_levels[floor_index]["id"] if floor_index < len(old_ordered_levels) else str(uuid4())
        level_name = "Ground Floor" if floor_index == 0 else f"Floor {floor_index + 1}"
        names = choose_rooms(floor_index)
        columns = min(2, len(names))
        rows = math.ceil(len(names) / columns)
        cell_width = width / columns
        cell_length = length / rows
        rooms = []
        for index, name in enumerate(names):
            row, column = divmod(index, columns)
            # Open doors only toward adjacent rooms, windows only toward the outside,
            # plus one front entrance on the ground floor.
            door_sides: set[str] = set()
            window_sides: set[str] = set()
            if column == 0 and columns > 1:
                door_sides.add("north")
                window_sides.add("south")
            elif column == columns - 1:
                if columns > 1:
                    door_sides.add("south")
                window_sides.add("north")
            if row < rows - 1:
                door_sides.add("east")
            if row > 0:
                door_sides.add("west")
            if row == 0 and column == 0 and floor_index == 0:
                door_sides.add("west")
            if row == 0:
                window_sides.add("west")
            if row == rows - 1:
                window_sides.add("east")
            window_sides -= door_sides
            actual_length, actual_width = cell_length, cell_width
            if name.lower().startswith("bathroom"):
                actual_length, actual_width = min(cell_length, 2.6), min(cell_width, 2.6)
            elif name.lower() in {"stair hall", "stair landing"}:
                actual_length, actual_width = min(cell_length, 4.0), min(cell_width, 3.4)
            elif name.lower() == "hallway":
                actual_length, actual_width = cell_length, min(cell_width, 2.0)
            cell_x, cell_z = row * cell_length, column * cell_width
            room_x = cell_x + (cell_length - actual_length) / 2
            room_z = cell_z + (cell_width - actual_width) / 2
            old_match = old_by_name.get(name.lower())
            if old_match and old_match[0]["id"] != level_id:
                old_match = None
            room_id = old_match[1]["id"] if old_match else None
            generated_room = _room(name, level_id, actual_length, actual_width, height, room_id=room_id,
                                   roof_type=roof_type if floor_index == floors - 1 else None,
                                   door_sides=door_sides, window_sides=window_sides)
            rooms.append(generated_room)
            room_placements[generated_room["id"]] = {"x_m": round(room_x, 3), "z_m": round(room_z, 3)}
            all_names.append(name)
        levels.append({"id": level_id, "name": level_name, "elevation_m": floor_index * height,
                       "height_m": height, "order": floor_index, "rooms": rooms})

    # Keep rooms referenced by existing BOQ, procurement, or schedule records rather than orphaning those records.
    included_ids = {room["id"] for level in levels for room in level["rooms"]}
    for old_level in old_ordered_levels:
        preserved = [room for room in old_level.get("rooms", []) if room["id"] in existing_room_ids and room["id"] not in included_ids]
        if not preserved:
            continue
        destination = next((level for level in levels if level["id"] == old_level["id"]), None)
        if destination is None:
            raise ValueError(f"'{preserved[0]['name']}' has saved BOQ or planning records on a floor outside the requested floor count. Keep that floor or move those records before rebuilding.")
        for old_room in preserved:
            destination["rooms"].append(_room(old_room["name"], destination["id"], old_room["length_m"], old_room["width_m"], height,
                                               room_id=old_room["id"], roof_type=None))
    model = {"schema_version": "1.0", "units": "metric", "metadata": {
        "generated_from_brief": brief, "footprint_width_m": width, "footprint_length_m": length,
        "floor_count": floors, "room_placements": room_placements, "building_shape": shape,
    }, "levels": levels}
    pool_dimensions = re.search(r"(\d+(?:\.\d+)?)\s*m?\s*(?:x|by)\s*(\d+(?:\.\d+)?)\s*m?\s*(?:swimming\s+)?pool", text)
    pool_match = pool_dimensions or re.search(r"(?:swimming\s+)?pool(?:\s+(\d+(?:\.\d+)?)\s*(?:m)?\s*(?:x|by)\s*(\d+(?:\.\d+)?)\s*m?)?", text)
    if pool_match:
        pool_length = float(pool_match.group(1) or 8)
        pool_width = float(pool_match.group(2) or 4)
        model["metadata"]["site_features"] = {"pool": {"length_m": min(30, max(2, pool_length)), "width_m": min(15, max(2, pool_width)), "depth_m": 1.5}}
    if re.search(r"\b(lawn|lawn area|yard|garden)\b", text):
        model["metadata"].setdefault("site_features", {})["lawn"] = True
    site_note = " and an outdoor pool" if pool_match else ""
    circulation = ", a repeated stair core, and connected hallways" if floors > 1 else " and a hallway"
    shape_note = f" with a {shape} footprint"
    lawn_note = " and a lawn" if model["metadata"].get("site_features", {}).get("lawn") else ""
    summary = f"Drafted {floors} floor{'s' if floors != 1 else ''} for a {width:g} m × {length:g} m{shape_note}, with {bedrooms} planned bedroom(s), {bathrooms} bathroom(s), perimeter walls, doors, windows, bathroom fixtures, starter furnishings{circulation}{site_note}{lawn_note}. Review room sizes and layout before treating this as a construction plan."
    return model, summary
