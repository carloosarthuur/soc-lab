import json
from types import SimpleNamespace
from io import BytesIO

from simulator import event_cleanup as cleanup


def test_cleanup_scopes_files_and_indices(tmp_path, monkeypatch):
    directory = tmp_path / 'instances/team-01'
    (directory / 'events').mkdir(parents=True)
    (directory / 'runs').mkdir()
    (directory / '.env').write_text('ELASTIC_PASSWORD=test-password\n')
    event = directory / 'events/simulated_events.jsonl'
    event.write_text('{}\n')
    history = directory / 'runs/history.json'
    history.write_text('{}')
    monkeypatch.setattr(cleanup.InstanceConfig, 'load', lambda *a, **k: SimpleNamespace(directory=directory))
    calls = []
    def compose(args, **kwargs):
        calls.append(tuple(args[3:]))
        assert args[2] == '01'
        if args[3] == 'stop':
            assert event.exists()
        if args[3] == 'run':
            assert not event.exists()
        return SimpleNamespace(stdout='filebeat\n' if args[3] == 'ps' else '')
    def es(req, timeout):
        path = req.full_url.split(':9200')[1]
        calls.append(path)
        if '_delete_by_query' in path:
            assert json.loads(req.data) == {'query': {'match_all': {}}}
            assert not event.exists()
            data = {'deleted': 3, 'failures': [], 'timed_out': False, 'version_conflicts': 0}
        elif '_count' in path:
            data = {'count': 0, '_shards': {'failed': 0}}
        else:
            data = {'status': 'yellow'}
        return BytesIO(json.dumps(data).encode())
    monkeypatch.setattr(cleanup.subprocess, 'run', compose)
    monkeypatch.setattr(cleanup, 'build_opener', lambda *a: SimpleNamespace(open=es))
    assert cleanup.clean_team(tmp_path, '01') == 3
    assert history.read_text() == '{}'
    assert not event.exists()
    assert calls[0] == '/_cluster/health'
    assert calls[1] == ('stop', 'filebeat')
    assert calls[3].startswith('/soc-events-*/_delete_by_query')
    assert calls[-1].startswith('/soc-events-*/_count')
