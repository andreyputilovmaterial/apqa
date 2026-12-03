
import re
from functools import partial

from .frontend.endpoints import (
    render_page_home,
    render_page_version,
    render_page_about,
    render_page_help,
    render_page_test,
    renderer_assets,
    handle_rule_crud,
    handle_group_crud,
    handle_project_crud,
    handle_reorder,
    handle_app,
    handle_cmdlets,
    handle_functionality,
    handle_health,
    handle_qcrule_run,
)




# Each handler keeps the contract `handler(net_request_handler, event_data,
# app_data)`. webserve calls each endpoint renderer as
# `renderer(net_request_handler, event_data)` and no longer forwards a
# `config`/`added_data` keyword: the app config is bound here as `app_data`
# (via `functools.partial`), and a handler's mount path is folded into
# `event_data['added_data']` by `_fold_added_data`. Moving a handler to a
# different path only requires editing this one table.


def _fold_added_data(handler, added_data):
    """Return a renderer that folds ``added_data`` into the per-request event_data.

    webserve calls a renderer as ``renderer(net_request_handler, event_data)``
    where ``event_data`` is a per-request dict (empty for a plain request, or
    ``{'msg': e}`` for a status-code renderer). The mount path (previously a
    separate ``added_data`` keyword) now rides inside ``event_data['added_data']``.
    """
    def renderer(net_request_handler, event_data):
        event_data = dict(event_data) if event_data else {}
        event_data['added_data'] = added_data
        return handler(net_request_handler, event_data)
    return renderer


def make_endpoints(config):
    """Build the route table, binding the app config as ``app_data``.

    ``config`` is the full app config object (built in ``src/main_ui_program.py``);
    it is embedded into each endpoint handler with ``functools.partial``, so the
    handlers keep the signature ``handler(net_request_handler, event_data, app_data)``.
    """
    def bind(handler, added_data=None):
        bound = partial(handler, app_data=config)
        if added_data is None:
            return bound
        return _fold_added_data(bound, added_data)

    return {
        '/': bind(render_page_home),
        '/version': bind(render_page_version),
        '/about': bind(render_page_about),
        '/help': bind(render_page_help),
        '/testpage': bind(render_page_test),
        re.compile(r'^/qc/rules(?=$|/)'): bind(handle_rule_crud, '/qc/rules'),
        re.compile(r'^/qc/groups(?=$|/)'): bind(handle_group_crud, '/qc/groups'),
        re.compile(r'^/qc/reorder$'): bind(handle_reorder, '/qc/reorder'),
        re.compile(r'^/qc/project(?=$|/)'): bind(handle_project_crud, '/qc/project'),
        re.compile(r'^/app(?=$|/)'): bind(handle_app, '/app'),
        re.compile(r'^/cmdlets(?=$|/)'): bind(handle_cmdlets, '/cmdlets'),
        re.compile(r'^/functionality(?=$|/)'): bind(handle_functionality, '/functionality'),
        '/health': bind(handle_health, '/health'),
        re.compile(r'^/tests/run$'): bind(handle_qcrule_run, '/tests/run'),

        re.compile('^/assets/.*'): bind(renderer_assets),
    }
