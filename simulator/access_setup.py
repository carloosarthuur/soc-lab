"""Provisionamento local de credenciais e permissões das equipes."""
import base64
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]
KEYS = ('KIBANA_SECURITY_KEY', 'KIBANA_SAVED_OBJECTS_KEY', 'KIBANA_REPORTING_KEY')
ROLE = 'soc_lab_participant'
# Explicit allowlist for the Elastic 9.x investigation features.
FEATURE_GROUPS = (
    ('discover_v2', 'discover'),
    ('dashboard_v2', 'dashboard'),
    ('visualize_v2', 'visualize'),
    ('siemV5', 'siemV4', 'siem'),
    ('securitySolutionTimeline',),
    ('securitySolutionRulesV4', 'securitySolutionRulesV3'),
    ('securitySolutionAlertsV1',),
)


def investigation_features(features):
    available = {feature['id']: feature for feature in features}
    selected = {}
    for group in FEATURE_GROUPS:
        for name in group:
            feature = available.get(name, {})
            if feature.get('privileges', {}).get('read') is not None:
                selected[name] = ['read']
                break
        else:
            raise RuntimeError(f'Funcionalidade de investigação sem privilégio read: {group[0]}')
    return selected


def read_env(path):
    values = {}
    for line in path.read_text().splitlines():
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        if key in values:
            raise ValueError(f'Variável duplicada: {key}')
        values[key] = value.strip().strip('"').strip("'")
    return values


def prepare_secrets(path, participant=True):
    values = read_env(path)
    names = (*KEYS, 'SOC_PARTICIPANT_PASSWORD') if participant else KEYS
    updates = {}
    for key in names:
        value = values.get(key)
        if not value or value == 'CHANGE_ME':
            updates[key] = secrets.token_hex(32)
        elif not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', value):
            raise ValueError(f'Valor inválido em {key}; não será substituído.')
    if updates:
        lines = [line for line in path.read_text().splitlines()
                 if line.split('=', 1)[0] not in updates]
        lines.extend(f'{key}={value}' for key, value in updates.items())
        with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            try:
                os.fchmod(f.fileno(), 0o600)
                f.write('\n'.join(lines) + '\n')
                f.flush()
                os.fsync(f.fileno())
                os.replace(temp, path)
            finally:
                temp.unlink(missing_ok=True)
    os.chmod(path, 0o600)
    return read_env(path)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(port, path, username, password, method='GET', body=None, expected=(200,)):
    # Sem proxy ou redirects: segredos administrativos nunca saem do loopback.
    auth = base64.b64encode(f'{username}:{password}'.encode()).decode()
    headers = {'Authorization': 'Basic ' + auth, 'kbn-xsrf': 'soc-lab',
               'Content-Type': 'application/json'}
    req = Request(f'http://127.0.0.1:{port}{path}', headers=headers,
                  data=None if body is None else json.dumps(body).encode(), method=method)
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=45) as response:
            code, data = response.status, response.read()
    except HTTPError as error:
        code, data = error.code, error.read()
    if code not in expected:
        raise RuntimeError(f'{method} {path}: HTTP {code}')
    return json.loads(data) if data and code < 300 else None


def provision_participant(path, team, call=request):
    values = read_env(path)
    es, kb = 9199 + int(team), 5600 + int(team)
    for key, expected in {'COMPOSE_PROJECT_NAME': f'soc-lab-instance-{team}',
                          'ELASTIC_PORT': str(es), 'KIBANA_PORT': str(kb)}.items():
        if values.get(key) != expected:
            raise ValueError(f'Configuração incompatível: {key}')
    admin_password = values['ELASTIC_PASSWORD']
    password = values['SOC_PARTICIPANT_PASSWORD']
    if admin_password == 'CHANGE_ME' or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', password):
        raise ValueError('Credenciais não preparadas.')
    username = f'equipe_{team}'
    features = investigation_features(call(kb, '/api/features', 'elastic', admin_password))
    role = {'elasticsearch': {'cluster': [], 'indices': [
        {'names': ['soc-events-*'], 'privileges': ['read', 'view_index_metadata']}]},
        'kibana': [{'base': [], 'feature': features, 'spaces': ['default']}]}
    call(kb, f'/api/security/role/{ROLE}', 'elastic', admin_password,
         'PUT', role, (204,))
    call(es, f'/_security/user/{username}', 'elastic', admin_password,
         'PUT', {'password': password, 'roles': [ROLE], 'enabled': True})
    authenticated = call(es, '/_security/_authenticate', username, password)
    if authenticated.get('username') != username or authenticated.get('roles') != [ROLE]:
        raise RuntimeError('Conta de participante não corresponde ao perfil esperado.')
    # Verifica privilégios sem efetuar operações de escrita ou exclusão.
    perms = call(es, '/_security/user/_has_privileges', username, password, 'POST', {
        'cluster': ['manage_security', 'manage'],
        'index': [{'names': ['soc-events-*'], 'privileges': [
            'read', 'view_index_metadata', 'write', 'delete', 'delete_index', 'manage']}]
    })
    idx = perms['index']['soc-events-*']
    if (not idx['read'] or not idx['view_index_metadata'] or
            any(idx[k] for k in ('write', 'delete', 'delete_index', 'manage')) or
            any(perms['cluster'].values())):
        raise RuntimeError('Privilégios do participante não correspondem ao perfil restrito.')
    ensure_data_view(kb, admin_password, call)
    return username


def ensure_data_view(port, password, call=request):
    """Reaproveita um Data View existente; não altera os objetos do administrador."""
    views = call(port, '/api/data_views', 'elastic', password)['data_view']
    for view in views:
        if view.get('title') == 'soc-events-*':
            view_id = view['id']
            break
    else:
        created = call(port, '/api/data_views/data_view', 'elastic', password, 'POST', {
            'data_view': {'name': 'SOC Events', 'title': 'soc-events-*',
                          'timeFieldName': '@timestamp', 'allowNoIndex': True},
            'override': False
        })
        view_id = created['data_view']['id']
    call(port, '/api/data_views/default', 'elastic', password, 'POST', {
        'data_view_id': view_id, 'force': False})


def main():
    try:
        mode, team = sys.argv[1:]
        if team == 'legacy' and mode == 'keys':
            prepare_secrets(ROOT / '.env', participant=False)
        elif re.fullmatch(r'0[1-9]|[1-9][0-9]', team):
            directory = ROOT / 'instances' / f'team-{team}'
            path = directory / '.env'
            if any(p.is_symlink() for p in (directory.parent, directory, path)) or not path.is_file():
                raise ValueError('Diretório de equipe inválido.')
            if mode == 'keys':
                prepare_secrets(path)
            elif mode == 'participant':
                user = provision_participant(path, team)
                print(f'[OK] Usuário restrito {user} validado. Senha em SOC_PARTICIPANT_PASSWORD da equipe.')
            else:
                raise ValueError('Modo inválido.')
        else:
            raise ValueError('Equipe inválida.')
    except Exception as error:
        # Não imprime payload, headers ou credenciais, mesmo em erro de rede.
        print(f'ERRO de provisionamento de acesso: {type(error).__name__}: '
              f'{error if isinstance(error, (RuntimeError, ValueError)) and not isinstance(error, json.JSONDecodeError) else "consulte os serviços"}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
