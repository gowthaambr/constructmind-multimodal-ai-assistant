import { useEffect, useMemo, useState } from 'react';

type ProjectDocument = { id: string; original_name: string; status: string; extraction: Record<string, unknown>; reviewed_data: Record<string, unknown> | null };
type Room = { id: string; name: string };
const API = import.meta.env.VITE_API_URL ?? '';

export default function BoqImport({ document, projectId, rooms, onImported }: { document: ProjectDocument; projectId: string; rooms: Room[]; onImported: () => void }) {
  const source = document.reviewed_data ?? document.extraction;
  const rows = Array.isArray(source.rows) ? source.rows as Record<string, unknown>[] : [];
  const columns = useMemo(() => [...new Set(rows.flatMap(row => Object.keys(row)))], [document]);
  const guess = (pattern: RegExp) => columns.find(key => pattern.test(key.toLowerCase())) ?? columns[0] ?? '';
  const [descriptionKey, setDescriptionKey] = useState(guess(/description|item|work|material|particular/));
  const [rateKey, setRateKey] = useState(guess(/rate|price|cost/));
  const [roomId, setRoomId] = useState(rooms[0]?.id ?? '');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  useEffect(() => { setDescriptionKey(guess(/description|item|work|material|particular/)); setRateKey(guess(/rate|price|cost/)); }, [document.id, columns.join('|')]);
  useEffect(() => { if (rooms.length && !rooms.some(room => room.id === roomId)) setRoomId(rooms[0].id); }, [rooms]);
  const validRows = rows.filter(row => String(row[descriptionKey] ?? '').trim() && Number.isFinite(Number(String(row[rateKey] ?? '').replace(/[₹,\s]/g, ''))) && Number(String(row[rateKey] ?? '').replace(/[₹,\s]/g, '')) >= 0);
  if (document.status !== 'reviewed' || rows.length === 0 || columns.length === 0) return null;

  async function importRows() {
    setError(''); setMessage('');
    if (!roomId || !validRows.length) { setError('Choose a room and map at least one row with a description and numeric rate.'); return; }
    const items = validRows.map(row => ({ room_id: roomId, description: String(row[descriptionKey]).trim().slice(0, 200), unit: 'm2', unit_rate: Number(String(row[rateKey]).replace(/[₹,\s]/g, '')) }));
    try {
      const response = await fetch(`${API}/api/projects/${projectId}/boq/import`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items }) });
      const result = await response.json(); if (!response.ok) throw new Error(result.detail ?? 'Could not import these rows.');
      setMessage(`${result.length} BOQ item${result.length === 1 ? '' : 's'} imported.`); onImported();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not import these rows.'); }
  }
  return <div className="boq-import"><strong>Import reviewed rows into BOQ</strong><span>{validRows.length} of {rows.length} rows have a description and non-negative numeric rate.</span><div className="boq-map"><label>Description column<select aria-label="Description column" value={descriptionKey} onChange={event => setDescriptionKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>Rate column<select aria-label="Rate column" value={rateKey} onChange={event => setRateKey(event.target.value)}>{columns.map(key => <option key={key}>{key}</option>)}</select></label><label>Apply items to<select aria-label="Import room" value={roomId} onChange={event => setRoomId(event.target.value)}>{rooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}</select></label><button className="review-button" onClick={() => void importRows()} disabled={!validRows.length || !rooms.length}>Import valid rows</button></div>{error && <div className="error">{error}</div>}{message && <div className="success">{message}</div>}</div>;
}
