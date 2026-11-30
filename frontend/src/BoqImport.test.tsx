import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import BoqImport from './BoqImport';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function jsonResponse(body: unknown, status = 201) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: async () => body });
}

describe('reviewed BOQ import', () => {
  it('maps reviewed rows to an explicit room and imports them in one request', async () => {
    const fetchMock = vi.fn((_input: RequestInfo | URL, _init?: RequestInit) => jsonResponse([{ id: 'item-1' }]));
    vi.stubGlobal('fetch', fetchMock);
    const onImported = vi.fn();
    render(<BoqImport projectId="demo-project" rooms={[{ id: 'living-room', name: 'Living Room' }]} onImported={onImported} document={{ id: 'doc-1', original_name: 'boq.csv', status: 'reviewed', extraction: {}, reviewed_data: { rows: [{ description: 'Floor tiles', rate: '1,500' }] } }}/>);
    fireEvent.click(screen.getByRole('button', { name: 'Import valid rows' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());
    const payload = JSON.parse(String(fetchMock.mock.calls[0][1]?.body));
    expect(payload.items).toEqual([{ room_id: 'living-room', description: 'Floor tiles', unit: 'm2', unit_rate: 1500 }]);
    expect(onImported).toHaveBeenCalledOnce();
  });
});
