import csv
import io
import re
from pathlib import Path
from typing import Any
from datetime import date, datetime

import pymupdf
from openpyxl import load_workbook
from app.services.documents.floor_plan import extract_floor_plan

MAX_ROWS = 5000
MAX_TEXT_CHARS = 20000


def extract_document(filename: str, content: bytes) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        text = content.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        return {"document_type": "tabular", "status": "needs_review", "rows": rows[:MAX_ROWS],
                "truncated": len(rows) > MAX_ROWS, "notes": []}
    if suffix == ".xlsx":
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        iterator = sheet.iter_rows(values_only=True)
        headers = [str(value).strip() if value is not None else f"column_{index + 1}" for index, value in enumerate(next(iterator, []))]
        rows = [{key: value.isoformat() if isinstance(value, (date, datetime)) else value
                 for key, value in zip(headers, row)} for row in iterator if any(value is not None for value in row)]
        workbook.close()
        return {"document_type": "tabular", "sheet": sheet.title, "status": "needs_review",
                "rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS, "notes": []}
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}:
        return extract_floor_plan(filename, content)
    if suffix == ".pdf":
        plan = extract_floor_plan(filename, content)
        combined_text = "\n".join(page.get("source_text", "") for page in plan["floor_plan"]["pages"])
        table_document = re.search(r"\b(boq|bill of quantities|schedule of rates|procurement|activity list|invoice)\b", combined_text, re.I)
        has_room_labels = re.search(r"\b(bed ?room|bath ?room|kitchen|living|dining|floor ?plan|stair|garage)\b", combined_text, re.I)
        region_count = sum(len(page["regions"]) for page in plan["floor_plan"]["pages"])
        if region_count and not table_document and (has_room_labels or region_count >= 2):
            return plan
        with pymupdf.open(stream=content, filetype="pdf") as document:
            text = "\n".join(page.get_text("text") for page in document)[:MAX_TEXT_CHARS]
            page_count = len(document)
        has_text = bool(text.strip())
        notes = [] if has_text else ["No selectable PDF text or enclosed room regions were found. Try a high-contrast top-down plan image or clean PDF export."]
        return {"document_type": "pdf_or_drawing", "status": "needs_review", "page_count": page_count,
                "text": text, "notes": notes, "floor_plan": plan.get("floor_plan")}
    raise ValueError("Supported file types are PDF, PNG, JPG, TIFF, CSV, and XLSX")
