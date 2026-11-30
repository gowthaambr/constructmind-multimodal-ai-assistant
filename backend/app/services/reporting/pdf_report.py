from __future__ import annotations

from datetime import datetime
from io import BytesIO
import textwrap

import pymupdf


PAGE_W, PAGE_H = 595, 842
LEFT, RIGHT, CONTENT_W = 44, 551, 507
INK = (0.13, 0.19, 0.16)
GREEN = (0.18, 0.34, 0.25)
MUTED = (0.42, 0.48, 0.43)
LINE = (0.86, 0.89, 0.85)
PALE = (0.95, 0.96, 0.93)
WHITE = (1, 1, 1)
AMBER = (0.65, 0.39, 0.19)


def _money(value, currency: str) -> str:
    return "Not priced" if value is None else f"{currency} {value:,.2f}"


def _value(value, fallback="—"):
    return fallback if value is None or value == "" else str(value)


def _wrap(text: str, width: float, size: float, font: str) -> list[str]:
    words = str(text or "—").split()
    if not words:
        return ["—"]
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and pymupdf.get_text_length(candidate, fontname=font, fontsize=size) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines or ["—"]


def build_report_pdf(report: dict) -> bytes:
    """Render a polished, self-contained project report PDF."""
    project = report.get("project") or {}
    currency = project.get("currency") or "INR"
    project_name = project.get("name") or "Untitled project"
    model = report.get("model") or {}
    document = pymupdf.open()
    page = None
    page_no = 0
    y = 0.0

    def add_page(first: bool = False):
        nonlocal page, page_no, y
        page = document.new_page(width=PAGE_W, height=PAGE_H)
        page_no += 1
        page.draw_rect((0, 0, PAGE_W, 8), color=GREEN, fill=GREEN)
        page.insert_text((LEFT, 35), "CONSTRUCTMIND", fontsize=9, fontname="hebo", color=GREEN)
        page.insert_text((RIGHT - 136, 35), "PROJECT REPORT", fontsize=8, fontname="hebo", color=MUTED)
        page.draw_line((LEFT, 47), (RIGHT, 47), color=LINE, width=0.8)
        if first:
            page.insert_textbox((LEFT, 61, RIGHT, 101), project_name, fontsize=25, fontname="hebo", color=INK, lineheight=1.12)
            location = project.get("location") or "Location not provided"
            generated = report.get("generated_at")
            try:
                generated_label = datetime.fromisoformat(generated.replace("Z", "+00:00")).astimezone().strftime("%d %B %Y · %H:%M %Z")
            except (AttributeError, ValueError):
                generated_label = str(generated or "Date not recorded")
            page.insert_text((LEFT, 119), f"{location}   ·   {generated_label}", fontsize=9, fontname="helv", color=MUTED)
            page.draw_rect((LEFT, 133, RIGHT, 137), color=GREEN, fill=GREEN)
            y = 153
        else:
            page.insert_text((LEFT, 68), project_name, fontsize=13, fontname="hebo", color=INK)
            y = 88

    def ensure(height: float):
        nonlocal y
        if y + height > 778:
            add_page()

    def section(title: str, subtitle: str | None = None):
        nonlocal y
        ensure(34 if not subtitle else 46)
        page.draw_rect((LEFT, y, RIGHT, y + 25), color=PALE, fill=PALE)
        page.insert_text((LEFT + 10, y + 17), title.upper(), fontsize=9, fontname="hebo", color=GREEN)
        if subtitle:
            page.insert_text((RIGHT - 190, y + 17), subtitle, fontsize=7.5, fontname="helv", color=MUTED)
        y += 34

    def paragraph(text: str, *, color=INK, size=9, indent=0):
        nonlocal y
        lines = _wrap(text, CONTENT_W - indent, size, "helv")
        height = len(lines) * 13 + 3
        ensure(height)
        page.insert_textbox((LEFT + indent, y, RIGHT, y + height), "\n".join(lines), fontsize=size, fontname="helv", color=color, lineheight=1.18)
        y += height

    def table(headers: list[str], rows: list[list[object]], widths: list[float], *, font_size=7.6, right_align: set[int] | None = None):
        nonlocal y
        right_align = right_align or set()
        header_h = 25
        ensure(header_h + 28)
        page.draw_rect((LEFT, y, RIGHT, y + header_h), color=GREEN, fill=GREEN)
        x = LEFT
        for index, header in enumerate(headers):
            page.insert_textbox((x + 7, y + 6, x + widths[index] - 5, y + 20), str(header), fontsize=7.3, fontname="hebo", color=WHITE, align="right" if index in right_align else "left")
            x += widths[index]
        y += header_h
        if not rows:
            rows = [["No entries recorded"] + [""] * (len(headers) - 1)]
        for row_index, row in enumerate(rows):
            wrapped = [_wrap(str(cell if cell is not None else "—"), widths[col] - 12, font_size, "helv") for col, cell in enumerate(row)]
            row_h = max(25, max(len(lines) for lines in wrapped) * (font_size + 3) + 12)
            ensure(row_h)
            if row_index % 2 == 1:
                page.draw_rect((LEFT, y, RIGHT, y + row_h), color=(0.985, 0.988, 0.98), fill=(0.985, 0.988, 0.98))
            x = LEFT
            for col, lines in enumerate(wrapped):
                page.insert_textbox((x + 7, y + 6, x + widths[col] - 5, y + row_h - 4), "\n".join(lines), fontsize=font_size, fontname="helv", color=INK, lineheight=1.15, align="right" if col in right_align else "left")
                x += widths[col]
            page.draw_line((LEFT, y + row_h), (RIGHT, y + row_h), color=LINE, width=0.45)
            y += row_h
        y += 10

    def metric_cards(items: list[tuple[str, str, str]]):
        nonlocal y
        ensure(78)
        gap = 8
        card_w = (CONTENT_W - gap * (len(items) - 1)) / len(items)
        for index, (label, value, detail) in enumerate(items):
            x = LEFT + index * (card_w + gap)
            page.draw_rect((x, y, x + card_w, y + 69), color=LINE, fill=WHITE, width=0.8)
            page.insert_text((x + 9, y + 16), label.upper(), fontsize=6.8, fontname="hebo", color=MUTED)
            page.insert_textbox((x + 9, y + 23, x + card_w - 8, y + 47), value, fontsize=12, fontname="hebo", color=GREEN, lineheight=1.05)
            page.insert_textbox((x + 9, y + 50, x + card_w - 8, y + 65), detail, fontsize=6.7, fontname="helv", color=MUTED, lineheight=1.1)
        y += 82

    add_page(first=True)
    rooms = report.get("rooms") or []
    total_area = sum(float(room.get("area_m2") or 0) for room in rooms)
    boq = report.get("boq") or []
    procurement = report.get("procurement") or []
    schedule = report.get("schedule") or []
    actual = report.get("actual_spend") or {}
    budget = project.get("budget")

    section("Executive summary", "PROJECT SNAPSHOT")
    paragraph(f"This report records the current building model, entered quantities and rates, planned purchases, schedule, and verification status for {project_name}. Figures below reflect saved project data at the time shown above.", color=MUTED)
    verification = report.get("verification") or {}
    metric_cards([
        ("Modelled area", f"{total_area:,.1f} m²", f"{len(rooms)} rooms · {model.get('version', '—')} model version"),
        ("BOQ estimate", _money(report.get("configured_boq_total"), currency), f"{len(boq)} entered BOQ item(s)"),
        ("Procurement", _money(report.get("procurement_estimate_total"), currency), f"{len(procurement)} planned item(s)"),
        ("Verification", str(verification.get("status", "not available")).replace("_", " ").title(), f"{len(verification.get('checks') or [])} checks · actual spend not recorded"),
    ])
    paragraph(f"Project budget: {_money(budget, currency)}. Actual spend: {actual.get('message', 'Not recorded.')}", size=8.5)
    paragraph("Cost figures are based only on rates entered in this project. They are estimates, not invoices or supplier-confirmed quotations.", color=AMBER, size=8)

    section("Build scope & materials", f"{len(rooms)} ROOM(S) · {total_area:,.1f} m²")
    scope_rows = []
    for room in rooms:
        walls = room.get("walls") or []
        materials = sorted({str(wall.get("material")) for wall in walls if wall.get("material")})
        openings = [opening for wall in walls for opening in wall.get("openings") or []]
        wall_summary = f"{len(walls)} walls"
        if materials:
            wall_summary += "; " + ", ".join(materials)
        if openings:
            wall_summary += f"; {sum(item.get('type') == 'door' for item in openings)} doors, {sum(item.get('type') == 'window' for item in openings)} windows"
        roof = room.get("roof")
        finish = f"Roof: {roof.get('type', 'unspecified')}" if roof else "Roof not specified"
        furniture = room.get("furniture") or []
        if furniture:
            finish += "; furnished"
        scope_rows.append([room.get("level", "—"), room.get("name", "Room"), f"{room.get('length_m', 0):g} × {room.get('width_m', 0):g} m", f"{room.get('area_m2', 0):,.1f} m²", wall_summary + ". " + finish + "."])
    table(["Floor", "Space", "Dimensions", "Area", "Construction & finish summary"], scope_rows, [72, 93, 78, 48, 216], font_size=7.1)
    if not rooms:
        paragraph("No rooms are currently recorded in the building model.", color=MUTED)

    section("Bill of quantities & pricing", "ENTERED RATES ONLY")
    boq_rows = []
    for item in boq:
        boq_rows.append([item.get("description", "BOQ item"), _value(item.get("quantity"), "Unknown"), item.get("unit", ""), _money(item.get("unit_rate"), currency), _money(item.get("amount"), currency)])
    if boq_rows:
        table(["Description", "Quantity", "Unit", "Rate", "Amount"], boq_rows, [205, 74, 48, 88, 92], font_size=7.3, right_align={1, 3, 4})
        page.draw_rect((LEFT + 240, y - 3, RIGHT, y + 25), color=PALE, fill=PALE)
        page.insert_text((LEFT + 250, y + 15), "CONFIGURED BOQ TOTAL", fontsize=7.4, fontname="hebo", color=GREEN)
        page.insert_textbox((LEFT + 380, y + 6, RIGHT - 8, y + 20), _money(report.get("configured_boq_total"), currency), fontsize=8, fontname="hebo", color=GREEN, align="right")
        y += 35
    else:
        paragraph("No BOQ entries are recorded. Add quantities and confirmed rates to prepare a priced estimate.", color=MUTED)
    budget_check = report.get("budget_check")
    if budget_check:
        paragraph(f"Budget review · {budget_check.get('message')} Budget {_money(budget_check.get('budget'), currency)}; BOQ {_money(report.get('configured_boq_total'), currency)}.", color=MUTED, size=8)
    else:
        paragraph("Budget comparison is unavailable because the project budget or complete BOQ pricing is missing.", color=MUTED, size=8)

    section("Procurement & materials planning", "PLANNED REQUIREMENTS")
    procurement_rows = [[item.get("description", "Material"), _value(item.get("quantity"), "Unknown"), item.get("unit", ""), _money(item.get("unit_rate"), currency), _money(item.get("amount"), currency), f"{_value(item.get('lead_time_days'), '—')} days"] for item in procurement]
    if procurement_rows:
        table(["Material / item", "Quantity", "Unit", "Rate", "Estimate", "Lead time"], procurement_rows, [156, 68, 42, 79, 91, 71], font_size=7.1, right_align={1, 3, 4, 5})
        page.draw_rect((LEFT + 240, y - 3, RIGHT, y + 25), color=PALE, fill=PALE)
        page.insert_text((LEFT + 250, y + 15), "PROCUREMENT ESTIMATE", fontsize=7.4, fontname="hebo", color=GREEN)
        page.insert_textbox((LEFT + 380, y + 6, RIGHT - 8, y + 20), _money(report.get("procurement_estimate_total"), currency), fontsize=8, fontname="hebo", color=GREEN, align="right")
        y += 35
    else:
        paragraph("No procurement or material purchase entries are recorded.", color=MUTED)
    paragraph("These are planned requirements. Purchases, supplier confirmations, taxes, and actual material consumption are not tracked unless separately entered.", color=MUTED, size=8)

    section("Programme & approved changes")
    schedule_rows = [[task.get("name", "Task"), f"{_value(task.get('duration_days'), '—')} days", str(task.get("status", "Not set")).replace("_", " ").title()] for task in schedule]
    if schedule_rows:
        table(["Activity", "Duration", "Status"], schedule_rows, [311, 90, 106], font_size=7.5)
    else:
        paragraph("No schedule activities are recorded.", color=MUTED)
    change = report.get("change")
    if change:
        section("Latest approved model change")
        before, after = change.get("before") or {}, change.get("after") or {}
        paragraph(f"{change.get('action', 'Model update')} · {change.get('status', 'status not recorded')}. Area impact {change.get('area_delta_m2', 0):+g} m²; cost impact {_money(change.get('cost_delta'), currency)}.")
        paragraph(f"Before: {before.get('name', 'Room')} {before.get('length_m', '—')} × {before.get('width_m', '—')} m.  After: {after.get('name', 'Room')} {after.get('length_m', '—')} × {after.get('width_m', '—')} m.", color=MUTED)

    section("Source documents & verification")
    documents = report.get("documents") or []
    paragraph("Source files: " + ("; ".join(f"{item.get('name', 'Document')} | {item.get('status', 'status not recorded')}" for item in documents) if documents else "No source documents uploaded."), size=8)
    status = str(verification.get("status", "not available")).replace("_", " ").upper()
    paragraph(f"Verification result: {status}.", color=GREEN if verification.get("status") == "pass" else AMBER, size=9)
    checks = verification.get("checks") or []
    if checks:
        table(["Check", "Result"], [[item.get("message", item.get("id", "Check")), str(item.get("status", "unknown")).replace("_", " ").upper()] for item in checks], [405, 102], font_size=7.3)
    unknowns = verification.get("unknowns") or []
    if unknowns:
        paragraph("Open items: " + "; ".join(str(item) for item in unknowns), color=AMBER, size=8)

    section("Basis, assumptions & limitations")
    for assumption in report.get("assumptions", []):
        paragraph("-  " + str(assumption), color=MUTED, size=8)
    paragraph("This report is generated from the saved local project model and its entered records. Actual expenditure, invoices, confirmed supplier quotations, taxes, labour costs, and completed material consumption are not available unless separately recorded. Missing values are shown as unavailable rather than estimated. This is a planning document and does not provide engineering approval or construction-ready drawings.", size=8.2)

    for index, pdf_page in enumerate(document, start=1):
        pdf_page.draw_line((LEFT, 801), (RIGHT, 801), color=LINE, width=0.7)
        pdf_page.insert_text((LEFT, 819), "CONSTRUCTMIND  ·  LOCAL PROJECT RECORD", fontsize=7.3, fontname="helv", color=MUTED)
        pdf_page.insert_text((RIGHT - 56, 819), f"{index:02d}  /  {len(document):02d}", fontsize=7.3, fontname="helv", color=MUTED)

    output = BytesIO()
    document.save(output, garbage=4, deflate=True)
    document.close()
    return output.getvalue()
