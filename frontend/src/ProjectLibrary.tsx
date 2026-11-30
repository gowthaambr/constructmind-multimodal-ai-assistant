import { useEffect, useState } from 'react';

type ProjectInfo = { id: string; name: string; location?: string | null; currency?: string; budget?: number | null };
const API = import.meta.env.VITE_API_URL ?? '';

export default function ProjectLibrary({ current, onSelect, onReload }: { current: ProjectInfo | null; onSelect: (id: string) => void; onReload: () => void }) {
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [mode, setMode] = useState<'new' | 'edit' | null>(null);
  const [name, setName] = useState('');
  const [location, setLocation] = useState('');
  const [currency, setCurrency] = useState('INR');
  const [budget, setBudget] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function loadProjects() {
    const response = await fetch(`${API}/api/projects`);
    if (!response.ok) throw new Error('Could not load projects.');
    const items: ProjectInfo[] = await response.json(); setProjects(items); return items;
  }
  useEffect(() => { void loadProjects().catch(e => setError(e.message)); }, []);
  useEffect(() => {
    if (mode !== 'edit' || !current) return;
    setName(current.name); setLocation(current.location ?? ''); setCurrency(current.currency ?? 'INR'); setBudget(current.budget == null ? '' : String(current.budget));
  }, [mode, current]);

  function open(modeName: 'new' | 'edit') {
    setError(''); setNotice(''); setMode(modeName);
    if (modeName === 'new') { setName(''); setLocation(''); setCurrency('INR'); setBudget(''); }
  }
  async function save(event: React.FormEvent) {
    event.preventDefault(); setError(''); setNotice('');
    const payload = { name: name.trim(), location: location.trim() || null, currency: currency.toUpperCase(), budget: budget === '' ? null : Number(budget), units: 'metric' };
    try {
      const isNew = mode === 'new';
      const modelKey = globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
      const response = await fetch(`${API}/api/projects${isNew ? '' : `/${current?.id}`}`, {
        method: isNew ? 'POST' : 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(isNew ? { ...payload, model: { schema_version: '1.0', units: 'metric', metadata: {}, levels: [{ id: `ground-${modelKey}`, name: 'Ground Floor', elevation_m: 0, height_m: 3, order: 0, rooms: [{ id: `main-${modelKey}`, name: 'Main Room', length_m: 5, width_m: 4 }] }] } } : payload),
      });
      const result = await response.json(); if (!response.ok) throw new Error(result.detail ?? 'Could not save project.');
      await loadProjects(); setMode(null); setNotice(isNew ? 'Project created with a starter room.' : 'Project details saved.');
      if (isNew) onSelect(result.id); else onReload();
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not save project.'); }
  }
  async function deleteProject(item: ProjectInfo) {
    if (!window.confirm(`Permanently delete “${item.name}” and its model, files, and change history?`)) return;
    setError('');
    try {
      const response = await fetch(`${API}/api/projects/${item.id}`, { method: 'DELETE' });
      if (!response.ok) { const body = await response.json(); throw new Error(body.detail ?? 'Could not delete project.'); }
      const remaining = (await loadProjects()).filter(project => project.id !== item.id);
      if (current?.id === item.id && remaining[0]) onSelect(remaining[0].id);
      setNotice('Project deleted.');
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not delete project.'); }
  }

  return <div className="project-library">
    <label>PROJECT<select aria-label="Current project" value={current?.id ?? ''} onChange={event => onSelect(event.target.value)}>{projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    <button className="quiet" onClick={() => open('new')}>＋ New project</button>
    {current && <button className="quiet" onClick={() => open('edit')}>Edit details</button>}
    {current && projects.length > 1 && <button className="text-button" onClick={() => void deleteProject(current)}>Delete project</button>}
    {(error || notice) && <div className={error ? 'error' : 'success'}>{error || notice}</div>}
    {mode && <form className="project-form" onSubmit={save}><h3>{mode === 'new' ? 'Create a project' : 'Edit project details'}</h3><label>Project name<input value={name} onChange={event => setName(event.target.value)} maxLength={200} required/></label><label>Location (optional)<input value={location} onChange={event => setLocation(event.target.value)} maxLength={200}/></label><label>Currency<input value={currency} onChange={event => setCurrency(event.target.value)} minLength={3} maxLength={3} required/></label><label>Budget (optional)<input type="number" min="0" step="0.01" value={budget} onChange={event => setBudget(event.target.value)}/></label><div className="project-form-actions"><button className="review-button">Save project</button><button type="button" className="quiet" onClick={() => setMode(null)}>Cancel</button></div></form>}
  </div>;
}
