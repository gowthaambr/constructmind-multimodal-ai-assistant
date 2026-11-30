import { useEffect, useMemo, useState } from 'react';

type ProjectDocument = { id: string; original_name: string; status: string; extraction: Record<string, unknown>; reviewed_data: Record<string, unknown> | null };
type RoomRow = Record<string, unknown>;
type Model = { schema_version: string; units: string; metadata: Record<string, unknown>; levels: { id: string; name: string; elevation_m: number; height_m: number; order: number; rooms: { id: string; name: string; length_m: number; width_m: number }[] }[] };
const API = import.meta.env.VITE_API_URL ?? '';
const numberValue = (value: unknown) => Number(String(value ?? '').replace(/[\s,]/g, ''));

export default function RoomImport({ document, projectId, onImported }: { document: ProjectDocument; projectId: string; onImported: () => void }) {
  const source = document.reviewed_data ?? document.extraction;
  const rows = Array.isArray(source.rows) ? source.rows as RoomRow[] : [];
  const columns = useMemo(() => [...new Set(rows.flatMap(row => Object.keys(row)))], [document]);
  const guess = (pattern: RegExp, fallback: string) => columns.find(key => pattern.test(key.toLowerCase())) ?? fallback;
  const [nameKey, setNameKey] = useState(guess(/room|space|name/, columns[0] ?? ''));
  const [lengthKey, setLengthKey] = useState(guess(/length|long|x.?dim/, columns[1] ?? ''));
  const [widthKey, setWidthKey] = useState(guess(/width|breadth|short|y.?dim/, columns[2] ?? ''));
  const [model, setModel] = useState<Model | null>(null);
  const [levelId, setLevelId] = useState('');
  const [scale, setScale] = useState('1');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => { setNameKey(guess(/room|space|name/, columns[0] ?? '')); setLengthKey(guess(/length|long|x.?dim/, columns[1] ?? '')); setWidthKey(guess(/width|breadth|short|y.?dim/, columns[2] ?? '')); }, [document.id, columns.join('|')]);
  useEffect(() => {
    if (document.status !== 'reviewed' || !columns.length) return;
    void fetch(`${API}/api/projects/${projectId}/model`).then(response => response.json()).then((result: Model) => {
      if (Array.isArray(result.levels)) { setModel(result); if (result.levels.length && !result.levels.some(level => level.id === levelId)) setLevelId(result.levels[0].id); }
    }).catch(() => setError('Could not load the building model for room import.'));
  }, [document.id, document.status, projectId, columns.length]);

  const validRows = rows.filter(row => String(row[nameKey] ?? '').trim() && numberValue(row[lengthKey]) > 0 && numberValue(row[widthKey]) > 0);
  if (document.status !== 'reviewed' || rows.length === 0 || columns.length < 3) return null;
  async function importRooms() {
    setError(''); setMessage('');
    const metresPerUnit = Number(scale);
    if (!model || !levelId || !Number.isFinite(metresPerUnit) || metresPerUnit <= 0 || !validRows.length) { setError('Choose a level, enter a positive scale, and map valid room rows.'); return; }
    const next = structuredClone(model); const level = next.levels.find(item => item.id === levelId);
    if (!level) { setError('The selected level no longer exists. Refresh the model and try again.'); return; }
    const key = globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    const imported = validRows.map((row, index) => ({ id: `import-${key}-${index}`, name: String(row[nameKey]).trim().slice(0, 120), length_m: numberValue(row[lengthKey]) * metresPerUnit, width_m: numberValue(row[widthKey]) * metresPerUnit }));
    level.rooms.push(...imported);
    try {
      const response = await fetch(`${API}/api/projects/${projectId}/model`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) });
      const result = await response.json(); if (!response.ok) throw new Error(result.detail ?? 'Could not import these rooms.');
      setModel(result); setMessage(`${imported.length} room${imported.length === 1 ? '' : 's'} imported at ${metresPerUnit} m per source unit.`); onImported();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not import these rooms.'); }
  }
  return <div className="boq-import room-import"><strong>Import reviewed room dimensions</strong><span>Map rectangular room rows. This uses the scale you supply; it does not infer geometry from a drawing.</span><div className="boq-map"><label>Room name column<select aria-label="Room name column" value={nameKey} onChange={event => setNameKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>Length column<select aria-label="Room length column" value={lengthKey} onChange={event => setLengthKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>Width column<select aria-label="Room width column" value={widthKey} onChange={event => setWidthKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>Scale (metres per source unit)<input aria-label="Room import scale" type="number" min="0.000001" step="any" value={scale} onChange={event => setScale(event.target.value)}/></label><label>Building level<select aria-label="Room import level" value={levelId} onChange={event => setLevelId(event.target.value)}>{model?.levels.map(level => <option key={level.id} value={level.id}>{level.name}</option>)}</select></label><button className="review-button" onClick={() => void importRooms()} disabled={!model || !validRows.length}>Import valid rooms</button></div><small>{validRows.length} of {rows.length} rows have a name and positive dimensions.</small>{error && <div className="error">{error}</div>}{message && <div className="success">{message}</div>}</div>;
}
