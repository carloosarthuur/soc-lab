"""Explicit maintenance of one team's simulation events (not system indices)."""
import base64
import json
from pathlib import Path
import subprocess
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError
from dotenv import dotenv_values
from simulator.instance_config import InstanceConfig


def cleanup_pending(root, number):
    return Path(root) / 'instances' / f'team-{number}' / '.cleanup-pending'


def clean_team(root, number):
    root = Path(root).resolve()
    config = InstanceConfig.load(number, root=root)
    password = dotenv_values(config.directory / '.env', interpolate=False).get('ELASTIC_PASSWORD')
    if not password or password == 'CHANGE_ME':
        raise RuntimeError('Credenciais Elastic indisponíveis.')
    auth = base64.b64encode(f'elastic:{password}'.encode()).decode()
    opener = build_opener(ProxyHandler({}))
    def es(path, body=None):
        req = Request(f'http://127.0.0.1:{9199+int(number)}{path}',
                      data=None if body is None else json.dumps(body).encode(),
                      headers={'Authorization': f'Basic {auth}', 'Content-Type': 'application/json'})
        try:
            with opener.open(req, timeout=90) as response:
                return json.load(response)
        except HTTPError as error:
            raise RuntimeError(f'Elasticsearch HTTP {error.code}.') from None
        except OSError:
            raise RuntimeError('Elasticsearch indisponível ou timeout.') from None
    def compose(*args):
        try:
            result = subprocess.run(['bash', str(root / 'team-compose.sh'), number, *args], cwd=root,
                           check=True, timeout=120, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            return result.stdout
        except (subprocess.SubprocessError, OSError):
            raise RuntimeError(f'Falha no Compose ({args[0]}). Consulte os serviços da equipe.') from None
    events = config.directory / 'events'
    # Preflight before stopping or deleting anything.
    es('/_cluster/health')
    files = list(events.glob('*.jsonl'))
    if any(p.is_symlink() or not p.is_file() for p in files):
        raise RuntimeError('Arquivo de eventos inválido.')
    compose('stop', 'filebeat')
    # Fail closed: on any error, leave the marker and do not start a new Run.
    for path in files:
        path.unlink()
    # The registry lives in this team's named data volume. Reset only registry,
    # not the volume itself. A fresh registry cannot replay removed input files.
    compose('run', '--rm', '--no-deps', '--entrypoint', '/bin/sh', 'filebeat',
            '-c', 'rm -rf /usr/share/filebeat/data/registry')
    result = es('/soc-events-*/_delete_by_query?refresh=true&allow_no_indices=true&ignore_unavailable=true',
                {'query': {'match_all': {}}})
    if result.get('timed_out') or result.get('failures') or result.get('version_conflicts') or 'deleted' not in result:
        raise RuntimeError('Exclusão incompleta no Elasticsearch.')
    compose('up', '-d', '--no-deps', 'filebeat')
    if 'filebeat' not in compose('ps', '--status', 'running', '--services').splitlines():
        raise RuntimeError('Filebeat não está em execução após a limpeza.')
    count = es('/soc-events-*/_count?allow_no_indices=true&ignore_unavailable=true')
    if count.get('count') != 0 or count.get('_shards', {}).get('failed', 0):
        raise RuntimeError('Ainda existem eventos ou falhas na consulta de verificação.')
    return result['deleted']
