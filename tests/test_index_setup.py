import pytest

from simulator.core.event_fields import FIELD_TYPES
from simulator.index_setup import (TYPES, TEMPLATE_NAME, field_type,
                                   install_template, mismatches, template_body)


def config(tmp_path, team='02'):
    p = tmp_path / '.env'
    p.write_text(f'ELASTIC_PORT={9199+int(team)}\n'
                 f'COMPOSE_PROJECT_NAME=soc-lab-instance-{team}\nELASTIC_PASSWORD=test\n')
    return p


def test_template_covers_all_optional_fields():
    assert set(FIELD_TYPES) <= set(TYPES)
    for name, kind in FIELD_TYPES.items():
        if kind in ('ip', 'ip_list'):
            assert TYPES[name] == 'ip'
        elif kind in ('long', 'port', 'status'):
            assert TYPES[name] == 'long'
        else:
            assert TYPES[name] in ('keyword', 'wildcard')
    body = template_body()
    assert body['index_patterns'] == ['soc-events-*']
    assert 'data_stream' not in body
    assert not mismatches(body['template']['mappings'])


def test_important_base_types():
    m = template_body()['template']['mappings']
    for name, kind in {'@timestamp': 'date', 'source.ip': 'ip',
                       'event.category': 'keyword', 'host.name': 'keyword',
                       'message': 'match_only_text'}.items():
        assert field_type(m, name) == kind


def test_install_and_warn_without_touching_existing_indices(tmp_path):
    calls = []
    def fake(port, path, user, password, method, body):
        calls.append((port, path, method))
        assert user == 'elastic' and password == 'test'
        if method == 'PUT':
            assert body == template_body()
            return {'acknowledged': True}
        if method == 'POST':
            return {'template': template_body()['template']}
        return {'soc-events-2026.12.06': {'mappings': {}},
                'soc-events-2026.12.07': template_body()['template']}
    assert install_template(config(tmp_path), '02', fake) == ['soc-events-2026.12.06']
    assert calls == [(9201, '/_index_template/' + TEMPLATE_NAME, 'PUT'),
                     (9201, '/_index_template/_simulate_index/soc-events-2099.01.01', 'POST'),
                     (9201, '/soc-events-*/_mapping?allow_no_indices=true&ignore_unavailable=true', 'GET')]


def test_wrong_team_rejected_before_requests(tmp_path):
    with pytest.raises(ValueError):
        install_template(config(tmp_path), '01', lambda *args: pytest.fail('network call'))


@pytest.mark.parametrize('acknowledged', [False, True])
def test_rejects_failed_install_or_incompatible_template(tmp_path, acknowledged):
    def fake(port, path, user, password, method, body):
        if method == 'PUT':
            return {'acknowledged': acknowledged}
        if method == 'POST':
            return {'template': {'mappings': {}}}
        pytest.fail('should not proceed')
    with pytest.raises(RuntimeError):
        install_template(config(tmp_path), '02', fake)
