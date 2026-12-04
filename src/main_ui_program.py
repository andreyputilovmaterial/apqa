

from datetime import datetime, timezone
import argparse
from pathlib import Path
from dotenv import load_dotenv # for loading .env
import os # for loading .env


# Entry-point module: import relatively (inside the `src` package / pinliner
# bundle) or flat (inlined with no parent package).
if __package__:
    from .webserver_engine.webserve.src.webserver import Webserver # a wrapper around python http.server - no flask or django
    from .webserver_engine.webserve.src.webserver import HTTP403, HTTP404, WebResponse
    from .webserver_config import select_webserver_port
    from .browser_launcher import (
        BROWSER_MODE_DEFAULT,
        BROWSER_MODE_NOOP,
        BROWSER_MODE_PYWEBVIEW,
        launch_browser_for_mode,
    )

    from .db_processors import DBFile

    from .GENERATED.VERSION import _VERSION as script_version
    from .GENERATED.HELP import _MD as help_md
    from .helper_utilities import (
        prettyprint_config,
        is_in_pinliner,
        assess_python_ver,
    )
    from .helper_logger import setup_logging

    from .endpoints import make_endpoints
    from .rule_runner import run_rule, run_rule_with_report
    from .group_aliases import AliasCache
    from .cmdlets.meta import get_cmdlet_metadata
    from .user_settings import UserSettings
else:
    # flat context: inlined with no parent package.
    from webserver_engine.webserve.src.webserver import Webserver
    from webserver_engine.webserve.src.webserver import HTTP403, HTTP404, WebResponse
    from webserver_config import select_webserver_port
    from browser_launcher import (
        BROWSER_MODE_DEFAULT,
        BROWSER_MODE_NOOP,
        BROWSER_MODE_PYWEBVIEW,
        launch_browser_for_mode,
    )

    from db_processors import DBFile

    from GENERATED.VERSION import _VERSION as script_version
    from GENERATED.HELP import _MD as help_md
    from helper_utilities import (
        prettyprint_config,
        is_in_pinliner,
        assess_python_ver,
    )
    from helper_logger import setup_logging

    from endpoints import make_endpoints
    from rule_runner import run_rule, run_rule_with_report
    from group_aliases import AliasCache
    from cmdlets.meta import get_cmdlet_metadata
    from user_settings import UserSettings

if is_in_pinliner():
    from .GENERATED.HARDCODED import _CREDENTIALS_STR as credentials_str
    credentials_str = credentials_str.strip()
else:
    load_dotenv()
    credentials_str = os.getenv("CREDENTIALS", "-")



CONFIG_WEBSERVER_MULTITHREADED = True
# The default listen port (5280) and the `--config-webserver-port` options are
# handled in src/webserver_config.py. NOTE for developers: the Vite frontend dev
# server has 5280 pre-configured and hard-coded (vite.config.js proxies every
# API call to http://localhost:5280), so while developing against Vite keep the
# backend on 5280; without the dev frontend server any port works equally well.


script_version = f'{script_version}'.strip()

# STDOUT_COLOR_RED = "\033[91m"
STDOUT_COLOR_RED = "\033[31m"
STDOUT_COLOR_RESET = "\033[0m"
STDOUT_COLOR_GREEN = "\033[32m"








def _log_webserve_event(logger, event_name, payload):
    """Log a webserve event through the ``apqa`` logger.

    webserve's built-in console logging is disabled (``config['logging']['to_stdout']``
    is ``False``), so this listener re-implements the request/error/lifecycle
    logging on the caller side from the events webserve emits.
    """
    payload = payload or {}
    if event_name == 'request':
        status = payload.get('status_code')
        try:
            status_int = int(status)
        except (TypeError, ValueError):
            status_int = None
        if status_int is None:
            status_text = f'{status}'
        else:
            if status_int >= 500:
                color = STDOUT_COLOR_RED
            elif status_int >= 400:
                color = "\033[33m"  # yellow
            elif status_int >= 300:
                color = "\033[36m"  # cyan
            else:
                color = STDOUT_COLOR_GREEN
            status_text = f'{color}[{status_int:03d}]{STDOUT_COLOR_RESET}'
        logger.info(
            f'{payload.get("remote_address")} - - '
            f'[{payload.get("timestamp")}] {status_text} '
            f'"{payload.get("request_line")}"'
        )
    elif event_name == 'error':
        logger.error(
            f'{STDOUT_COLOR_RED}Error:{STDOUT_COLOR_RESET}\n'
            f'{payload.get("message")}\n'
            f'{payload.get("traceback")}'
        )
    elif event_name == 'webserver_start':
        logger.info(
            f'{STDOUT_COLOR_GREEN}starting webserver at '
            f'{payload.get("host")}:{payload.get("port")}{STDOUT_COLOR_RESET}'
        )
    elif event_name == 'webserver_stop':
        logger.info(f'Stopped ({payload.get("reason")})')


def get_help_pages():
    return help_md


def main(*argcs,**kwargs):
    logger = setup_logging()
    time_start = datetime.now(timezone.utc)
    script_name = 'apqa ui script'

    parser = argparse.ArgumentParser(
        description="apqa_ui"
    )
    parser.add_argument(
        #'-1',
        '--db-file',
        type=str,
        required=True
    )
    parser.add_argument(
        '--browser',
        choices=[BROWSER_MODE_DEFAULT, BROWSER_MODE_NOOP, BROWSER_MODE_PYWEBVIEW],
        default=BROWSER_MODE_DEFAULT,
        help=(
            'how to open the web UI: launch-system-default-browser (default, '
            'opens the OS default browser), no-op (start without a browser), '
            'pywebview (reserved, not implemented yet)'
        ),
    )
    parser.add_argument(
        '--config-webserver-port',
        type=str,
        default=None,
        help=(
            'backend listen port: a fixed port (fail if it is occupied), or '
            '"<port>+" to auto-increment by one until a free port is found; '
            'the default is auto-increment starting at 5280. NOTE: the Vite '
            'dev server hard-codes localhost:5280 as its proxy target, so keep '
            'the backend on 5280 while developing against it; without it any '
            'port works equally well.'
        ),
    )
    args = parser.parse_args(*argcs,**kwargs)

    # Fail early: pywebview is declared as an option but not implemented yet.
    if args.browser == BROWSER_MODE_PYWEBVIEW:
        raise NotImplementedError(
            f'--browser {BROWSER_MODE_PYWEBVIEW} is not implemented yet'
        )

    logger.info(f'{STDOUT_COLOR_GREEN}starting {script_name} at {time_start}{STDOUT_COLOR_RESET}')

    # In-memory user settings for this session. Not persisted anywhere yet —
    # a placeholder until it is decided whether settings belong to the user
    # globally, to the project, or to a user x project combination.
    user_settings = UserSettings()

    def run_rule_for_session(rule, aliases=None):
        return run_rule(rule, settings=user_settings, aliases=aliases)

    def run_rule_with_report_for_session(rule, aliases=None):
        return run_rule_with_report(rule, settings=user_settings, aliases=aliases)

    config = {
        'time_start': time_start,
        'script_name': script_name,
        'script_version': script_version,
        'credentials:year': f'{datetime.now().year}',
        'credentials:name': credentials_str,
        'credentials:version': script_version,

        'db_file': None,

        'http_host': None,
        'http_port': None,
        'http_address': None,

        'app_config': {
            'is_webserver_multithreaded': CONFIG_WEBSERVER_MULTITHREADED,
        },

        'user_settings': user_settings,

        'info': {},
        'warnings': [],

        'iface': {
            'WebResponse': WebResponse,
            'HTTP403': HTTP403,
            'HTTP404': HTTP404,
            'get_help_pages': get_help_pages,
            'run_rule': run_rule_for_session,
            'run_rule_with_report': run_rule_with_report_for_session,
            'get_cmdlet_metadata': get_cmdlet_metadata,
        },
    }

    verify_python_ver = assess_python_ver()
    config['info'].update(verify_python_ver)
    if verify_python_ver.get('is_not_supported'):
        config['warnings'].append(f'Warning: python {verify_python_ver.get("python_version")} is quite old and is beyond its EOL and is not receiving security updates. Please consider updating.')

    if args.db_file:
        db_file = f'{args.db_file}' # make sure it's text
        db_file_instance = DBFile(db_file)
        # Store the processor's resource path (an absolute resolved path for
        # physical files, the sanitized URL for http(s) resources) so every
        # consumer (the page header and GET /qc/project) serves the same string
        # as db_file.resource_path.
        config['db_file'] = str(db_file_instance.resource_path)
        config['iface']['db_file'] = db_file_instance
        config['iface']['alias_cache'] = AliasCache(db_file_instance)
    else:
        raise Exception('db_file not specified')

    logger.info('\npreparing webserver...\n')
    config['http_host'] = 'localhost'
    config['http_port'] = select_webserver_port(config['http_host'], args.config_webserver_port)
    config['http_protocol'] = 'http'
    config['http_address'] = (
        f'{config["http_protocol"]}://'
        f'{config["http_host"]}:{config["http_port"]}'
    )

    cfg_to_print_verify = {
        "db_file":config.get("db_file"),
        "http_address":config.get("http_address"),
    }
    logger.info(f'CONFIG:\n{prettyprint_config(cfg_to_print_verify)}')
    logger.info('\n')

    # webserve now takes a single, purpose-scoped config dict (not the whole app
    # config). Built-in stdout logging is off and re-implemented through events
    # below; 503 error bodies are delivered for both handler and webserve-internal
    # errors.
    server_config = {
        'http_host': config['http_host'],
        'http_port': config['http_port'],
        'is_threading': CONFIG_WEBSERVER_MULTITHREADED,
        'logging': {
            'to_stdout': False,
            'to_event_queue': True,
        },
        'error': {
            'show_handler_errors': True,
            'show_any_errors': True,
        },
    }
    server = Webserver(server_config) # a wrapper around python http.server - no flask or django

    server.events.subscribe(
        lambda event_name, payload: _log_webserve_event(logger, event_name, payload)
    )

    endpoints = make_endpoints(config)
    server.assign_handlers(endpoints)
    # print(f'{STDOUT_COLOR_GREEN}starting webserver at {config.get("http_address")}{STDOUT_COLOR_RESET}')

    launch_browser_for_mode(args.browser, f'{config.get("http_address")}/')
    server.run()


if __name__ == '__main__':
    main()
