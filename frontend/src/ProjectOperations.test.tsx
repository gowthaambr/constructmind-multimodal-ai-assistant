import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectOperations from './ProjectOperations';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: async () => body });
}
const model = { schema_version: '1.0', units: 'metric', metadata: {}, levels: [{ id: 'ground-floor', name: 'Ground Floor', elevation_m: 0, height_m: 3, order: 0, rooms: [{ id: 'living-room', name: 'Living Room', length_m: 5, width_m: 4, area_m2: 20 }] }] };

describe('project controls', () => {
  it('adds a room by saving the canonical building model', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/model') && init?.method === 'PUT') return jsonResponse(JSON.parse(String(init.body)));
      if (String(input).endsWith('/model')) return jsonResponse(model);
      return jsonResponse([]);
    });
    vi.stubGlobal('fetch', fetchMock);
    const changed = vi.fn(); render(<ProjectOperations projectId="demo-project" modelVersion={1} contextVersion={1} onChanged={changed}/>);
    expect(await screen.findByText('Living Room')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Room name'), { target: { value: 'Bedroom' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add room' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/model'), expect.objectContaining({ method: 'PUT' })));
    expect(await screen.findByText('Bedroom added to the model.')).toBeTruthy();
    expect(changed).toHaveBeenCalledOnce();
  });

  it('creates a BOQ item with an explicit room and rate', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/boq') && init?.method === 'POST') return jsonResponse({ id: 'boq-1' }, 201);
      if (String(input).endsWith('/boq')) return jsonResponse([]);
      if (String(input).endsWith('/model')) return jsonResponse(model);
      return jsonResponse([]);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectOperations projectId="demo-project" modelVersion={1} contextVersion={1} onChanged={() => {}}/>);
    await screen.findByText('Living Room');
    fireEvent.click(screen.getByRole('tab', { name: 'BOQ' }));
    fireEvent.change(await screen.findByLabelText('BOQ description'), { target: { value: 'Tile flooring' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add BOQ item' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/boq'), expect.objectContaining({ method: 'POST' })));
    expect(await screen.findByText('BOQ item added.')).toBeTruthy();
  });

  it('saves perimeter walls and a gable roof into the building model', async () => {
    let savedModel: any = model;
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/model') && init?.method === 'PUT') { savedModel = JSON.parse(String(init.body)); return jsonResponse(savedModel); }
      if (String(input).endsWith('/model')) return jsonResponse(savedModel);
      return jsonResponse([]);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<ProjectOperations projectId="demo-project" modelVersion={1} contextVersion={1} onChanged={() => {}}/>);
    await screen.findByText('Living Room');
    fireEvent.click(screen.getByRole('button', { name: '＋ Add four perimeter walls' }));
    await waitFor(() => expect(savedModel.levels[0].rooms[0].walls).toHaveLength(4));
    fireEvent.change(screen.getByLabelText('Living Room roof type'), { target: { value: 'gable' } });
    await waitFor(() => expect(savedModel.levels[0].rooms[0].roof?.type).toBe('gable'));
    expect(savedModel.levels[0].rooms[0].roof?.pitch_deg).toBe(25);
    fireEvent.click(screen.getAllByRole('button', { name: '＋ Add door' })[1]);
    await waitFor(() => expect(savedModel.levels[0].rooms[0].walls[1].openings).toHaveLength(1));
    expect(savedModel.levels[0].rooms[0].walls[1].openings[0]).toMatchObject({ type: 'door', width_m: 0.9, height_m: 2, sill_height_m: 0 });
    fireEvent.click(screen.getAllByRole('button', { name: '＋ Add window' })[0]);
    await waitFor(() => expect(savedModel.levels[0].rooms[0].walls[0].openings).toHaveLength(1));
    expect(savedModel.levels[0].rooms[0].walls[0].openings[0]).toMatchObject({ type: 'window', width_m: 1.2, height_m: 1.2, sill_height_m: 0.9 });
  });
});
