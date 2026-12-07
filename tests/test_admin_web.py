import re
from types import SimpleNamespace

from fastapi.testclient import TestClient

from simulator.admin_web import create_admin_app


class Controller:
    def __init__(self):
        self.teams = {'01': None, '02': None}
        self.restartable = set()
        self.states = {n: 'idle' for n in self.teams}
        self.calls = []

    def status(self):
        return {n: {'status': status, 'api_online': True, 'run_id': None,
                    'flow_id': None} for n, status in self.states.items()}

    def pending_cleanup(self):
        return []

    def clear_events(self):
        if "running" in self.states.values():
            raise RuntimeError("Rodada ativa.")
        self.calls.append(("clear",))
        return {n: {"ok": True, "deleted": 1} for n in self.teams}

    def start_round(self, scenario):
        if 'running' in self.states.values():
            raise RuntimeError('Rodada ativa.')
        self.calls.append(('start', scenario.name))
        self.restartable = set(self.teams)
        self.states = dict.fromkeys(self.teams, 'running')

    def stop_all(self):
        self.calls.append(('stop',))
        self.states = dict.fromkeys(self.teams, 'stopped')
        self.restartable.clear()

    def restart_team(self, n):
        self.calls.append(('restart', n))
        self.states[n] = 'running'


def client():
    admin = Controller()
    c = TestClient(create_admin_app(admin, {'4': SimpleNamespace(name='Diagnóstico')}),
                   base_url='http://localhost:8080')
    page = c.get('/')
    assert page.status_code == 200
    assert page.headers['cache-control'] == 'no-store'
    token = re.search(r'name="admin-csrf" content="([^"]+)"', page.text)[1]
    return admin, c, {'Origin': 'http://localhost:8080', 'X-Admin-CSRF': token}


def test_panel_commands():
    admin, c, headers = client()
    assert c.get('/admin/status').json()['teams']['01']['status'] == 'idle'
    assert c.post('/admin/start', json={'scenario': 'wrong'}, headers=headers).status_code == 400
    r = c.post('/admin/start', json={'scenario': '4'}, headers=headers)
    assert r.status_code == 200
    assert all(s['status'] == 'running' for s in r.json()['teams'].values())
    assert c.post('/admin/start', json={'scenario': '4'}, headers=headers).status_code == 409
    assert c.post('/admin/restart/01', json={'confirmed': False}, headers=headers).status_code == 400
    assert c.post('/admin/restart/99', json={'confirmed': True}, headers=headers).status_code == 404
    assert c.post('/admin/restart/01', json={'confirmed': True}, headers=headers).status_code == 200
    assert c.post('/admin/stop', json={'confirmed': True}, headers=headers).status_code == 200
    assert admin.calls == [('start', 'Diagnóstico'), ('restart', '01'), ('stop',)]


def test_panel_rejects_cross_origin_and_missing_token():
    admin, c, headers = client()
    assert c.get('/', headers={'Host': 'untrusted.example'}).status_code == 403
    assert c.get('/admin/status', headers={'Origin': 'https://untrusted.example'}).status_code == 403
    for h in ({}, {'Origin': headers['Origin']}, {'X-Admin-CSRF': headers['X-Admin-CSRF']},
              {**headers, 'Origin': 'https://untrusted.example'}, {**headers, 'X-Admin-CSRF': 'wrong'}):
        assert c.post('/admin/start', json={'scenario': '4'}, headers=h).status_code == 403
    assert c.get('/docs').status_code == 404
    assert admin.calls == []


def test_clear_events_requires_confirmation_and_idle():
    admin, c, headers = client()
    assert c.post('/admin/clear-events', json={'confirmed': True}).status_code == 403
    assert c.post('/admin/clear-events', json={'confirmed': False}, headers=headers).status_code == 400
    admin.states['01'] = 'running'
    assert c.post('/admin/clear-events', json={'confirmed': True}, headers=headers).status_code == 409
    admin.states['01'] = 'completed'
    result = c.post('/admin/clear-events', json={'confirmed': True}, headers=headers)
    assert result.status_code == 200
    assert result.json()['cleanup_results']['01']['deleted'] == 1
    assert admin.calls == [('clear',)]
