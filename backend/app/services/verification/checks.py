from app.models.entities import Project


def _cross_floor_checks(model) -> list[dict]:
    """Check approximate vertical coordination from saved room placements.

    These are planning warnings, not structural or code-compliance checks.
    """
    if not model or len(model.levels) < 2:
        return [{"id": "cross_floor_overview", "status": "unknown",
                 "message": "Add at least two modeled floors to check vertical coordination."}]

    levels = sorted(model.levels, key=lambda item: item.order)
    placements = (model.metadata_json or {}).get("room_placements", {})
    if not isinstance(placements, dict):
        placements = {}

    def center(room):
        position = placements.get(room.id)
        if not isinstance(position, dict) or not isinstance(position.get("x_m"), (int, float)) or not isinstance(position.get("z_m"), (int, float)):
            return None
        return (float(position["x_m"]) + room.length_m / 2,
                float(position["z_m"]) + room.width_m / 2)

    results = []
    stair_rooms = []
    for level in levels:
        found = [room for room in level.rooms if any(token in room.name.casefold() for token in ("stair", "stairwell", "landing"))]
        stair_rooms.append((level, found))
    if any(not found for _, found in stair_rooms):
        missing = [level.name for level, found in stair_rooms if not found]
        results.append({"id": "cross_floor_stair_continuity", "status": "warning",
                        "message": f"No stair or landing room was identified on: {', '.join(missing)}. Confirm the stair path connects every floor."})
    else:
        centers = [(level, center(found[0])) for level, found in stair_rooms]
        if any(point is None for _, point in centers):
            results.append({"id": "cross_floor_stair_continuity", "status": "unknown",
                            "message": "Stair rooms exist, but saved placements are missing; their alignment cannot be checked."})
        else:
            distances = [(((centers[i][1][0] - centers[i - 1][1][0]) ** 2 + (centers[i][1][1] - centers[i - 1][1][1]) ** 2) ** 0.5)
                         for i in range(1, len(centers))]
            worst = max(distances, default=0)
            aligned = worst <= 0.75
            results.append({"id": "cross_floor_stair_continuity", "status": "pass" if aligned else "warning",
                            "message": f"Stair/landing centers are {'aligned' if aligned else 'offset'} between adjacent floors (largest offset {worst:.2f} m; 0.75 m review threshold). Verify a continuous flight and landing in the 3D model."})

    bathroom_pairs = []
    for lower, upper in zip(levels, levels[1:]):
        lower_baths = [room for room in lower.rooms if any(token in room.name.casefold() for token in ("bath", "washroom", "toilet", "wc"))]
        upper_baths = [room for room in upper.rooms if any(token in room.name.casefold() for token in ("bath", "washroom", "toilet", "wc"))]
        if lower_baths and upper_baths:
            bathroom_pairs.append((lower, upper, lower_baths, upper_baths))
    if not bathroom_pairs:
        results.append({"id": "cross_floor_bathroom_stack", "status": "unknown",
                        "message": "No bathrooms were found on adjacent floors to compare. Bathrooms do not have to stack; add locations to review plumbing alignment."})
    else:
        distances = []
        missing_location = False
        for _, _, lower_baths, upper_baths in bathroom_pairs:
            lower_centers = [point for point in (center(room) for room in lower_baths) if point is not None]
            upper_centers = [point for point in (center(room) for room in upper_baths) if point is not None]
            if not lower_centers or not upper_centers:
                missing_location = True
                continue
            distances.append(min(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a in lower_centers for b in upper_centers))
        if missing_location and not distances:
            results.append({"id": "cross_floor_bathroom_stack", "status": "unknown",
                            "message": "Bathrooms are present on adjacent floors, but saved placements are missing; plumbing alignment cannot be checked."})
        else:
            worst = max(distances, default=0)
            aligned = worst <= 2.0
            qualifier = " Some floors lack placements." if missing_location else ""
            results.append({"id": "cross_floor_bathroom_stack", "status": "pass" if aligned else "warning",
                            "message": f"Nearest bathroom centers are within {worst:.2f} m across checked adjacent floors (2.00 m review threshold). This is only a location proxy, not a plumbing-route check.{qualifier}" if aligned else f"Bathroom centers are up to {worst:.2f} m apart on adjacent floors. Review plumbing alignment; this check does not infer pipes."})

    bounds = []
    for level in levels:
        room_bounds = []
        for room in level.rooms:
            position = placements.get(room.id)
            if not isinstance(position, dict) or not isinstance(position.get("x_m"), (int, float)) or not isinstance(position.get("z_m"), (int, float)):
                room_bounds = []
                break
            x, z = float(position["x_m"]), float(position["z_m"])
            room_bounds.append((x, z, x + room.length_m, z + room.width_m))
        if room_bounds:
            bounds.append((level, (min(b[0] for b in room_bounds), min(b[1] for b in room_bounds),
                                    max(b[2] for b in room_bounds), max(b[3] for b in room_bounds))))
    if len(bounds) != len(levels):
        results.append({"id": "cross_floor_perimeter_alignment", "status": "unknown",
                        "message": "Some room placements are missing; floor-plate perimeter alignment cannot be estimated."})
    else:
        offsets = [max(abs(a - b) for a, b in zip(bounds[i - 1][1], bounds[i][1])) for i in range(1, len(bounds))]
        worst = max(offsets, default=0)
        aligned = worst <= 0.75
        results.append({"id": "cross_floor_perimeter_alignment", "status": "pass" if aligned else "warning",
                        "message": f"Estimated floor-plate edges are {'aligned' if aligned else 'offset'} between adjacent floors (largest edge shift {worst:.2f} m; 0.75 m review threshold). Interior wall alignment is not inferred."})
    return results


def verify_project(project: Project) -> dict:
    model = project.building_model
    rooms = [room for level in model.levels for room in level.rooms] if model else []
    room_ids = {room.id for room in rooms}
    dimensions_valid = all(room.length_m > 0 and room.width_m > 0 for room in rooms)
    levels_valid = all(level.height_m > 0 for level in model.levels) if model else False
    boq_links_valid = all(item.room_id in room_ids for item in project.boq_items)
    checks = [
        {"id": "canonical_model_present", "status": "pass" if model else "fail",
         "message": "Canonical building model is present." if model else "Project has no building model."},
        {"id": "positive_room_dimensions", "status": "pass" if rooms and dimensions_valid else "fail",
         "message": f"Checked {len(rooms)} room dimension record(s); dimensions must be positive."},
        {"id": "positive_level_heights", "status": "pass" if levels_valid else "fail",
         "message": "All level heights are positive." if levels_valid else "One or more level heights are invalid or no levels are present."},
        {"id": "boq_room_references", "status": "pass" if boq_links_valid else "fail",
         "message": "Every BOQ line points to a room in the current model." if boq_links_valid else "One or more BOQ lines reference a missing room."},
        {"id": "area_calculation", "status": "pass" if dimensions_valid else "fail",
         "message": "Room areas are recomputed as length × width in square metres."},
    ]
    checks.extend(_cross_floor_checks(model))
    unknowns = []
    if not project.boq_items:
        unknowns.append("No BOQ rates are configured; cost impact is unknown.")
    if not project.schedule_tasks:
        unknowns.append("No schedule tasks are supplied; schedule impact is unknown.")
    elif any(task.width_change_days_per_m is None for task in project.schedule_tasks):
        unknowns.append("Some schedule tasks have no explicit width-change impact rule.")
    if not project.procurement_items:
        unknowns.append("No procurement items are supplied.")
    elif any(item.unit_rate is None or item.lead_time_days is None for item in project.procurement_items):
        unknowns.append("Some procurement items are missing explicit rates or lead times.")
    for document in project.documents:
        if document.status != "reviewed":
            unknowns.append(f"Document {document.original_name} has unreviewed extracted content.")
        for note in document.extraction_json.get("notes", []):
            unknowns.append(f"Document {document.original_name}: {note}")
    return {"status": "fail" if any(check["status"] == "fail" for check in checks) else "pass",
            "checks": checks, "unknowns": unknowns}
