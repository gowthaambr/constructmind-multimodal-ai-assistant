"""Offline, image-based floor-plan region detection for PDFs and common image files.

This deliberately emits a reviewable geometric draft. It does not claim to recover
construction-grade dimensions or structural information from arbitrary drawings.
"""
from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageEnhance, ImageOps, ImageFilter
from rapidocr_onnxruntime import RapidOCR

MAX_SIDE = 720
OCR_MAX_SIDE = 1440
MAX_PAGES = 5
MIN_REGION_FRACTION = 0.0025
MAX_REGION_FRACTION = 0.70

ROOM_WORDS = {
    "living room": "Living Room", "family room": "Family Room", "lounge": "Lounge",
    "master bedroom": "Master Bedroom", "primary bedroom": "Primary Bedroom",
    "kitchen": "Kitchen", "dining room": "Dining Room", "bedroom": "Bedroom",
    "bathroom": "Bathroom", "toilet": "Bathroom", "washroom": "Bathroom",
    "garage": "Garage", "study": "Study", "office": "Office", "utility": "Utility",
    "laundry": "Laundry", "stair": "Stair Hall", "hallway": "Hallway",
    "corridor": "Hallway", "balcony": "Balcony", "store room": "Storage",
    "walk in closet": "Walk-in Closet", "walk-in closet": "Walk-in Closet", "closet": "Closet",
    "pantry": "Pantry", "entry": "Entry", "foyer": "Foyer", "mudroom": "Mudroom",
    "family lounge": "Family Lounge", "rec room": "Recreation Room", "play room": "Play Room",
    "terrace": "Terrace", "patio": "Patio", "deck": "Deck", "porch": "Porch",
    "wine cellar": "Wine Cellar", "gym": "Gym", "alfresco": "Alfresco", "media": "Media Room",
    "masterbed": "Master Bedroom", "master bed": "Master Bedroom", "ens": "Ensuite",
    "ptry": "Pantry", "wir": "Walk-in Closet", "portico": "Portico",
    "children's": "Children's Room", "childrens": "Children's Room", "l dry": "Laundry",
}

DIMENSION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*m\s*[x×]\s*(\d+(?:\.\d+)?)\s*m", re.I)
AREA_RE = re.compile(r"(\d+(?:\.\d+)?)\s*sq[.,]?\s*m", re.I)
AREA_SQFT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:sq\.?\s*ft|square\s+feet)", re.I)
_OCR_ENGINE: RapidOCR | None = None


def _offline_ocr_lines(page: pymupdf.Page, scale: float) -> list[dict[str, Any]]:
    """Recognize labels from a drawing with bundled models; no remote service is used."""
    global _OCR_ENGINE
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    try:
        with tempfile.TemporaryDirectory(prefix="constructmind-ocr-") as directory:
            image_path = Path(directory) / "plan.png"
            pixmap.save(str(image_path))
            if _OCR_ENGINE is None:
                _OCR_ENGINE = RapidOCR()
            result, _ = _OCR_ENGINE(str(image_path))
        def unpack(ocr_result):
            output = []
            for polygon, text, confidence in ocr_result or []:
                xs = [point[0] for point in polygon]
                ys = [point[1] for point in polygon]
                output.append({"text": str(text), "x": min(xs), "y": min(ys),
                               "width": max(xs) - min(xs), "height": max(ys) - min(ys),
                               "confidence": float(confidence)})
            return output
        lines = unpack(result)
        mean_confidence = sum(line["confidence"] for line in lines) / max(len(lines), 1)
        if len(lines) < 24 or mean_confidence < 0.78:
            # Boost faint pencil and photocopied text, keeping every pass local.
            with Image.open(image_path) as source:
                enhanced = ImageOps.autocontrast(ImageOps.grayscale(source))
                enhanced = ImageEnhance.Contrast(enhanced).enhance(1.35).filter(ImageFilter.UnsharpMask(radius=1.2, percent=150, threshold=3))
                enhanced_path = Path(directory) / "plan-enhanced.png"
                enhanced.save(enhanced_path)
            boosted, _ = _OCR_ENGINE(str(enhanced_path))
            for candidate in unpack(boosted):
                duplicate = any(candidate["text"].lower() == line["text"].lower() and
                                 math.hypot((candidate["x"] - line["x"]) / max(pixmap.width, 1),
                                            (candidate["y"] - line["y"]) / max(pixmap.height, 1)) < .025
                                 for line in lines)
                if not duplicate:
                    lines.append(candidate)
            if len(lines) < 10 or mean_confidence < 0.68:
                # A hard-contrast pass often recovers pencil labels and faded scans.
                thresholded_path = Path(directory) / "plan-threshold.png"
                enhanced.point(lambda value: 255 if value > 158 else 0).save(thresholded_path)
                thresholded, _ = _OCR_ENGINE(str(thresholded_path))
                for candidate in unpack(thresholded):
                    duplicate = any(candidate["text"].lower() == line["text"].lower() and
                                     math.hypot((candidate["x"] - line["x"]) / max(pixmap.width, 1),
                                                (candidate["y"] - line["y"]) / max(pixmap.height, 1)) < .025
                                     for line in lines)
                    if not duplicate:
                        lines.append(candidate)
        # Sketch photos and phone captures are often rotated. Retry the original
        # image at right angles only when the first pass did not find room labels.
        # Coordinates are mapped back to the original page so the review overlay
        # still lines up with the uploaded drawing.
        if not any(_ocr_room_label(line["text"]) for line in lines):
            with Image.open(image_path) as source:
                original = source.convert("RGB")
                original_width, original_height = original.size
                for angle in (90, 180, 270):
                    rotated_path = Path(directory) / f"plan-rotated-{angle}.png"
                    original.rotate(angle, expand=True).save(rotated_path)
                    rotated, _ = _OCR_ENGINE(str(rotated_path))
                    for candidate in unpack(rotated):
                        x, y, w, h = candidate["x"], candidate["y"], candidate["width"], candidate["height"]
                        if angle == 90:
                            candidate["x"], candidate["y"] = y, original_height - x - w
                            candidate["width"], candidate["height"] = h, w
                        elif angle == 180:
                            candidate["x"], candidate["y"] = original_width - x - w, original_height - y - h
                        else:
                            candidate["x"], candidate["y"] = original_width - y - h, x
                            candidate["width"], candidate["height"] = h, w
                        if not any(candidate["text"].lower() == old["text"].lower() and
                                   math.hypot((candidate["x"] - old["x"]) / max(original_width, 1),
                                              (candidate["y"] - old["y"]) / max(original_height, 1)) < .025
                                   for old in lines):
                            lines.append(candidate)
        return lines
    except (OSError, RuntimeError, ValueError):
        return []


def _ocr_room_label(text: str) -> str | None:
    token = re.sub(r"[^a-z0-9 ]", " ", text.lower()).strip()
    token = re.sub(r"\s+", " ", token)
    bedroom = re.search(r"\bbed\s*(?:room\s*)?(\d+)\b", token)
    bathroom = re.search(r"\b(?:bath\s*room|bathroom)\s*(\d+)\b", token)
    if bedroom: return f"Bedroom {bedroom.group(1)}"
    if bathroom: return f"Bathroom {bathroom.group(1)}"
    if re.search(r"\ben\s*[- ]?suite\b", token): return "Ensuite"
    if re.search(r"\bmaster\s*bed\b", token): return "Master Bedroom"
    if re.search(r"\bliving\b", token): return "Living Room"
    if re.search(r"\bdining\b", token): return "Dining Room"
    if re.search(r"\bhall\b", token): return "Hallway"
    if re.search(r"\bbath\b", token): return "Bathroom"
    if re.search(r"\bl\s*dry\b", token): return "Laundry"
    for phrase, name in sorted(ROOM_WORDS.items(), key=lambda item: len(item[0]), reverse=True):
        if phrase in token:
            if phrase in {"bedroom", "master bedroom", "primary bedroom"}: return name
            if phrase in {"bathroom", "toilet", "washroom"}: return "Bathroom"
            return name
    if re.search(r"\bwc\b", token): return "WC"
    return None


def _room_dimensions(text: str) -> list[float] | None:
    metric = DIMENSION_RE.search(text)
    if metric:
        return [float(metric.group(1)), float(metric.group(2))]
    imperial = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot|['′’])\s*(?:(\d+(?:\.\d+)?)\s*(?:in(?:ches?)?|[\"″]))?\s*[x×]\s*"
        r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot|['′’])\s*(?:(\d+(?:\.\d+)?)\s*(?:in(?:ches?)?|[\"″]))?",
        text, re.I,
    )
    if imperial:
        a, ai, b, bi = imperial.groups()
        return [round((float(a) + float(ai or 0) / 12) * .3048, 3),
                round((float(b) + float(bi or 0) / 12) * .3048, 3)]
    # A simple 25 × 40 note commonly means feet; numbers above 60 are usually millimetres.
    plain = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(?:ft|feet|foot)?\b", text, re.I)
    if plain:
        values = [float(plain.group(1)), float(plain.group(2))]
        if max(values) >= 100: return [value / 1000 for value in values]
        if min(values) >= 10: return [round(value * .3048, 3) for value in values]
    return None


def _estimated_room_dimensions(label: str) -> list[float]:
    normalized = label.lower()
    estimates = (
        ("garage", [5.8, 3.2]), ("master bedroom", [4.5, 4.0]), ("primary bedroom", [4.5, 4.0]),
        ("bedroom", [3.5, 3.2]), ("lounge", [4.5, 4.0]), ("living", [4.5, 4.0]),
        ("kitchen", [3.2, 3.0]), ("dining", [3.5, 3.0]), ("bathroom", [2.4, 2.0]),
        ("ensuite", [2.3, 1.6]), ("wc", [1.4, 1.5]), ("utility", [2.2, 1.6]),
        ("laundry", [2.2, 1.8]), ("stair", [2.0, 3.0]), ("hall", [1.5, 3.5]),
        ("closet", [1.6, 1.8]), ("pantry", [1.8, 1.6]),
    )
    return next((dimensions for phrase, dimensions in estimates if phrase in normalized), [2.8, 2.8])


def _split_plan_seam(pixmap: pymupdf.Pixmap) -> int | None:
    """Find a clear vertical gutter between side-by-side floor drawings."""
    width, height = pixmap.width, pixmap.height
    if width < 300: return None
    samples = pixmap.samples
    channels = pixmap.n
    top, bottom = int(height * .13), int(height * .84)
    start, end = int(width * .35), int(width * .7)
    counts = []
    for x in range(start, end):
        dark = 0
        for y in range(top, bottom):
            i = (y * width + x) * channels
            if samples[i] < 120 and samples[i + 1] < 120 and samples[i + 2] < 120:
                dark += 1
        counts.append(dark)
    if not counts: return None
    ordered = sorted(counts)
    median = ordered[len(ordered) // 2]
    index = min(range(len(counts)), key=counts.__getitem__)
    if median > 0 and counts[index] / median < .28:
        return start + index
    return None


def _ocr_plan_pages(lines: list[dict[str, Any]], width: int, height: int,
                    seam: int | None) -> list[dict[str, Any]]:
    detected = []
    for line in lines:
        label = _ocr_room_label(str(line.get("text", "")))
        if label:
            detected.append({"label": label, "line": line, "cx": line["x"] + line["width"] / 2,
                             "cy": line["y"] + line["height"] / 2})
    if not detected:
        return []
    # Attach printed room dimensions to the closest room-name line; metric and imperial both work.
    for room in detected:
        candidates = []
        for line in lines:
            dimensions = _room_dimensions(str(line.get("text", "")))
            if not dimensions: continue
            cx = line["x"] + line["width"] / 2
            cy = line["y"] + line["height"] / 2
            distance = math.hypot((cx - room["cx"]) / max(width, 1), (cy - room["cy"]) / max(height, 1))
            if distance <= .12:
                candidates.append((distance, dimensions))
        room["dimensions_m"] = min(candidates, default=(0, None), key=lambda item: item[0])[1]
    groups = [detected]
    if seam is not None:
        left = [room for room in detected if room["cx"] < seam]
        right = [room for room in detected if room["cx"] >= seam]
        if len(left) >= 2 and len(right) >= 2:
            groups = [left, right]
    pages = []
    for group_index, group in enumerate(groups):
        x0, x1 = (0, seam) if seam is not None and len(groups) == 2 and group_index == 0 else (
            (seam, width) if seam is not None and len(groups) == 2 else (0, width))
        y0 = max(0, min(room["cy"] for room in group) - height * .09)
        y1 = min(height, max(room["cy"] for room in group) + height * .09)
        floor_area = None
        for line in lines:
            line_text = str(line.get("text", ""))
            match = AREA_RE.search(line_text)
            center_x = line["x"] + line["width"] / 2
            if match and x0 <= center_x < x1:
                floor_area = float(match.group(1))
                break
            sqft = AREA_SQFT_RE.search(line_text)
            if sqft and x0 <= center_x < x1:
                floor_area = round(float(sqft.group(1)) * 0.092903, 2)
                break
        ratio = (x1 - x0) / max(y1 - y0, 1)
        footprint_length_px = math.sqrt(floor_area * ratio) if floor_area else 15.0
        footprint_width_px = math.sqrt(floor_area / ratio) if floor_area else 15.0
        pixels_per_meter_x = (x1 - x0) / max(footprint_length_px, 1)
        pixels_per_meter_y = (y1 - y0) / max(footprint_width_px, 1)
        regions = []
        for index, room in enumerate(group):
            dimensions = room["dimensions_m"] or _estimated_room_dimensions(room["label"])
            box_w = max(float(dimensions[0]) * pixels_per_meter_x, 28)
            box_h = max(float(dimensions[1]) * pixels_per_meter_y, 24)
            regions.append({"label": room["label"], "x_px": room["cx"] - box_w / 2,
                            "y_px": room["cy"] - box_h / 2, "width_px": box_w,
                            "height_px": box_h, "area_px": box_w * box_h,
                            "center_x_px": room["cx"], "center_y_px": room["cy"],
                            "dimensions_m": room["dimensions_m"],
                            "dimensions_source": "printed" if room["dimensions_m"] else "room-type estimate"})
        if len(groups) > 1 and not any(room["label"].lower().startswith("stair") for room in group):
            stair_x = x0 + (x1 - x0) * .9
            stair_y = y0 + (y1 - y0) * (.66 if group_index == 0 else .55)
            stair_w = 1.2 * pixels_per_meter_x
            stair_h = 3.0 * pixels_per_meter_y
            regions.append({"label": "Stair Hall", "x_px": stair_x - stair_w / 2,
                            "y_px": stair_y - stair_h / 2, "width_px": stair_w,
                            "height_px": stair_h, "area_px": stair_w * stair_h,
                            "center_x_px": stair_x, "center_y_px": stair_y,
                            "dimensions_m": [1.2, 3.0], "inferred": True})
        group_bounds = {"x": x0, "y": y0, "width": max(1, x1 - x0), "height": max(1, y1 - y0)}
        pages.append({"page_number": group_index + 1, "regions": regions,
                      "bounds": {"width_px": width, "height_px": height, **group_bounds},
                      "dimension_pair_m": None, "footprint_area_m2": floor_area,
                      "source_text": "\n".join(str(line.get("text", "")) for line in lines)})
    return pages


def _page_labels(page: pymupdf.Page, scale: float, regions: list[dict[str, Any]]) -> None:
    lines: dict[tuple[int, int], list] = {}
    for word in page.get_text("words"):
        lines.setdefault((int(word[5]), int(word[6])), []).append(word)
    for words in lines.values():
        text = " ".join(str(word[4]) for word in sorted(words, key=lambda item: item[7]))
        name = _ocr_room_label(text)
        if not name:
            continue
        cx = ((min(word[0] for word in words) + max(word[2] for word in words)) / 2) * scale
        cy = ((min(word[1] for word in words) + max(word[3] for word in words)) / 2) * scale
        for region in regions:
            x, y, w, h = region["x_px"], region["y_px"], region["width_px"], region["height_px"]
            if x <= cx <= x + w and y <= cy <= y + h:
                if region["label"].startswith("Room ") or name not in [item["label"] for item in regions]:
                    region["label"] = name
                break


def _find_regions(page: pymupdf.Page) -> tuple[list[dict[str, Any]], dict[str, int]]:
    rect = page.rect
    scale = min(MAX_SIDE / max(rect.width, rect.height), 2.0)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
    width, height = pixmap.width, pixmap.height
    samples = pixmap.samples
    size = width * height
    # Try several luminance thresholds and closure sizes. A single aggressive
    # threshold/close tends to merge an entire coloured or hand-drawn plan into
    # one blob, so retain the most plausible enclosed-room result.
    gray = Image.frombytes("L", (width, height), samples)
    candidates: list[list[dict[str, int]]] = []
    for threshold in (70, 100, 135, 170, 205):
        ink = gray.point(lambda value, limit=threshold: 255 if value < limit else 0)
        for kernel in (5, 11, 21):
            closed = ink.filter(ImageFilter.MaxFilter(kernel)).filter(ImageFilter.MinFilter(kernel))
            dark = bytearray(1 if value else 0 for value in closed.tobytes())
            candidate = _components_from_wall_mask(dark, width, height, size)
            if candidate:
                candidates.append(candidate)
    components = max(candidates, key=lambda found: (min(len(found), 12), sum(item["area"] for item in found)), default=[])

    regions = [{"label": f"Room {index + 1}", "x_px": item["x"], "y_px": item["y"],
                "width_px": item["w"], "height_px": item["h"], "area_px": item["area"]}
               for index, item in enumerate(components)]
    _page_labels(page, scale, regions)
    if regions:
        left = min(item["x_px"] for item in regions); top = min(item["y_px"] for item in regions)
        right = max(item["x_px"] + item["width_px"] for item in regions)
        bottom = max(item["y_px"] + item["height_px"] for item in regions)
        bounds = {"x": left, "y": top, "width": right - left, "height": bottom - top}
    else:
        bounds = {"x": 0, "y": 0, "width": width, "height": height}
    return regions, {"width_px": width, "height_px": height, **bounds}


def _components_from_wall_mask(dark: bytearray, width: int, height: int, size: int) -> list[dict[str, int]]:
    """Find enclosed light regions inside one candidate wall mask."""
    horizontal = bytearray(size)
    for y in range(height):
        row = y * width
        for x in range(width):
            i = row + x
            if dark[i]:
                horizontal[i] = 1
                if x: horizontal[i - 1] = 1
                if x + 1 < width: horizontal[i + 1] = 1
    walls = bytearray(horizontal)
    for y in range(height):
        row = y * width
        for x in range(width):
            i = row + x
            if horizontal[i]:
                if y: walls[i - width] = 1
                if y + 1 < height: walls[i + width] = 1
    visited = bytearray(size)
    components: list[dict[str, int]] = []
    min_area = max(28, int(size * MIN_REGION_FRACTION))
    max_area = int(size * MAX_REGION_FRACTION)
    for start in range(size):
        if walls[start] or visited[start]:
            continue
        visited[start] = 1
        stack = [start]
        area = 0
        min_x = width; min_y = height; max_x = 0; max_y = 0
        touches_edge = False
        while stack:
            index = stack.pop()
            y, x = divmod(index, width)
            area += 1
            if x < min_x: min_x = x
            if x > max_x: max_x = x
            if y < min_y: min_y = y
            if y > max_y: max_y = y
            if x == 0 or y == 0 or x == width - 1 or y == height - 1: touches_edge = True
            for neighbor in (index - 1 if x else -1, index + 1 if x + 1 < width else -1,
                             index - width if y else -1, index + width if y + 1 < height else -1):
                if neighbor >= 0 and not walls[neighbor] and not visited[neighbor]:
                    visited[neighbor] = 1
                    stack.append(neighbor)
        box_w, box_h = max_x - min_x + 1, max_y - min_y + 1
        if not touches_edge and min_area <= area <= max_area and box_w >= 16 and box_h >= 16:
            components.append({"x": min_x, "y": min_y, "w": box_w, "h": box_h, "area": area})
    # Reject specks/text and keep spaces with substantial enclosed area.
    components.sort(key=lambda item: item["area"], reverse=True)
    if components:
        floor_region_area = max(item["area"] for item in components)
        components = [item for item in components if item["area"] >= max(min_area, floor_region_area * 0.06)]
    components = components[:24]
    components.sort(key=lambda item: (item["y"], item["x"]))
    return components


def _dimension_pair(text: str) -> tuple[float, float] | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|cm|m)?", text, re.I)
    if not match:
        return None
    first, unit_a, second, unit_b = match.groups()
    values = [float(first), float(second)]
    units = [unit_a, unit_b]
    converted = []
    for value, unit in zip(values, units):
        unit = (unit or "").lower()
        if unit == "mm" or (not unit and value >= 100): value /= 1000
        elif unit == "cm": value /= 100
        elif not unit and value > 60: value /= 1000
        if not 2 <= value <= 100:
            return None
        converted.append(value)
    return converted[0], converted[1]


def extract_floor_plan(filename: str, content: bytes) -> dict[str, Any]:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in {"pdf", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"}:
        raise ValueError("Choose a PDF, PNG, JPG, or TIFF floor plan or sketch.")
    document = pymupdf.open(stream=content, filetype=suffix)
    try:
        pages = []
        for index, page in enumerate(document[:MAX_PAGES]):
            page_text = page.get_text("text")[:20000]
            regions, bounds = _find_regions(page)
            pair = _dimension_pair(page_text)
            page_data = {"page_number": index + 1, "regions": regions, "bounds": bounds,
                         "dimension_pair_m": list(pair) if pair else None,
                         "source_text": page_text[:3000]}
            if suffix in {"png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"} or not regions:
                ocr_scale = min(OCR_MAX_SIDE / max(page.rect.width, page.rect.height), 2.0)
                raster = page.get_pixmap(matrix=pymupdf.Matrix(ocr_scale, ocr_scale), colorspace=pymupdf.csRGB, alpha=False)
                ocr_pages = _ocr_plan_pages(_offline_ocr_lines(page, ocr_scale), raster.width, raster.height,
                                             _split_plan_seam(raster))
                if ocr_pages:
                    # Keep geometry-only rooms when OCR reads some, but not all, labels.
                    # Vector/text and pixel passes use different raster scales, so map
                    # the geometric boxes onto the OCR page before checking overlap.
                    factor = raster.width / max(bounds.get("width_px", raster.width), 1)
                    for region in regions:
                        x = region["x_px"] * factor; y = region["y_px"] * factor
                        width_px = region["width_px"] * factor; height_px = region["height_px"] * factor
                        center_x, center_y = x + width_px / 2, y + height_px / 2
                        target = next((item for item in ocr_pages
                                       if item["bounds"]["x"] <= center_x <= item["bounds"]["x"] + item["bounds"]["width"]
                                       and item["bounds"]["y"] <= center_y <= item["bounds"]["y"] + item["bounds"]["height"]), None)
                        if target is None: continue
                        duplicate = False
                        for found in target["regions"]:
                            left = max(x, found["x_px"]); top = max(y, found["y_px"])
                            right = min(x + width_px, found["x_px"] + found["width_px"])
                            bottom = min(y + height_px, found["y_px"] + found["height_px"])
                            overlap = max(0, right - left) * max(0, bottom - top)
                            if overlap / max(width_px * height_px, 1) >= 0.2:
                                duplicate = True; break
                        if not duplicate:
                            target["regions"].append({"label": region["label"], "x_px": x, "y_px": y,
                                "width_px": width_px, "height_px": height_px, "area_px": region["area_px"] * factor ** 2,
                                "dimensions_m": None, "dimensions_source": "outline estimate"})
                    for offset, ocr_page in enumerate(ocr_pages):
                        ocr_page["page_number"] = index + offset + 1
                        ocr_page["source_text"] = page_text[:3000]
                        ocr_page["dimension_pair_m"] = list(pair) if pair else None
                    pages.extend(ocr_pages)
                    continue
            pages.append(page_data)
    finally:
        document.close()
    has_regions = any(page["regions"] for page in pages)
    notes = []
    if not has_regions:
        notes.append("Room spaces could not be identified confidently. This file is still available for manual room entry or adjustment in the model editor.")
    if not any(page["dimension_pair_m"] for page in pages):
        if any(page.get("footprint_area_m2") for page in pages):
            notes.append("Floor area labels were read and used to estimate each footprint. Enter the true overall length and width in the review if they are known.")
        else:
            notes.append("No overall dimensions were read, so the initial scale is an estimate. Set the footprint dimensions in the review before building.")
    notes.append("Room labels and printed dimensions are read offline. Missing room sizes are estimated by room type; wall thickness, door swings, windows, and structural details should be reviewed against the source.")
    return {"document_type": "floor_plan", "status": "needs_review", "page_count": len(pages),
            "floor_plan": {"pages": pages, "max_pages": MAX_PAGES}, "notes": notes}
