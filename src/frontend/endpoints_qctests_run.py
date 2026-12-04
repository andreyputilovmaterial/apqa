
from urllib.parse import urlparse
import json
import sys
import traceback

from .common_functions import JSONEncoder, path_relative_to


# net_request_handler is derived from BaseHTTPRequestHandler (python's http.server).
def handle_qcrule_run(net_request_handler, event_data: dict, app_data: dict):
    """Run an arbitrary QC rule, dispatched from the ``/tests/run`` route.

    Requests (``<mount>`` = the route registered in ``src/endpoints.py`` and
    folded into ``event_data['added_data']``; the rule arrives as a JSON request
    body, nothing in the path or query string):

    - ``POST <mount>`` (JSON body: a rule dict) -> `run_rule_with_report` /
      `run_rule`: execute the rule, return ``{result, notes?}``. A cmdlet error
      returns HTTP 400 ``{error, traceback}`` (``error`` is the short message,
      ``traceback`` the full stack, which is also printed to the console).

    Rule execution is delegated to ``app_data['iface']['run_rule_with_report']`` /
    ``app_data['iface']['run_rule']`` (see ``src/rule_runner.py``).
    """

    WebResponse = app_data.get('iface').get('WebResponse')
    run_rule = (app_data.get('iface') or {}).get('run_rule')
    run_rule_with_report = (app_data.get('iface') or {}).get('run_rule_with_report')
    alias_cache = (app_data.get('iface') or {}).get('alias_cache')

    def json_response(status_code, data, headers=None):
        return WebResponse(
            status_code=status_code,
            content_type='application/json',
            body=json.dumps(data, cls=JSONEncoder),
            headers=headers or [],
        )

    method = net_request_handler.command
    path = f'{urlparse(net_request_handler.path).path}'

    if path_relative_to(path, event_data.get('added_data')) != '' or method != 'POST':
        return json_response(
            405, {'error': f'renderer for {method} {path} is not recognized'}
        )

    if not callable(run_rule) and not callable(run_rule_with_report):
        return json_response(404, {'error': 'rule runner is not available'})

    body = net_request_handler.request_body.read()
    if not body:
        return json_response(400, {'error': 'request body must be a valid JSON object'})

    try:
        payload = json.loads(body)
    except ValueError:
        return json_response(400, {'error': 'request body must be a valid JSON object'})

    if not isinstance(payload, dict):
        return json_response(400, {'error': 'request body must be a JSON object (rule)'})

    try:
        if callable(run_rule_with_report):
            result, notes = run_rule_with_report(payload, aliases=alias_cache)
            data = {'result': bool(result)}
            if notes:
                data['notes'] = notes
            return json_response(200, data)
        result = run_rule(payload, aliases=alias_cache)
    except Exception as e:
        traceback_text = ''.join(traceback.format_exception(e))
        # A failed rule is a normal QC outcome (not an unhandled crash), so this
        # is a 400, not a 500. Still print the full stack to the console among the
        # request logs (interleaved under the threaded server) and hand it to the
        # frontend, where the short `error` can be clicked to reveal the full trace.
        print(traceback_text, file=sys.stdout, flush=True)
        return json_response(400, {'error': f'{e}', 'traceback': traceback_text})

    return json_response(200, {'result': bool(result)})
