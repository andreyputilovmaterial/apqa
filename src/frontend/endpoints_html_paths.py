
import html # for escaping
from urllib.parse import urlparse, parse_qs # to detect ?embed=1
import re # to detect ?embed=1 flag
import random # to print #help to container with random id - should not be needed because of proper design and isolation via iframe, but we have it for now



from .template.make_html import make_html
from .icon import make_icon



def render_block_banner_config(app_data):
    return f'''
<div class="banner-global-folder-props">
</div>
'''


def render_block_header_nav(include_project_settings=False):
    settings = '''
    <div class="apqaui-html-page-project-settings">
        <a href="#project-settings" data-open-vue-modal="project" navigation-role="project-settings" aria-label="Edit project name and description" title="Edit project name and description">
            <i class="ri-settings-3-line" aria-hidden="true"></i>
        </a>
    </div>
''' if include_project_settings else ''
    return f'''
<div class="apqaui-html-page-navigation">
    <ul>
        <li navigation-role="home"><a href="/" target="_blank">Home</a></li>
        <li navigation-role="about"><a href="/about" target="_blank">About</a></li>
        <li navigation-role="version"><a href="/version" target="_blank">Version</a></li>
        <li navigation-role="help"><a href="/help" target="_blank">Help</a></li>
        <li navigation-role="testpage"><a href="#testpage" data-open-vue-modal="testpage">Test page</a></li>
    </ul>
    {settings}
</div>
'''


def render_block_header_project(project, db_path):
    name = project.name or '' if project else ''
    comment = project.comment or '' if project else ''
    return f'''
<div class="apqaui-html-page-project">
    <div class="apqaui-html-page-project-line apqaui-html-page-project-path">{html.escape(db_path or '')}</div>
    <div class="apqaui-html-page-project-line apqaui-html-page-project-name">Project name: {html.escape(name)}</div>
    <div class="apqaui-html-page-project-line apqaui-html-page-project-comment">Description: {html.escape(comment)}</div>
</div>
'''


def render_block_html_page_navigatation_block(pagename,app_data):
    banner_apqauiapp_folders_config = render_block_banner_config(app_data)
    nav = render_block_header_nav()
    return f'''
<div class="apqaui-html-page-header-outer">
    <div class="apqaui-html-page-header">
        <div class="apqaui-html-pagename">{pagename}</div>
        {nav}
    </div>
    {banner_apqauiapp_folders_config}
</div>
'''


def render_block_html_page_home_navigatation_block(app_data, project, db_path):
    banner_apqauiapp_folders_config = render_block_banner_config(app_data)
    nav = render_block_header_nav(include_project_settings=True)
    project_block = render_block_header_project(project, db_path)
    return f'''
<div class="apqaui-html-page-header-outer">
    <div class="apqaui-html-page-header">
        <div class="apqaui-html-page-brand">
            <div class="apqaui-html-pagename">apqaui app</div>
            {project_block}
        </div>
        {nav}
    </div>
    {banner_apqauiapp_folders_config}
</div>
'''


def check_query_string_flag(net_request_handler,param_name):
    parsed = urlparse(net_request_handler.path)
    params = parse_qs(parsed.query)
    flag = params.get(param_name, ["0"])[0]
    flag = flag.strip()
    if re.match(r'^\s*\d+\s*$',flag):
        return not not int(flag)
    elif re.match(r'^\s*(?:yes|true)\s*$',flag,flags=re.I):
        return True
    elif re.match(r'^\s*(?:no|false)\s*$',flag,flags=re.I):
        return False
    else:
        return not not flag


def make_default_assets_list(app_data):
    return [
        ('icon',(make_icon(),),),
        ('meta',('apqa:datetime-process-started',app_data.get("time_start"),)),
        ('meta',('apqa:script-name',app_data.get("script_name"),)),
        ('meta',('apqa:script-version',app_data.get("credentials:version"),)),
        ('meta',('app:author',app_data.get("credentials:name"),)),
        ('meta',('app:version',app_data.get("credentials:version"),)),
        ('meta',('keywords','apqa',)),
        ('css-link',('/assets/vendorlibs/fonts/ibm-plex-sans/css/ibm-plex-sans-all.css',),),
        ('css-link',('/assets/vendorlibs/fonts/ibm-plex-mono/css/ibm-plex-mono-all.css',),),
        ('css-link',('/assets/vendorlibs/fonts/remixicon/remixicon.css',),),
        ('css-link',('/assets/project-specific.css',),),
    ]


def render_page_home(net_request_handler, event_data: dict, app_data: dict):
    WebResponse = app_data.get('iface').get('WebResponse')
    year = app_data.get("credentials:year")

    db_file = app_data.get('iface', {}).get('db_file')
    project = None
    if db_file is not None:
        try:
            project = db_file.get_project()
        except Exception:
            project = None

    project_name = (project.name or '').strip() if project else ''
    title = f'QC rules for {project_name}' if project_name else 'QC rules'
    page_h1 = f'Manage QC rule list'

    # Prefer the DBFile instance's resolved path (the single source of truth,
    # also served by GET /qc/project) and only fall back to the raw app_data
    # value, so the header never shows a different path form than the API.
    db_path = ''
    if db_file is not None:
        db_path = f'{getattr(db_file, "resource_path", "")}'
    if not db_path:
        db_path = app_data.get('db_file') or ''

    page_body = make_html(
        title = title,
        header_block = render_block_html_page_home_navigatation_block(app_data, project, db_path),
        footer_block = f'@AP 2026-{html.escape(year)}',
        h1 = page_h1,
        assets = [] + \
            make_default_assets_list(app_data) + \
            [
                ('tag-any',('script',{'type':'importmap'},'{ "imports": { "vue": "./assets/vendorlibs/vue.js" } }',),),
                # ('js-link',('/assets/vendorlibs/vue.js',),),
                ('js-link-module',('/assets/app.js',),),
            ],
        body_css_classes= ['apqaui','apqaui-page-home','ui-embed' if check_query_string_flag(net_request_handler,'embed') else '','apqaui-page-header-narrow',],
        banners = [
            # render_block_banner_config(app_data),
        ],
        sections = ['<div class="container"><div id="ui_app"></div></div>'],
    )

    return WebResponse(
        status_code = 200,
        content_type = 'text/html',
        body = page_body,
        headers = [],
    )



def render_page_version(net_request_handler, event_data: dict, app_data: dict):
    WebResponse = app_data.get('iface').get('WebResponse')
    version = app_data.get("credentials:version")
    version = f'{version}'.strip()
    year = app_data.get("credentials:year")

    title = f'git ui - version'
    page_h1 = f'Version'

    page_body = make_html(
        title = title,
        header_block = render_block_html_page_navigatation_block(pagename='Version', app_data=app_data),
        footer_block = f'@AP 2026-{html.escape(year)}',
        h1 = page_h1,
        assets = [] + \
            make_default_assets_list(app_data) + \
            [
            ],
        body_css_classes= ['apqaui','apqaui-page-version','gitui-embed' if check_query_string_flag(net_request_handler,'embed') else '',],
        banners = [
            # render_block_banner_config(app_data),
        ],
        sections = [f'<div class="container"><span>Version: <span class="version-string">{version}</span></span></div>'],
    )

    return WebResponse(
        status_code = 200,
        content_type = 'text/html',
        body = page_body,
        headers = [],
    )



def render_page_about(net_request_handler, event_data: dict, app_data: dict):
    WebResponse = app_data.get('iface').get('WebResponse')
    version = app_data.get("credentials:version")
    version = f'{version}'.strip()
    year = app_data.get("credentials:year")
    myname = app_data.get("credentials:name")

    title = f'git ui - about'
    page_h1 = f'About'

    page_body = make_html(
        title = title,
        header_block = render_block_html_page_navigatation_block(pagename='About', app_data=app_data),
        footer_block = f'@AP 2026-{html.escape(year)}',
        h1 = page_h1,
        assets = [] + \
            make_default_assets_list(app_data) + \
            [
            ],
        body_css_classes= ['apqaui','apqaui-page-about','gitui-embed' if check_query_string_flag(net_request_handler,'embed') else '',],
        banners = [
            # render_block_banner_config(app_data),
        ],
        sections = [
            f'''
<div class="container">
    <div>
        <p>{html.escape(myname)}</p>
    </div>
    <div>
        <p>Version: <span class="version-string">{html.escape(version)}</span></p>
    </div>
    <div>
        <p>@ 2026-{html.escape(year)}</p>
    </div>
</div>
'''
        ],
    )

    return WebResponse(
        status_code = 200,
        content_type = 'text/html',
        body = page_body,
        headers = [],
    )



def render_page_help(net_request_handler, event_data: dict, app_data: dict):
    WebResponse = app_data.get('iface').get('WebResponse')
    version = app_data.get("credentials:version")
    version = f'{version}'.strip()
    year = app_data.get("credentials:year")
    myname = app_data.get("credentials:name")

    title = f'git ui - help'
    page_h1 = f'Help'

    block_main_section = f'''
<div class="container">
<div>
<div id="id_help_placeholder_7256347265" class="helppage-fetch-content apqaui-fetched-content">Loading, please wait...</div>
''' + '''
<script>
(async function() {
try {
    async function embedStyles(document) {
        const txt = '.helppage-fetch-content { /* margin: 56px 0 56px; */ }';
        const style = document.createElement('style');
        style.textContent = txt;
        const target = document.head || document;
        target.append(style);
    }
    async function fetchHelpPage() {
        const response = await fetch('/app/help-pages');
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        const payload = await response.json();
        return payload.help_pages;
    };
    const promisePageReady = new Promise((resolve,reject) => {
        document.addEventListener("DOMContentLoaded", () => {
            try{
                resolve(document);
            } catch(e) {
                reject(e);
            }
        });
    });
    const promiseTargetReady = new Promise((resolve,reject) => {
        promisePageReady.then(
            document => {
                try{
                    const targetEl = document.querySelector('#id_help_placeholder_7256347265');
                    if(!!targetEl)
                        resolve(targetEl);
                    else
                        reject('Fetching page contents: placeholder id not found');
                } catch(e) {
                    reject(e);
                }
            },
            e => reject(e),
        );
    });
    promisePageReady.then(embedStyles);
    const help_text_md = await fetchHelpPage();
    const helpFormatted = DOMPurify.sanitize(marked.parse(help_text_md));
    const targetEl = await promiseTargetReady;
    targetEl.innerHTML = helpFormatted;
} catch(e) {
    console.error(e);
    const targetEl = document.querySelector('#id_help_placeholder_7256347265');
    targetEl.innerHTML = '<div class="error"></div>';
    targetEl.querySelector('.error').textContent = `${e}`;
}
})();
</script>
''' + f'''
</div>
</div>
'''
    def id_char():
        chardict = 'abcdefghigklmnopqrstuvwxwz_0123456789'
        return random.choice(chardict)
    id = 'id_help_placeholder_ran_'+''.join([id_char() for _ in range(0,10)])
    block_main_section = block_main_section.replace('id_help_placeholder_7256347265',id)

    page_body = make_html(
        title = title,
        header_block = render_block_html_page_navigatation_block(pagename='Help', app_data=app_data),
        footer_block = f'@AP 2026-{html.escape(year)}',
        h1 = page_h1,
        assets = [] + \
            make_default_assets_list(app_data) + \
            [
        ('js-link',('/assets/vendorlibs/marked.js',),),
        ('js-link',('/assets/vendorlibs/dompurify.js',),),
            ],
        body_css_classes= ['apqaui','apqaui-page-help','gitui-embed' if check_query_string_flag(net_request_handler,'embed') else '',],
        banners = [
            # render_block_banner_config(app_data),
        ],
        sections = [
            block_main_section,
        ],
    )

    return WebResponse(
        status_code = 200,
        content_type = 'text/html',
        body = page_body,
        headers = [],
    )

def render_page_test(net_request_handler, event_data: dict, app_data: dict):
    WebResponse = app_data.get('iface').get('WebResponse')
    page_body = '''
<!doctype html>
<html>
<head>
  <style>
    body { font-family: sans-serif; }
  </style>
</head>
<body>
  <h1>Test</h1>
  <p>Hello.</p>
</body>
</html>
'''
    return WebResponse(
        status_code = 200,
        content_type = 'text/html',
        body = page_body,
        headers = [],
    )
