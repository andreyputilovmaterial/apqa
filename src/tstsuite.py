
import os

from collections.abc import Iterable

from .db_processors import DBFile
from .group_aliases import AliasResolver
from .rule_runner import run_rule_with_report
from .cmdlets.diagnostic import format_notes


DB_FILE_ENV_VAR_NAME = "APQA_DB_FILE"



def read_resource_path_from_env():
    db_file = os.environ.get(DB_FILE_ENV_VAR_NAME)
    if not db_file:
        # raise RuntimeError("APQA_DB_FILE environment variable is not set")
        return None
    return db_file


def load(resource_path=None):
    """Load the project and return ``(rules, alias_resolver)``.

    The alias resolver is built once and shared by every rule in the run, so a
    folder alias is resolved (and cached) on first use and reused by every rule
    that references it.
    """
    if resource_path is None:
        resource_path = read_resource_path_from_env()
    if not resource_path:
        raise RuntimeError('db_file resource_path is not provided')
    try:
        dbfile = DBFile(resource_path)
    except Exception as e:
        raise RuntimeError(f'db_file: can\'t load file: {resource_path}: {e}') from e

    resolver = AliasResolver(dbfile.list_groups())
    return list(dbfile.list_rules()), resolver


def load_cases(resource_path=None) -> Iterable:
    """Yield every rule as a flat, one-entry-per-rule list."""
    rules, _resolver = load(resource_path)
    for rule in rules:
        yield rule


def run_tst_case(rule, aliases=None):
    result, notes = run_rule_with_report(rule, aliases=aliases)
    if result is not True:
        details = format_notes(notes)
        message = f'QC rule failed: {rule.name} [{rule.id}] (result: {result})'
        if details:
            message = f'{message}\n{details}'
        raise AssertionError(message)
    return None


def markers_for(rule):
    meta = getattr(rule, 'meta', None) or {}
    markers = meta.get('markers') or []
    if isinstance(markers, str):
        markers = [markers]
    return [f'{marker}' for marker in markers]


def pytest_param_for(rule):
    import pytest
    markers = markers_for(rule)
    marks = []
    # NOTE: there used to be an ``is_unfinished(rule)`` check here that skipped a
    # rule with an empty left/op/right as "rule is unfinished". Removed on
    # purpose: the backend is intentionally heuristic-free, so a rule that
    # cannot run (a missing piece, a broken chain, an unrecognized cmdlet, …)
    # is left to fail at run time with a normal exception. The "unfinished"
    # state is computed and highlighted only in the frontend (see
    # ``src/frontend/app_js/src/app/qcrules_list/grouping.js`` ``isUnfinished``).
    if 'skip' in markers:
        marks.append(pytest.mark.skip(reason="rule marked 'skip'"))
    if 'xfail' in markers:
        marks.append(pytest.mark.xfail(reason="rule marked 'xfail'", strict=False))
    return pytest.param(rule, id=rule.id, marks=marks)


def load_case_params(resource_path=None) -> Iterable:
    for rule in load_cases(resource_path):
        yield pytest_param_for(rule)


def load_program(resource_path=None):
    """Return ``(pytest_params, alias_resolver)`` for the bundle entry point."""
    rules, resolver = load(resource_path)
    return [pytest_param_for(rule) for rule in rules], resolver


