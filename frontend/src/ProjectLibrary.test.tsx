import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import ProjectLibrary from './ProjectLibrary';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
function jsonResponse(body: unknown, status = 200) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: async () => body });
}

describe('project library', () => {
  it('creates a local project with a usable starter model', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith('/api/projects') && init?.method === 'POST') return jsonResponse({ id: 'new-project', name: 'Demo house' }, 201);
      return jsonResponse([{ id: 'demo-project', name: 'ConstructMind Demo', currency: 'INR' }]);
    });
    vi.stubGlobal('fetch', fetchMock);
    const onSelect = vi.fn();
    render(<ProjectLibrary current={{ id: 'demo-project', name: 'ConstructMind Demo', currency: 'INR' }} onSelect={onSelect} onReload={() => {}}/>);
    fireEvent.click(await screen.findByRole('button', { name: /New project/ }));
    fireEvent.change(screen.getByLabelText('Project name'), { target: { value: 'Demo house' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save project' }));
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith('new-project'));
    const createCall = fetchMock.mock.calls.find(call => call[1]?.method === 'POST');
    expect(JSON.parse(String(createCall?.[1]?.body)).model.levels[0].rooms[0]).toMatchObject({ name: 'Main Room', length_m: 5, width_m: 4 });
  });
});
