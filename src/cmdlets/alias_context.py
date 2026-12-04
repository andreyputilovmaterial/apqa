"""Runtime scope for folder aliases.

A ``use-alias`` cmdlet needs to reach the folder's alias resolver while a rule
runs, but cmdlets keep the fixed ``(value, args)`` signature. Like the session's
``UserSettings`` (see ``src/user_settings.py``), the active alias scope is
carried in a ``ContextVar``, so nested chain runs (an alias chain that itself
uses ``use-alias``) inherit the same resolver without an extra parameter threaded
through every cmdlet signature, and concurrent rule runs never mix their scopes.
"""

from contextlib import contextmanager
from contextvars import ContextVar

__all__ = [
    'AliasEnvironment',
    'alias_scope',
    'current_alias_env',
]


class AliasEnvironment:
    """The active alias scope for one chain run.

    Holds the resolver and the id of the group whose ancestor chain defines the
    visible aliases. ``resolve(name)`` delegates to the resolver, which runs the
    alias chain lazily and caches the result.
    """

    def __init__(self, resolver, group_id):
        self.resolver = resolver
        self.group_id = f'{group_id}'

    def resolve(self, name):
        return self.resolver.resolve(self.group_id, name)


_ALIAS_ENV = ContextVar('apqa_alias_env', default=None)


@contextmanager
def alias_scope(resolver, group_id):
    """Make ``(resolver, group_id)`` the active alias scope for one chain run."""
    token = _ALIAS_ENV.set(AliasEnvironment(resolver, group_id))
    try:
        yield
    finally:
        _ALIAS_ENV.reset(token)


def current_alias_env():
    """The active alias scope, or ``None`` outside one."""
    return _ALIAS_ENV.get()
