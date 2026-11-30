from datetime import datetime, timezone

from app.models.entities import ChangeRecord, Project
from app.services.verification.checks import verify_project


def build_impact_report(project: Project, change: ChangeRecord | None) -> dict:
    model = project.building_model
    rooms = []
    room_area = {}
    if model:
        for level in model.levels:
            for room in level.rooms:
                area = room.length_m * room.width_m
                room_area[room.id] = area
                rooms.append({"id": room.id, "name": room.name, "level": level.name,
                              "length_m": room.length_m, "width_m": room.width_m, "area_m2": area,
                              "walls": room.walls_json or [], "roof": room.roof_json,
                              "furniture": room.furniture_json or []})
    boq = []
    cost_total = 0.0
    all_rates_known = bool(project.boq_items)
    for item in project.boq_items:
        area = room_area.get(item.room_id)
        amount = area * item.unit_rate if area is not None else None
        if amount is None:
            all_rates_known = False
        else:
            cost_total += amount
        boq.append({"id": item.id, "room_id": item.room_id, "description": item.description,
                    "quantity": area, "unit": item.unit, "unit_rate": item.unit_rate, "amount": amount})
    checks = verify_project(project)
    budget_check = None
    if project.budget is not None and all_rates_known:
        budget_check = {"status": "warning" if cost_total > project.budget else "pass",
                        "budget": project.budget, "configured_boq_total": cost_total,
                        "message": "Configured BOQ total exceeds the project budget." if cost_total > project.budget else "Configured BOQ total is within the project budget."}
    else:
        checks["unknowns"].append("Budget comparison is unknown because the budget or complete configured rates are missing.")
    schedules = [{"id": task.id, "name": task.name, "room_id": task.room_id,
                  "duration_days": task.duration_days, "width_change_days_per_m": task.width_change_days_per_m,
                  "status": task.status} for task in project.schedule_tasks]
    procurement = []
    procurement_total = 0.0
    procurement_total_known = bool(project.procurement_items)
    for item in project.procurement_items:
        area = room_area.get(item.room_id) if item.room_id else sum(room_area.values())
        quantity = area * item.quantity_per_m2 if area is not None else None
        amount = quantity * item.unit_rate if quantity is not None and item.unit_rate is not None else None
        if amount is None:
            procurement_total_known = False
        else:
            procurement_total += amount
        procurement.append({"id": item.id, "description": item.description, "room_id": item.room_id,
                            "quantity_per_m2": item.quantity_per_m2, "quantity": quantity,
                            "unit": item.unit, "unit_rate": item.unit_rate, "amount": amount,
                            "lead_time_days": item.lead_time_days})
    evidence = [{"type": "project", "id": project.id}]
    if model:
        evidence.append({"type": "building_model", "id": model.id, "version": model.version})
    evidence.extend({"type": "boq_item", "id": item.id} for item in project.boq_items)
    evidence.extend({"type": "schedule_task", "id": task.id} for task in project.schedule_tasks)
    evidence.extend({"type": "procurement_item", "id": item.id} for item in project.procurement_items)
    evidence.extend({"type": "document", "id": document.id} for document in project.documents)
    if change:
        evidence.append({"type": "change_record", "id": change.id})
    assumptions = ["Rectangular room area is calculated as stored length × width in metric units.",
                  "Costs use explicit configured BOQ rates; no market rates are inferred.",
                  "Schedule impacts use only explicit width-change duration rules.",
                  "This report is decision support and does not provide engineering approval."]
    if any(item.id == "demo-flooring" for item in project.boq_items):
        assumptions.append("The demo flooring rate is sample data and should be replaced with a project-confirmed rate.")
    return {"generated_at": datetime.now(timezone.utc).isoformat(),
            "project": {"id": project.id, "name": project.name, "currency": project.currency,
                        "budget": project.budget, "units": project.units},
            "model": {"id": model.id, "version": model.version, "schema_version": model.schema_version} if model else None,
            "rooms": rooms, "boq": boq,
            "configured_boq_total": cost_total if all_rates_known else None,
            "budget_check": budget_check,
            "schedule": schedules, "procurement": procurement,
            "procurement_estimate_total": procurement_total if procurement_total_known else None,
            "actual_spend": {"amount": None, "status": "not_recorded",
                             "message": "Actual payments and invoices are not tracked in this project yet."},
            "documents": [{"id": document.id, "name": document.original_name, "status": document.status}
                          for document in project.documents],
            "change": {"id": change.id, "action": change.action, "status": change.status, "before": change.before_json,
                       "after": change.after_json, "area_delta_m2": change.area_delta_m2,
                       "cost_delta": change.cost_delta} if change else None,
            "verification": checks, "assumptions": assumptions,
            "evidence": evidence}
