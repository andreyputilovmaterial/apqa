"""Resolve folder (group) aliases for QC rules.

An alias binds a short ``name`` to the value produced by running its ``chain``
of cmdlets. Aliases live on a group (folder) and are inherited by descendant
groups, like a ``with`` statement: a folder's aliases are resolved lazily — the
first time a rule actually uses one — and then shared (cached) by every rule
inside that folder and its sub-folders.

The cache key is ``(defining_group_id, name)`` rather than ``name`` alone, so two
sibling folders may define an alias with the same name without colliding, and a
child that shadows a parent's alias gets its own cached value.
"""

from .cmdlets.alias_context import alias_scope
from .cmdlets.chain_runner import run_chain


class AliasResolver:
    """Resolve each group's aliases lazily and cache the resulting values."""

    def __init__(self, groups):
        # Snapshot the minimal fields we need, so a long-lived resolver stays
        # consistent even if a ``Group`` object is mutated afterwards.
        self._groups = {
            group.id: {
                'parent': group.parent,
                'aliases': [
                    {'name': f"{alias['name']}", 'chain': alias['chain']}
                    for alias in group.aliases
                ],
            }
            for group in groups
        }
        self._cache = {}
        self._resolving = set()

    def resolve(self, group_id, name):
        """Return the value of ``name`` visible from ``group_id``.

        Walks the ancestor chain from outermost to innermost; the innermost
        group that defines ``name`` wins. The alias chain runs lazily on first
        use and the result is cached under the defining group.
        """
        group_id = f'{group_id}'
        name = f'{name}'
        defining_group_id = self._lookup(group_id, name)
        if defining_group_id is None:
            raise ValueError(
                f"unknown alias {name!r} in folder {group_id!r}"
            )
        return self._run(defining_group_id, name)

    def _lookup(self, group_id, name):
        found = None
        for ancestor_id in self._ancestors(group_id):
            for alias in self._groups[ancestor_id]['aliases']:
                if alias['name'] == name:
                    found = ancestor_id
        return found

    def _ancestors(self, group_id):
        """Ids from the root to ``group_id`` (inclusive), outermost first."""
        if group_id not in self._groups:
            return []
        chain = []
        seen = set()
        current = group_id
        while current and current in self._groups and current not in seen:
            seen.add(current)
            chain.append(current)
            current = self._groups[current]['parent']
        chain.reverse()
        return chain

    def _run(self, defining_group_id, name):
        key = (defining_group_id, name)
        if key in self._cache:
            return self._cache[key]
        if key in self._resolving:
            raise ValueError(
                f'folder alias cycle detected at {name!r} in folder '
                f'{defining_group_id!r}'
            )

        alias = next(
            a for a in self._groups[defining_group_id]['aliases']
            if a['name'] == name
        )

        self._resolving.add(key)
        try:
            # Run the alias chain under the *defining* folder's scope, so its own
            # `use-alias` references resolve lexically against that folder's
            # ancestors, not against the folder of the rule that happens to
            # trigger the resolution.
            with alias_scope(self, defining_group_id):
                value = run_chain(alias['chain'])
        finally:
            self._resolving.discard(key)

        self._cache[key] = value
        return value


class AliasCache:
    """Session-scoped alias cache tied to one DB file.

    Holds a lazily-built :class:`AliasResolver` and can be invalidated when the
    project's folders change, so the next run rebuilds the resolver (and drops
    cached alias values).
    """

    def __init__(self, db_file):
        self._db_file = db_file
        self._resolver = None

    def _build(self):
        return AliasResolver(self._db_file.list_groups())

    def resolve(self, group_id, name):
        if self._resolver is None:
            self._resolver = self._build()
        return self._resolver.resolve(group_id, name)

    def invalidate(self):
        self._resolver = None
