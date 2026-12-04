"""Tests for folder (group) alias resolution — lazy, scoped, cached."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pytest

from src.group_aliases import AliasCache, AliasResolver
from src.rule_runner import run_rule_with_report
from src.tstsuite import load, load_cases, run_tst_case


class _Group:
    def __init__(self, name, parent='', aliases=None):
        self.name = name
        self.id = name  # tests use the display name as the id for convenience
        self.parent = parent
        self.aliases = aliases or []


def _literal_alias(name, value):
    return {'name': name, 'chain': [{'cmdlet': 'literal', 'args': {'value': value}}]}


def _use_alias(name):
    return {'cmdlet': 'use-alias', 'args': {'name': name}}


def _literal(value):
    return {'cmdlet': 'literal', 'args': {'value': value}}


# ---- AliasResolver ----------------------------------------------------------

def test_resolver_resolves_lazily_and_caches():
    resolver = AliasResolver([_Group('Root', '', [_literal_alias('a', 1)])])
    first = resolver.resolve('Root', 'a')
    assert first == 1
    assert resolver.resolve('Root', 'a') is first


def test_resolver_child_inherits_parent_alias():
    groups = [
        _Group('Root', '', [_literal_alias('a', 1)]),
        _Group('Child', 'Root'),
    ]
    resolver = AliasResolver(groups)
    assert resolver.resolve('Child', 'a') == 1


def test_resolver_child_shadows_parent_alias():
    groups = [
        _Group('Root', '', [_literal_alias('x', 1)]),
        _Group('Child', 'Root', [_literal_alias('x', 2)]),
    ]
    resolver = AliasResolver(groups)
    assert resolver.resolve('Child', 'x') == 2
    assert resolver.resolve('Root', 'x') == 1


def test_resolver_sibling_aliases_do_not_collide():
    groups = [
        _Group('Root', '', [_literal_alias('x', 0)]),
        _Group('A', 'Root', [_literal_alias('x', 1)]),
        _Group('B', 'Root', [_literal_alias('x', 2)]),
    ]
    resolver = AliasResolver(groups)
    assert resolver.resolve('A', 'x') == 1
    assert resolver.resolve('B', 'x') == 2
    assert resolver.resolve('Root', 'x') == 0


def test_resolver_shares_parent_alias_value_across_descendants():
    groups = [
        _Group('Root', '', [_literal_alias('x', [1, 2, 3])]),
        _Group('A', 'Root'),
        _Group('B', 'Root'),
    ]
    resolver = AliasResolver(groups)
    assert resolver.resolve('A', 'x') is resolver.resolve('B', 'x')


def test_resolver_alias_visible_to_descendants_only():
    groups = [
        _Group('Root', '', [_literal_alias('root_alias', 1)]),
        _Group('Child', 'Root', [_literal_alias('child_alias', 2)]),
    ]
    resolver = AliasResolver(groups)
    assert resolver.resolve('Child', 'root_alias') == 1
    with pytest.raises(ValueError):
        resolver.resolve('Root', 'child_alias')


def test_resolver_unknown_group_or_alias_raises():
    resolver = AliasResolver([_Group('Root', '', [_literal_alias('a', 1)])])
    with pytest.raises(ValueError):
        resolver.resolve('Ghost', 'a')
    with pytest.raises(ValueError):
        resolver.resolve('Root', 'missing')


def test_resolver_nested_use_alias_resolves_lexically():
    groups = [
        _Group('Root', '', [_literal_alias('x', 42)]),
        _Group('Child', 'Root', [{'name': 'y', 'chain': [_use_alias('x')]}]),
    ]
    resolver = AliasResolver(groups)
    assert resolver.resolve('Child', 'y') == 42


def test_resolver_cycle_raises():
    groups = [
        _Group('Root', '', [
            {'name': 'a', 'chain': [_use_alias('b')]},
            {'name': 'b', 'chain': [_use_alias('a')]},
        ]),
    ]
    resolver = AliasResolver(groups)
    with pytest.raises(Exception, match='cycle'):
        resolver.resolve('Root', 'a')


# ---- run_rule_with_report + aliases ----------------------------------------

def test_run_rule_with_report_resolves_use_alias():
    groups = [_Group('Root', '', [_literal_alias('expected', 42)])]
    resolver = AliasResolver(groups)
    rule = {
        'group': 'Root',
        'left': [_use_alias('expected')],
        'op': 'cmp-eq',
        'right': [_literal(42)],
    }
    assert run_rule_with_report(rule, aliases=resolver)[0] is True


def test_run_rule_with_report_use_alias_outside_scope_raises():
    rule = {
        'group': '',
        'left': [_use_alias('expected')],
        'op': 'cmp-eq',
        'right': [_literal(42)],
    }
    with pytest.raises(Exception):
        run_rule_with_report(rule, aliases=AliasResolver(
            [_Group('Root', '', [_literal_alias('expected', 42)])]
        ))


# ---- load / load_cases ------------------------------------------------------

YAML = """\
groups:
  - name: Data
    aliases:
      - name: expected
        chain:
          - cmdlet: literal
            args:
              value: 42
rules:
  - name: ungrouped
    op: cmp-eq
    left:
      - cmdlet: literal
        args:
          value: expected
    right:
      - cmdlet: literal
        args:
          value: expected
  - name: grouped
    group: Data
    op: cmp-eq
    left:
      - cmdlet: use-alias
        args:
          name: expected
    right:
      - cmdlet: literal
        args:
          value: 42
"""


def test_load_returns_rules_and_resolver(tmp_path):
    db_file = tmp_path / 'project.yaml'
    db_file.write_text(YAML, encoding='utf-8')

    rules, resolver = load(str(db_file))
    by_name = {rule.name: rule for rule in rules}
    assert set(by_name) == {'ungrouped', 'grouped'}
    # `Data`'s technical id is the slug `data` (ids are auto-generated from names).
    assert resolver.resolve('data', 'expected') == 42


def test_load_cases_yields_flat_rule_list_without_substitution(tmp_path):
    db_file = tmp_path / 'project.yaml'
    db_file.write_text(YAML, encoding='utf-8')

    cases = list(load_cases(str(db_file)))
    by_name = {case.name: case for case in cases}

    # A string arg equal to an alias name is now a plain literal — no inlining.
    assert by_name['ungrouped'].left[0]['args']['value'] == 'expected'
    # The grouped rule still carries the explicit use-alias cmdlet.
    assert by_name['grouped'].left[0]['cmdlet'] == 'use-alias'


def test_run_tst_case_with_aliases(tmp_path):
    db_file = tmp_path / 'project.yaml'
    db_file.write_text(YAML, encoding='utf-8')

    rules, resolver = load(str(db_file))
    grouped = next(r for r in rules if r.name == 'grouped')
    assert run_tst_case(grouped, aliases=resolver) is None


# ---- AliasCache -------------------------------------------------------------

class _DbFile:
    def __init__(self, groups):
        self._groups = groups

    def list_groups(self):
        return list(self._groups)


def test_alias_cache_resolves_and_invalidates():
    groups = [_Group('Root', '', [_literal_alias('x', 1)])]
    cache = AliasCache(_DbFile(groups))
    assert cache.resolve('Root', 'x') == 1

    # Mutate the folder's aliases and invalidate: the next resolve sees the
    # new value instead of a stale cached one.
    groups[0].aliases = [_literal_alias('x', 2)]
    cache.invalidate()
    assert cache.resolve('Root', 'x') == 2
