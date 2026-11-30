import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import ProjectOperations from './ProjectOperations';
import ProjectLibrary from './ProjectLibrary';
import BoqImport from './BoqImport';
import RoomImport from './RoomImport';
import PlanningImport from './PlanningImport';
import FloorPlanImport from './FloorPlanImport';
import ResultsMatrix from './ResultsMatrix';
const RoomViewer = lazy(() => import('./RoomViewer'));

type Room = { id: string; name: string; length_m: number; width_m: number; area_m2: number; level_name?: string; elevation_m?: number; level_order?: number; walls?: { id: string; side: 'north' | 'east' | 'south' | 'west'; height_m: number; thickness_m: number; material: string; openings?: { id: string; type: 'door' | 'window'; offset_m: number; width_m: number; height_m: number; sill_height_m: number }[] }[]; roof?: { type: 'flat' | 'gable'; thickness_m: number; overhang_m: number; pitch_deg: number; material: string } | null };
type Change = {
  id: string;
  status: string;
  action: string;
  before: Room;
  area_delta_m2: number;
  cost_delta: number | null;
  after: Room & { schedule_impacts?: { task_id: string; name: string; impact: string; duration_delta_days: number | null }[]; procurement_impacts?: { item_id: string; description: string; quantity_delta: number; cost_delta: number | null; lead_time_days: number | null }[] };
};
type ImpactReport = { id: string; generated_at: string; verification: { status: string; checks: { id: string; status: string; message: string }[]; unknowns: string[] }; rooms: { id: string; name: string; area_m2: number }[]; change: { area_delta_m2: number; cost_delta: number | null } | null; evidence: { type: string; id: string }[] };
type ImpactReportSummary = { id: string; generated_at: string; model_version: number; context_version: number };
type ConversationTurn = { id: string; request_text: string; assistant_text: string; interpretation: Interpretation };
type ProjectDocument = { id: string; original_name: string; status: string; extraction: Record<string, unknown>; reviewed_data: Record<string, unknown> | null };
type Interpretation = { room_id: string | null; width_m: number | null; confidence: string; source: string; ambiguities: string[]; preview: { room_name: string; area_delta_m2: number; cost_delta: number | null } | null };
type SpeechResult = { isFinal: boolean; 0: { transcript: string } };
type SpeechRecognitionLike = {
  processLocally?: boolean; lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((event: { results: ArrayLike<SpeechResult> }) => void) | null;
  onstart: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null; onend: (() => void) | null;
  start: () => void; stop: () => void;
};
type SpeechRecognitionConstructor = {
  new(): SpeechRecognitionLike;
  available?: (options: { langs: string[]; processLocally: boolean }) => Promise<string>;
  install?: (options: { langs: string[]; processLocally: boolean }) => Promise<boolean>;
};
type Project = {
  id: string;
  name: string;
  location?: string | null;
  currency?: string;
  budget?: number | null;
  context_version?: number;
  room: Room;
  model: { version: number; metadata?: Record<string, unknown>; levels?: { elevation_m?: number; order?: number; rooms: Room[] }[] };
  boq: { id: string; room_id: string; unit_rate: number; amount: number }[];
};
// In local development, use the Vite proxy so browser requests stay same-origin.
// This avoids localhost/127.0.0.1 CORS and IPv4/IPv6 mismatches on macOS.
const API = import.meta.env.VITE_API_URL ?? '';
type DesignPalette = 'natural' | 'sand' | 'ocean' | 'slate' | 'terracotta' | 'forest' | 'ivory' | 'midnight';
type BuildingShape = 'rectangular' | 'square' | 'circular';
function readPreference(key: string): string | null {
  try { return typeof localStorage?.getItem === 'function' ? localStorage.getItem(key) : null; } catch { return null; }
}
function savePreference(key: string, value: string) {
  try { if (typeof localStorage?.setItem === 'function') localStorage.setItem(key, value); } catch { /* Keep the current selection for this page session. */ }
}

export default function App() {
  const [project, setProject] = useState<Project | null>(null);
  const [modelRooms, setModelRooms] = useState<Room[]>([]);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [conversation, setConversation] = useState<ConversationTurn[]>([]);
  const [report, setReport] = useState<ImpactReport | null>(null);
  const [reportHistory, setReportHistory] = useState<ImpactReportSummary[]>([]);
  const [documentEdits, setDocumentEdits] = useState<Record<string, string>>({});
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadStatus, setUploadStatus] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [width, setWidth] = useState(4);
  const [requestText, setRequestText] = useState('');
  const [interpretation, setInterpretation] = useState<Interpretation | null>(null);
  const [preview, setPreview] = useState<Change | null>(null);
  const [lastChange, setLastChange] = useState<Change | null>(null);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [selectedRoomId, setSelectedRoomId] = useState('living-room');
  const [buildingBrief, setBuildingBrief] = useState('A 2-floor home, 10 m wide by 15 m long, with 3 bedrooms and 2 bathrooms.');
  const [buildingShape, setBuildingShape] = useState<BuildingShape>('rectangular');
  const [includeLawn, setIncludeLawn] = useState(false);
  const [includePool, setIncludePool] = useState(false);
  const [buildingStatus, setBuildingStatus] = useState('');
  const [buildingBusy, setBuildingBusy] = useState(false);
  const [voiceActive, setVoiceActive] = useState(false);
  const [voiceLanguage, setVoiceLanguage] = useState('en-IN');
  const [viewMode, setViewMode] = useState<'exterior' | 'interior'>('exterior');
  const [theme, setTheme] = useState<'light' | 'dark'>(() => readPreference('constructmind-theme') === 'dark' ? 'dark' : 'light');
  const [designPalette, setDesignPalette] = useState<DesignPalette>(() => (readPreference('constructmind-palette') as DesignPalette) || 'natural');
  const voiceRef = useRef<SpeechRecognitionLike | null>(null);
  const transcriptRef = useRef('');
  const voiceErrorRef = useRef(false);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    savePreference('constructmind-theme', theme);
  }, [theme]);
  useEffect(() => { savePreference('constructmind-palette', designPalette); }, [designPalette]);

  async function refreshProject(projectId?: string) {
    const response = await fetch(projectId ? `${API}/api/projects/${projectId}` : `${API}/api/projects`);
    if (!response.ok) throw new Error('Unable to load the demo project.');
    const responseBody = await response.json();
    const raw = projectId ? responseBody : Array.isArray(responseBody) ? responseBody[0] : responseBody;
    if (!raw) throw new Error('No local projects are available yet. Create a project and try again.');
    const nextRooms: Room[] = raw.model?.levels?.flatMap((level: { rooms?: Room[]; name?: string; elevation_m?: number; order?: number }, index: number) => (level.rooms ?? []).map(room => ({ ...room, level_name: level.name ?? `Floor ${index + 1}`, elevation_m: level.elevation_m ?? index * 3, level_order: level.order ?? index }))) ?? [];
    const result: Project = { ...raw, room: raw.room ?? nextRooms[0] };
    if (!result.room) throw new Error('This project has no rooms in its building model.');
    setProject(result);
    setModelRooms(nextRooms);
    const activeRoom = nextRooms.find(item => item.id === selectedRoomId) ?? nextRooms[0] ?? result.room;
    setSelectedRoomId(activeRoom.id);
    setWidth(activeRoom.width_m);
    const documentResponse = await fetch(`${API}/api/projects/${result.id}/documents`);
    const conversationResponse = await fetch(`${API}/api/projects/${result.id}/conversation`);
    const reportsResponse = await fetch(`${API}/api/projects/${result.id}/reports`);
    if (conversationResponse.ok) setConversation(await conversationResponse.json());
    if (reportsResponse.ok) setReportHistory(await reportsResponse.json());
    if (documentResponse.ok) {
      const loaded: ProjectDocument[] = await documentResponse.json();
      setDocuments(loaded);
      setDocumentEdits(Object.fromEntries(loaded.map(item => [item.id, JSON.stringify(item.extraction, null, 2)])));
    }
  }

  useEffect(() => { refreshProject().catch(() => setError('Backend unavailable. Start the API and refresh.')); }, []);

  async function generateReport() {
    if (!project) return;
    setError('');
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/reports`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}),
      });
      const body: ImpactReport = await response.json();
      if (!response.ok) throw new Error('Could not generate the report.');
      setReport(body);
      const historyResponse = await fetch(`${API}/api/projects/${project.id}/reports`);
      if (historyResponse.ok) setReportHistory(await historyResponse.json());
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not generate the report.'); }
  }

  async function openReport(reportId: string) {
    if (!project) return;
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/reports/${reportId}`);
      const body: ImpactReport = await response.json();
      if (!response.ok) throw new Error('Could not load the saved report.');
      setReport(body);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not load the saved report.'); }
  }

  async function downloadReport() {
    if (!report || !project) return;
    setError('');
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/reports/${report.id}/download`);
      if (!response.ok) throw new Error('Could not download the project report. Generate a fresh report and try again.');
      const link = document.createElement('a');
      link.href = URL.createObjectURL(await response.blob());
      link.download = `constructmind-project-report-${report.id.slice(0, 8)}.pdf`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not download the project report.'); }
  }

  async function buildFromBrief(brief = buildingBrief) {
    if (!project || !brief.trim()) return;
    const shapeText = /\b(rectangular|square|circular|circle|round)\b/i.test(brief) ? brief : `${brief}, with a ${buildingShape} footprint`;
    let preparedBrief = includeLawn && !/\b(lawn|yard|garden)\b/i.test(shapeText) ? `${shapeText}, with a lawn area` : shapeText;
    if (includePool && !/\b(pool|swimming pool)\b/i.test(preparedBrief)) preparedBrief = `${preparedBrief}, with an 8 m by 4 m swimming pool`;
    setBuildingBusy(true); setBuildingStatus('Drafting the building locally…'); setError('');
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/building-brief`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ brief: preparedBrief }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? 'Could not build from this brief. Add the building dimensions and try again.');
      setBuildingStatus(body.summary);
      await refreshProject(project.id);
      setWholeHouseView(true);
      setViewMode('exterior');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) { setBuildingStatus(''); setError(e instanceof Error ? e.message : 'Could not build from this brief.'); }
    finally { setBuildingBusy(false); }
  }

  async function startLocalVoiceBuild() {
    const speechWindow = window as typeof window & { SpeechRecognition?: SpeechRecognitionConstructor; webkitSpeechRecognition?: SpeechRecognitionConstructor };
    const Speech = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition;
    if (!Speech) {
      setBuildingStatus('This browser does not offer offline speech recognition. Type the same brief below, or open the local app in Chrome or Edge with its offline speech pack installed.');
      return;
    }
    const recognition = new Speech();
    if (!('processLocally' in recognition)) {
      setBuildingStatus('This browser cannot guarantee on-device speech recognition. Voice input is disabled here to keep audio local; type the brief instead.');
      return;
    }
    recognition.processLocally = true;
    recognition.lang = voiceLanguage;
    recognition.interimResults = true;
    recognition.continuous = true;
    transcriptRef.current = '';
    voiceErrorRef.current = false;
    recognition.onstart = () => setBuildingStatus('Listening on this device… Say your brief, then tap Stop & build.');
    recognition.onresult = event => {
      const spokenBrief = Array.from(event.results).map(result => result[0].transcript).join(' ').trim();
      if (spokenBrief) { transcriptRef.current = spokenBrief; setBuildingBrief(spokenBrief); }
    };
    recognition.onerror = event => {
      voiceErrorRef.current = true;
      setVoiceActive(false); voiceRef.current = null;
      const message = event.error === 'not-allowed' ? 'Microphone access was not allowed. Enable it for this local page or type your brief.'
        : event.error === 'language-not-supported' || event.error === 'service-not-allowed' ? 'The offline speech pack is unavailable for this language. Install it in the browser or choose another supported language.'
          : `Voice capture stopped (${event.error}). You can still type your brief.`;
      setBuildingStatus(message);
    };
    recognition.onend = () => {
      setVoiceActive(false); voiceRef.current = null;
      if (voiceErrorRef.current) { voiceErrorRef.current = false; return; }
      const spokenBrief = transcriptRef.current.trim();
      if (spokenBrief) { setBuildingBrief(spokenBrief); void buildFromBrief(spokenBrief); }
      else setBuildingStatus('No words came back from the browser. Check microphone permission and the local speech pack, speak after “Listening on this device…” appears, then try again. You can also type the brief.');
    };
    try {
      if (Speech.available) {
        const availability = await Speech.available({ langs: [voiceLanguage], processLocally: true });
        if (availability === 'unavailable') { setBuildingStatus(`Offline speech recognition is unavailable for ${voiceLanguage} in this browser. Type the brief instead.`); return; }
        if (availability === 'downloadable' && Speech.install) {
          setBuildingStatus('Installing the browser’s offline speech pack. Audio is not sent to an online service.');
          const installed = await Speech.install({ langs: [voiceLanguage], processLocally: true });
          if (!installed) { setBuildingStatus('The offline speech pack could not be installed. Type the brief instead.'); return; }
        }
      }
      voiceRef.current = recognition; setVoiceActive(true); setBuildingStatus('Listening on this device… Say the footprint, floors, and rooms, then tap Stop & build.'); recognition.start();
    } catch {
      setVoiceActive(false); voiceRef.current = null;
      setBuildingStatus('The local speech pack is not ready or microphone access was denied. Type the brief below.');
    }
  }

  async function uploadDocument(file: File | undefined) {
    setUploadError(''); setUploadStatus('');
    if (!file) return;
    if (!project) { setUploadError('The project is still loading. Wait a moment, then choose the file again.'); return; }
    const supported = /\.(pdf|png|jpe?g|webp|bmp|tiff?)$/i.test(file.name) || /\.(csv|xlsx)$/i.test(file.name);
    if (!supported) { setUploadError('Choose a PDF, image, CSV, or XLSX file.'); return; }
    if (file.size > 20 * 1024 * 1024) { setUploadError('This file is larger than the 20 MB local upload limit. Choose a smaller file.'); return; }
    setUploadBusy(true); setUploadStatus(`Uploading ${file.name}…`); setError('');
    const form = new FormData(); form.append('file', file);
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/documents`, { method: 'POST', body: form });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail ?? `The local API could not process this file (HTTP ${response.status}).`);
      setDocuments(current => [...current, body]);
      setDocumentEdits(current => ({ ...current, [body.id]: JSON.stringify(body.extraction, null, 2) }));
      const pageCount = body.extraction?.floor_plan?.pages?.filter((page: { regions?: unknown[] }) => page.regions?.length).length ?? 0;
      const roomCount = body.extraction?.floor_plan?.pages?.reduce((total: number, page: { regions?: unknown[] }) => total + (page.regions?.length ?? 0), 0) ?? 0;
      setUploadStatus(body.extraction?.document_type === 'floor_plan'
        ? `Uploaded ${file.name}. ${roomCount} room area${roomCount === 1 ? '' : 's'} found across ${pageCount} page${pageCount === 1 ? '' : 's'}.`
        : `Uploaded ${file.name}. It is ready for review.`);
    } catch (e) {
      const message = e instanceof TypeError ? 'Could not reach the local API. Keep the ConstructMind launcher open, then try again.' : e instanceof Error ? e.message : 'Could not process this document.';
      setUploadError(message); setUploadStatus('');
    } finally { setUploadBusy(false); }
  }

  async function markDocumentReviewed(document: ProjectDocument) {
    if (!project) return;
    let reviewedData: Record<string, unknown>;
    try { reviewedData = JSON.parse(documentEdits[document.id] ?? JSON.stringify(document.extraction)); }
    catch { setError(`Fix the JSON for ${document.original_name} before confirming it.`); return; }
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/documents/${document.id}/review`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reviewed_data: reviewedData }),
      });
      const updated = await response.json();
      if (!response.ok) throw new Error(updated.detail ?? 'Could not save the review.');
      setDocuments(current => current.map(item => item.id === document.id ? updated : item));
      setNotice('Review saved.'); setError('');
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not save the document review.'); }
  }

  async function deleteDocument(document: ProjectDocument) {
    if (!project || !window.confirm(`Remove ${document.original_name} from this project?`)) return;
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/documents/${document.id}`, { method: 'DELETE' });
      if (!response.ok) throw new Error('Could not remove this document.');
      setDocuments(current => current.filter(item => item.id !== document.id));
      setDocumentEdits(current => { const next = { ...current }; delete next[document.id]; return next; });
      setNotice('Document removed.'); setError('');
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not remove the document.'); }
  }

  async function interpretRequest() {
    if (!project || !requestText.trim()) return;
    setError(''); setNotice(''); setPreview(null);
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/conversation`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: requestText }),
      });
      const turn: ConversationTurn = await response.json();
      if (!response.ok) throw new Error('Could not interpret this request.');
      setConversation(current => [...current, turn]);
      const body = turn.interpretation;
      setInterpretation(body);
      if (body.width_m && body.room_id) { setWidth(body.width_m); setSelectedRoomId(body.room_id); }
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not interpret this request.'); }
  }

  async function requestPreview() {
    if (!project) return;
    setError(''); setNotice(''); setLastChange(null);
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/changes/preview`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ room_id: room?.id ?? project.room.id, width_m: width }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? 'Could not create a change preview.');
      setPreview(body);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not create a change preview.'); }
  }

  async function confirmPreview() {
    if (!project || !preview) return;
    setError('');
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/changes/${preview.id}/apply`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirmed: true }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? 'Could not apply this change. Refresh and preview again.');
      setLastChange(body); setPreview(null); setNotice('Change applied and saved to history.');
      await refreshProject(project.id);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not apply this change.'); }
  }

  async function rejectPreview() {
    if (!project || !preview) return;
    try {
      await fetch(`${API}/api/projects/${project.id}/changes/${preview.id}/reject`, { method: 'POST' });
      setPreview(null); setNotice('Preview rejected. The model was not changed.');
    } catch { setError('Could not reject this preview.'); }
  }

  async function undoLastChange() {
    if (!project || !lastChange) return;
    setError('');
    try {
      const response = await fetch(`${API}/api/projects/${project.id}/changes/${lastChange.id}/undo`, { method: 'POST' });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? 'Could not undo this change.');
      setLastChange(null); setNotice('Change undone. The previous room dimensions are restored.');
      await refreshProject(project.id);
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not undo this change.'); }
  }

  const room = modelRooms.find(item => item.id === selectedRoomId) ?? project?.room;
  const [wholeHouseView, setWholeHouseView] = useState(false);
  const floorGroups = Array.from(modelRooms.reduce((groups, item) => {
    const order = item.level_order ?? 0;
    groups.set(order, [...(groups.get(order) ?? []), item]);
    return groups;
  }, new Map<number, Room[]>()).entries()).sort((a, b) => a[0] - b[0]);
  const generatedBrief = typeof project?.model.metadata?.generated_from_brief === 'string';
  const groundRooms = modelRooms.filter(item => item.level_order === Math.min(...modelRooms.map(room => room.level_order ?? 0)));
  const savedWidth = Number(project?.model.metadata?.footprint_width_m);
  const savedLength = Number(project?.model.metadata?.footprint_length_m);
  const normalizeDimension = (value: number) => Math.abs(value - Math.round(value)) < 0.05 ? Math.round(value) : Number(value.toFixed(1));
  const houseWidth = generatedBrief ? (savedWidth || (groundRooms.length ? normalizeDimension(groundRooms[0].width_m * 2) : null)) : null;
  const houseLength = generatedBrief ? (savedLength || (groundRooms.length ? normalizeDimension(groundRooms[0].length_m * Math.ceil(groundRooms.length / 2)) : null)) : null;
  const applicableRates = project?.boq.filter(item => item.room_id === room?.id) ?? [];
  const hasApplicableRate = applicableRates.length > 0;
  const flooringRate = applicableRates.reduce((sum, item) => sum + item.unit_rate, 0);
  const costDelta = room ? (room.length_m * width - room.area_m2) * flooringRate : null;
  const shownBefore = preview?.before ?? room;
  const shownAfter = preview?.after;

  return <main className="shell">
    <header><a className="brand"><span className="mark">C</span> construct<span>mind</span></a><div className="top-right"><span className="live-dot"/> LOCAL WORKSPACE <button className="theme-toggle" onClick={() => setTheme(value => value === 'light' ? 'dark' : 'light')} aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}>{theme === 'light' ? '◐ Dark' : '☼ Light'}</button><span className="avatar">G</span></div></header>
    <section className="intro"><div><div className="eyebrow">PROJECT OVERVIEW <span> / </span> LOCAL PROJECT</div><h1>{project?.name ?? 'ConstructMind Demo'}</h1><p>Explore your design and understand the impact of a change.</p></div><ProjectLibrary current={project} onSelect={id => { void refreshProject(id); }} onReload={() => { if (project) void refreshProject(project.id); }}/></section>
    <section className="workspace">
      <div className="viewer-card">
        <div className="card-head"><div><div className="eyebrow">BUILDING MODEL</div><h2>{wholeHouseView ? 'Whole House' : room?.name ?? 'Building model'}</h2></div><span className="version">MODEL · V{project?.model.version ?? 1}</span></div>
        <div className="viewer-modebar"><span>3D VIEW</span><div className="viewer-tools"><label className="palette-picker">DESIGN COLOUR<select aria-label="Building colors" value={designPalette} onChange={event => setDesignPalette(event.target.value as DesignPalette)}><option value="natural">Natural stone</option><option value="sand">Warm sand</option><option value="ocean">Coastal blue</option><option value="slate">Charcoal slate</option><option value="terracotta">Terracotta</option><option value="forest">Forest green</option><option value="ivory">Ivory &amp; oak</option><option value="midnight">Midnight modern</option></select></label><div role="group" aria-label="3D view mode"><button className={viewMode === 'exterior' ? 'active' : ''} onClick={() => setViewMode('exterior')}>Exterior</button><button className={viewMode === 'interior' ? 'active' : ''} onClick={() => setViewMode('interior')}>Interior</button></div></div></div>
        <div className="canvas-wrap"><Suspense fallback={<div className="canvas-loading">Loading 3D viewer…</div>}><RoomViewer rooms={modelRooms} metadata={project?.model.metadata} selectedRoomId={wholeHouseView ? null : room?.id ?? null} onSelect={id => { if (id) { setWholeHouseView(false); setSelectedRoomId(id); const chosen = modelRooms.find(item => item.id === id); if (chosen) setWidth(chosen.width_m); setPreview(null); } }} viewMode={viewMode} palette={designPalette} darkTheme={theme === 'dark'}/></Suspense><span className="view-label">DRAG TO ORBIT <i>·</i> {viewMode.toUpperCase()} VIEW · {wholeHouseView ? 'WHOLE HOUSE' : `${room?.level_name ?? ''} · ${room?.name}`.toUpperCase()}</span><div className="axis">↗<small>Y</small><br/>→<small>X</small></div></div>
        <div className="viewer-foot"><label>⌖ &nbsp; SELECT ROOM <select aria-label="Select room" value={wholeHouseView ? '__whole_house__' : room?.id ?? ''} onChange={event => { if (event.target.value === '__whole_house__') { setWholeHouseView(true); setPreview(null); return; } const chosen = modelRooms.find(item => item.id === event.target.value); if (chosen) { setWholeHouseView(false); setSelectedRoomId(chosen.id); setWidth(chosen.width_m); setPreview(null); } }}><option value="__whole_house__">Whole house</option>{modelRooms.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><span>DIMENSIONS &nbsp; <b>{wholeHouseView && houseLength && houseWidth ? `${houseLength} × ${houseWidth}` : `${room?.length_m ?? 5} × ${room?.width_m ?? 4}`} m</b></span></div>
        <div className="room-map" aria-label="Room layout"><div className="room-map-title">ROOM LOCATIONS <span>SELECT A ROOM TO HIGHLIGHT IT</span></div>{floorGroups.map(([order, floorRooms]) => <section className="room-map-floor" key={order}><strong>{floorRooms[0]?.level_name ?? `Floor ${order + 1}`}</strong><div className="room-map-grid">{floorRooms.map(item => <button key={item.id} className={!wholeHouseView && item.id === room?.id ? 'selected' : ''} aria-pressed={!wholeHouseView && item.id === room?.id} onClick={() => { setWholeHouseView(false); setSelectedRoomId(item.id); setWidth(item.width_m); setPreview(null); }}>{item.name}</button>)}</div></section>)}</div>
      </div>
      <aside className="side-card">
        <div className="building-agent"><div className="eyebrow">LOCAL VOICE BUILDER <span>NO CLOUD TRANSCRIPTION</span></div><h2>Describe your building</h2><p className="muted">Say or type the footprint, floors, bedrooms, and bathrooms. Multi-floor plans include aligned stairs and hallways. Add a pool or lawn with the controls or describe them in your brief.</p><div className="design-options"><label>EXTERIOR SHAPE<select aria-label="Building shape" value={buildingShape} onChange={event => setBuildingShape(event.target.value as BuildingShape)}><option value="rectangular">Rectangular</option><option value="square">Square</option><option value="circular">Circular</option></select></label><label className="site-option"><input type="checkbox" checked={includeLawn} onChange={event => setIncludeLawn(event.target.checked)}/> Add lawn area</label><label className="site-option"><input type="checkbox" checked={includePool} onChange={event => setIncludePool(event.target.checked)}/> Add swimming pool</label></div><label htmlFor="building-brief">BUILDING BRIEF</label><textarea id="building-brief" value={buildingBrief} onChange={event => setBuildingBrief(event.target.value)} rows={3} placeholder="A 2-floor home, 10 m wide by 15 m long, with 3 bedrooms and 2 bathrooms."/><div className="voice-actions"><select aria-label="Offline speech language" value={voiceLanguage} onChange={event => setVoiceLanguage(event.target.value)}><option value="en-IN">English (India)</option><option value="en-US">English (US)</option></select><button className="quiet" onClick={() => voiceActive ? voiceRef.current?.stop() : void startLocalVoiceBuild()} disabled={buildingBusy}>{voiceActive ? 'Stop & build' : '● Record & build'}</button><button className="apply" onClick={() => void buildFromBrief()} disabled={buildingBusy || !buildingBrief.trim()}>{buildingBusy ? 'Building…' : 'Build from brief'} <span>→</span></button></div><small className="voice-privacy">Wait for “Listening on this device…”, speak your brief, then tap Stop & build. Audio is processed by your browser locally and is never sent to ConstructMind.</small>{buildingStatus && <div className={buildingBusy ? 'voice-status' : 'success'} role="status">{buildingStatus}</div>}</div>
        <div className="eyebrow">CHANGE REQUEST <span className="draft">● {preview ? 'PREVIEW READY' : 'READY'}</span></div><h2>Adjust room width</h2><p className="muted">Review the calculated impact before confirming a model update.</p>
        <label htmlFor="change-request">DESCRIBE A CHANGE <span>LOCAL PARSING</span></label>
        <div className="request-row"><input id="change-request" value={requestText} placeholder="Make the Living Room 2 m wider" onChange={e => { setRequestText(e.target.value); setInterpretation(null); }}/><button onClick={interpretRequest} disabled={!requestText.trim()}>Interpret</button></div>
        {interpretation && <div className={interpretation.width_m ? 'parse-result' : 'parse-result ambiguous'}>{interpretation.width_m ? `Parsed as ${interpretation.preview?.room_name} width ${interpretation.width_m} m · ${interpretation.source}` : interpretation.ambiguities.join(' ')}</div>}
        {conversation.length > 0 && <div className="conversation-history">{conversation.slice(-3).map(turn => <div className="conversation-turn" key={turn.id}><small>YOU</small><p>{turn.request_text}</p><small>CONSTRUCTMIND</small><p>{turn.assistant_text}</p></div>)}</div>}
        <label htmlFor="width">NEW WIDTH <span>METRES</span></label><div className="input-row"><input id="width" type="number" min="0.1" step="0.1" value={width} onChange={e => { setWidth(Number(e.target.value)); setPreview(null); }}/><span>m</span></div>
        <div className="impact"><div className="impact-title">AREA IMPACT <span>DETERMINISTIC</span></div><div className="metrics"><div><small>{preview ? 'BEFORE' : 'CURRENT AREA'}</small><strong>{shownBefore?.area_m2 ?? '—'} <em>m²</em></strong></div><div className="arrow">→</div><div><small>{preview ? 'PROPOSED AREA' : 'NEW AREA'}</small><strong>{shownAfter?.area_m2 ?? (room ? (room.length_m * width).toFixed(1).replace(/\.0$/, '') : '—')} <em>m²</em></strong></div></div>
          {room && <div className="delta">↗ &nbsp; {preview ? `${preview.area_delta_m2 >= 0 ? '+' : ''}${preview.area_delta_m2} m² area change` : `${room.length_m * width - room.area_m2 >= 0 ? '+' : ''}${(room.length_m * width - room.area_m2).toFixed(1).replace(/\.0$/, '')} m² area change`} · {hasApplicableRate ? `${(preview?.cost_delta ?? costDelta ?? 0) >= 0 ? '+' : '−'}₹${Math.round(Math.abs(preview?.cost_delta ?? costDelta ?? 0)).toLocaleString('en-IN')} ${preview ? 'cost change' : 'at configured rate'}` : 'cost unknown · no rate configured'}</div>}
          {hasApplicableRate ? <div className="rate-note">Flooring rate: ₹{applicableRates.reduce((sum, item) => sum + item.unit_rate, 0).toLocaleString('en-IN')}/m²</div> : null}
          {preview && <div className="impact-data">{(preview.after.schedule_impacts ?? []).map(item => <div key={item.task_id}>Schedule · {item.name}: {item.duration_delta_days === null ? 'impact unknown (no rule configured)' : `${item.duration_delta_days >= 0 ? '+' : ''}${item.duration_delta_days} days`}</div>)}{(preview.after.procurement_impacts ?? []).map(item => <div key={item.item_id}>Procurement · {item.description}: {item.quantity_delta >= 0 ? '+' : ''}{item.quantity_delta} m²{item.cost_delta === null ? ' · cost unknown' : ` · ${item.cost_delta >= 0 ? '+' : '−'}₹${Math.round(Math.abs(item.cost_delta)).toLocaleString('en-IN')}`}{item.lead_time_days === null ? ' · lead time unknown' : ` · ${item.lead_time_days} day lead time`}</div>)}</div>}
        </div>
        {!preview ? <button className="apply" onClick={requestPreview} disabled={!room || width <= 0 || width === room.width_m}>Preview change <span>→</span></button> : <div className="actions"><button className="apply" onClick={confirmPreview}>Confirm &amp; apply <span>✓</span></button><button className="reject" onClick={rejectPreview}>Reject preview</button></div>}
        {error && <div className="error">{error}</div>}{notice && <div className="success">{notice}</div>}{lastChange && <button className="undo" onClick={undoLastChange}>↶ Undo this change</button>}
        <div className="note"><span>ⓘ</span><p>Approved changes are saved with their before and after values. Undo is allowed while the model remains at that change version.</p></div>
      </aside>
    </section>
    {project && <ProjectOperations projectId={project.id} modelVersion={project.model.version} contextVersion={project.context_version ?? 1} onChanged={() => { void refreshProject(project.id); }}/>}
    <section className="documents-card"><div className="documents-heading"><div><div className="eyebrow">PROJECT FILES</div><h2>Document intake</h2><p className="muted">Upload a colour plan, scan, hand sketch, or PDF. Local text and drawing analysis builds a reviewable 3D draft and marks estimated details.</p></div><label className={`upload-button${uploadBusy || !project ? ' upload-disabled' : ''}`}>{uploadBusy ? '◌ Uploading and reading…' : '＋ Upload floor plan or project file'}<input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.csv,.xlsx" disabled={uploadBusy || !project} onChange={e => { const file = e.currentTarget.files?.[0]; e.currentTarget.value = ''; void uploadDocument(file); }}/></label></div>
      {uploadStatus && <div className="success upload-feedback" role="status">{uploadStatus}</div>}{uploadError && <div className="error upload-feedback" role="alert">{uploadError}</div>}
      {documents.length === 0 ? <div className="empty-docs">No project files uploaded yet.</div> : <div className="document-list">{documents.map(document => <article className="document-row" key={document.id}><div className="document-title"><strong>{document.original_name}</strong><span className={document.status === 'reviewed' || document.status === 'model_built' ? 'doc-status reviewed' : 'doc-status'}>{document.status.replace('_', ' ')}</span><button className="text-button" onClick={() => void deleteDocument(document)}>Remove</button></div><FloorPlanImport document={document} projectId={project?.id ?? ''} onBuilt={() => { if (project) void refreshProject(project.id); }}/><textarea className="document-editor" aria-label={`Review extracted content from ${document.original_name}`} value={documentEdits[document.id] ?? JSON.stringify(document.extraction, null, 2)} onChange={e => setDocumentEdits(current => ({ ...current, [document.id]: e.target.value }))}/>{document.status !== 'reviewed' && document.status !== 'model_built' && <button className="review-button" onClick={() => void markDocumentReviewed(document)}>Save reviewed content</button>}{project && <><BoqImport document={document} projectId={project.id} rooms={modelRooms} onImported={() => { void refreshProject(project.id); }}/><RoomImport document={document} projectId={project.id} onImported={() => { void refreshProject(project.id); }}/><PlanningImport document={document} projectId={project.id} rooms={modelRooms} onImported={() => { void refreshProject(project.id); }}/></>}</article>)}</div>}
    </section>
    <section className="report-card"><div className="documents-heading"><div><div className="eyebrow">VERIFICATION &amp; REPORTING</div><h2>Project Report</h2><p className="muted">Building scope, BOQ, pricing estimates, procurement, schedule, actual spend status, and verification in a shareable PDF.</p></div><div className="report-actions"><button className="quiet" onClick={generateReport}>Generate report</button>{report && <button className="review-button" onClick={() => void downloadReport()}>Download PDF</button>}</div></div>
      {report && <div className="report-result"><div className={`report-status ${report.verification.status}`}>{report.verification.status === 'pass' ? 'Checks passed' : 'Needs attention'}</div><span>{report.rooms.length} room(s) · {report.evidence.length} evidence link(s) · {new Date(report.generated_at).toLocaleString()}</span>{report.change && <span>Latest change: {report.change.area_delta_m2 >= 0 ? '+' : ''}{report.change.area_delta_m2} m²{report.change.cost_delta === null ? ' · cost unknown' : ` · ${report.change.cost_delta >= 0 ? '+' : '−'}₹${Math.round(Math.abs(report.change.cost_delta)).toLocaleString('en-IN')}`}</span>}<details><summary>View checks and unknowns</summary><ul>{report.verification.checks.map(check => <li key={check.id}>{check.status.toUpperCase()} · {check.message}</li>)}{report.verification.unknowns.map(unknown => <li key={unknown}>UNKNOWN · {unknown}</li>)}</ul></details></div>}
      {reportHistory.length > 0 && <div className="report-history"><strong>Saved reports</strong>{reportHistory.map(item => <button key={item.id} onClick={() => void openReport(item.id)}>{new Date(item.generated_at).toLocaleString()} · model v{item.model_version} · {report?.id === item.id ? 'Open report' : 'View report'}</button>)}</div>}
    </section>
    <ResultsMatrix />
    <footer><span>CONSTRUCTMIND <i>·</i> LOCAL DECISION SUPPORT</span><span>DEMO MODEL &nbsp; · &nbsp; METRIC UNITS</span></footer>
  </main>;
}
