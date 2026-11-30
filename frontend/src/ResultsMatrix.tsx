import { useMemo, useState } from 'react';
import cvcFpDemoRows from './cvcfp-demo-results.json';

type EvaluationRow = { model: string; plan_id: string; class_name: string; tp: number; fp: number; fn: number; pixel_correct: number; pixel_total: number; dimension_abs_error_m: number; dimension_count: number };
type ClassMetrics = { name: string; tp: number; fp: number; fn: number; precision: number; recall: number; f1: number; iou: number };

const TEMPLATE = '\uFEFF# ConstructMind resultant matrix template\r\n# Replace the EXAMPLE_ONLY row with measured predictions compared against reference annotations. Do not report this example as a benchmark result.\r\n# Use the same plan IDs, room classes, image masks, and measurement rules for every model.\r\nmodel,plan_id,class,tp,fp,fn,pixel_correct,pixel_total,dimension_abs_error_m,dimension_count\r\nEXAMPLE_ONLY,EXAMPLE_PLAN,room,1,1,1,98,100,0.25,1\r\n';
const COLUMNS = ['model', 'plan_id', 'class', 'tp', 'fp', 'fn', 'pixel_correct', 'pixel_total', 'dimension_abs_error_m', 'dimension_count'];
const pct = (value: number) => `${(value * 100).toFixed(1)}%`;

function parseCsv(text: string): EvaluationRow[] {
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/).filter(line => line.trim() && !line.trim().startsWith('#'));
  if (lines.length < 2) throw new Error('The CSV needs a header and at least one result row.');
  const parseLine = (line: string) => {
    const cells: string[] = []; let cell = ''; let quoted = false;
    for (let i = 0; i < line.length; i++) {
      const char = line[i];
      if (char === '"' && quoted && line[i + 1] === '"') { cell += '"'; i++; }
      else if (char === '"') quoted = !quoted;
      else if (char === ',' && !quoted) { cells.push(cell.trim()); cell = ''; }
      else cell += char;
    }
    cells.push(cell.trim()); return cells;
  };
  const headers = parseLine(lines[0]).map(value => value.toLowerCase());
  const missing = COLUMNS.filter(column => !headers.includes(column));
  if (missing.length) throw new Error(`Missing CSV columns: ${missing.join(', ')}.`);
  const index = Object.fromEntries(COLUMNS.map(column => [column, headers.indexOf(column)]));
  const rows = lines.slice(1).map((line, rowIndex) => {
    const values = parseLine(line);
    if (values[0]?.toUpperCase() === 'EXAMPLE_ONLY') return null;
    const number = (key: string) => Number(values[index[key]]);
    const row = { model: values[index.model], plan_id: values[index.plan_id], class_name: values[index.class], tp: number('tp'), fp: number('fp'), fn: number('fn'), pixel_correct: number('pixel_correct'), pixel_total: number('pixel_total'), dimension_abs_error_m: number('dimension_abs_error_m'), dimension_count: number('dimension_count') };
    if (!row.model || !row.plan_id || !row.class_name || Object.values(row).some(value => typeof value === 'number' && (!Number.isFinite(value) || value < 0))) throw new Error(`Invalid or negative value on CSV row ${rowIndex + 2}.`);
    if (![row.tp, row.fp, row.fn, row.pixel_correct, row.pixel_total, row.dimension_count].every(Number.isInteger)) throw new Error(`Counts must be whole numbers on CSV row ${rowIndex + 2}.`);
    if (row.pixel_correct > row.pixel_total || row.dimension_abs_error_m > 0 && row.dimension_count === 0) throw new Error(`Inconsistent totals on CSV row ${rowIndex + 2}.`);
    return row;
  }).filter((row): row is EvaluationRow => row !== null);
  if (!rows.length) throw new Error('No evaluation results found. Replace the EXAMPLE_ONLY template row with measured results before importing.');
  const modelPlans = new Map<string, Set<string>>(); const keys = new Set<string>();
  rows.forEach(row => { modelPlans.set(row.model, (modelPlans.get(row.model) ?? new Set()).add(row.plan_id)); const key = `${row.model}\u0000${row.plan_id}\u0000${row.class_name}`; if (keys.has(key)) throw new Error(`Duplicate model/plan/class result for ${row.model}, ${row.plan_id}, ${row.class_name}.`); keys.add(key); });
  const planSets = [...modelPlans.values()];
  if (planSets.length > 1 && planSets.some(set => set.size !== planSets[0].size || [...set].some(plan => !planSets[0].has(plan)))) throw new Error('Each model must be evaluated on the same plan IDs for a fair comparison.');
  if (modelPlans.size > 1) {
    const coverage = new Map<string, Set<string>>();
    rows.forEach(row => coverage.set(row.model, (coverage.get(row.model) ?? new Set()).add(`${row.plan_id}\u0000${row.class_name}`)));
    const firstCoverage = [...coverage.values()][0];
    if ([...coverage.values()].some(set => set.size !== firstCoverage.size || [...set].some(key => !firstCoverage.has(key)))) throw new Error('Each model must include the same plan and room-class combinations for a fair comparison.');
    const totals = new Map<string, Set<number>>();
    rows.forEach(row => totals.set(row.plan_id, (totals.get(row.plan_id) ?? new Set()).add(row.pixel_total)));
    if ([...totals.values()].some(set => set.size > 1)) throw new Error('Pixel totals must match between models for each plan; check image size and preprocessing.');
  }
  return rows;
}

export default function ResultsMatrix() {
  const [rows, setRows] = useState<EvaluationRow[]>(() => { try { const value = localStorage.getItem('constructmind-evaluation-results'); return value ? JSON.parse(value) as EvaluationRow[] : cvcFpDemoRows as EvaluationRow[]; } catch { return cvcFpDemoRows as EvaluationRow[]; } });
  const [error, setError] = useState('');
  const [dataset, setDataset] = useState(() => { try { return localStorage.getItem('constructmind-evaluation-results') ? localStorage.getItem('constructmind-evaluation-dataset') ?? 'Custom reference dataset' : 'CVC-FP research set'; } catch { return 'CVC-FP research set'; } });
  const plans = useMemo(() => new Set(rows.map(row => row.plan_id)).size, [rows]);
  const metrics = useMemo(() => {
    const modelGroups = new Map<string, EvaluationRow[]>();
    rows.forEach(row => modelGroups.set(row.model, [...(modelGroups.get(row.model) ?? []), row]));
    const models = [...modelGroups.entries()].map(([name, modelRows]) => {
      const groups = new Map<string, EvaluationRow[]>(); modelRows.forEach(row => groups.set(row.class_name, [...(groups.get(row.class_name) ?? []), row]));
      const classes: ClassMetrics[] = [...groups.entries()].map(([className, values]) => {
      const tp = values.reduce((sum, item) => sum + item.tp, 0), fp = values.reduce((sum, item) => sum + item.fp, 0), fn = values.reduce((sum, item) => sum + item.fn, 0);
      const precision = tp + fp ? tp / (tp + fp) : 0, recall = tp + fn ? tp / (tp + fn) : 0;
      return { name: className, tp, fp, fn, precision, recall, f1: precision + recall ? 2 * precision * recall / (precision + recall) : 0, iou: tp + fp + fn ? tp / (tp + fp + fn) : 0 };
      }).sort((a, b) => a.name.localeCompare(b.name));
      const pixelCorrect = modelRows.reduce((sum, item) => sum + item.pixel_correct, 0), pixelTotal = modelRows.reduce((sum, item) => sum + item.pixel_total, 0);
      const dimensionCount = modelRows.reduce((sum, item) => sum + item.dimension_count, 0), dimensionError = modelRows.reduce((sum, item) => sum + item.dimension_abs_error_m, 0);
      return { name, classes, pixelAccuracy: pixelTotal ? pixelCorrect / pixelTotal : null, meanIoU: classes.length ? classes.reduce((sum, item) => sum + item.iou, 0) / classes.length : null, dimensionMae: dimensionCount ? dimensionError / dimensionCount : null };
    }).sort((a, b) => a.name.localeCompare(b.name));
    return { models };
  }, [rows]);

  async function importFile(file?: File) {
    if (!file) return;
    try {
      const parsed = parseCsv(await file.text()); setRows(parsed); localStorage.setItem('constructmind-evaluation-results', JSON.stringify(parsed)); const selectedDataset = file.name.toLowerCase().includes('cvcfp') ? 'CVC-FP research set' : 'Custom reference dataset'; setDataset(selectedDataset); localStorage.setItem('constructmind-evaluation-dataset', selectedDataset); setError('');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not read this CSV.'); }
  }
  function downloadTemplate() {
    const url = URL.createObjectURL(new Blob([TEMPLATE], { type: 'text/csv;charset=utf-8' })); const link = document.createElement('a'); link.href = url; link.download = 'constructmind-resultant-matrix-template.csv'; document.body.appendChild(link); link.click(); link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section className="evaluation-card">
    <div className="documents-heading"><div><div className="eyebrow">MODEL VALIDATION</div><h2>Resultant matrix</h2><p className="muted">Compare model outputs against annotated reference plans. Results are calculated locally from your imported evaluation CSV.</p></div><div className="evaluation-actions"><button className="quiet" onClick={downloadTemplate}>Download CSV template</button><label className="review-button">Import results CSV<input type="file" accept=".csv,text/csv" onChange={event => { void importFile(event.currentTarget.files?.[0]); event.currentTarget.value = ''; }}/></label></div></div>
    <div className="evaluation-dataset"><label>Benchmark dataset<select value={dataset} onChange={event => { const selected = event.target.value; if (selected !== dataset) { setRows([]); localStorage.removeItem('constructmind-evaluation-results'); setError(`Dataset changed to ${selected}. Import results evaluated on that dataset; previous scores were cleared to prevent mislabeling.`); } setDataset(selected); try { localStorage.setItem('constructmind-evaluation-dataset', selected); } catch { /* Keep selection for current session. */ } }}><option>CubiCasa5K</option><option>CVC-FP research set</option><option>Custom reference dataset</option></select></label><span>{plans} plans · {rows.length} plan/class rows</span></div>
    {dataset === 'CVC-FP research set' && rows === cvcFpDemoRows && <div className="evaluation-provenance"><strong>EXPLORATORY RUN · 20 CVC-FP plans · ONE MODEL</strong><span>This is a single-model sample, not a model-to-model comparison. The local extractor’s rectangular room-region predictions were compared pixel-by-pixel with author-provided Room polygons. Pixel accuracy includes background pixels; dimension error and construction accuracy were not evaluated.</span></div>}
    {rows.length > 0 && metrics.models.length === 1 && !(dataset === 'CVC-FP research set' && rows === cvcFpDemoRows) && <div className="evaluation-provenance"><strong>SINGLE-MODEL RESULT · NO COMPARISON YET</strong><span>Add at least one other model evaluated on the same plans and room classes to compare outputs. Scores describe agreement with reference annotations, not general building accuracy.</span></div>}
    {error && <p className="error" role="alert">{error}</p>}
    {rows.length === 0 ? <div className="evaluation-empty"><strong>No benchmark results imported</strong><span>Import predictions evaluated against ground-truth annotations. Accuracy stays blank until real results are loaded; no demo score is fabricated.</span><button className="text-button" onClick={downloadTemplate}>Download the CSV schema</button><small>Fill one row per plan, model, and room class with TP/FP/FN counts, pixel counts, and any dimension error. Evaluate models on the same held-out plans. The template contains column names only; it has no sample scores.</small></div> : <>
      <div className="evaluation-kpis">{metrics.models.map(model => <article key={model.name}><span>{model.name.toUpperCase()}</span><strong>{model.meanIoU === null ? '—' : pct(model.meanIoU)} mIoU</strong><small>Pixel accuracy {model.pixelAccuracy === null ? '—' : pct(model.pixelAccuracy)} · Dimension MAE {model.dimensionMae === null ? '—' : `${model.dimensionMae.toFixed(3)} m`}</small></article>)}<article><span>REFERENCE PLANS</span><strong>{plans}</strong><small>{dataset} · {metrics.models.length > 1 ? 'same plan set across models' : 'single-model evaluation sample'}</small></article></div>
      <div className="evaluation-chart"><div className="evaluation-chart-title"><strong>Room class IoU by model</strong><span>Higher overlap with reference annotations is better</span></div><div className="iou-bars" role="img" aria-label="Bar chart showing intersection over union by model and room class">{metrics.models.flatMap(model => model.classes.map(item => <div className="iou-bar-row" key={`${model.name}-${item.name}`}><span>{model.name} · {item.name}</span><div className="iou-track"><i style={{ width: `${item.iou * 100}%` }} /></div><b>{pct(item.iou)}</b></div>))}</div></div>
      <div className="evaluation-table-wrap"><table className="evaluation-table"><thead><tr><th>Model</th><th>Room class</th><th>TP</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th><th>F1</th><th>IoU</th></tr></thead><tbody>{metrics.models.flatMap(model => model.classes.map(item => <tr key={`${model.name}-${item.name}`}><th>{model.name}</th><th>{item.name}</th><td>{item.tp}</td><td>{item.fp}</td><td>{item.fn}</td><td>{pct(item.precision)}</td><td>{pct(item.recall)}</td><td>{pct(item.f1)}</td><td>{pct(item.iou)}</td></tr>))}</tbody></table></div>
      <p className="evaluation-footnote">Metrics are computed from imported counts. Pixel accuracy can be inflated by background pixels, so inspect room IoU, precision, recall, and F1 together. Dimension MAE is the imported sum of absolute errors divided by the measurement count.</p>
      <button className="text-button" onClick={() => { setRows([]); localStorage.removeItem('constructmind-evaluation-results'); }}>Clear imported evaluation</button>
    </>}
  </section>;
}
