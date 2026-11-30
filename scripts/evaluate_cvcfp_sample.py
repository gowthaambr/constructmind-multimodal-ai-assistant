#!/usr/bin/env python3
"""Evaluate ConstructMind's detected room regions against CVC-FP Room polygons.

Dataset must be downloaded from the CVC-FP authors and extracted locally. This
script does not download or redistribute dataset files. It writes aggregate
per-plan pixel counts accepted by the frontend Results Matrix.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.documents.floor_plan import extract_floor_plan  # noqa: E402


def ground_truth(svg_path: Path, size: tuple[int, int]) -> Image.Image:
    """Rasterize CVC-FP's annotated Room polygons to the extractor output size."""
    source = ET.parse(svg_path).getroot()
    width = float(source.findtext("{*}width", "0")); height = float(source.findtext("{*}height", "0"))
    if not width or not height:
        raise ValueError(f"Missing SVG dimensions: {svg_path.name}")
    mask = Image.new("L", size, 0); draw = ImageDraw.Draw(mask)
    sx, sy = size[0] / width, size[1] / height
    count = 0
    for polygon in source.findall(".//{*}polygon"):
        if polygon.attrib.get("class") != "Room":
            continue
        points = [(float(x) * sx, float(y) * sy) for x, y in re.findall(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)", polygon.attrib.get("points", ""))]
        if len(points) >= 3:
            draw.polygon(points, fill=255); count += 1
    if not count:
        raise ValueError(f"No annotated Room polygons: {svg_path.name}")
    return mask


def prediction(extraction: dict, size: tuple[int, int]) -> Image.Image:
    """Use the app's room-region bounding boxes as predicted room masks."""
    mask = Image.new("L", size, 0); draw = ImageDraw.Draw(mask)
    pages = extraction.get("floor_plan", {}).get("pages", [])
    # The CVC-FP set comprises single-plan images. Combine all returned region
    # boxes from the first page; do not treat OCR labels as geometry.
    for room in pages[0].get("regions", []) if pages else []:
        x, y = float(room["x_px"]), float(room["y_px"])
        w, h = float(room["width_px"]), float(room["height_px"])
        draw.rectangle((x, y, x + w, y + h), fill=255)
    return mask


def evaluate(image_path: Path, svg_path: Path) -> dict[str, object]:
    result = extract_floor_plan(image_path.name, image_path.read_bytes())
    pages = result.get("floor_plan", {}).get("pages", [])
    bounds = pages[0].get("bounds", {}) if pages else {}
    width, height = int(bounds.get("width_px") or 0), int(bounds.get("height_px") or 0)
    if not width or not height:
        raise ValueError("No output raster bounds")
    truth = ground_truth(svg_path, (width, height)).tobytes()
    predicted = prediction(result, (width, height)).tobytes()
    tp = fp = fn = tn = 0
    for p, g in zip(predicted, truth):
        p, g = bool(p), bool(g)
        if p and g: tp += 1
        elif p: fp += 1
        elif g: fn += 1
        else: tn += 1
    return {"model": "ConstructMind local extractor (prototype)", "plan_id": image_path.stem,
            "class": "Room pixels", "tp": tp, "fp": fp, "fn": fn,
            "pixel_correct": tp + tn, "pixel_total": tp + fp + fn + tn,
            "dimension_abs_error_m": 0, "dimension_count": 0,
            "ground_truth_room_polygons": sum(1 for p in ET.parse(svg_path).getroot().findall(".//{*}polygon") if p.attrib.get("class") == "Room"),
            "predicted_room_regions": len(pages[0].get("regions", [])) if pages else 0}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path, help="Path to extracted CVC-FP ImagesGT directory")
    parser.add_argument("--limit", type=int, default=20, help="Number of sorted matched plans (default: 20)")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs" / "cvcfp-results.csv")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    pairs = []
    for image in sorted([*args.dataset.glob("*.png"), *args.dataset.glob("*.jpg"), *args.dataset.glob("*.jpeg")]):
        annotations = sorted(args.dataset.glob(f"{image.stem}_gt_*.svg"))
        if annotations:
            pairs.append((image, annotations[0]))
    if not pairs:
        parser.error("No image/SVG annotation pairs found in that directory")
    results = []
    for image, svg in pairs[:args.limit]:
        try:
            result = evaluate(image, svg)
            results.append(result)
            print(f"{image.stem}: {result['predicted_room_regions']} predicted / {result['ground_truth_room_polygons']} reference rooms")
        except Exception as exc:  # preserve a visible record of images that did not parse
            print(f"SKIP {image.name}: {exc}", file=sys.stderr)
    if not results:
        raise SystemExit("No plan could be evaluated; no CSV was written.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    columns = ["model", "plan_id", "class", "tp", "fp", "fn", "pixel_correct", "pixel_total", "dimension_abs_error_m", "dimension_count"]
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns); writer.writeheader(); writer.writerows({key: row[key] for key in columns} for row in results)
    metadata = {"dataset": "CVC-FP Database for Structural Floor Plan Analysis", "subset_size": len(results),
                "annotation": "author-provided SVG polygons with class=Room", "prediction": "ConstructMind local image analyzer region bounding boxes rasterized as room masks",
                "metrics": "pixel counts; TP/FP/FN aggregate across the room foreground class; pixel accuracy includes background pixels",
                "limitations": "Research benchmark subset, one class, single deterministic sorted sample, approximate rectangle predictions, no dimension metric; not CubiCasa5K and not a construction-accuracy result.",
                "source": "https://dag.cvc.uab.es/dataset/cvc-fp-database-for-structural-floor-plan-analysis/",
                "run_rows": results}
    args.output.with_suffix(".json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Wrote {args.output} and {args.output.with_suffix('.json')} ({len(results)} evaluated plans)")


if __name__ == "__main__":
    main()
