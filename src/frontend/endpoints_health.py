
from urllib.parse import urlparse, quote
import json

from .common_functions import path_relative_to


# The served project resource path is delivered as a response header so a single
# liveness probe (/health) also detects a project-file change, replacing the
# previous second poll of GET /qc/project. The value is percent-encoded because
# HTTP header values must be ASCII (webserve serializes them as latin-1) while a
# path may contain non-ASCII characters.
PROJECT_PATH_HEADER = 'X-Apqa-Project-Path'


def _served_project_path(app_data):
    # The same resolved path string served by GET /qc/project and the page header
    # (config['db_file'], set from db_file.resource_path in main_ui_program.py).
    # Falls back to the DBFile instance's resource_path when the precomputed
    # string is absent (e.g. in unit tests).
    path = app_data.get('db_file')
    if not path:
        db_file = (app_data.get('iface') or {}).get('db_file')
        if db_file is not None:
            path = getattr(db_file, 'resource_path', '')
    return f'{path}' if path else ''


# net_request_handler is derived from BaseHTTPRequestHandler (python's http.server).
def handle_health(net_request_handler, event_data: dict, app_data: dict):
    """Liveness probe, dispatched from the ``/health`` route.

    Requests (``<mount>`` = the route registered in ``src/endpoints.py`` and
    folded into ``event_data['added_data']``; nothing in the path, query string,
    or body):

    - ``GET <mount>`` / ``HEAD <mount>`` -> ``{"status": "ok"}`` with the served
      project path percent-encoded in the ``X-Apqa-Project-Path`` response header
      (the same string GET /qc/project returns as ``path``). The handler reads
      the precomputed path from ``app_data`` and does not touch the project DB;
      the webserver suppresses the HEAD body.
    """

    WebResponse = app_data.get('iface').get('WebResponse')

    method = net_request_handler.command
    path_parsed = f'{urlparse(net_request_handler.path).path}'

    if path_relative_to(path_parsed, event_data.get('added_data')) == '':
        headers = [(PROJECT_PATH_HEADER, quote(_served_project_path(app_data)))]
        if method in ('GET',):
            return WebResponse(
                status_code=200,
                content_type='application/json',
                body=json.dumps({'status': 'ok'}),
                headers=headers,
            )
        elif method in ('HEAD',):
            return WebResponse(
                status_code=200,
                content_type='application/json',
                body=None,
                headers=headers,
            )

    return WebResponse(
            status_code=405,
            content_type='application/json',
            body=json.dumps({'error': f'renderer for {method} {path_parsed} is not recognized'}),
            headers=[],
        )
