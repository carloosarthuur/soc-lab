import pytest
from simulator.access_setup import KEYS, prepare_secrets, provision_participant, ensure_data_view, investigation_features, FEATURE_GROUPS


def test_secrets_persistent_and_independent(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    for path in (a, b):
        path.write_text('ELASTIC_PASSWORD=original\n')
    x, y = prepare_secrets(a), prepare_secrets(b)
    assert x == prepare_secrets(a)
    assert x['ELASTIC_PASSWORD'] == 'original'
    assert all(x[k] != y[k] and len(x[k]) == 64 for k in (*KEYS, 'SOC_PARTICIPANT_PASSWORD'))
    assert a.stat().st_mode & 0o777 == 0o600


def test_invalid_existing_secret_is_preserved(tmp_path):
    p = tmp_path / '.env'
    p.write_text('KIBANA_SECURITY_KEY=invalid\n')
    with pytest.raises(ValueError):
        prepare_secrets(p)
    assert p.read_text() == 'KIBANA_SECURITY_KEY=invalid\n'


def test_restricted_role_and_user(tmp_path):
    p = tmp_path / '.env'
    p.write_text('COMPOSE_PROJECT_NAME=soc-lab-instance-02\nELASTIC_PORT=9201\nKIBANA_PORT=5602\nELASTIC_PASSWORD=admin\n')
    prepare_secrets(p)
    calls = []
    def fake(*args):
        calls.append(args)
        if args[1] == '/api/features':
            return [{'id': group[0], 'privileges': {'read': {}}} for group in FEATURE_GROUPS]
        if args[1] == '/api/data_views':
            return {'data_view': [{'title': 'soc-events-*', 'id': 'existing'}]}
        if args[1].endswith('_authenticate'):
            return {'username': 'equipe_02', 'roles': ['soc_lab_participant']}
        if args[1].endswith('_has_privileges'):
            return {'cluster': {'manage_security': False, 'manage': False}, 'index': {'soc-events-*': {
                'read': True, 'view_index_metadata': True, 'write': False, 'delete': False,
                'delete_index': False, 'manage': False}}}
    assert provision_participant(p, '02', fake) == 'equipe_02'
    assert calls[1][0] == 5602 and calls[2][0] == 9201
    assert calls[1][5]['elasticsearch']['cluster'] == []
    assert calls[1][5]['elasticsearch']['indices'][0]['privileges'] == ['read', 'view_index_metadata']
    assert calls[2][5]['roles'] == ['soc_lab_participant']
    assert calls[1][5]['kibana'] == [{'base': [], 'feature': {
        group[0]: ['read'] for group in FEATURE_GROUPS}, 'spaces': ['default']}]


def test_data_view_created_only_when_missing():
    calls = []
    def fake(*args):
        calls.append(args)
        if args[1] == '/api/data_views':
            return {'data_view': []}
        if args[1] == '/api/data_views/data_view':
            return {'data_view': {'id': 'new'}}
    ensure_data_view(5601, 'admin', fake)
    assert calls[1][5]['data_view'] == {'name': 'SOC Events', 'title': 'soc-events-*',
                                       'timeFieldName': '@timestamp', 'allowNoIndex': True}
    assert calls[2][5] == {'data_view_id': 'new', 'force': False}


def test_feature_allowlist_excludes_unrelated_features():
    features = [{'id': group[0], 'privileges': {'read': {}}} for group in FEATURE_GROUPS]
    features += [{'id': name, 'privileges': {'read': {}}} for name in ('dev_tools', 'fleet', 'ml', 'securitySolutionAssistant')]
    assert set(investigation_features(features)) == {group[0] for group in FEATURE_GROUPS}


def test_missing_feature_fails_without_broad_grant():
    with pytest.raises(RuntimeError, match='discover'):
        investigation_features([])
