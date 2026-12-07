import json
import socket
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import pytest

from simulator.admin import Admin, select_teams
from simulator.instance_config import InstanceConfig, instance_lock
from simulator.scenarios.interaction_demo import SCENARIO


@pytest.fixture
def local_teams(tmp_path, monkeypatch):
    # Reserve distinct ephemeral port numbers to avoid assuming 8000/8001 are free.
    sockets = [socket.socket(), socket.socket()]
    try:
        for sock in sockets:
            sock.bind(('127.0.0.1', 0))
        ports = [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()
    configs = {}
    for n, port in zip(('01', '02'), ports):
        directory = tmp_path / 'instances' / f'team-{n}'
        (directory / 'events').mkdir(parents=True)
        (directory / 'runs').mkdir()
        configs[n] = InstanceConfig(directory, port, f'test-token-{n}')
    monkeypatch.setattr(InstanceConfig, 'load', lambda n, **kw: configs[n])
    return tmp_path, configs


def call(config, path, data=None, token=None):
    headers = {'Authorization': f'Bearer {token or config.token}'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(data).encode()
    with urlopen(Request(f'http://127.0.0.1:{config.port}{path}', data=data, headers=headers), timeout=3) as response:
        return json.load(response)


def ready(config, flow):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        status = call(config, '/run/status')
        if status['flow_id'] == flow and status['accepting_actions']:
            return status
        time.sleep(.02)
    pytest.fail(f'Fluxo {flow} não ficou pronto')


def test_selection(local_teams):
    root, _ = local_teams
    assert select_teams(root=root) == ['01', '02']
    assert select_teams(1, root=root) == ['01']
    with pytest.raises(ValueError):
        select_teams(0, root=root)


def test_round_api_and_independent_restart(local_teams):
    root, configs = local_teams
    a, b = configs.values()
    with Admin(['01', '02'], root=root) as admin:
        assert call(a, '/health') == call(b, '/health') == {'status': 'ok'}
        with pytest.raises(HTTPError) as error:
            call(b, '/run/status', token=a.token)
        assert error.value.code == 401
        admin.start_round(SCENARIO)
        first, second = ready(a, 'demo_auth'), ready(b, 'demo_auth')
        assert first['run_id'] != second['run_id']
        with pytest.raises(RuntimeError):
            admin.start_round(SCENARIO)
        result = call(a, '/run/action', {'run_id': first['run_id'], 'flow_id': 'demo_auth', 'answer': 'block_ip:203.0.113.50'})
        assert result['action'] == 'transition_requested'
        ready(a, 'demo_containment')
        assert ready(b, 'demo_auth')['run_id'] == second['run_id']
        admin.restart_team('01')
        assert ready(a, 'demo_auth')['run_id'] != first['run_id']
        assert ready(b, 'demo_auth')['run_id'] == second['run_id']
        admin.stop_all()
        assert all(s['status'] == 'stopped' for s in admin.status().values())
        assert call(a, '/health') == {'status': 'ok'}
    for config in configs.values():
        with instance_lock(config.directory):
            pass
        assert (config.directory / 'runs/history.json').exists()
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', config.port))


def test_port_conflict_releases_locks(local_teams):
    root, configs = local_teams
    with socket.socket() as occupied:
        occupied.bind(('127.0.0.1', configs['02'].port))
        occupied.listen()
        with pytest.raises(OSError):
            with Admin(['01', '02'], root=root):
                pass
    for config in configs.values():
        with instance_lock(config.directory):
            pass


def test_cleanup_pending_blocks_rounds_and_can_retry(local_teams, monkeypatch):
    root, configs = local_teams
    calls = []
    def clean(root, n):
        calls.append(n)
        if n == '02' and calls.count(n) == 1:
            raise RuntimeError('test failure')
        return 4
    monkeypatch.setattr('simulator.admin.clean_team', clean)
    with Admin(['01', '02'], root=root) as admin:
        admin.start_round(SCENARIO)
        with pytest.raises(RuntimeError):
            admin.clear_events()
        assert not calls
        admin.stop_all()
        result = admin.clear_events()
        assert result['01']['ok'] and not result['02']['ok']
        assert admin.pending_cleanup() == ['02']
        with pytest.raises(RuntimeError):
            admin.start_round(SCENARIO)
        with pytest.raises(RuntimeError):
            admin.restart_team('01')
    with Admin(['01', '02'], root=root) as admin:
        assert admin.pending_cleanup() == ['02']
        assert all(r['ok'] for r in admin.clear_events().values())
        assert not admin.pending_cleanup()
        admin.start_round(SCENARIO)
        assert all(s['status'] == 'running' for s in admin.status().values())
