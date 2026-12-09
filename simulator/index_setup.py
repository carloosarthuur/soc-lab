"""Install the SOC Lab event mappings before starting Filebeat."""
import re
import sys
from pathlib import Path

from simulator.access_setup import read_env, request

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_NAME = 'soc-lab-events-ecs'
PATTERN = 'soc-events-*'

# ECS 8.17 subset used by the Engine and event_factory, plus Filebeat metadata
# and local soc.* fields. Keep in sync with core/event_fields.py.
TYPES = {
    '@timestamp': 'date', 'ecs.version': 'keyword',
    'message': 'match_only_text',
    **{f'event.{name}': 'keyword' for name in (
        'kind', 'category', 'type', 'action', 'outcome', 'dataset', 'provider', 'id', 'code')},
    'source.ip': 'ip', 'source.port': 'long', 'source.bytes': 'long',
    'destination.ip': 'ip', 'destination.port': 'long', 'destination.bytes': 'long',
    'host.name': 'keyword', 'host.ip': 'ip',
    'user.name': 'keyword', 'user.email': 'keyword',
    'process.name': 'keyword', 'process.executable': 'keyword',
    'process.pid': 'long', 'process.command_line': 'wildcard',
    'file.name': 'keyword', 'file.path': 'keyword', 'file.extension': 'keyword',
    'file.size': 'long', 'email.message_id': 'wildcard', 'email.subject': 'keyword',
    'email.from.address': 'keyword', 'email.to.address': 'keyword',
    'network.bytes': 'long', 'network.transport': 'keyword',
    'network.protocol': 'keyword', 'network.direction': 'keyword',
    'url.path': 'wildcard', 'url.domain': 'keyword',
    'http.request.method': 'keyword', 'http.response.status_code': 'long',
    'soc.session.id': 'keyword', 'soc.repository.name': 'keyword',
    **{f'agent.{name}': 'keyword' for name in ('id', 'ephemeral_id', 'name', 'type', 'version')},
    'input.type': 'keyword', 'log.file.path': 'keyword', 'log.offset': 'long',
}
TEXT_SUBFIELDS = {'user.name', 'process.name', 'process.executable',
                  'process.command_line', 'file.name', 'file.path', 'email.subject'}


def template_body():
    properties = {}
    for field, kind in TYPES.items():
        parts = field.split('.')
        current = properties
        for part in parts[:-1]:
            current = current.setdefault(part, {'properties': {}})['properties']
        definition = {'type': kind}
        if field in TEXT_SUBFIELDS:
            definition['fields'] = {'text': {'type': 'match_only_text'}}
        current[parts[-1]] = definition
    return {'index_patterns': [PATTERN], 'priority': 150, 'version': 1,
            '_meta': {'description': 'SOC Lab ECS event mappings'},
            'template': {'mappings': {'properties': properties}}}


def field_type(mapping, field):
    node = mapping
    for part in field.split('.'):
        node = node.get('properties', {}).get(part, {})
    return node.get('type')


def mismatches(mapping):
    return [name for name, kind in TYPES.items() if field_type(mapping, name) != kind]


def install_template(path, team, call=request):
    env = read_env(path)
    if team == 'legacy':
        port = 9200
    elif re.fullmatch(r'0[1-9]|[1-9][0-9]', team):
        port = 9199 + int(team)
        if (env.get('ELASTIC_PORT') != str(port) or
                env.get('COMPOSE_PROJECT_NAME') != f'soc-lab-instance-{team}'):
            raise ValueError('Configuração da instância não corresponde à equipe.')
    else:
        raise ValueError('Equipe inválida.')
    password = env.get('ELASTIC_PASSWORD')
    if not password or password == 'CHANGE_ME':
        raise ValueError('Credencial Elasticsearch não preparada.')

    def es(path, method='GET', body=None):
        return call(port, path, 'elastic', password, method, body)

    response = es(f'/_index_template/{TEMPLATE_NAME}', 'PUT', template_body())
    if response.get('acknowledged') is not True:
        raise RuntimeError('Instalação do template não confirmada.')
    # Verify the effective template, not just the saved definition.
    simulated = es('/_index_template/_simulate_index/soc-events-2099.01.01', 'POST')
    mapping = simulated.get('template', {}).get('mappings', {})
    missing = mismatches(mapping)
    if missing:
        raise RuntimeError('Template efetivo incompatível: ' + ', '.join(missing))
    # Existing indices are NOT modified. Missing fields in old indices also
    # require attention: dynamic mapping could infer an incompatible type later.
    existing = es('/soc-events-*/_mapping?allow_no_indices=true&ignore_unavailable=true')
    return sorted(name for name, data in existing.items()
                  if mismatches(data.get('mappings', {})))


def main():
    try:
        team, = sys.argv[1:]
        if team == 'legacy':
            path = ROOT / '.env'
            parts = (path,)
        elif re.fullmatch(r'0[1-9]|[1-9][0-9]', team):
            directory = ROOT / 'instances' / f'team-{team}'
            path = directory / '.env'
            parts = (directory.parent, directory, path)
        else:
            raise ValueError('Equipe inválida.')
        if any(p.is_symlink() for p in parts) or not path.is_file():
            raise ValueError('Diretório de configuração inválido.')
        old = install_template(path, team)
        print(f'[OK] Template ECS validado: {team}')
        if old:
            print('ATENÇÃO: índices anteriores com mapeamento incompleto/incompatível: '
                  + ', '.join(old))
            print('Nenhum índice foi alterado; a migração/limpeza requer decisão separada.')
        return 0
    except Exception as error:
        # Avoid dumping network bodies or credentials.
        detail = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        print('ERRO no template SOC Lab: ' + detail, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
