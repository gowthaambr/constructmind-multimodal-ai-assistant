import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import RoomImport from './RoomImport';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: async () => body });
}
const model = { schema_version: '1.0', units: 'metric', metadata: {}, levels: [{ id: 'ground', name: 'Ground Floor', elevation_m: 0, height_m: 3, order: 0, rooms: [] }] };

describe('reviewed room import', () => {
  it('applies an explicit drawing scale before adding rooms to the canonical model', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/model') && init?.method === 'PUT') return jsonResponse(JSON.parse(String(init.body)));
      return jsonResponse(model);
    });
    vi.stubGlobal('fetch', fetchMock);
    const onImported = vi.fn();
    render(<RoomImport document={{ id: 'plan-table', original_name: 'plan.csv', status: 'reviewed', extraction: {}, reviewed_data: { rows: [{ Room: 'Studio', Length: '500', Width: '400' }] } }} projectId="demo-project" onImported={onImported}/>);
    fireEvent.change(await screen.findByLabelText('Room import scale'), { target: { value: '0.01' } });
    fireEvent.click(screen.getByRole('button', { name: 'Import valid rooms' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/model'), expect.objectContaining({ method: 'PUT' })));
    const call = fetchMock.mock.calls.find(([, init]) => init?.method === 'PUT');
    const requestModel = JSON.parse(String(call?.[1]?.body));
    expect(requestModel.levels[0].rooms).toContainEqual(expect.objectContaining({ name: 'Studio', length_m: 5, width_m: 4 }));
    expect(onImported).toHaveBeenCalledOnce();
  });
});
