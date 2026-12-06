import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from simulator.core.run_manager import RunManager
from simulator.instance_config import InstanceConfig, instance_lock


@pytest.fixture
def prepared(tmp_path):
    root = tmp_path / 'repo with spaces'
    root.mkdir()
    source = Path(__file__).resolve().parents[1]
    for file in ('setup.sh', 'provision-teams.sh', 'team-compose.sh'):
        shutil.copyfile(source / file, root / file)
    subprocess.run(['bash', str(root / 'setup.sh'), '--teams', '2', '--prepare-only'],
                   check=True, capture_output=True, cwd=tmp_path)
    return root


def test_prepare_only_creates_data_not_copies_and_preserves_existing(prepared):
    first = prepared / 'instances' / 'team-01'
    assert {p.name for p in first.iterdir()} == {'.env', 'events', 'runs'}
    original = (first / '.env').read_text().replace('SOC_ACTION_TOKEN=CHANGE_ME', 'SOC_ACTION_TOKEN=local-test')
    (first / '.env').write_text(original)
    history = first / 'runs' / 'history.json'
    history.write_text('{}')
    subprocess.run(['bash', str(prepared / 'setup.sh'), '--teams', '2', '--prepare-only'],
                   check=True, capture_output=True)
    assert (first / '.env').read_text() == original
    assert history.read_text() == '{}'
    assert not (prepared / '.env').exists()
    assert (first / '.env').stat().st_mode & 0o777 == 0o600


def test_config_separates_ports_and_tokens(prepared, monkeypatch):
    for n in (1, 2):
        env = prepared / 'instances' / f'team-{n:02d}' / '.env'
        env.write_text(env.read_text().replace('SOC_ACTION_TOKEN=CHANGE_ME', f'SOC_ACTION_TOKEN=test-{n}'))
    monkeypatch.setenv('SOC_API_PORT', '9999')
    monkeypatch.setenv('SOC_ACTION_TOKEN', 'unrelated')
    a, b = [InstanceConfig.load(n, root=prepared) for n in (1, 2)]
    assert (a.port, b.port) == (8000, 8001)
    assert (a.token, b.token) == ('test-1', 'test-2')
    with pytest.raises(ValueError):
        InstanceConfig.load('../02', root=prepared)
    with pytest.raises(ValueError):
        InstanceConfig.load(3, root=prepared)


def test_two_managers_share_code_not_events_or_history(tmp_path, make_flow, make_scenario):
    managers = [RunManager(tmp_path / f'team-{n:02d}') for n in (1, 2)]
    for n, manager in enumerate(managers, 1):
        event = dict(delay=0, user=f'team-{n}', source_ip='203.0.113.50', outcome='success')
        manager.start(make_scenario([make_flow(events=[event])]))
    for n, manager in enumerate(managers, 1):
        manager.wait()
        assert manager.get_status() == 'completed'
        directory = tmp_path / f'team-{n:02d}'
        records = [json.loads(line) for line in (directory / 'events' / 'simulated_events.jsonl').read_text().splitlines()]
        assert [record['user']['name'] for record in records] == [f'team-{n}']
        history = json.loads((directory / 'runs' / 'history.json').read_text())
        assert set(history) == {manager.get_run_info()['run_id']}
        assert managers[1 if n == 1 else 0].get_run_info()['run_id'] not in history


def test_single_process_lock_per_team(prepared):
    a, b = [InstanceConfig.load(n, root=prepared) for n in (1, 2)]
    with instance_lock(a.directory), instance_lock(b.directory):
        with pytest.raises(ValueError):
            with instance_lock(a.directory):
                pass
    with instance_lock(a.directory):
        pass


def test_compose_uses_central_file_and_correct_instance(prepared, tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    docker = bin_dir / 'docker'
    docker.write_text('#!/usr/bin/env python3\nimport os,json,sys\nprint(json.dumps([sys.argv[1:],os.environ["SOC_EVENTS_DIR"],os.environ["SOC_FILEBEAT_CONFIG"],os.environ.get("ELASTIC_PORT")]))\n')
    docker.chmod(0o700)
    env = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}', ELASTIC_PORT='9999')
    output = subprocess.check_output(['bash', str(prepared / 'team-compose.sh'), '02', 'ps'],
                                     text=True, env=env)
    args, events, config, leaked_port = json.loads(output)
    assert args == ['compose', '--project-directory', str(prepared), '--env-file',
                    str(prepared / 'instances/team-02/.env'), '-f', str(prepared / 'docker-compose.yml'),
                    '-p', 'soc-lab-instance-02', 'ps']
    assert events == str(prepared / 'instances/team-02/events')
    assert config == str(prepared / 'filebeat/filebeat.yml')
    assert leaked_port is None
