from functools import partial
from urllib.parse import urlparse, unquote
import json

from ..common_functions import JSONEncoder, path_relative_to


# net_request_handler is derived from BaseHTTPRequestHandler (python's http.server).
def handle_group_crud(net_request_handler, event_data: dict, app_data: dict):
    """QC-group (folder) CRUD, dispatched from the ``/qc/groups`` route.

    Requests (``<mount>`` = the route registered in ``src/endpoints.py`` and
    folded into ``event_data['added_data']``; ids come from the URL path, the
    rest from a JSON request body, nothing from query/GET params):

    - ``GET <mount>`` -> `handle_list_groups`: list all groups.
    - ``POST <mount>`` (JSON body: new group) -> `handle_create_group`: add a group.
    - ``GET <mount>/<id>`` -> `handle_get_group`: fetch one group.
    - ``PUT <mount>/<id>`` (JSON body: fields to change) -> `handle_update_group`: patch a group.
    - ``DELETE <mount>/<id>`` -> `handle_delete_group`: delete a group.
    - ``POST <mount>/<id>/rename`` (JSON body: ``{"new_name": ...}``) -> `handle_rename_group`: rename a group.

    Persistence is delegated to ``app_data['iface']['db_file']`` (see ``src/db_processors``).
    """

    WebResponse = app_data.get('iface').get('WebResponse')
    db_file = app_data.get('iface').get('db_file')  # a DBFile instance with CRUD methods
    alias_cache = (app_data.get('iface') or {}).get('alias_cache')

    def invalidate_alias_cache():
        if alias_cache is not None and hasattr(alias_cache, 'invalidate'):
            alias_cache.invalidate()

    def json_response(status_code, data, headers=None):
        return WebResponse(
            status_code=status_code,
            content_type='application/json',
            body=json.dumps(data, cls=JSONEncoder),
            headers=headers or [],
        )

    def read_json_body():
        body = net_request_handler.request_body.read()
        if not body:
            return None
        try:
            payload = json.loads(body)
        except ValueError:
            return None
        if not isinstance(payload, dict):
            return None
        return payload

    # ---- handlers -----------------------------------------------------------

    def handle_list_groups():
        groups = db_file.list_groups()
        return json_response(200, {'groups': [g.to_dict() for g in groups]})

    def handle_create_group():
        payload = read_json_body()
        if payload is None:
            return json_response(400, {'error': 'request body must be a valid JSON object'})
        name = payload.get('name')
        if name is None or name == '':
            return json_response(400, {'error': "group must have a 'name' field"})
        try:
            group = db_file.add_group(payload)
        except ValueError as e:
            return json_response(400, {'error': f'{e}'})
        db_file.save()
        invalidate_alias_cache()
        return json_response(201, {'group': group.to_dict()})

    def handle_get_group(group_id):
        if not db_file.has_group(group_id):
            return json_response(404, {'error': f'group not found: {group_id}'})
        return json_response(200, {'group': db_file.get_group(group_id).to_dict()})

    def handle_update_group(group_id):
        if not db_file.has_group(group_id):
            return json_response(404, {'error': f'group not found: {group_id}'})
        payload = read_json_body()
        if payload is None:
            return json_response(400, {'error': 'request body must be a valid JSON object'})
        changes = dict(payload)
        if 'id' in changes:
            return json_response(400, {'error': "a group's id cannot be changed"})
        try:
            group = db_file.update_group(group_id, **changes)
        except ValueError as e:
            return json_response(400, {'error': f'{e}'})
        db_file.save()
        invalidate_alias_cache()
        return json_response(200, {'group': group.to_dict()})

    def handle_delete_group(group_id):
        if not db_file.has_group(group_id):
            return json_response(404, {'error': f'group not found: {group_id}'})
        try:
            deleted = db_file.delete_group(group_id)
        except ValueError as e:
            return json_response(409, {'error': f'{e}'})
        db_file.save()
        invalidate_alias_cache()
        return json_response(200, {'group': deleted.to_dict()})

    def handle_rename_group(group_id):
        if not db_file.has_group(group_id):
            return json_response(404, {'error': f'group not found: {group_id}'})
        payload = read_json_body()
        if payload is None:
            return json_response(400, {'error': 'request body must be a valid JSON object'})
        new_name = payload.get('new_name')
        if new_name is None or new_name == '':
            return json_response(400, {'error': "rename requires a 'new_name' field"})
        try:
            group = db_file.rename_group(group_id, new_name)
        except ValueError as e:
            return json_response(400, {'error': f'{e}'})
        db_file.save()
        invalidate_alias_cache()
        return json_response(200, {'group': group.to_dict()})

    # ---- routing ------------------------------------------------------------

    method = net_request_handler.command
    path_with_query = net_request_handler.path
    path_parsed = f'{urlparse(path_with_query).path}'
    # `event_data['added_data']` is the mount point this handler was registered
    # at (see src/endpoints.py). Route on the path *below* it: '' for the
    # collection, '/<id>' for an item, '/<id>/rename' for the rename action.
    relative = path_relative_to(path_parsed, event_data.get('added_data'))
    segments = relative.split('/') if relative is not None else None

    renderer = None

    if segments is not None:
        if len(segments) == 1 and segments[0] == '':
            if method == 'GET':
                renderer = handle_list_groups
            elif method == 'POST':
                renderer = handle_create_group
        elif len(segments) == 2 and segments[0] == '':
            group_id = unquote(segments[1])
            if method == 'GET':
                renderer = partial(handle_get_group, group_id)
            elif method == 'PUT':
                renderer = partial(handle_update_group, group_id)
            elif method == 'DELETE':
                renderer = partial(handle_delete_group, group_id)
        elif len(segments) == 3 and segments[0] == '' and segments[2] == 'rename':
            if method == 'POST':
                renderer = partial(handle_rename_group, unquote(segments[1]))

    if renderer is None:
        return json_response(405, {'error': f'renderer for {method} {path_parsed} is not recognized'})
    return renderer()
