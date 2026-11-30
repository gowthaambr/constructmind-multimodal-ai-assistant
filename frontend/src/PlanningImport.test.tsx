import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import PlanningImport from './PlanningImport';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('reviewed schedule and procurement imports', () => {
  it('imports only mapped schedule rows and leaves missing impact rules unknown', async () => {
    const fetchMock = vi.fn((_input: RequestInfo | URL, _init?: RequestInit) => Promise.resolve({ ok: true, json: async () => [{ id: 'task-1' }] }));
    vi.stubGlobal('fetch', fetchMock);
    const onImported = vi.fn();
    render(<PlanningImport document={{ id: 'schedule-1', original_name: 'schedule.csv', status: 'reviewed', extraction: {}, reviewed_data: { rows: [{ Activity: 'Install flooring', Days: '3' }] } }} projectId="demo-project" rooms={[{ id: 'living-room', name: 'Living Room' }]} onImported={onImported}/>);
    fireEvent.click(screen.getByRole('button', { name: 'Import valid rows' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledOnce());
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/schedule/tasks/import'), expect.objectContaining({ method: 'POST' }));
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ items: [{ room_id: 'living-room', name: 'Install flooring', duration_days: 3, width_change_days_per_m: null, status: 'planned' }] });
    expect(onImported).toHaveBeenCalledOnce();
  });
});
