
from .cmdlets import comparisons
from .cmdlets.alias_context import alias_scope
from .cmdlets.chain_runner import run_chain  # re-exported for compatibility
from .cmdlets.diagnostic import collect_notes
from .cmdlets.value_types import coerce


def run_rule(rule, settings=None, aliases=None):
    """Run a single QC rule and return ``True``/``False``.

    Convenience wrapper around :func:`run_rule_with_report` that discards the
    collected diagnostic notes. ``settings`` is the session's ``UserSettings``
    permission allow-list (``None`` grants every group); ``aliases`` is an
    optional folder-alias resolver used to satisfy ``use-alias`` cmdlets.
    """
    result, _notes = run_rule_with_report(rule, settings=settings, aliases=aliases)
    return result


def run_rule_with_report(rule, settings=None, aliases=None):
    """Run a single QC rule and return ``(result, notes)``.

    ``rule`` is the full rule representation as a JSON object (a ``dict``) with
    ``left`` (list of cmdlets), ``op`` (comparison op name), ``op_args``
    (optional mapping passed to the comparison op), and ``right`` (list of
    cmdlets); ``name``/``meta`` are accepted but ignored. A ``Rule`` instance
    (or anything exposing ``to_dict()``) is also accepted.

    ``settings`` is the session's ``UserSettings`` permission allow-list (see
    ``src/user_settings.py``) used to gate each cmdlet; ``None`` grants every
    permission group, so all cmdlets run.

    ``aliases`` is an optional folder-alias resolver exposing
    ``resolve(group_id, name)`` (see ``src/group_aliases.py``). When provided
    and the rule has a non-empty ``group``, both chains run inside that folder's
    alias scope, so a ``use-alias`` step resolves (and caches) the alias value
    lazily. ``None`` runs the rule without alias resolution.

    ``result`` is ``True`` or ``False`` — a *false comparison* returns
    ``False``. ``notes`` is the list of diagnostic notes recorded by cmdlets
    that know *where* a value failed (see ``src/cmdlets/diagnostic.py`` and
    ``docs/qc-results-reporting.md``); it is empty when nothing recorded a note.

    Any *error* (missing/unknown cmdlet or op, unreadable data, bad arguments,
    a permission-denied cmdlet, …) raises; a cmdlet error is wrapped in
    ``ChainError`` identifying the step.
    """
    left, right, op, op_args, group = _parse_rule(rule)

    def run_chains():
        left_value = run_chain(left, settings=settings)
        right_value = run_chain(right, settings=settings)
        return comparisons.get(op)(coerce(left_value), coerce(right_value), op_args)

    with collect_notes() as notes:
        if aliases is not None and group:
            with alias_scope(aliases, group):
                result = run_chains()
        else:
            result = run_chains()

    return result, notes.items


def _parse_rule(rule):
    """Validate/normalize a rule into ``(left, right, op, op_args, group)``."""
    if not isinstance(rule, dict):
        to_dict = getattr(rule, 'to_dict', None)
        if callable(to_dict):
            rule = to_dict()
        else:
            raise ValueError(
                f'rule must be a mapping, got {type(rule).__name__}'
            )

    left = rule.get('left') or []
    right = rule.get('right') or []
    op = rule.get('op') or ''
    op_args = rule.get('op_args') or {}
    group = rule.get('group') or ''
    group = f'{group}' if group else ''

    if not isinstance(left, list):
        raise ValueError('rule: left must be a list of cmdlets')
    if not isinstance(right, list):
        raise ValueError('rule: right must be a list of cmdlets')
    op = f'{op}'
    if op == '':
        raise ValueError('rule: missing comparison op')
    if not isinstance(op_args, dict):
        raise ValueError('rule: op_args must be a mapping')

    return left, right, op, op_args, group

