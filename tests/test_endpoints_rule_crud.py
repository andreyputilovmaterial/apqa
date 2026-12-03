"""Tests for the rule CRUD HTTP endpoint (/qc/rules...)."""

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pytest

from src.db_processors import DBFile
from src.frontend.endpoints_qcrules.rule_crud import handle_rule_crud
from src.webserver_engine.webserve.src.common_defs import WebResponse


class FakeRequest:
    """Minimal stand-in for BaseHTTPRequestHandler."""

    def __init__(self, method, path, body=b''):
        self.command = method
        self.path = path
        self.headers = {}
        self._body = body
        self.request_body = self

    def read(self):
        return self._body


@pytest.fixture
def config(tmp_path):
    db_file = tmp_path / 'projects.yaml'
    db_file.write_text('[]', encoding='utf-8')
    return {'iface': {'WebResponse': WebResponse, 'db_file': DBFile(str(db_file))}}


def call(config, method, path, body=None):
    if body is None:
        raw = b''
    elif isinstance(body, dict):
        raw = json.dumps(body).encode('utf-8')
    else:
        raw = body
    resp = handle_rule_crud(FakeRequest(method, path, raw), {'added_data': '/qc/rules'}, config)
    data = json.loads(resp.body) if resp.body else None
    return resp.status_code, data


def test_list_empty(config):
    status, data = call(config, 'GET', '/qc/rules')
    assert status == 200
    assert data == {'rules': []}


def test_create_and_list(config):
    status, data = call(config, 'POST', '/qc/rules', {'name': 'r1', 'op': 'cmp-eq'})
    assert status == 201
    assert data['rule']['name'] == 'r1'
    assert data['rule']['id'] == 'r1'

    status, data = call(config, 'GET', '/qc/rules')
    assert status == 200
    assert [r['name'] for r in data['rules']] == ['r1']
    assert [r['id'] for r in data['rules']] == ['r1']


def test_create_duplicate_id_returns_400(config):
    status, data = call(config, 'POST', '/qc/rules', {'name': 'r1'})
    assert status == 201
    status, data = call(config, 'POST', '/qc/rules', {'name': 'r1'})
    assert status == 400
    assert 'already exists' in data['error']


def test_create_explicit_duplicate_id_returns_400(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    status, data = call(config, 'POST', '/qc/rules', {'name': 'different', 'id': 'r1'})
    assert status == 400
    assert 'already exists' in data['error']


def test_create_missing_name(config):
    status, data = call(config, 'POST', '/qc/rules', {'op': 'cmp-eq'})
    assert status == 400


def test_create_invalid_json(config):
    status, data = call(config, 'POST', '/qc/rules', b'{not json')
    assert status == 400


def test_get_rule(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1', 'op': 'cmp-eq'})
    status, data = call(config, 'GET', '/qc/rules/r1')
    assert status == 200
    assert data['rule']['op'] == 'cmp-eq'


def test_get_rule_missing(config):
    status, data = call(config, 'GET', '/qc/rules/nope')
    assert status == 404


def test_update_rule(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1', 'op': 'cmp-eq'})
    status, data = call(config, 'PUT', '/qc/rules/r1', {'op': 'cmp-lt'})
    assert status == 200
    assert data['rule']['op'] == 'cmp-lt'


def test_update_rule_rejects_id_change(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    status, data = call(config, 'PUT', '/qc/rules/r1', {'id': 'r2'})
    assert status == 400


def test_delete_rule(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    status, data = call(config, 'DELETE', '/qc/rules/r1')
    assert status == 200
    assert data['rule']['name'] == 'r1'

    status, data = call(config, 'GET', '/qc/rules/r1')
    assert status == 404


def test_delete_rule_missing(config):
    status, data = call(config, 'DELETE', '/qc/rules/nope')
    assert status == 404


def test_rename_rule(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    status, data = call(config, 'POST', '/qc/rules/r1/rename', {'new_name': 'r2'})
    assert status == 200
    assert data['rule']['name'] == 'r2'
    assert data['rule']['id'] == 'r1'


def test_rename_rule_allows_duplicate_display_name(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    call(config, 'POST', '/qc/rules', {'name': 'r2'})
    status, data = call(config, 'POST', '/qc/rules/r1/rename', {'new_name': 'r2'})
    assert status == 200
    assert data['rule']['name'] == 'r2'
    assert data['rule']['id'] == 'r1'


def test_rename_rule_missing_new_name(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    status, data = call(config, 'POST', '/qc/rules/r1/rename', {})
    assert status == 400


def test_unknown_method(config):
    status, data = call(config, 'PATCH', '/qc/rules')
    assert status == 405


def test_unknown_path(config):
    status, data = call(config, 'GET', '/qc/rules/r1/extra')
    assert status == 405


def test_create_rule_with_group(config):
    config['iface']['db_file'].add_group({'name': 'Data'})
    status, data = call(config, 'POST', '/qc/rules', {'name': 'r1', 'group': 'Data'})
    assert status == 201
    assert data['rule']['group'] == 'data'


def test_create_rule_with_missing_group(config):
    status, data = call(config, 'POST', '/qc/rules', {'name': 'r1', 'group': 'Nope'})
    assert status == 400


def test_update_rule_with_missing_group(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    status, data = call(config, 'PUT', '/qc/rules/r1', {'group': 'Nope'})
    assert status == 400


def test_update_rule_with_group(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1'})
    config['iface']['db_file'].add_group({'name': 'Data'})
    status, data = call(config, 'PUT', '/qc/rules/r1', {'group': 'Data'})
    assert status == 200
    assert data['rule']['group'] == 'data'


def test_duplicate_rule(config):
    call(config, 'POST', '/qc/rules', {'name': 'r1', 'op': 'cmp-eq'})

    status, data = call(config, 'POST', '/qc/rules/r1/duplicate')

    assert status == 201
    assert data['rule']['id'] == 'r1-2'
    assert data['rule']['name'] == 'r1'
    assert data['rule']['op'] == 'cmp-eq'

    status, data = call(config, 'GET', '/qc/rules')
    assert status == 200
    assert [r['id'] for r in data['rules']] == ['r1', 'r1-2']


def test_duplicate_rule_missing(config):
    status, data = call(config, 'POST', '/qc/rules/nope/duplicate')
    assert status == 404


def test_duplicate_rule_places_copy_right_after_original(config):
    for name in ('a', 'b', 'c'):
        call(config, 'POST', '/qc/rules', {'name': name})

    status, data = call(config, 'POST', '/qc/rules/b/duplicate')
    assert status == 201
    assert data['rule']['id'] == 'b-2'

    status, data = call(config, 'GET', '/qc/rules')
    assert status == 200
    orders = {r['id']: (r['meta'] or {}).get('order') for r in data['rules']}
    assert orders['a'] < orders['b'] < orders['b-2'] < orders['c']
