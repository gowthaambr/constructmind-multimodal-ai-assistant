# Evaluation plan

## Current deterministic acceptance case

The automated API suite covers a 5 m × 4 m room, its 20 m² initial area, previewing a width of 7 m, a 35 m² proposed area, a +15 m² delta, and the +₹22,500 delta at the explicitly configured sample rate of ₹1,500/m². It checks that preview does not mutate the model, explicit confirmation is required, stale previews are rejected after model or rate changes, undo restores the original geometry, and history/report values match the database.

Other API tests cover project/model CRUD, metric and positive-dimension validation, BOQ quantity/cost arithmetic, schedule/procurement explicit-rule arithmetic, unknown inputs, natural-language fallback/ambiguity, local document extraction/review, and report evidence links.

## AI parser evaluation

The deterministic fallback is the baseline. The optional Ollama parser remains disabled by default and must be evaluated against a reviewed request set before being enabled in production. The request set should include absolute dimensions, relative changes, room-name ambiguity, missing units, unsupported operations, multiple rooms, invalid/negative dimensions, and prompts that request unrelated work. Track exact room match, exact numeric dimension match, ambiguity detection, unsupported-operation rejection, and unsupported-field mutation (target: zero). Model output must never be applied without user confirmation and deterministic validation.

## Data extraction evaluation

CSV/XLSX extraction is checked with generated simple tables. PDF support currently extracts selectable text only. Before treating any document parser as production-ready, add representative project files and measure field-level precision/recall, row/column accuracy, uncertainty calibration, and reviewer correction rate. Floor-plan geometry recognition has not been implemented or evaluated.

## Floor-plan benchmark resultant matrix

The frontend includes an offline Resultant Matrix that imports a CSV of per-model, per-plan, per-room-class evaluation counts and computes pixel accuracy, mean room IoU, precision, recall, F1, and dimension MAE where supplied. It graphs per-class IoU by model and stores imported evaluation rows in browser local storage. It does not run inference or download a dataset. The downloadable CSV includes instructions and an `EXAMPLE_ONLY` row; that row is excluded from calculations, and importing it without replacing it produces a clear empty-results message rather than sample scores.

CSV columns: `model,plan_id,class,tp,fp,fn,pixel_correct,pixel_total,dimension_abs_error_m,dimension_count`. There should be one row per evaluated plan, model, and room class. `tp/fp/fn` are matched class-region counts (use a consistent matching rule); `pixel_correct/pixel_total` are semantic-mask pixel counts; dimension error is the sum of absolute errors in metres across `dimension_count` measurements. For two models, evaluate both on exactly the same held-out plan IDs with identical preprocessing. The UI rejects duplicate model/plan/class rows, unequal plan-ID sets, mismatched plan/class coverage, and different pixel totals for the same plan across models. Keep dataset version, official split, class mapping, scale handling, inference settings, and matching rule in the accompanying experiment record. Do not substitute room counts for pixel counts or present pixel accuracy alone as model correctness.

The UI currently summarizes imported rows; generating those rows from actual CubiCasa5K masks and ConstructMind predictions remains a separate benchmark pipeline task. The dataset is commonly referred to as **CubiCasa5K**. Its repository states CC BY-NC 4.0, so confirm rights before commercial use or redistribution. No CubiCasa5K images or scores are bundled in this application.

## Real exploratory run: CVC-FP

To have real data in the demo matrix, the application now ships derived evaluation counts from a deterministic 20-plan subset of the academic CVC-FP database. Its public dataset page describes 122 scanned plans with ground truth for rooms, walls, doors, and windows, and links to a downloadable archive. We downloaded the archive to a temporary local folder, used the paired SVG polygons with `class="Room"` as ground truth, and ran the existing offline `extract_floor_plan` implementation on the 20 alphabetically first image/annotation pairs. Raw images and annotations are not bundled. The public page we inspected does not state a dataset license; this demo therefore includes only derived measurements, not source files, and should not be taken as clearance for commercial reuse.

Observed aggregate results for the 20-plan exploratory slice: pixel accuracy **84.7%**, room-pixel precision **63.7%**, recall **56.6%**, F1 **59.9%**, and IoU **42.8%**. Pixel accuracy includes background pixels; IoU/F1 are more informative here. The app's region bounding boxes are rasterized as predicted room masks, so this measures coarse room-region overlap, not semantic room labels, dimension accuracy, 3D reconstruction fidelity, or construction accuracy. The subset is small and fixed, not a representative held-out benchmark. Per-plan/per-class counts and run metadata are in `outputs/cvcfp-results.csv` and `outputs/cvcfp-results.json`; reproduce with `scripts/evaluate_cvcfp_sample.py` after downloading/extracting the CVC-FP data. The resultant matrix loads this explicitly labeled sample by default and still accepts new CSVs.

## Release checks

Run `scripts/check.sh`. It runs backend tests, frontend Vitest tests, TypeScript checks, and a production build. The browser-level Playwright workflow is not configured yet; the frontend currently has a deterministic UI workflow test and backend integration coverage. Lint and formatter gates are not configured yet. Migration smoke checks are run separately against a fresh SQLite URL and an existing versioned SQLite database. Browser-level end-to-end tests, cross-platform verification, and a broad construction-document benchmark remain future work.
