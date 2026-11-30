import { useEffect, useMemo, useState } from 'react';

type Region = { label: string; x_px: number; y_px: number; width_px: number; height_px: number; area_px: number; dimensions_m?: number[] | null; dimensions_source?: string; inferred?: boolean };
type Page = { page_number: number; regions: Region[]; bounds: { x: number; y: number; width: number; height: number }; dimension_pair_m?: number[] | null; footprint_area_m2?: number | null };
type ProjectDocument = { id: string; original_name: string; status: string; extraction: Record<string, any>; reviewed_data: Record<string, any> | null };
const API = import.meta.env.VITE_API_URL ?? '';

export default function FloorPlanImport({ document, projectId, onBuilt }: { document: ProjectDocument; projectId: string; onBuilt: () => void }) {
  const source = document.reviewed_data ?? document.extraction;
  const pages = (source.floor_plan?.pages ?? []) as Page[];
  const pageCount = pages.filter(page => page.regions?.length).length;
  const dimensionPair = pages.find(page => page.dimension_pair_m?.length === 2)?.dimension_pair_m;
  const firstBounds = pages.find(page => page.regions?.length)?.bounds;
  const areaEstimate = pages.find(page => page.footprint_area_m2)?.footprint_area_m2;
  const planRatio = firstBounds && firstBounds.height > 0 ? firstBounds.width / firstBounds.height : 1.5;
  const estimateLength = dimensionPair ? Math.max(...dimensionPair) : areaEstimate ? Math.sqrt(areaEstimate * planRatio) : 15;
  const estimateWidth = dimensionPair ? Math.min(...dimensionPair) : areaEstimate ? Math.sqrt(areaEstimate / planRatio) : firstBounds && firstBounds.width > 0 ? Math.max(2, Math.round(estimateLength * firstBounds.height / firstBounds.width * 10) / 10) : 10;
  const [length, setLength] = useState(String(estimateLength));
  const [width, setWidth] = useState(String(estimateWidth));
  const [busy, setBusy] = useState(false);
  const [reanalyzing, setReanalyzing] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => { setLength(String(estimateLength)); setWidth(String(estimateWidth)); setMessage(''); setError(''); }, [document.id, estimateLength, estimateWidth]);
  const totalRooms = useMemo(() => pages.reduce((sum, page) => sum + (page.regions?.length ?? 0), 0), [pages]);
  if (source.document_type !== 'floor_plan') return null;

  async function buildModel() {
    setBusy(true); setError(''); setMessage('');
    try {
      const response = await fetch(`${API}/api/projects/${projectId}/documents/${document.id}/build-model`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ footprint_length_m: Number(length), footprint_width_m: Number(width) }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail ?? 'Could not build a model from this drawing.');
      setMessage(`${result.summary} Model version ${result.model.version} is now active.`);
      onBuilt();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not build a model from this drawing.'); }
    finally { setBusy(false); }
  }

  async function reanalyze() {
    setReanalyzing(true); setError(''); setMessage('');
    try {
      const response = await fetch(`${API}/api/projects/${projectId}/documents/${document.id}/reanalyze`, { method: 'POST' });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail ?? 'Could not re-analyze this drawing.');
      setMessage('Drawing analyzed again with the latest local reader.');
      onBuilt();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not re-analyze this drawing.'); }
    finally { setReanalyzing(false); }
  }

  return <div className="floorplan-import">
    <div className="floorplan-import-head"><div><b>Floor plan detected</b><span>{totalRooms} room area{totalRooms === 1 ? '' : 's'} · {pageCount} floor plan{pageCount === 1 ? '' : 's'}{areaEstimate ? ` · ${areaEstimate} m² noted` : ''}</span></div><span className="offline-tag">LOCAL ANALYSIS</span></div>
    <p className="muted">ConstructMind reads room labels and drawing regions from colour plans, scans, and sketches, then drafts the layout in 3D. Review the room areas and overall scale before building.</p>
    {pageCount > 0 ? <div className="floorplan-pages">{pages.filter(page => page.regions?.length).map(page => <div className="floorplan-page" key={page.page_number}><strong>{pageCount === 1 ? 'Detected layout' : `Floor page ${page.page_number}`}</strong><svg viewBox={`${page.bounds.x} ${page.bounds.y} ${page.bounds.width} ${page.bounds.height}`} role="img" aria-label={`Detected room layout, page ${page.page_number}`}>
      <rect x={page.bounds.x} y={page.bounds.y} width={page.bounds.width} height={page.bounds.height} fill="#f1f2eb" stroke="#667866" strokeWidth={Math.max(1, page.bounds.width / 350)} />
      {page.regions.map((region, index) => <g key={index}><rect x={region.x_px} y={region.y_px} width={region.width_px} height={region.height_px} fill={index % 2 ? '#dfe8dc' : '#e9eadf'} stroke="#4a624d" strokeWidth={Math.max(1, page.bounds.width / 450)} /><text x={region.x_px + region.width_px / 2} y={region.y_px + region.height_px / 2} textAnchor="middle" dominantBaseline="middle" fontSize={Math.max(7, Math.min(18, page.bounds.width / 26))}>{region.label}</text></g>)}
    </svg><small>{page.regions.length} space{page.regions.length === 1 ? '' : 's'} recognized{page.regions.some(region => region.dimensions_m) ? ` · ${page.regions.filter(region => region.dimensions_source === 'printed').length} printed size(s)` : ' · room sizes estimated'}{page.dimension_pair_m ? ` · dimension note ${page.dimension_pair_m.join(' × ')} m` : ''}</small><div className="floorplan-room-list">{page.regions.map((region, index) => <span key={index}>{region.label} · {region.dimensions_m?.map(value => value.toFixed(1)).join(' × ') ?? 'size estimated'}</span>)}</div></div>)}</div> : <div className="floorplan-retry"><p className="error">The earlier saved scan has no detected spaces. Re-analyze it with the current local reader; it tries rotated views and several drawing contrast levels. If boundaries still aren’t clear, it will keep the source available for manual room entry.</p><button className="review-button" onClick={() => void reanalyze()} disabled={reanalyzing}>{reanalyzing ? 'Analyzing drawing…' : 'Re-analyze this drawing'}</button></div>}
    <div className="floorplan-scale"><label>Overall length (m)<input aria-label={`Overall length for ${document.original_name}`} type="number" min="2" max="100" step="0.1" value={length} onChange={event => setLength(event.target.value)}/></label><label>Overall width (m)<input aria-label={`Overall width for ${document.original_name}`} type="number" min="2" max="100" step="0.1" value={width} onChange={event => setWidth(event.target.value)}/></label><button className="review-button" onClick={() => void buildModel()} disabled={busy || totalRooms === 0}>{busy ? 'Building 3D model…' : 'Build this floor plan in 3D →'}</button></div>
    <small className="floorplan-note">All processing stays on this computer. ConstructMind combines text recognition with wall and region detection across colour plans, scans, and sketches. Unlabeled boundaries, openings, and missing sizes are estimates; review the draft against its source.</small>
    {error && <div className="error" role="alert">{error}</div>}{message && <div className="success" role="status">{message}</div>}
  </div>;
}
