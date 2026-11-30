import { useEffect, useState } from 'react';

type Opening = { id: string; type: 'door' | 'window'; offset_m: number; width_m: number; height_m: number; sill_height_m: number };
type Wall = { id: string; side: 'north' | 'east' | 'south' | 'west'; height_m: number; thickness_m: number; material: string; openings: Opening[] };
type Roof = { type: 'flat' | 'gable'; thickness_m: number; overhang_m: number; pitch_deg: number; material: string };
type Furniture = { id: string; name: string; kind: string; x_m: number; z_m: number; width_m: number; depth_m: number; height_m: number; color: string };
type Room = { id: string; name: string; length_m: number; width_m: number; area_m2?: number; walls: Wall[]; roof: Roof | null; furniture?: Furniture[] };
type Level = { id: string; name: string; elevation_m: number; height_m: number; order: number; rooms: Room[] };
type Model = { schema_version: string; units: string; metadata: Record<string, unknown>; levels: Level[] };
type VerificationCheck = { id: string; status: 'pass' | 'fail' | 'warning' | 'unknown'; message: string };
type Placement = { x_m: number; z_m: number };
type RepairMove = { roomId: string; roomName: string; levelName: string; from: Placement; to: Placement; blockedBy: string[] };
type BoqItem = { id: string; room_id: string; description: string; unit: string; unit_rate: number; quantity: number | null; amount: number | null };
type ScheduleTask = { id: string; room_id: string | null; name: string; duration_days: number; width_change_days_per_m: number | null; status: string };
type ProcurementItem = { id: string; room_id: string | null; description: string; unit: string; quantity_per_m2: number; unit_rate: number | null; lead_time_days: number | null };
type ChangeItem = { id: string; action: string; status: string; room_id: string; before: Room; after: Room; area_delta_m2: number; cost_delta: number | null; model_version_after: number; context_version_after: number };

const API = import.meta.env.VITE_API_URL ?? '';
const tabNames = ['Model', 'BOQ', 'Schedule', 'Procurement', 'History'] as const;
type TabName = typeof tabNames[number];
const floorLabels = ['Ground Floor', 'First Floor', 'Second Floor', 'Third Floor'];
function floorLabel(level: Level, index: number) { return floorLabels[index] ?? level.name; }

function proposeCrossFloorRepair(model: Model, issueId: string): { title: string; moves: RepairMove[]; note: string } {
  const levels = [...model.levels].sort((a, b) => a.order - b.order);
  const rawPlacements = model.metadata.room_placements;
  const placements = rawPlacements && typeof rawPlacements === 'object' ? rawPlacements as Record<string, Placement> : {};
  const isStair = (room: Room) => /stair|landing/i.test(room.name);
  const isBathroom = (room: Room) => /bath|washroom|toilet|\bwc\b/i.test(room.name);
  const center = (room: Room) => {
    const p = placements[room.id];
    return p && Number.isFinite(p.x_m) && Number.isFinite(p.z_m) ? { x_m: p.x_m + room.length_m / 2, z_m: p.z_m + room.width_m / 2 } : null;
  };
  if (issueId === 'cross_floor_perimeter_alignment') {
    const boundsFor = (level: Level) => {
      const entries = level.rooms.map(room => ({ room, position: placements[room.id] })).filter(entry => entry.position && Number.isFinite(entry.position.x_m) && Number.isFinite(entry.position.z_m));
      if (entries.length !== level.rooms.length || !entries.length) return null;
      return {
        minX: Math.min(...entries.map(({ position }) => position.x_m)), minZ: Math.min(...entries.map(({ position }) => position.z_m)),
        maxX: Math.max(...entries.map(({ room, position }) => position.x_m + room.length_m)), maxZ: Math.max(...entries.map(({ room, position }) => position.z_m + room.width_m)),
      };
    };
    const base = levels[0] ? boundsFor(levels[0]) : null;
    if (!base) return { title: 'Fix unavailable', moves: [], note: 'Saved room positions are required on every floor before the floor-plate alignment can be reviewed.' };
    const moves: RepairMove[] = [];
    let worstAfter = 0;
    for (const level of levels.slice(1)) {
      const bounds = boundsFor(level);
      if (!bounds) return { title: 'Fix unavailable', moves: [], note: `Saved room positions are required for ${level.name}.` };
      const dx = ((base.minX + base.maxX) - (bounds.minX + bounds.maxX)) / 2;
      const dz = ((base.minZ + base.maxZ) - (bounds.minZ + bounds.maxZ)) / 2;
      const residual = Math.max(Math.abs((bounds.minX + dx) - base.minX), Math.abs((bounds.minZ + dz) - base.minZ), Math.abs((bounds.maxX + dx) - base.maxX), Math.abs((bounds.maxZ + dz) - base.maxZ));
      worstAfter = Math.max(worstAfter, residual);
      for (const room of level.rooms) {
        const from = placements[room.id];
        moves.push({ roomId: room.id, roomName: room.name, levelName: level.name, from, to: { x_m: from.x_m + dx, z_m: from.z_m + dz }, blockedBy: [] });
      }
    }
    return {
      title: 'Review floor-plate alignment', moves,
      note: worstAfter <= 0.75
        ? `This translates each upper floor as a group to center its estimated footprint on the ground floor. The predicted largest edge shift after moving is ${worstAfter.toFixed(2)} m (0.75 m threshold). Room sizes and relative layout stay unchanged; review the 3D model before applying.`
        : `A group translation would still leave a ${worstAfter.toFixed(2)} m edge shift, above the 0.75 m threshold. The floor footprints have different dimensions; this tool will not resize rooms or distort the plan. Adjust the relevant room dimensions or footprint manually, then recheck.`
    };
  }
  const targetRoom = levels[0]?.rooms.find(issueId === 'cross_floor_stair_continuity' ? isStair : isBathroom);
  const targetCenter = targetRoom ? center(targetRoom) : null;
  if (!targetCenter) return { title: 'Fix unavailable', moves: [], note: 'A reference room with a saved position is required. Add or confirm room locations, then refresh the checks.' };

  const moves: RepairMove[] = [];
  for (const level of levels.slice(1)) {
    const alignedRooms = level.rooms.filter(issueId === 'cross_floor_stair_continuity' ? isStair : isBathroom);
    for (const room of alignedRooms) {
      const current = placements[room.id];
      const currentCenter = center(room);
      if (!current || !currentCenter) continue;
      const to = { x_m: targetCenter.x_m - room.length_m / 2, z_m: targetCenter.z_m - room.width_m / 2 };
      if (Math.hypot(currentCenter.x_m - targetCenter.x_m, currentCenter.z_m - targetCenter.z_m) < 0.05) continue;
      const blockedBy = level.rooms.filter(other => other.id !== room.id).filter(other => {
        const otherPosition = placements[other.id];
        if (!otherPosition) return false;
        const overlapX = Math.min(to.x_m + room.length_m, otherPosition.x_m + other.length_m) - Math.max(to.x_m, otherPosition.x_m);
        const overlapZ = Math.min(to.z_m + room.width_m, otherPosition.z_m + other.width_m) - Math.max(to.z_m, otherPosition.z_m);
        return overlapX > 0.1 && overlapZ > 0.1;
      }).map(other => other.name);
      moves.push({ roomId: room.id, roomName: room.name, levelName: level.name, from: current, to, blockedBy });
    }
  }
  const kind = issueId === 'cross_floor_stair_continuity' ? 'stair and landing' : 'bathroom';
  const blockers = moves.filter(move => move.blockedBy.length).length;
  return {
    title: `Review ${kind} alignment`,
    moves,
    note: blockers ? `${blockers} proposed move(s) would overlap another room. Resolve those conflicts in the floor layout before applying any moves.` : 'This updates room positions only. Inspect doors, walls, and circulation in the 3D model after applying; no dimensions or quantities will change.'
  };
}

export default function ProjectOperations({ projectId, modelVersion, contextVersion, onChanged }: { projectId: string; modelVersion: number; contextVersion: number; onChanged: () => void }) {
  const [tab, setTab] = useState<TabName>('Model');
  const [model, setModel] = useState<Model | null>(null);
  const [selectedLevelId, setSelectedLevelId] = useState('');
  const [boq, setBoq] = useState<BoqItem[]>([]);
  const [schedule, setSchedule] = useState<ScheduleTask[]>([]);
  const [procurement, setProcurement] = useState<ProcurementItem[]>([]);
  const [history, setHistory] = useState<ChangeItem[]>([]);
  const [crossFloorChecks, setCrossFloorChecks] = useState<VerificationCheck[]>([]);
  const [repairPreview, setRepairPreview] = useState<ReturnType<typeof proposeCrossFloorRepair> | null>(null);
  const [repairBusy, setRepairBusy] = useState(false);
  const [roomName, setRoomName] = useState('Bedroom');
  const [roomLevelId, setRoomLevelId] = useState('');
  const [levelName, setLevelName] = useState('Upper Floor');
  const [length, setLength] = useState('4');
  const [width, setWidth] = useState('3');
  const [boqDescription, setBoqDescription] = useState('Floor finish');
  const [boqRate, setBoqRate] = useState('1500');
  const [boqRoom, setBoqRoom] = useState('');
  const [taskName, setTaskName] = useState('Floor installation');
  const [taskDays, setTaskDays] = useState('5');
  const [taskRule, setTaskRule] = useState('');
  const [itemName, setItemName] = useState('Flooring material');
  const [itemFactor, setItemFactor] = useState('1');
  const [itemRate, setItemRate] = useState('1500');
  const [leadTime, setLeadTime] = useState('');
  const [roomRef, setRoomRef] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(false);

  const rooms = Array.isArray(model?.levels) ? model.levels.flatMap(level => level.rooms ?? []) : [];
  const activeLevel = model?.levels.find(level => level.id === selectedLevelId) ?? model?.levels[0];
  async function request(path: string, init?: RequestInit) {
    const response = await fetch(`${API}/api/projects/${projectId}${path}`, init);
    const body = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) throw new Error(body?.detail ?? `Request failed (${response.status}).`);
    return body;
  }

  async function load() {
    setLoading(true); setError('');
    try {
      if (tab === 'Model') {
        const result = await request('/model');
        if (!result || !Array.isArray(result.levels)) throw new Error('This project does not have a valid building model yet.');
        setModel(result);
      }
      if (tab === 'BOQ') setBoq(await request('/boq'));
      if (tab === 'Schedule') setSchedule(await request('/schedule/tasks'));
      if (tab === 'Procurement') setProcurement(await request('/procurement'));
      if (tab === 'History') setHistory(await request('/changes'));
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not load project data.'); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, [projectId, tab]);
  useEffect(() => { if (rooms.length && !rooms.some(room => room.id === boqRoom)) setBoqRoom(rooms[0].id); }, [model]);
  useEffect(() => { if (model?.levels.length && !model.levels.some(level => level.id === roomLevelId)) setRoomLevelId(model.levels[0].id); }, [model]);
  useEffect(() => { if (model?.levels.length && !model.levels.some(level => level.id === selectedLevelId)) setSelectedLevelId(model.levels[0].id); }, [model]);
  useEffect(() => {
    if (!model) { setCrossFloorChecks([]); return; }
    let active = true;
    fetch(`${API}/api/projects/${projectId}/verification`).then(response => response.ok ? response.json() : null)
      .then(result => { if (active) setCrossFloorChecks((result?.checks ?? []).filter((check: VerificationCheck) => check.id.startsWith('cross_floor_'))); })
      .catch(() => { if (active) setCrossFloorChecks([{ id: 'cross_floor_unavailable', status: 'unknown', message: 'Cross-floor checks are unavailable right now. Refresh the model to try again.' }]); });
    return () => { active = false; };
  }, [model, projectId]);

  function reviewFix(issueId: string) {
    if (!model) return;
    setRepairPreview(proposeCrossFloorRepair(model, issueId));
  }

  async function applyReviewedFix() {
    if (!model || !repairPreview?.moves.length || repairPreview.moves.some(move => move.blockedBy.length) || (repairPreview.title.includes('floor-plate') && !repairPreview.note.includes('predicted largest edge shift after moving'))) return;
    setRepairBusy(true); setError('');
    const next = structuredClone(model);
    const stored = next.metadata.room_placements;
    const placements = stored && typeof stored === 'object' ? { ...(stored as Record<string, Placement>) } : {};
    repairPreview.moves.forEach(move => { placements[move.roomId] = move.to; });
    next.metadata = { ...next.metadata, room_placements: placements };
    try {
      setModel(await request('/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) }));
      setNotice('Reviewed position changes applied. The checks have been recalculated; review any remaining warnings below.');
      setRepairPreview(null); onChanged();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not apply the alignment fixes.'); }
    finally { setRepairBusy(false); }
  }

  async function addRoom(event: React.FormEvent) {
    event.preventDefault(); if (!model) return;
    const cleanName = roomName.trim(); if (!cleanName || Number(length) <= 0 || Number(width) <= 0) return;
    const id = `${cleanName.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${Date.now().toString(36)}`;
    const next = structuredClone(model);
    if (!next.levels.length) next.levels.push({ id: 'ground-floor', name: 'Ground Floor', elevation_m: 0, height_m: 3, order: 0, rooms: [] });
    const destination = next.levels.find(level => level.id === roomLevelId) ?? next.levels[0];
    destination.rooms.push({ id, name: cleanName, length_m: Number(length), width_m: Number(width), walls: [], roof: null, furniture: [] });
    try { setModel(await request('/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) })); setNotice(`${cleanName} added to the model.`); setRoomName(''); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not add the room.'); }
  }

  async function addLevel(event: React.FormEvent) {
    event.preventDefault(); if (!model || !levelName.trim()) return;
    const next = structuredClone(model); const last = next.levels[next.levels.length - 1];
    const id = `${levelName.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${Date.now().toString(36)}`;
    next.levels.push({ id, name: levelName.trim(), elevation_m: last ? last.elevation_m + last.height_m : 0, height_m: 3, order: next.levels.length, rooms: [] });
    try { setModel(await request('/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) })); setRoomLevelId(id); setSelectedLevelId(id); setLevelName(''); setNotice('Building level added.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not add the level.'); }
  }

  async function updateRoom(roomId: string, field: 'length_m' | 'width_m', value: number) {
    if (!model || value <= 0) return;
    const next = structuredClone(model); const room = next.levels.flatMap(level => level.rooms).find(item => item.id === roomId);
    if (!room) return; room[field] = value;
    try { setModel(await request('/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) })); setNotice('Building model saved.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not save the model.'); }
  }

  async function removeRoom(roomId: string) {
    if (!model || !window.confirm('Remove this room from the building model?')) return;
    const next = structuredClone(model); next.levels.forEach(level => { level.rooms = level.rooms.filter(room => room.id !== roomId); });
    try { setModel(await request('/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) })); setNotice('Room removed.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not remove the room.'); }
  }

  async function saveRoomStructure(roomId: string, edit: (room: Room, levelHeight: number) => void, message: string) {
    if (!model) return;
    const next = structuredClone(model);
    const level = next.levels.find(item => item.rooms.some(room => room.id === roomId));
    const room = level?.rooms.find(item => item.id === roomId);
    if (!room || !level) return;
    room.walls ??= []; edit(room, level.height_m);
    try { setModel(await request('/model', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(next) })); setNotice(message); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not save walls or roof.'); }
  }

  async function addPerimeterWalls(room: Room) {
    const sides = ['north', 'east', 'south', 'west'] as const;
    await saveRoomStructure(room.id, (target, levelHeight) => {
      target.walls.forEach(wall => { wall.openings ??= []; });
      for (const side of sides) if (!target.walls.some(wall => wall.side === side)) target.walls.push({ id: `${target.id}-${side}-${Date.now().toString(36)}`, side, height_m: levelHeight, thickness_m: 0.15, material: 'Masonry', openings: [] });
    }, 'Perimeter walls added.');
  }

  async function updateWall(room: Room, side: Wall['side'], values: Partial<Wall>) {
    await saveRoomStructure(room.id, target => { const wall = target.walls.find(item => item.side === side); if (wall) Object.assign(wall, values); }, 'Wall saved.');
  }

  async function removeWall(room: Room, side: Wall['side']) {
    await saveRoomStructure(room.id, target => { target.walls = target.walls.filter(wall => wall.side !== side); }, `${side[0].toUpperCase()}${side.slice(1)} wall removed.`);
  }

  async function setRoof(room: Room, type: Roof['type'] | '') {
    await saveRoomStructure(room.id, target => { target.roof = type ? { ...(target.roof ?? { thickness_m: 0.15, overhang_m: 0.3, pitch_deg: 25, material: 'Concrete' }), type } : null; }, type ? `${type === 'flat' ? 'Flat' : 'Gable'} roof saved.` : 'Roof removed.');
  }

  async function updateRoof(room: Room, values: Partial<Roof>) {
    await saveRoomStructure(room.id, target => { if (target.roof) Object.assign(target.roof, values); }, 'Roof saved.');
  }

  async function addOpening(room: Room, wall: Wall, type: Opening['type']) {
    const sideLength = wall.side === 'north' || wall.side === 'south' ? room.length_m : room.width_m;
    const width = Math.min(type === 'door' ? 0.9 : 1.2, sideLength * 0.7);
    const sill = type === 'window' ? Math.min(0.9, Math.max(0, wall.height_m - 0.2)) : 0;
    const height = Math.min(type === 'door' ? 2 : 1.2, wall.height_m - sill);
    if (width <= 0.1 || height <= 0.1) { setError('This wall is too small for the default opening. Increase its size first.'); return; }
    const opening: Opening = { id: `${wall.id}-${type}-${Date.now().toString(36)}`, type, offset_m: (sideLength - width) / 2, width_m: width, height_m: height, sill_height_m: sill };
    await saveRoomStructure(room.id, target => { const targetWall = target.walls.find(item => item.id === wall.id); if (targetWall) { targetWall.openings ??= []; targetWall.openings.push(opening); } }, `${type === 'door' ? 'Door' : 'Window'} opening added to ${wall.side} wall.`);
  }

  async function updateOpening(room: Room, wall: Wall, opening: Opening, values: Partial<Opening>) {
    await saveRoomStructure(room.id, target => { const targetOpening = target.walls.find(item => item.id === wall.id)?.openings.find(item => item.id === opening.id); if (targetOpening) Object.assign(targetOpening, values); }, 'Opening saved.');
  }

  async function removeOpening(room: Room, wall: Wall, opening: Opening) {
    await saveRoomStructure(room.id, target => { const targetWall = target.walls.find(item => item.id === wall.id); if (targetWall) targetWall.openings = targetWall.openings.filter(item => item.id !== opening.id); }, `${opening.type === 'door' ? 'Door' : 'Window'} opening removed.`);
  }

  async function addBoq(event: React.FormEvent) {
    event.preventDefault();
    try { await request('/boq', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ room_id: boqRoom, description: boqDescription, unit: 'm2', unit_rate: Number(boqRate) }) }); setBoq(await request('/boq')); setNotice('BOQ item added.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not add the BOQ item.'); }
  }
  async function saveBoqRate(item: BoqItem, value: number) {
    try { await request(`/boq/${item.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ unit_rate: value }) }); setBoq(await request('/boq')); setNotice('Rate saved.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not save the rate.'); }
  }
  async function deleteBoq(item: BoqItem) {
    if (!window.confirm(`Remove “${item.description}” from the BOQ?`)) return;
    try { await request(`/boq/${item.id}`, { method: 'DELETE' }); setBoq(await request('/boq')); setNotice('BOQ item removed.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not remove the BOQ item.'); }
  }
  async function addTask(event: React.FormEvent) {
    event.preventDefault();
    try { await request('/schedule/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ room_id: roomRef || null, name: taskName.trim(), duration_days: Number(taskDays), width_change_days_per_m: taskRule === '' ? null : Number(taskRule), status: 'planned' }) }); setSchedule(await request('/schedule/tasks')); setNotice('Schedule task added.'); setTaskName(''); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not add the schedule task.'); }
  }
  async function updateTask(task: ScheduleTask, patch: Partial<ScheduleTask>) {
    try { await request(`/schedule/tasks/${task.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) }); setSchedule(await request('/schedule/tasks')); setNotice('Schedule activity updated.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not update the schedule activity.'); }
  }
  async function deleteTask(task: ScheduleTask) {
    if (!window.confirm(`Remove schedule activity “${task.name}”?`)) return;
    try { await request(`/schedule/tasks/${task.id}`, { method: 'DELETE' }); setSchedule(await request('/schedule/tasks')); setNotice('Schedule activity removed.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not remove the schedule activity.'); }
  }
  async function addItem(event: React.FormEvent) {
    event.preventDefault();
    try { await request('/procurement', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ room_id: roomRef || null, description: itemName.trim(), unit: 'm2', quantity_per_m2: Number(itemFactor), unit_rate: itemRate === '' ? null : Number(itemRate), lead_time_days: leadTime === '' ? null : Number(leadTime) }) }); setProcurement(await request('/procurement')); setNotice('Procurement item added.'); setItemName(''); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not add the procurement item.'); }
  }
  async function updateItem(item: ProcurementItem, patch: Partial<ProcurementItem>) {
    try { await request(`/procurement/${item.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) }); setProcurement(await request('/procurement')); setNotice('Procurement input updated.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not update the procurement input.'); }
  }
  async function deleteItem(item: ProcurementItem) {
    if (!window.confirm(`Remove procurement input “${item.description}”?`)) return;
    try { await request(`/procurement/${item.id}`, { method: 'DELETE' }); setProcurement(await request('/procurement')); setNotice('Procurement input removed.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not remove the procurement input.'); }
  }
  async function undo(change: ChangeItem) {
    try { await request(`/changes/${change.id}/undo`, { method: 'POST' }); setHistory(await request('/changes')); setNotice('Change undone.'); onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : 'This change could not be undone.'); }
  }

  return <section className="operations-card">
    <div className="documents-heading"><div><div className="eyebrow">PROJECT CONTROLS</div><h2>Model, quantities &amp; planning</h2><p className="muted">Edit source data and review saved project activity.</p></div><button className="quiet" onClick={() => void load()} disabled={loading}>↻ Refresh</button></div>
    <div className="operation-tabs" role="tablist">{tabNames.map(name => <button key={name} role="tab" aria-selected={tab === name} className={tab === name ? 'active' : ''} onClick={() => setTab(name)}>{name}</button>)}</div>
    {error && <div className="error" role="alert">{error}</div>}{notice && <div className="success" role="status">{notice}</div>}{loading && <p className="muted">Loading {tab.toLowerCase()}…</p>}
    {!loading && tab === 'Model' && model && <div className="operation-content"><section className="cross-floor-panel" aria-label="Cross-floor consistency checks"><div className="cross-floor-heading"><div><strong>Cross-floor consistency</strong><small>Planning checks based on saved room locations</small></div><span>{crossFloorChecks.some(check => check.status === 'warning') ? 'REVIEW' : 'MODEL CHECKS'}</span></div><div className="cross-floor-list">{crossFloorChecks.map(check => <div className={`cross-floor-check ${check.status}`} key={check.id}><span aria-hidden="true">{check.status === 'pass' ? '✓' : check.status === 'warning' ? '!' : 'i'}</span><div className="cross-floor-check-copy"><p>{check.message}</p>{check.status === 'warning' && ['cross_floor_stair_continuity', 'cross_floor_bathroom_stack'].includes(check.id) && <button className="text-button cross-floor-fix-button" onClick={() => reviewFix(check.id)}>Review fix</button>}{check.status === 'warning' && check.id === 'cross_floor_perimeter_alignment' && <button className="text-button cross-floor-fix-button" onClick={() => reviewFix(check.id)}>Review fix</button>}</div></div>)}</div>{repairPreview && <div className="cross-floor-repair-preview"><div className="cross-floor-heading"><strong>{repairPreview.title}</strong><button className="text-button" onClick={() => setRepairPreview(null)}>Close</button></div>{repairPreview.moves.length ? <ul>{repairPreview.moves.map(move => <li key={move.roomId}><strong>{move.roomName} · {move.levelName}:</strong> move {move.from.x_m.toFixed(2)}, {move.from.z_m.toFixed(2)} m → {move.to.x_m.toFixed(2)}, {move.to.z_m.toFixed(2)} m{move.blockedBy.length > 0 && <span className="repair-blocked"> · overlaps {move.blockedBy.join(', ')}</span>}</li>)}</ul> : <p>{repairPreview.note}</p>}<small>{repairPreview.note}</small>{repairPreview.moves.length > 0 && <button className="review-button" onClick={() => void applyReviewedFix()} disabled={repairBusy || repairPreview.moves.some(move => move.blockedBy.length) || (repairPreview.title.includes('floor-plate') && !repairPreview.note.includes('predicted largest edge shift after moving'))}>{repairBusy ? 'Applying…' : 'Apply reviewed position fixes'}</button>}</div>}<small className="cross-floor-note">These are geometric planning checks only. Confirm actual stair flights, wall construction, and plumbing locations; this is not a structural or code review.</small></section><div className="model-floor-select"><label>Show floor<select aria-label="Model floor" value={activeLevel?.id ?? model.levels[0]?.id ?? ""} onChange={event => setSelectedLevelId(event.target.value)}>{model.levels.map((level, index) => <option key={level.id} value={level.id}>{floorLabel(level, index)}</option>)}</select></label></div><div className="model-levels">{activeLevel && <div className="level-editor" key={activeLevel.id}><h3>{floorLabel(activeLevel, model.levels.findIndex(level => level.id === activeLevel.id))} <small>Elevation {activeLevel.elevation_m} m · height {activeLevel.height_m} m</small></h3>{activeLevel.rooms.map(room => <div className="model-room-editor" key={room.id}><div className="model-room-row"><strong>{room.name}</strong><label>Length <input aria-label={`${room.name} length`} type="number" min="0.1" step="0.1" defaultValue={room.length_m} onBlur={event => { if (Number(event.target.value) !== room.length_m) void updateRoom(room.id, 'length_m', Number(event.target.value)); }}/></label><label>Width <input aria-label={`${room.name} width`} type="number" min="0.1" step="0.1" defaultValue={room.width_m} onBlur={event => { if (Number(event.target.value) !== room.width_m) void updateRoom(room.id, 'width_m', Number(event.target.value)); }}/></label><span>{(room.length_m * room.width_m).toFixed(1)} m²</span><button className="text-button" onClick={() => void removeRoom(room.id)}>Remove room</button></div><div className="structure-editor"><strong>Walls &amp; roof</strong>{(room.walls ?? []).length === 0 ? <button className="quiet" onClick={() => void addPerimeterWalls(room)}>＋ Add four perimeter walls</button> : <><div className="wall-editor-list">{(room.walls ?? []).map(wall => <div className="wall-card" key={wall.id}><div className="wall-editor-row"><b>{wall.side[0].toUpperCase() + wall.side.slice(1)} wall</b><label>Height (m)<input aria-label={`${room.name} ${wall.side} wall height`} type="number" min="0.1" step="0.1" defaultValue={wall.height_m} onBlur={event => { const value = Number(event.target.value); if (value > 0 && value !== wall.height_m) void updateWall(room, wall.side, { height_m: value }); }}/></label><label>Thickness (m)<input aria-label={`${room.name} ${wall.side} wall thickness`} type="number" min="0.04" step="0.01" defaultValue={wall.thickness_m} onBlur={event => { const value = Number(event.target.value); if (value > 0.03 && value !== wall.thickness_m) void updateWall(room, wall.side, { thickness_m: value }); }}/></label><button className="text-button" onClick={() => void removeWall(room, wall.side)}>Remove wall</button></div><div className="opening-controls">{(wall.openings ?? []).map(opening => <div className="opening-row" key={opening.id}><b>{opening.type === 'door' ? 'Door' : 'Window'}</b><label>Width (m)<input aria-label={`${room.name} ${wall.side} ${opening.type} width`} type="number" min="0.11" step="0.05" defaultValue={opening.width_m} onBlur={event => { const value = Number(event.target.value); if (value > 0.1 && value !== opening.width_m) void updateOpening(room, wall, opening, { width_m: value }); }}/></label><label>Height (m)<input aria-label={`${room.name} ${wall.side} ${opening.type} height`} type="number" min="0.11" step="0.05" defaultValue={opening.height_m} onBlur={event => { const value = Number(event.target.value); if (value > 0.1 && value !== opening.height_m) void updateOpening(room, wall, opening, { height_m: value }); }}/></label><label>Position from end (m)<input aria-label={`${room.name} ${wall.side} ${opening.type} position`} type="number" min="0" step="0.05" defaultValue={opening.offset_m} onBlur={event => { const value = Number(event.target.value); if (value >= 0 && value !== opening.offset_m) void updateOpening(room, wall, opening, { offset_m: value }); }}/></label>{opening.type === 'window' && <label>Sill height (m)<input aria-label={`${room.name} ${wall.side} window sill`} type="number" min="0" step="0.05" defaultValue={opening.sill_height_m} onBlur={event => { const value = Number(event.target.value); if (value >= 0 && value !== opening.sill_height_m) void updateOpening(room, wall, opening, { sill_height_m: value }); }}/></label>}<button className="text-button" onClick={() => void removeOpening(room, wall, opening)}>Remove</button></div>)}<div className="opening-actions"><button className="quiet" onClick={() => void addOpening(room, wall, 'door')}>＋ Add door</button><button className="quiet" onClick={() => void addOpening(room, wall, 'window')}>＋ Add window</button></div></div></div>)}</div>{(room.walls ?? []).length < 4 && <button className="quiet" onClick={() => void addPerimeterWalls(room)}>＋ Add missing perimeter walls</button>}</>}<div className="roof-editor-row"><label>Roof<select aria-label={`${room.name} roof type`} value={room.roof?.type ?? ''} onChange={event => void setRoof(room, event.target.value as Roof['type'] | '')}><option value="">No roof</option><option value="flat">Flat roof</option><option value="gable">Gable roof</option></select></label>{room.roof && <><label>Overhang (m)<input aria-label={`${room.name} roof overhang`} type="number" min="0" step="0.05" defaultValue={room.roof.overhang_m} onBlur={event => { const value = Number(event.target.value); if (value >= 0 && value !== room.roof?.overhang_m) void updateRoof(room, { overhang_m: value }); }}/></label>{room.roof.type === 'gable' && <label>Pitch (degrees)<input aria-label={`${room.name} roof pitch`} type="number" min="5" max="60" step="1" defaultValue={room.roof.pitch_deg} onBlur={event => { const value = Number(event.target.value); if (value >= 5 && value <= 60 && value !== room.roof?.pitch_deg) void updateRoof(room, { pitch_deg: value }); }}/></label>}</>}</div></div></div>)}</div>}</div><form className="operation-form" onSubmit={addLevel}><strong>Add a building level</strong><input aria-label="Level name" placeholder="Level name" value={levelName} onChange={event => setLevelName(event.target.value)} required/><button className="quiet">Add level</button></form><form className="operation-form" onSubmit={addRoom}><strong>Add a rectangular room</strong><input aria-label="Room name" placeholder="Room name" value={roomName} onChange={event => setRoomName(event.target.value)} required/><select aria-label="Room level" value={roomLevelId} onChange={event => setRoomLevelId(event.target.value)}>{model.levels.map(level => <option key={level.id} value={level.id}>{level.name}</option>)}</select><label>Length (m)<input aria-label="Room length" type="number" min="0.1" step="0.1" value={length} onChange={event => setLength(event.target.value)} required/></label><label>Width (m)<input aria-label="Room width" type="number" min="0.1" step="0.1" value={width} onChange={event => setWidth(event.target.value)} required/></label><button className="review-button">Add room</button></form></div>}
    {!loading && tab === 'BOQ' && <div className="operation-content"><form className="operation-form" onSubmit={addBoq}><strong>Add a measured item</strong><input aria-label="BOQ description" value={boqDescription} onChange={event => setBoqDescription(event.target.value)} required/><select aria-label="BOQ room" value={boqRoom} onChange={event => setBoqRoom(event.target.value)}>{rooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}</select><label>Rate per m²<input aria-label="BOQ rate" type="number" min="0" step="0.01" value={boqRate} onChange={event => setBoqRate(event.target.value)} required/></label><button className="review-button" disabled={!rooms.length}>Add BOQ item</button></form><div className="operation-list">{boq.map(item => <div className="operation-row" key={item.id}><div><strong>{item.description}</strong><small>{rooms.find(room => room.id === item.room_id)?.name ?? 'Room removed'} · {item.quantity?.toFixed(2) ?? '—'} {item.unit}</small></div><label>₹ / {item.unit}<input type="number" min="0" step="0.01" defaultValue={item.unit_rate} onBlur={event => { if (Number(event.target.value) !== item.unit_rate) void saveBoqRate(item, Number(event.target.value)); }}/></label><strong>{item.amount == null ? 'Rate or quantity unknown' : `₹${item.amount.toLocaleString('en-IN')}`}</strong><button className="text-button" onClick={() => void deleteBoq(item)}>Remove</button></div>)}{!boq.length && <p className="muted">No BOQ items yet.</p>}</div></div>}
    {!loading && tab === 'Schedule' && <div className="operation-content"><form className="operation-form" onSubmit={addTask}><strong>Add a schedule activity</strong><input aria-label="Task name" placeholder="Activity name" value={taskName} onChange={event => setTaskName(event.target.value)} required/><label>Duration (days)<input aria-label="Task duration" type="number" min="0.1" step="0.5" value={taskDays} onChange={event => setTaskDays(event.target.value)} required/></label><label>Extra days per metre of width change<input aria-label="Width duration rule" type="number" min="0" step="0.25" placeholder="Leave blank if unknown" value={taskRule} onChange={event => setTaskRule(event.target.value)}/></label><select aria-label="Schedule room" value={roomRef} onChange={event => setRoomRef(event.target.value)}><option value="">Whole project</option>{rooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}</select><button className="review-button">Add activity</button></form><div className="operation-list">{schedule.map(task => <div className="operation-row" key={task.id}><div><strong>{task.name}</strong><small>{task.room_id ? rooms.find(room => room.id === task.room_id)?.name : 'Whole project'}</small></div><label>Days<input type="number" min="0.1" step="0.5" aria-label={`${task.name} duration`} defaultValue={task.duration_days} onBlur={event => { if (Number(event.target.value) !== task.duration_days) void updateTask(task, { duration_days: Number(event.target.value) }); }}/></label><label>Width rule<input type="number" min="0" step="0.25" aria-label={`${task.name} width rule`} defaultValue={task.width_change_days_per_m ?? ''} placeholder="Unknown" onBlur={event => { const value = event.target.value === '' ? null : Number(event.target.value); if (value !== task.width_change_days_per_m) void updateTask(task, { width_change_days_per_m: value }); }}/></label><select aria-label={`${task.name} status`} value={task.status} onChange={event => void updateTask(task, { status: event.target.value })}><option value="planned">Planned</option><option value="in_progress">In progress</option><option value="complete">Complete</option></select><button className="text-button" onClick={() => void deleteTask(task)}>Remove</button></div>)}{!schedule.length && <p className="muted">No schedule activities added. Impacts remain unknown until supported rules are provided.</p>}</div></div>}
    {!loading && tab === 'Procurement' && <div className="operation-content"><form className="operation-form" onSubmit={addItem}><strong>Add a procurement input</strong><input aria-label="Procurement item" placeholder="Material or item" value={itemName} onChange={event => setItemName(event.target.value)} required/><label>Quantity per m²<input aria-label="Quantity factor" type="number" min="0" step="0.01" value={itemFactor} onChange={event => setItemFactor(event.target.value)} required/></label><label>Unit rate (₹)<input aria-label="Procurement rate" type="number" min="0" step="0.01" placeholder="Unknown" value={itemRate} onChange={event => setItemRate(event.target.value)}/></label><label>Lead time (days)<input aria-label="Lead time" type="number" min="0" step="1" placeholder="Unknown" value={leadTime} onChange={event => setLeadTime(event.target.value)}/></label><select aria-label="Procurement room" value={roomRef} onChange={event => setRoomRef(event.target.value)}><option value="">Whole project</option>{rooms.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}</select><button className="review-button">Add item</button></form><div className="operation-list">{procurement.map(item => <div className="operation-row" key={item.id}><div><strong>{item.description}</strong><small>{item.room_id ? rooms.find(room => room.id === item.room_id)?.name : 'Whole project'}</small></div><label>Qty / m²<input type="number" min="0" step="0.01" aria-label={`${item.description} quantity factor`} defaultValue={item.quantity_per_m2} onBlur={event => { if (Number(event.target.value) !== item.quantity_per_m2) void updateItem(item, { quantity_per_m2: Number(event.target.value) }); }}/></label><label>Rate<input type="number" min="0" step="0.01" aria-label={`${item.description} unit rate`} defaultValue={item.unit_rate ?? ''} placeholder="Unknown" onBlur={event => { const value = event.target.value === '' ? null : Number(event.target.value); if (value !== item.unit_rate) void updateItem(item, { unit_rate: value }); }}/></label><label>Lead days<input type="number" min="0" step="1" aria-label={`${item.description} lead time`} defaultValue={item.lead_time_days ?? ''} placeholder="Unknown" onBlur={event => { const value = event.target.value === '' ? null : Number(event.target.value); if (value !== item.lead_time_days) void updateItem(item, { lead_time_days: value }); }}/></label><button className="text-button" onClick={() => void deleteItem(item)}>Remove</button></div>)}{!procurement.length && <p className="muted">No procurement inputs added.</p>}</div></div>}
    {!loading && tab === 'History' && <div className="operation-list">{history.map(change => { const undoable = change.status === 'applied' && change.action === 'change' && change.model_version_after === modelVersion && change.context_version_after === contextVersion; return <div className="operation-row" key={change.id}><div><strong>{change.action === 'undo' ? 'Undo' : 'Room width change'} · {change.before?.name}</strong><small>{change.before?.width_m} → {change.after?.width_m} m · {change.area_delta_m2 >= 0 ? '+' : ''}{change.area_delta_m2} m²</small></div><span className={`doc-status ${change.status === 'applied' ? 'reviewed' : ''}`}>{change.status}</span>{undoable && <button className="text-button" onClick={() => void undo(change)}>Undo change</button>}</div>; })}{!history.length && <p className="muted">No changes recorded yet.</p>}</div>}
  </section>;
}
