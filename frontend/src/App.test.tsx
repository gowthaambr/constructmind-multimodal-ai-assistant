import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from './App';

vi.mock('./RoomViewer', () => ({ default: () => <div data-testid="room-viewer" /> }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); if (typeof localStorage?.clear === 'function') localStorage.clear(); delete document.documentElement.dataset.theme; });

function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: async () => body });
}

const project = {
  id: 'demo-project', name: 'ConstructMind Demo',
  room: { id: 'living-room', name: 'Living Room', length_m: 5, width_m: 4, area_m2: 20 },
  model: { version: 1 },
  boq: [{ id: 'floor', room_id: 'living-room', unit_rate: 1500, amount: 30000 }],
};

describe('ConstructMind change workflow', () => {
  it('loads the canonical room in the viewer and shows its area', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/api/projects')) return jsonResponse([project]);
      if (url.endsWith('/api/projects/demo-project')) return jsonResponse(project);
      if (url.endsWith('/documents') || url.endsWith('/conversation')) return jsonResponse([]);
      throw new Error(`Unexpected fetch ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    expect(await screen.findByTestId('room-viewer')).toBeTruthy();
    expect(screen.getByText('AREA IMPACT').parentElement?.querySelector('.metrics strong')?.textContent).toContain('20');
    expect(screen.getByRole('button', { name: /Preview change/ })).toBeTruthy();
  });

  it('offers a local building brief and an interior view mode', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/api/projects')) return jsonResponse([project]);
      if (url.endsWith('/api/projects/demo-project')) return jsonResponse(project);
      if (url.endsWith('/documents') || url.endsWith('/conversation') || url.endsWith('/reports')) return jsonResponse([]);
      if (url.endsWith('/model')) return jsonResponse({ levels: [] });
      if (url.endsWith('/verification')) return jsonResponse({ checks: [] });
      throw new Error(`Unexpected fetch ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    expect(await screen.findByLabelText('BUILDING BRIEF')).toBeTruthy();
    expect(screen.getByRole('button', { name: /Record & build/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Build from brief/ })).toBeTruthy();
    expect(screen.getByRole('option', { name: 'Whole house' })).toBeTruthy();
    expect(screen.getByRole('combobox', { name: 'Building colors' })).toBeTruthy();
    fireEvent.change(screen.getByRole('combobox', { name: 'Building colors' }), { target: { value: 'ocean' } });
    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    fireEvent.click(screen.getByRole('button', { name: 'Interior' }));
    expect(screen.getByText(/INTERIOR VIEW/)).toBeTruthy();
  });

  it('does not fall back to a cloud speech service when local voice is unavailable', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/api/projects')) return jsonResponse([project]);
      if (url.endsWith('/api/projects/demo-project')) return jsonResponse(project);
      if (url.endsWith('/documents') || url.endsWith('/conversation') || url.endsWith('/reports')) return jsonResponse([]);
      if (url.endsWith('/model')) return jsonResponse({ levels: [] });
      if (url.endsWith('/verification')) return jsonResponse({ checks: [] });
      throw new Error(`Unexpected fetch ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    await screen.findByLabelText('BUILDING BRIEF');
    fireEvent.click(screen.getByRole('button', { name: /Record & build/ }));
    expect(await screen.findByText(/does not offer offline speech recognition/)).toBeTruthy();
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('voice'))).toBe(false);
  });

  it('keeps interim offline speech and submits it when the browser ends capture early', async () => {
    class LocalSpeechMock {
      static available = async () => 'available';
      lang = '';
      interimResults = false;
      continuous = false;
      processLocally = true;
      onresult: ((event: { results: Array<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null = null;
      onerror: ((event: { error: string }) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        this.onresult?.({ results: [{ isFinal: false, 0: { transcript: 'A two-floor home, 10 m wide by 50 m long' } }] });
        this.onend?.();
      }
      stop() { this.onend?.(); }
    }
    vi.stubGlobal('SpeechRecognition', LocalSpeechMock);
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/projects')) return jsonResponse([project]);
      if (url.endsWith('/api/projects/demo-project')) return jsonResponse(project);
      if (url.endsWith('/documents') || url.endsWith('/conversation') || url.endsWith('/reports')) return jsonResponse([]);
      if (url.endsWith('/building-brief') && init?.method === 'POST') return jsonResponse({ summary: 'Drafted 2 floors.' });
      if (url.endsWith('/model')) return jsonResponse({ levels: [] });
      return jsonResponse({});
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    await screen.findByLabelText('BUILDING BRIEF');
    fireEvent.click(screen.getByRole('button', { name: /Record & build/ }));
    await waitFor(() => expect((screen.getByLabelText('BUILDING BRIEF') as HTMLTextAreaElement).value).toContain('50 m long'));
    await waitFor(() => expect(fetchMock.mock.calls.some(([url, init]) => String(url).endsWith('/building-brief') && JSON.parse(String(init?.body)).brief.includes('50 m long'))).toBe(true));
    expect(await screen.findByText('Drafted 2 floors.')).toBeTruthy();
  });

  it('keeps interpretation, preview, apply, and undo as separate actions', async () => {
    const turn = {
      id: 'turn-1', request_text: 'Make the Living Room 2 metres wider',
      assistant_text: 'Interpreted as a proposal only.',
      interpretation: { room_id: 'living-room', width_m: 6, confidence: 'high', source: 'deterministic',
        ambiguities: [], preview: { room_name: 'Living Room', area_delta_m2: 10, cost_delta: 15000 } },
    };
    const proposal = { id: 'change-1', status: 'previewed', action: 'change',
      before: project.room, after: { ...project.room, width_m: 6, area_m2: 30,
        schedule_impacts: [], procurement_impacts: [] }, area_delta_m2: 10, cost_delta: 15000 };
    const applied = { ...proposal, status: 'applied' };
    const undo = { id: 'undo-1', status: 'applied', action: 'undo', before: proposal.after, after: project.room,
      area_delta_m2: -10, cost_delta: -15000 };
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/api/projects')) return jsonResponse([project]);
      if (url.endsWith('/api/projects/demo-project')) return jsonResponse(project);
      if (url.endsWith('/documents') || url.endsWith('/conversation') && !init?.method) return jsonResponse([]);
      if (url.endsWith('/conversation') && init?.method === 'POST') return jsonResponse(turn, 201);
      if (url.endsWith('/changes/preview')) return jsonResponse(proposal, 201);
      if (url.endsWith('/change-1/apply')) return jsonResponse(applied);
      if (url.endsWith('/change-1/undo')) return jsonResponse(undo);
      return jsonResponse([]);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<App />);
    const request = await screen.findByLabelText(/DESCRIBE A CHANGE/);
    fireEvent.change(request, { target: { value: 'Make the Living Room 2 metres wider' } });
    fireEvent.click(screen.getByRole('button', { name: 'Interpret' }));
    await waitFor(() => expect((screen.getByLabelText(/NEW WIDTH/) as HTMLInputElement).value).toBe('6'));
    expect(screen.getByRole('button', { name: /Preview change/ })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Preview change/ }));
    expect(await screen.findByRole('button', { name: /Confirm & apply/ })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Confirm & apply/ }));
    expect(await screen.findByRole('button', { name: /Undo this change/ })).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Undo this change/ }));
    await waitFor(() => expect(screen.getByText(/Change undone/)).toBeTruthy());
  });
});
