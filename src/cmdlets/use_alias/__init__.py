"""`use-alias` — emit the value of a folder alias."""

from ..registry import cmdlets
from ..value_types import PipeValue
from ..alias_context import current_alias_env


@cmdlets.register(
    'use-alias',
    kind='source',
    args=[
        {
            'name': 'name',
            'type': 'text',
            'required': True,
            'description': 'Alias name defined by an enclosing folder.',
        },
    ],
    compact=[{'text': '@'}, {'arg': 'name'}],
    full=[{'text': '@'}, {'arg': 'name'}],
)
def use_alias(value: PipeValue, args: dict) -> PipeValue:
    """Return the value bound to ``args['name']`` by an enclosing folder.

    The incoming ``value`` is ignored. The alias name is resolved against the
    active alias scope (the folder the running rule belongs to, plus its
    ancestors); the resolver runs the alias chain lazily and caches the result,
    so it is shared by every rule in the folder.
    """
    name = args.get('name')
    if name is None or f'{name}' == '':
        raise ValueError("use-alias: missing required arg 'name'")
    name = f'{name}'
    env = current_alias_env()
    if env is None:
        raise ValueError(
            f"use-alias: alias {name!r} used outside a folder alias scope"
        )
    return env.resolve(name)
