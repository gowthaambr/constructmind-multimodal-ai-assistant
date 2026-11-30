import { useEffect, useMemo, useState } from 'react';

type ProjectDocument = { id: string; original_name: string; status: string; extraction: Record<string, unknown>; reviewed_data: Record<string, unknown> | null };
type Row = Record<string, unknown>;
type Room = { id: string; name: string };
const API = import.meta.env.VITE_API_URL ?? '';
const clean = (value: unknown) => String(value ?? '').trim();
const numeric = (value: unknown) => Number(clean(value).replace(/[₹,\s]/g, ''));

export default function PlanningImport({ document, projectId, rooms, onImported }: { document: ProjectDocument; projectId: string; rooms: Room[]; onImported: () => void }) {
  const data = document.reviewed_data ?? document.extraction;
  const rows = Array.isArray(data.rows) ? data.rows as Row[] : [];
  const columns = useMemo(() => [...new Set(rows.flatMap(row => Object.keys(row)))], [document]);
  const scheduleLike = columns.some(key => /task|activity|name/i.test(key)) && columns.some(key => /duration.*day|days/i.test(key));
  const procurementLike = columns.some(key => /material|item|description/i.test(key)) && columns.some(key => /quantity.*m2|per.*m2|factor/i.test(key));
  const [kind, setKind] = useState<'schedule' | 'procurement'>(scheduleLike ? 'schedule' : 'procurement');
  const [nameKey, setNameKey] = useState('');
  const [quantityKey, setQuantityKey] = useState('');
  const [ruleKey, setRuleKey] = useState('');
  const [rateKey, setRateKey] = useState('');
  const [leadKey, setLeadKey] = useState('');
  const [roomId, setRoomId] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const guess = (pattern: RegExp) => columns.find(key => pattern.test(key.toLowerCase())) ?? '';
  useEffect(() => {
    setKind(scheduleLike ? 'schedule' : 'procurement');
    setNameKey(guess(scheduleLike ? /task|activity|name/ : /material|item|description/));
    setQuantityKey(guess(scheduleLike ? /duration.*day|days/ : /quantity.*m2|per.*m2|factor/));
    setRuleKey(guess(/width.*day|day.*metre|days.*m/));
    setRateKey(guess(/unit.*rate|rate|price|cost/));
    setLeadKey(guess(/lead.*day|lead.*time/));
  }, [document.id, columns.join('|')]);
  useEffect(() => { if (rooms.length && !rooms.some(room => room.id === roomId)) setRoomId(rooms[0].id); }, [rooms]);
  const validRows = rows.filter(row => clean(row[nameKey]) && clean(row[quantityKey]) !== '' && Number.isFinite(numeric(row[quantityKey])) && (kind === 'schedule' ? numeric(row[quantityKey]) > 0 : numeric(row[quantityKey]) >= 0));
  if (document.status !== 'reviewed' || rows.length === 0 || !((scheduleLike && kind === 'schedule') || (procurementLike && kind === 'procurement'))) return null;

  async function importRows() {
    setError(''); setMessage('');
    if (!roomId || !validRows.length) { setError('Choose a room and map at least one valid row.'); return; }
    const items = validRows.map(row => kind === 'schedule'
      ? { room_id: roomId, name: clean(row[nameKey]).slice(0, 200), duration_days: numeric(row[quantityKey]), width_change_days_per_m: ruleKey && clean(row[ruleKey]) ? numeric(row[ruleKey]) : null, status: 'planned' }
      : { room_id: roomId, description: clean(row[nameKey]).slice(0, 200), unit: 'm2', quantity_per_m2: numeric(row[quantityKey]), unit_rate: rateKey && clean(row[rateKey]) ? numeric(row[rateKey]) : null, lead_time_days: leadKey && clean(row[leadKey]) ? numeric(row[leadKey]) : null });
    try {
      const endpoint = kind === 'schedule' ? 'schedule/tasks/import' : 'procurement/import';
      const response = await fetch(`${API}/api/projects/${projectId}/${endpoint}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items }) });
      const result = await response.json(); if (!response.ok) throw new Error(result.detail ?? 'Could not import the reviewed rows.');
      setMessage(`${result.length} ${kind === 'schedule' ? 'schedule activities' : 'procurement items'} imported.`); onImported();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not import the reviewed rows.'); }
  }
  return <div className="boq-import planning-import"><strong>Import reviewed {kind === 'schedule' ? 'schedule' : 'procurement'} rows</strong><span>{validRows.length} of {rows.length} rows have the required name and numeric value. Imports retain unknown optional rules as unknown.</span><div className="boq-map"><label>Name column<select aria-label="Planning name column" value={nameKey} onChange={event => setNameKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>{kind === 'schedule' ? 'Duration days' : 'Quantity per m²'} column<select aria-label="Planning quantity column" value={quantityKey} onChange={event => setQuantityKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label>{kind === 'schedule' && <label>Days per metre rule<select aria-label="Schedule rule column" value={ruleKey} onChange={event => setRuleKey(event.target.value)}><option value="">Unknown</option>{columns.map(key => <option key={key}>{key}</option>)}</select></label>}{kind === 'procurement' && <><label>Unit rate column<select aria-label="Procurement rate column" value={rateKey} onChange={event => setRateKey(event.target.value)}><option value="">Unknown</option>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>Lead time column<select aria-label="Lead time column" value={leadKey} onChange={event => setLeadKey(event.target.value)}><option value="">Unknown</option>{columns.map(key => <option key={key}>{key}</option>)}</select></label></>}<label>Apply to room<select aria-label="Planning room" value={roomId} onChange={event => setRoomId(event.target.value)}>{rooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}</select></label><button className="review-button" onClick={() => void importRows()} disabled={!validRows.length || !rooms.length}>Import valid rows</button></div>{error && <div className="error">{error}</div>}{message && <div className="success">{message}</div>}</div>;
}
