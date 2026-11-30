"""Turn detected plan regions into an editable local 3D model draft."""
from __future__ import annotations

from uuid import uuid4

from app.services.building_generator import _furnishings, _room


def _unique_label(label: str, seen: dict[str, int]) -> str:
    base = (label or "Room").strip()[:100]
    key = base.lower()
    seen[key] = seen.get(key, 0) + 1
    if seen[key] == 1 and not base.lower().startswith("room "):
        return base
    return f"{base} {seen[key]}" if not base.lower().startswith("room ") else f"Room {sum(seen.values())}"


def _touch(a: dict, b: dict, side: str, tolerance: float) -> bool:
    if side == "east": return abs(a["x1"] - b["x0"]) <= tolerance and min(a["z1"], b["z1"]) - max(a["z0"], b["z0"]) > tolerance
    if side == "west": return abs(a["x0"] - b["x1"]) <= tolerance and min(a["z1"], b["z1"]) - max(a["z0"], b["z0"]) > tolerance
    if side == "south": return abs(a["z1"] - b["z0"]) <= tolerance and min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]) > tolerance
    return abs(a["z0"] - b["z1"]) <= tolerance and min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]) > tolerance


def model_from_floor_plan(extraction: dict, document_id: str, *, footprint_length_m: float | None = None,
                          footprint_width_m: float | None = None, existing_model: dict | None = None) -> tuple[dict, str]:
    pages = [page for page in extraction.get("floor_plan", {}).get("pages", []) if page.get("regions")]
    if not pages:
        raise ValueError("No enclosed rooms were detected. Upload a clean top-down floor plan or dimensioned sketch.")
    pages = pages[:5]
    old_levels = (existing_model or {}).get("levels", [])
    old_names: dict[tuple[int, str], str] = {}
    for level in old_levels:
        order = int(level.get("order", 0))
        for room in level.get("rooms", []):
            old_names[(order, room.get("name", "").lower())] = room.get("id", "")

    lengths, widths = [], []
    page_regions = []
    reference_area = next((float(page["footprint_area_m2"]) for page in pages if page.get("footprint_area_m2")), None)
    for page_index, page in enumerate(pages):
        bounds = page["bounds"]
        source_w = max(float(bounds.get("width", 0)), 1)
        source_h = max(float(bounds.get("height", 0)), 1)
        pair = page.get("dimension_pair_m")
        if footprint_length_m and footprint_width_m:
            page_area = float(page.get("footprint_area_m2") or 0)
            if page_index > 0 and reference_area and page_area and page_area < reference_area * .9:
                ratio = source_w / source_h
                length, width = (page_area * ratio) ** 0.5, (page_area / ratio) ** 0.5
            else:
                length, width = float(footprint_length_m), float(footprint_width_m)
        elif pair:
            length, width = max(pair), min(pair)
            if source_w < source_h: length, width = min(pair), max(pair)
        elif page.get("footprint_area_m2"):
            ratio = source_w / source_h
            area = float(page["footprint_area_m2"])
            length, width = (area * ratio) ** 0.5, (area / ratio) ** 0.5
        else:
            length = float(footprint_length_m or 15.0)
            width = float(footprint_width_m or length * source_h / source_w)
        if not (2 <= length <= 100 and 2 <= width <= 100):
            raise ValueError("Set the overall footprint between 2 m and 100 m in each direction.")
        lengths.append(length); widths.append(width)
        scale_x, scale_z = length / source_w, width / source_h
        mapped = []
        for region in page["regions"]:
            dimensions = region.get("dimensions_m")
            center_px_x = float(region.get("center_x_px", region["x_px"] + region["width_px"] / 2))
            center_px_z = float(region.get("center_y_px", region["y_px"] + region["height_px"] / 2))
            center_x = (center_px_x - bounds["x"]) * scale_x
            center_z = (center_px_z - bounds["y"]) * scale_z
            if dimensions and len(dimensions) == 2:
                room_length = min(length, max(0.5, float(dimensions[0])))
                room_width = min(width, max(0.5, float(dimensions[1])))
                x0 = center_x - room_length / 2
                z0 = center_z - room_width / 2
            else:
                x0 = max(0.0, (region["x_px"] - bounds["x"]) * scale_x)
                z0 = max(0.0, (region["y_px"] - bounds["y"]) * scale_z)
                x1 = min(length, (region["x_px"] + region["width_px"] - bounds["x"]) * scale_x)
                z1 = min(width, (region["y_px"] + region["height_px"] - bounds["y"]) * scale_z)
                room_length, room_width = max(1.5, x1 - x0), max(1.5, z1 - z0)
            x0 = min(max(0.0, x0), max(0.0, length - room_length))
            z0 = min(max(0.0, z0), max(0.0, width - room_width))
            mapped.append({"name": region.get("label", "Room"), "x0": x0, "z0": z0,
                           "x1": x0 + room_length, "z1": z0 + room_width,
                           "length": room_length, "width": room_width})
        page_regions.append(mapped)

    levels = []
    placements = {}
    for floor_index, (page, regions) in enumerate(zip(pages, page_regions)):
        level_id = old_levels[floor_index].get("id") if floor_index < len(old_levels) else f"plan-{document_id[:8]}-level-{floor_index + 1}"
        level_name = "Ground Floor" if floor_index == 0 else ["", "First Floor", "Second Floor", "Third Floor", "Fourth Floor"][floor_index]
        seen: dict[str, int] = {}
        regions.sort(key=lambda room: (room["z0"], room["x0"]))
        rooms = []
        tolerance = max(min(lengths[floor_index], widths[floor_index]) * 0.015, 0.15)
        for region_index, item in enumerate(regions):
            name = _unique_label(item["name"], seen)
            room_id = old_names.get((floor_index, name.lower())) or f"plan-{document_id[:8]}-{floor_index + 1}-{region_index + 1}"
            door_sides: set[str] = set()
            window_sides: set[str] = set()
            for side in ("north", "east", "south", "west"):
                if any(other is not item and _touch(item, other, side, tolerance) for other in regions):
                    door_sides.add(side)
                elif ((side == "west" and item["x0"] <= tolerance) or
                      (side == "east" and item["x1"] >= lengths[floor_index] - tolerance) or
                      (side == "north" and item["z0"] <= tolerance) or
                      (side == "south" and item["z1"] >= widths[floor_index] - tolerance)):
                    window_sides.add(side)
            if floor_index == 0 and region_index == 0:
                door_sides.add("west")
                window_sides.discard("west")
            generated = _room(name, level_id, item["length"], item["width"], 3,
                              room_id=room_id, roof_type="flat" if floor_index == len(pages) - 1 else None,
                              door_sides=door_sides, window_sides=window_sides)
            # Replace furnishings after room dimensions have been calibrated from the detected plan.
            generated["furniture"] = _furnishings(name, item["length"], item["width"])
            rooms.append(generated)
            placements[room_id] = {"x_m": round(item["x0"], 3), "z_m": round(item["z0"], 3)}
        levels.append({"id": level_id, "name": level_name, "elevation_m": floor_index * 3,
                       "height_m": 3, "order": floor_index, "rooms": rooms})

    longest = max(lengths)
    widest = max(widths)
    model = {"schema_version": "1.0", "units": "metric", "metadata": {
        "generated_from_document": document_id, "generation_method": "local_floor_plan_regions",
        "footprint_length_m": longest, "footprint_width_m": widest,
        "level_footprints": [{"length_m": round(length, 3), "width_m": round(width, 3)}
                             for length, width in zip(lengths, widths)],
        "floor_count": len(levels), "room_placements": placements, "building_shape": "rectangular",
        "site_features": {}, "review_notes": extraction.get("notes", []),
    }, "levels": levels}
    return model, f"Detected {sum(len(level['rooms']) for level in levels)} room region(s) across {len(levels)} floor-plan page(s). The 3D draft uses {longest:g} m × {widest:g} m as its overall footprint. Review the scale, room labels, and wall openings against the source drawing."
