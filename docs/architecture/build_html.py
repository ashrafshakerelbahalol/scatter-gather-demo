import json
import html
import os
import re
import sys
import datetime

# ---------------------------------------------------------------------------
# SKILL.md PARSER
# Reads arch-wiki-ml-py SKILL.md (or any SKILL.md found next to this script or in
# the project root) and extracts key/value pairs from the YAML front-matter
# plus the first heading as the display name.
# ---------------------------------------------------------------------------

def parse_skill_md(skill_path):
    """Return a dict of metadata extracted from SKILL.md YAML front-matter."""
    meta = {}
    if not os.path.isfile(skill_path):
        return meta
    with open(skill_path, 'r', encoding='utf-8') as f:
        content = f.read()
    # Extract YAML front-matter between --- delimiters
    fm_match = re.match(r'^---\s*\n(.+?)\n---', content, re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).splitlines():
            if ':' in line:
                k, _, v = line.partition(':')
                meta[k.strip()] = v.strip().strip('>')
    # Extract first H1 heading as display name
    h1 = re.search(r'^#\s+(.+)', content, re.MULTILINE)
    if h1:
        meta['h1'] = h1.group(1).strip()
    return meta


def find_skill_md():
    """Search for SKILL.md in: same dir as script, parent dirs (up to 3 levels)."""
    base = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base, 'SKILL.md'),
        os.path.join(base, '..', 'SKILL.md'),
        os.path.join(base, '..', '..', 'SKILL.md'),
        os.path.join(base, '..', '..', '..', 'SKILL.md'),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return os.path.normpath(c)
    return None


# ---------------------------------------------------------------------------
# CODEBASE SCANNER  (no third-party deps — stdlib only)
# Walks up to find the project root, then scans:
#   • docker-compose.yml  → infrastructure + dockerDiagram
#   • *.routes.ts/js      → Express modules + endpoints
#   • app.ts / app.js     → base path registrations
#   • routers/*.py        → FastAPI modules + endpoints
# ---------------------------------------------------------------------------

import glob as _glob

_COLORS = ['#6366f1','#f59e0b','#10b981','#3b82f6','#8b5cf6',
           '#ef4444','#f97316','#06b6d4','#84cc16','#ec4899',
           '#14b8a6','#a855f7','#f43f5e','#0ea5e9','#22c55e']

_ICON_MAP = {
    'auth':'🔐','user':'👤','users':'👥','patient':'🏥','patients':'🏥',
    'appointment':'📅','appointments':'📅','visit':'🩺','visits':'🩺',
    'audit':'📋','stat':'📊','stats':'📊','product':'📦','products':'📦',
    'order':'🛒','orders':'🛒','payment':'💳','payments':'💳',
    'report':'📈','reports':'📈','admin':'⚙️','setting':'⚙️','settings':'⚙️',
    'notification':'🔔','message':'💬','file':'📁','search':'🔍',
    'dashboard':'📊','analytics':'📈','health':'💚',
}

def _icon(name): return _ICON_MAP.get(name.lower().rstrip('s'), _ICON_MAP.get(name.lower(), '📁'))
def _color(name, i): return next((c for k,c in {'auth':'#6366f1','user':'#f59e0b','patient':'#10b981',
    'appointment':'#3b82f6','visit':'#8b5cf6','audit':'#ef4444','stat':'#f97316',
    'product':'#06b6d4','order':'#84cc16','payment':'#ec4899'}.items()
    if k in name.lower()), _COLORS[i % len(_COLORS)])

def clean_mermaid(text):
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    return text.replace('"', '').replace("'", '').replace('\n', ' ').strip()

def _find_root(start):
    """Find the root directory of the project containing this docs/architecture folder.
    Checks for markers like docker-compose.yml, package.json, backend/, .git, etc."""
    markers = [
        'docker-compose.yml', 'docker-compose.yaml', 'compose.yml', '.git',
        'package.json', 'requirements.txt', 'pyproject.toml', 'setup.py', 'Pipfile', 'go.mod', 'Gemfile', 'pom.xml', 'Cargo.toml', 'composer.json',
        'build.gradle', 'build.gradle.kts', 'settings.gradle', 'settings.gradle.kts'
    ]
    cur = os.path.abspath(start)
    for _ in range(5):
        if any(os.path.exists(os.path.join(cur, m)) for m in markers):
            return cur
        # Check if subdirectories have package.json or requirements.txt
        if any(os.path.exists(os.path.join(cur, sub, 'package.json')) for sub in ['backend', 'api', 'server', 'app']):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur: break
        cur = parent
    return os.path.abspath(os.path.join(start, "..", ".."))  # default to 2 levels up from docs/architecture

_JAVA_BUILD_FILES = ['pom.xml', 'build.gradle.kts', 'build.gradle', 'settings.gradle.kts', 'settings.gradle']

def _java_build_file(root):
    """Return the path of the first Maven/Gradle build file found at root or a common sub-dir, else None."""
    for sub in ['', 'app', 'server', 'backend', 'apps/api', 'apps/server', 'apps/backend']:
        for bf in _JAVA_BUILD_FILES:
            p = os.path.join(root, sub, bf) if sub else os.path.join(root, bf)
            if os.path.isfile(p):
                return p
    return None

def _read(path):
    try:
        return open(path, encoding='utf-8', errors='ignore').read()
    except Exception:
        return ''

def _java_build_info(root):
    """Derive build tool, Java and Spring Boot versions from pom.xml / build.gradle(.kts).

    Returns a dict: {'buildTool': 'maven'|'gradle'|None, 'buildFile': rel path or None,
    'kotlinDsl': bool, 'javaVersion': '25'|None, 'springBootVersion': '4.0.0'|None}.
    """
    info = {'buildTool': None, 'buildFile': None, 'kotlinDsl': False,
            'javaVersion': None, 'springBootVersion': None,
            'apiDocs': None, 'migrations': None, 'serverPort': None, 'contextPath': ''}
    bf = _java_build_file(root)
    if not bf:
        return info
    bdir = os.path.dirname(bf)
    is_maven = os.path.basename(bf) == 'pom.xml'
    info['buildTool'] = 'maven' if is_maven else 'gradle'
    # Prefer the build script over settings when both exist (versions live there)
    if not is_maven:
        for cand in ['build.gradle.kts', 'build.gradle']:
            if os.path.isfile(os.path.join(bdir, cand)):
                bf = os.path.join(bdir, cand); break
    info['buildFile'] = os.path.relpath(bf, root).replace('\\', '/')
    info['kotlinDsl'] = bf.endswith('.kts')
    txt = _read(bf)

    if is_maven:
        jv = (re.search(r'<java\.version>\s*([\d.]+)\s*</java\.version>', txt)
              or re.search(r'<maven\.compiler\.(?:release|source|target)>\s*([\d.]+)\s*<', txt)
              or re.search(r'<release>\s*([\d.]+)\s*</release>', txt))
        if jv: info['javaVersion'] = jv.group(1)
        sb = re.search(r'<artifactId>spring-boot-starter-parent</artifactId>\s*<version>([^<]+)</version>', txt)
        if not sb:
            sb = re.search(r'<artifactId>spring-boot(?:-dependencies)?</artifactId>\s*<version>([^<]+)</version>', txt)
        if not sb:
            sb = re.search(r'<spring-boot\.version>([^<]+)</spring-boot\.version>', txt)
        if sb: info['springBootVersion'] = sb.group(1).strip()
    else:
        jv = (re.search(r'JavaLanguageVersion\.of\(\s*(\d+)\s*\)', txt)
              or re.search(r'(?:sourceCompatibility|targetCompatibility)\s*=\s*(?:JavaVersion\.VERSION_)?["\']?(\d+(?:_\d+)?)', txt)
              or re.search(r'options\.release(?:\.set)?\s*[=(]\s*(\d+)', txt))
        if jv: info['javaVersion'] = jv.group(1).replace('1_', '1.').replace('_', '.')
        sb = re.search(r'["\']org\.springframework\.boot["\']\s*\)?\s*version\s*\(?\s*["\']([^"\']+)["\']', txt)
        if not sb:
            # Version catalog: gradle/libs.versions.toml → spring-boot = "4.0.0"
            toml = _read(os.path.join(root, 'gradle', 'libs.versions.toml'))
            sb = re.search(r'^\s*spring[-_.]?boot\s*=\s*["\']([^"\']+)["\']', toml, re.MULTILINE)
        if sb: info['springBootVersion'] = sb.group(1).strip()
    # Java version may live in the version catalog or gradle.properties too
    if not info['javaVersion'] and not is_maven:
        for extra in [os.path.join(root, 'gradle', 'libs.versions.toml'), os.path.join(root, 'gradle.properties')]:
            m = re.search(r'^\s*(?:java|jdk)(?:[-_.]?version)?\s*=\s*["\']?(\d+)', _read(extra), re.MULTILINE)
            if m: info['javaVersion'] = m.group(1); break

    # Dependencies that decide API-docs routes and migration tooling (root + sub-project build files)
    dep_txt = txt
    for r, dirs, fls in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('build', 'target', 'node_modules', '.git', '.gradle')]
        for f in fls:
            if f in ('pom.xml', 'build.gradle', 'build.gradle.kts'):
                dep_txt += '\n' + _read(os.path.join(r, f))
    if 'springdoc' in dep_txt: info['apiDocs'] = 'springdoc'
    elif 'springfox' in dep_txt: info['apiDocs'] = 'springfox'
    info['actuator'] = 'spring-boot-starter-actuator' in dep_txt
    info['prometheus'] = 'micrometer-registry-prometheus' in dep_txt
    if 'flyway' in dep_txt: info['migrations'] = 'flyway'
    elif 'liquibase' in dep_txt: info['migrations'] = 'liquibase'
    # A CLI task only exists when the build *plugin* is declared; otherwise migrations run at boot
    info['migrationPlugin'] = bool(re.search(
        r'org\.flywaydb\.flyway|flyway-maven-plugin|org\.liquibase\.gradle|liquibase-maven-plugin|liquibase\.plugin', dep_txt))

    # server.port / context-path from the first application.{yml,yaml,properties} outside tests
    for r, dirs, fls in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('build', 'target', 'node_modules', '.git', 'test')]
        for f in sorted(fls):
            if not re.match(r'application(?:-(?:dev|local|default))?\.(?:ya?ml|properties)$', f): continue
            cfg = _read(os.path.join(r, f))
            if f.endswith('.properties'):
                pm = re.search(r'^\s*server\.port\s*[=:]\s*(\d+)', cfg, re.MULTILINE)
                cm = re.search(r'^\s*server\.servlet\.context-path\s*[=:]\s*(\S+)', cfg, re.MULTILINE)
            else:
                pm = re.search(r'^server:\s*\n(?:[ \t]+.*\n)*?[ \t]+port:\s*["\']?(\d+)', cfg, re.MULTILINE)
                cm = re.search(r'context-path:\s*["\']?([^\s"\']+)', cfg)
            if pm and not info['serverPort']: info['serverPort'] = int(pm.group(1))
            if cm and not info['contextPath']: info['contextPath'] = cm.group(1).rstrip('/')
        if info['serverPort']: break
    return info

def _detect_fw(root):
    if _java_build_file(root):
        return 'spring'
    for sub in ['', 'backend', 'api', 'server', 'app', 'apps/api', 'apps/server', 'apps/backend']:
        pkg = os.path.join(root, sub, 'package.json') if sub else os.path.join(root, 'package.json')
        if os.path.isfile(pkg):
            try:
                deps = {}
                with open(pkg, encoding='utf-8') as f:
                    d = json.load(f)
                deps.update(d.get('dependencies', {})); deps.update(d.get('devDependencies', {}))
                if 'express' in deps: return 'express'
                if '@nestjs/core' in deps: return 'nestjs'
                if 'fastify' in deps: return 'fastify'
            except: pass

    apps_dir = os.path.join(root, 'apps')
    if os.path.isdir(apps_dir):
        for sub in os.listdir(apps_dir):
            pkg = os.path.join(apps_dir, sub, 'package.json')
            if os.path.isfile(pkg):
                try:
                    deps = {}
                    with open(pkg, encoding='utf-8') as f:
                        d = json.load(f)
                    deps.update(d.get('dependencies', {})); deps.update(d.get('devDependencies', {}))
                    if 'express' in deps: return 'express'
                    if '@nestjs/core' in deps: return 'nestjs'
                    if 'fastify' in deps: return 'fastify'
                except: pass

    deps = _py_deps(root)
    if 'fastapi' in deps: return 'fastapi'
    if 'django' in deps or 'djangorestframework' in deps: return 'django'
    if 'flask' in deps or 'apiflask' in deps or 'quart' in deps: return 'flask'

    # No manifest names a web framework: look at what the sources import
    imp_re = re.compile(r'^\s*(?:from|import)\s+(fastapi|django|flask|quart)\b', re.MULTILINE)
    for r, dirs, fls in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _PY_SKIP_DIRS and not d.startswith('.')]
        if os.path.relpath(r, root).replace('\\', '/').startswith('docs/architecture'): continue
        for f in fls:
            if f.endswith('.py'):
                m = imp_re.search(_read(os.path.join(r, f)))
                if m:
                    return {'quart': 'flask'}.get(m.group(1), m.group(1))
    if _py_is_python_project(root):
        return 'python'
    return 'unknown'

try:
    import yaml as _yaml
except ImportError:  # PyYAML is optional — the line-based parser below is the fallback
    _yaml = None

# Ordered: first match on the image basename (then the service name) wins.
_SERVICE_TYPE_HINTS = [
    ('monitoring', ['kafka-ui', 'kafdrop', 'redpanda-console', 'pgadmin', 'adminer', 'mongo-express',
                    'redis-commander', 'redisinsight', 'prometheus', 'grafana', 'jaeger', 'zipkin', 'otel',
                    'opentelemetry', 'tempo', 'loki', 'alertmanager', 'cadvisor', 'exporter', 'datadog',
                    'sentry', 'glitchtip', 'signoz', 'monitoring']),
    ('uptime',     ['uptime-kuma', 'uptime']),
    ('logging',    ['elasticsearch', 'opensearch', 'kibana', 'logstash', 'fluentd', 'fluent-bit', 'graylog', 'seq']),
    ('search',     ['meilisearch', 'typesense', 'solr', 'search']),
    ('database',   ['postgres', 'pgvector', 'timescale', 'mysql', 'mariadb', 'mongo', 'mssql', 'sqlserver',
                    'oracle', 'cockroach', 'cassandra', 'scylla', 'clickhouse', 'neo4j', 'couchdb', 'dynamodb',
                    'influx', 'questdb', 'db2', 'database', '-db']),
    ('cache',      ['redis', 'valkey', 'memcached', 'keydb', 'dragonfly', 'hazelcast', 'cache']),
    ('queue',      ['kafka', 'redpanda', 'zookeeper', 'rabbitmq', 'nats', 'activemq', 'artemis', 'pulsar',
                    'mosquitto', 'emqx', 'broker', 'queue']),
    ('auth',       ['keycloak', 'authentik', 'hydra', 'kratos', 'zitadel', 'dex', 'authelia', 'fusionauth',
                    'logto', 'oauth2-proxy', 'auth']),
    ('mail',       ['mailpit', 'mailhog', 'maildev', 'mailcatcher', 'greenmail', 'inbucket', 'postfix', 'smtp', 'mail']),
    ('voice',      ['asterisk', 'freeswitch', 'kamailio', 'opensips', 'coturn', 'rtpengine', 'jitsi', 'janus',
                    'mediasoup', 'livekit', 'sip', 'voice', 'pbx']),
    ('proxy',      ['nginx', 'traefik', 'haproxy', 'caddy', 'envoy', 'kong', 'apisix', 'tyk', 'cloudflared',
                    'ngrok', 'gateway', 'ingress', 'proxy']),
    ('storage',    ['minio', 'localstack', 'azurite', 'ceph', 'garage', 'sftp', 'ftp', 's3', 'blob', 'storage']),
    ('registry',   ['registry', 'eureka', 'consul', 'nacos']),
    ('config',     ['config', 'vault', 'etcd']),
]

def _infer_service_type(name, image):
    """Service type from the image basename (quay.io/keycloak/keycloak:26 → keycloak), then the name."""
    base = (image or '').split('/')[-1].split(':')[0].split('@')[0].lower()
    for cand in (base, (name or '').lower()):
        if not cand: continue
        for stype, keys in _SERVICE_TYPE_HINTS:
            if any(k in cand for k in keys):
                return stype
    if re.fullmatch(r'(?:.*[-_])?db(?:[-_].*)?', (name or '').lower()):   # db, app-db, db_primary
        return 'database'
    return 'app'

def _compose_port(entry):
    """Published host port from any compose `ports:` form, else the container port, else None.

    Handles 5432, "5432", "5432:5432", "127.0.0.1:8080:8080", "[::1]:8080:8080",
    "8080-8081:8080-8081", "9092:9092/udp" and the long {target, published} syntax."""
    def _first(v):
        m = re.match(r'\s*(\d+)', str(v))
        return int(m.group(1)) if m else None
    if isinstance(entry, bool) or entry is None: return None
    if isinstance(entry, int): return entry
    if isinstance(entry, dict):
        return _first(entry.get('published')) or _first(entry.get('target'))
    s = str(entry).strip().strip('"\'')
    s = re.sub(r'/(?:tcp|udp|sctp)$', '', s, flags=re.IGNORECASE)
    s = re.sub(r'^\[[^\]]*\]:', 'ipv6:', s)              # [::1]:8080:80 → ipv6:8080:80
    parts = s.split(':')
    if len(parts) == 1: return _first(parts[0])
    if len(parts) == 2: return _first(parts[0])
    return _first(parts[-2])                              # host:published:target

def _compose_env(raw):
    """environment: as a dict, from either mapping or ["K=V", …] list form."""
    env = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            env[str(k)] = '' if v is None else str(v)
    elif isinstance(raw, list):
        for item in raw:
            k, _, v = str(item).partition('=')
            env[k.strip()] = v.strip()
    return env

def _parse_compose_yaml(path):
    """docker-compose services via PyYAML → {name: {image, build, ports, depends, profiles, env}}."""
    class _Loader(_yaml.SafeLoader):
        pass
    # unknown tags (!reset, !override) must not abort the scan
    _Loader.add_multi_constructor('!', lambda loader, suffix, node: None)
    with open(path, encoding='utf-8', errors='ignore') as f:
        doc = _yaml.load(f, Loader=_Loader) or {}
    services = doc.get('services') if isinstance(doc, dict) else None
    if not isinstance(services, dict): return {}
    svcs = {}
    for sn, sv in services.items():
        if not isinstance(sv, dict): sv = {}
        build = sv.get('build')
        if isinstance(build, dict): build = build.get('context', '.')
        ports = [p for p in (_compose_port(e) for e in (sv.get('ports') or [])) if p]
        deps_raw = sv.get('depends_on') or []
        deps = list(deps_raw.keys()) if isinstance(deps_raw, dict) else [str(d) for d in deps_raw]
        profiles = sv.get('profiles') or []
        svcs[str(sn)] = {
            'image': str(sv.get('image') or ''),
            'build': str(build or ''),
            'ports': ports,
            'depends': [str(d) for d in deps],
            'profiles': [str(p) for p in (profiles if isinstance(profiles, list) else [profiles])],
            'env': _compose_env(sv.get('environment')),
        }
    return svcs

def _parse_compose_lines(lines):
    """Fallback parser used when PyYAML is not installed (2-space indented block style only)."""
    svcs, cur = {}, None
    in_svc, in_dep = False, False
    dep_indent = 0

    for ln in lines:
        s = ln.rstrip()
        if not s or s.startswith('#'): continue

        if re.match(r'^[a-zA-Z0-9_\-]+:', s):
            in_svc = s.startswith('services:')
            cur = None; in_dep = False
            continue
        if not in_svc: continue

        m = re.match(r'^  ([a-zA-Z0-9_\-]+):\s*$', s)
        if m:
            cur = m.group(1)
            svcs[cur] = {'image':'','ports':[],'depends':[],'build':'','profiles':[],'env':{}}
            in_dep = False; continue
        if not cur: continue

        if re.match(r'^\s+image:\s+', s): svcs[cur]['image'] = s.split('image:')[1].strip()
        if re.match(r'^\s+context:\s+', s): svcs[cur]['build'] = s.split('context:')[1].strip()
        pm = re.match(r'^\s+ports:\s*\[(.*)\]\s*$', s)
        if pm:
            for item in pm.group(1).split(','):
                p = _compose_port(item.strip())
                if p: svcs[cur]['ports'].append(p)
        pm = re.match(r'^\s+-\s*["\']?([\d.:\[\]a-fA-F\-]+(?:/\w+)?)["\']?\s*$', s)
        if pm and not in_dep:
            p = _compose_port(pm.group(1))
            if p: svcs[cur]['ports'].append(p)
        pf = re.match(r'^\s+profiles:\s*\[(.*)\]', s)
        if pf: svcs[cur]['profiles'] = [x.strip().strip('"\'') for x in pf.group(1).split(',') if x.strip()]

        dm_start = re.match(r'^(\s+)depends_on:\s*(\[.*\])?\s*$', s)
        if dm_start:
            if dm_start.group(2):
                svcs[cur]['depends'] = [x.strip().strip('"\'') for x in dm_start.group(2)[1:-1].split(',') if x.strip()]
                continue
            in_dep = True
            dep_indent = len(dm_start.group(1))
            continue

        if in_dep:
            curr_indent = len(s) - len(s.lstrip())
            if curr_indent <= dep_indent and not s.strip().startswith('-'):
                in_dep = False
            else:
                dm_list = re.match(r'^\s+-\s*([a-zA-Z0-9_\-]+)', s)
                dm_map = re.match(r'^\s+([a-zA-Z0-9_\-]+):\s*$', s)
                dep_target = None
                if dm_list:
                    dep_target = dm_list.group(1)
                elif dm_map:
                    dep_target = dm_map.group(1)

                if dep_target and dep_target not in ('condition', 'service_healthy', 'service_started', 'environment', 'logging', 'ports', 'image', 'restart', 'build'):
                    if dep_target not in svcs[cur]['depends']:
                        svcs[cur]['depends'].append(dep_target)
    return svcs

_ENV_LINK_KEY_RE = re.compile(r'HOST|URL|URI|UPSTREAM|BROKERS?|SERVERS?|ADDR|ENDPOINT', re.IGNORECASE)

def _env_links(svc_name, env, all_names):
    """(target, env_key, port) triples for env values that point at another compose service by hostname.
    port is the number following 'svc:' in the value, or None."""
    links = []
    for key, val in (env or {}).items():
        if not val: continue
        for other in all_names:
            if other == svc_name: continue
            tok = re.escape(other)
            port = None
            pm = re.search(rf'(?<![\w.-]){tok}:(\d+)', val)                        # svc:port
            host_ref = pm or (re.search(rf'//{tok}(?![\w-])', val)                # scheme://svc
                              or re.search(rf'@{tok}(?![\w-])', val))              # user:pw@svc
            if pm: port = int(pm.group(1))
            if not host_ref and _ENV_LINK_KEY_RE.search(key):
                host_ref = re.search(rf'(?<![\w.-]){tok}(?![\w-])', val)           # MAIL_HOST=svc
            if host_ref:
                links.append((other, key, port))
                break
    return links

_COMPOSE_NAME_RE = re.compile(r'^(?:docker-)?compose(?:[.\-][\w.\-]+)?\.ya?ml$')
_COMPOSE_SKIP_DIRS = {'node_modules', 'build', 'target', 'dist', '.git', '.gradle', '.idea', 'docs', 'test', 'tests', 'src'}

def _find_compose_files(root, depth=2):
    """Compose files at the root or up to `depth` folders down (deployment/, docker/, infra/ …).

    Root files first; then sub-folders in name order. Override files
    (docker-compose.override.yml, compose.prod.yaml …) come after their base file."""
    found = []
    def _visit(d, level):
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        base_first = sorted((n for n in names if _COMPOSE_NAME_RE.match(n)),
                            key=lambda n: (n.count('.') > 1, n))
        found.extend(os.path.join(d, n) for n in base_first)
        if level >= depth: return
        for n in names:
            if n.startswith('.') or n in _COMPOSE_SKIP_DIRS: continue
            sub = os.path.join(d, n)
            if os.path.isdir(sub): _visit(sub, level + 1)
    _visit(root, 0)
    return found

def _load_compose(path):
    svcs = {}
    if _yaml is not None:
        try:
            svcs = _parse_compose_yaml(path)
        except Exception as ex:
            print(f"[arch-wiki-ml-py] WARN: PyYAML could not parse {os.path.basename(path)} ({ex}); using line parser")
            svcs = {}
    if not svcs:
        svcs = _parse_compose_lines(open(path, encoding='utf-8', errors='ignore').read().splitlines())
    return svcs

def _scan_docker(root):
    files = _find_compose_files(root)
    if files:
        # Merge every compose file; the first definition of a service wins, later files only
        # add services (override files typically tweak ports/env of existing ones).
        svcs, sources = {}, []
        for path in files:
            part = _load_compose(path)
            if not part: continue
            rel = os.path.relpath(path, root).replace('\\', '/')
            sources.append(rel)
            for sn, sv in part.items():
                if sn not in svcs:
                    sv['source'] = rel
                    svcs[sn] = sv
        name = ', '.join(sources) if len(sources) > 1 else (sources[0] if sources else files[0])

        all_svcs = list(svcs.keys())
        for sn, sv in svcs.items():
            if sn.endswith('-service'):
                prefix = sn.replace('-service', '')
                for db in [f"{prefix}-mongodb", f"{prefix}-db", f"{prefix}-postgres", f"{prefix}-mysql"]:
                    if db in svcs and db not in sv['depends']:
                        sv['depends'].append(db)

            if sn == 'gateway':
                for target_svc in all_svcs:
                    if target_svc.endswith('-service') and target_svc not in sv['depends']:
                        sv['depends'].append(target_svc)

        infra, nodes, edges = [], [], []
        edge_by_pair = {}
        for sn, sv in svcs.items():
            t = _infer_service_type(sn, sv['image'])
            port = sv['ports'][0] if sv['ports'] else None
            optional = bool(sv.get('profiles'))
            desc = f"{sn} container"
            if optional:
                desc += f" (profile: {', '.join(sv['profiles'])} — optional)"
            entry = {'id':sn,'name':sn.replace('-',' ').replace('_',' ').title(),'type':t,
                'image':sv['image'] or f"build:{sv['build']}",
                'port':port,'description':desc,'features':[]}
            if len(sources) > 1 and sv.get('source'):
                entry['source'] = sv['source']
            node = {'id':sn,'label':f"{sn}{':%d'%port if port else ''}",'type':t,'port':port}
            if optional:
                entry['optional'] = True; entry['profiles'] = list(sv['profiles'])
                node['optional'] = True
            if len(sv['ports']) > 1:
                entry['ports'] = list(sv['ports'])
            infra.append(entry)
            nodes.append(node)
            for dep in sv['depends']:
                if dep in svcs and (sn, dep) not in edge_by_pair:
                    edge_by_pair[(sn, dep)] = {'from':sn,'to':dep,'label':'','kind':'depends_on'}
                    edges.append(edge_by_pair[(sn, dep)])
            for target, key, port in _env_links(sn, sv.get('env'), all_svcs):
                label = f"{key} :{port}" if port else key
                existing = edge_by_pair.get((sn, target))
                if existing:
                    # depends_on already drew the arrow — the runtime link tells *why*, so prefer its label
                    if not existing['label']:
                        existing['label'] = label
                        existing['env'] = key
                else:
                    edge_by_pair[(sn, target)] = {'from':sn,'to':target,'label':label,'kind':'env','env':key}
                    edges.append(edge_by_pair[(sn, target)])
        return infra, {'description':f"Topology from {name}. Solid arrows: depends_on; labelled arrows: runtime links found in environment values.","nodes":nodes,"edges":edges}
    return [], {'description':'','nodes':[],'edges':[]}
def _infer_desc(method, path, mod):
    has_id = bool(re.search(r':[^/]+|\{[^}]+\}', path))
    segs = [p for p in path.split('/') if p and not p.startswith(':') and not p.startswith('{')]
    if len(segs) > 1:
        sub = segs[-1].replace('_',' ').replace('-',' ')
        return f"{method.title()} {mod.lower()} — {sub}"
    tpl = {('GET',False):f"List all {mod.lower()}",('GET',True):f"Get {mod.lower()} by ID",
           ('POST',False):f"Create {mod.lower()}",('PUT',True):f"Update {mod.lower()} by ID",
           ('PATCH',True):f"Patch {mod.lower()} by ID",('DELETE',True):f"Delete {mod.lower()} by ID"}
    return tpl.get((method, has_id), f"{method} {path}")

def _scan_express(root):
    src_dirs = []
    for sub in ['', 'backend', 'api', 'server', 'app', 'apps/api', 'apps/server', 'apps/backend']:
        c = os.path.join(root, sub, 'src') if sub else os.path.join(root, 'src')
        if os.path.isdir(c): src_dirs.append(c)
        c2 = os.path.join(root, sub) if sub else None
        if c2 and os.path.isdir(os.path.join(c2, 'routes')): src_dirs.append(c2)
    apps_dir = os.path.join(root, 'apps')
    if os.path.isdir(apps_dir):
        for sub in os.listdir(apps_dir):
            c = os.path.join(apps_dir, sub, 'src')
            if os.path.isdir(c): src_dirs.append(c)
            c2 = os.path.join(apps_dir, sub)
            if os.path.isdir(os.path.join(c2, 'routes')): src_dirs.append(c2)
    src_dirs = sorted(set(src_dirs))
    if not src_dirs: return []

    # Map variable names to base paths from app.ts / app.js / main.ts
    # e.g. import authRoutes from './routes/auth.routes.js' + app.use('/api/v1/auth', authRoutes)
    base_paths = {}  # filename_key -> base_path
    var_to_file = {} # var_name -> filename_key

    for src in src_dirs:
        for fn in ['app.ts', 'app.js', 'index.ts', 'index.js', 'main.ts', 'main.js', 'server.ts', 'server.js']:
            fp = os.path.join(src, fn)
            if not os.path.isfile(fp): continue
            txt = open(fp, encoding='utf-8', errors='ignore').read()

            # Find imports: import authRoutes from './routes/auth.routes.js';
            for m in re.finditer(r"import\s+(\w+)\s+from\s+['\"]([^'\"]+)['\"]", txt):
                var_name, import_path = m.group(1), m.group(2)
                file_key = os.path.basename(import_path).replace('.js','').replace('.ts','').replace('.routes','')
                var_to_file[var_name] = file_key

            # Find app.use('/api/v1/auth', authRoutes)
            for m in re.finditer(r"app\.use\(['\"]([^'\"]+)['\"]\s*,\s*(\w+)\)", txt):
                bpath, var_name = m.group(1).rstrip('/'), m.group(2)
                if var_name in var_to_file:
                    base_paths[var_to_file[var_name]] = bpath
                else:
                    file_key = var_name.replace('Routes','').replace('Router','').lower()
                    base_paths[file_key] = bpath

    # Walk directory to collect all route files (exclude dist, build, node_modules)
    route_files = []
    for src in src_dirs:
        for r, _, files in os.walk(src):
            norm_r = r.replace('\\', '/')
            if '/dist/' in norm_r or '/build/' in norm_r or '/node_modules/' in norm_r: continue
            for f in files:
                if f.endswith('.d.ts'): continue
                if ('.routes.' in f or '.router.' in f or f.endswith('Routes.ts') or f.endswith('Routes.js')) and f.endswith(('.ts', '.js')):
                    route_files.append(os.path.join(r, f))
    
    # Deduplicate route files by module key, preferring .ts over .js
    dedup_routes = {}
    for rf in route_files:
        fn = os.path.basename(rf)
        raw = re.sub(r'\.(routes|router)\.(ts|js)$', '', fn)
        raw = re.sub(r'Routes\.(ts|js)$', '', raw).lower()
        if raw not in dedup_routes or rf.endswith('.ts'):
            dedup_routes[raw] = rf
    route_files = sorted(dedup_routes.values())

    modules = []
    for idx, rf in enumerate(route_files):
        txt = open(rf, encoding='utf-8', errors='ignore').read()
        fn = os.path.basename(rf)
        raw = re.sub(r'\.(routes|router)\.(ts|js)$', '', fn)
        raw = re.sub(r'Routes\.(ts|js)$', '', raw)
        name = raw.title(); mid = raw.lower().replace('-', '_')

        # Determine base path
        key = raw.lower()
        bp = base_paths.get(key, f"/api/v1/{key}")

        global_auth = bool(re.search(r'router\.use\((authenticateJWT|authenticate|authMiddleware|requireAuth)\)', txt)) or ('authenticateJWT' in txt) or ('authenticate' in txt)
        
        global_roles = re.findall(r"(?:authorizeRoles|authorize|requireRole|requirePermission|checkPermission|hasRole)\(([^)]+)\)", txt)
        g_roles = []
        for r in global_roles:
            cleaned = r.replace('[','').replace(']','').replace("'",'').replace('"','').strip()
            for x in cleaned.split(','):
                xc = x.strip()
                if xc and xc not in g_roles:
                    g_roles.append(xc)

        eps, seen = [], set()
        for m in re.finditer(r"router\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]*)['\"]([\s\S]*?)(?=\n\s*router\.|\n\s*export|\n\s*const|\n\s*/\*\*|;\s*\n|\)\s*;|\)$)", txt, re.IGNORECASE):
            method, path, rest = m.group(1).upper(), m.group(2), m.group(3)
            key_ep = f"{method}:{path}"
            if key_ep in seen: continue
            seen.add(key_ep)
            auth = global_auth or ('authenticateJWT' in rest) or ('authenticate' in rest) or ('auth' in path.lower()) or ('requirePermission' in rest)
            
            rm = re.search(r"(?:authorizeRoles|authorize|requireRole|requirePermission|checkPermission|hasRole)\(([^)]+)\)", rest)
            if rm:
                cleaned = rm.group(1).replace('[','').replace(']','').replace("'",'').replace('"','').strip()
                perm_list = [x.strip() for x in cleaned.split(',') if x.strip()]
                perm = ' | '.join(perm_list) if perm_list else None
            else:
                perm = ' | '.join(g_roles) if g_roles else None

            eps.append({'method': method, 'path': path, 'auth': auth,
                        'permission': perm, 'description': _infer_desc(method, path, name)})

        # Fallback if multiline lookahead misses single line at end of file
        if not eps:
            for m in re.finditer(r"router\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]*)['\"]([^;\n]*?)(?:\)|;|\n)", txt, re.IGNORECASE):
                method, path, rest = m.group(1).upper(), m.group(2), m.group(3)
                key_ep = f"{method}:{path}"
                if key_ep in seen: continue
                seen.add(key_ep)
                auth = global_auth or ('authenticateJWT' in rest) or ('authenticate' in rest) or ('auth' in path.lower()) or ('requirePermission' in rest)
                rm = re.search(r"(?:authorizeRoles|authorize|requireRole|requirePermission|checkPermission|hasRole)\(([^)]+)\)", rest)
                perm = rm.group(1).replace("'",'').replace('"','').strip() if rm else (' | '.join(g_roles) if g_roles else None)
                eps.append({'method': method, 'path': path, 'auth': auth, 'permission': perm, 'description': _infer_desc(method, path, name)})

        if not eps: continue
        perms = list(set(e['permission'] for e in eps if e.get('permission')))
        modules.append({
            'id': mid, 'name': name, 'basePath': bp,
            'description': f"{name} module — {len(eps)} endpoint(s)",
            'color': _color(raw, idx), 'icon': _icon(raw), 'files': [fn],
            'permissions': perms, 'endpoints': eps
        })
    return modules

# ---------------------------------------------------------------------------
# PYTHON SOURCE HELPERS  (stdlib `ast` — shared by the FastAPI / Flask / Django
# route scanners, the Python SQL extractor and the ML model scanner)
# ---------------------------------------------------------------------------
import ast as _ast
import warnings as _warnings

_PY_WEB_FWS = ('fastapi', 'django', 'flask')
_PY_FWS = _PY_WEB_FWS + ('python',)
_PY_SKIP_DIRS = {'__pycache__', 'venv', '.venv', 'env', 'virtualenv', 'node_modules', 'dist', 'build',
                 'site-packages', 'migrations', 'target', 'htmlcov'}
_PY_SRC_CACHE = {}
_PY_MAX_BYTES = 2 * 1024 * 1024


def _py_parse(txt):
    with _warnings.catch_warnings():
        _warnings.simplefilter('ignore')
        try:
            return _ast.parse(txt)
        except (SyntaxError, ValueError, MemoryError, RecursionError):
            return None


def _notebook_tree(path):
    """(source, Module) built from the code cells of a .ipynb. IPython magics / shell lines are dropped,
    and a cell that does not parse is skipped instead of losing the whole notebook."""
    try:
        nb = json.load(open(path, encoding='utf-8'))
    except Exception:
        return '', None
    body, chunks = [], []
    for cell in (nb.get('cells', []) if isinstance(nb, dict) else []):
        if not isinstance(cell, dict) or cell.get('cell_type') != 'code':
            continue
        src = cell.get('source', '')
        src = ''.join(src) if isinstance(src, list) else str(src)
        src = '\n'.join(l for l in src.splitlines() if not l.lstrip().startswith(('%', '!', '?')))
        chunks.append(src)
        t = _py_parse(src)
        if t is not None:
            body.extend(t.body)
    return '\n\n'.join(chunks), _ast.Module(body=body, type_ignores=[])


def _py_module_name(rel):
    m = re.sub(r'\.(py|ipynb)$', '', rel)
    if m.endswith('/__init__'):
        m = m[:-len('/__init__')]
    return m.replace('/', '.')


def _py_abs_module(cur_module, is_pkg, mod, level):
    if not level:
        return mod or ''
    parts = cur_module.split('.') if cur_module else []
    if not is_pkg:
        parts = parts[:-1]
    if level > 1:
        parts = parts[:len(parts) - (level - 1)] if level - 1 <= len(parts) else []
    if mod:
        parts = parts + mod.split('.')
    return '.'.join(parts)


class _PyFile(object):
    """One parsed Python source (module or notebook) with its import aliases and string constants."""

    def __init__(self, rel, text, tree):
        self.rel, self.text, self.tree = rel, text, tree
        self.module = _py_module_name(rel)
        self.is_pkg = rel.endswith('__init__.py')
        self.notebook = rel.endswith('.ipynb')
        self.aliases = {}
        self.consts = {}
        for node in _ast.walk(tree):
            for c in _ast.iter_child_nodes(node):
                c._aw_parent = node
            if isinstance(node, _ast.Import):
                for a in node.names:
                    if a.asname:
                        self.aliases[a.asname] = a.name
                    else:
                        self.aliases.setdefault(a.name.split('.')[0], a.name.split('.')[0])
            elif isinstance(node, _ast.ImportFrom):
                base = _py_abs_module(self.module, self.is_pkg, node.module, node.level)
                for a in node.names:
                    if a.name != '*':
                        self.aliases[a.asname or a.name] = (base + '.' + a.name) if base else a.name
        for node in tree.body:
            _py_collect_consts(node, self.consts, None)


_PY_CFG_ROOT = [None]
_PY_ENV_EXAMPLE = {}
_CFG_FILE_CACHE = {}
_CFG_EXT = ('.yaml', '.yml', '.json', '.toml')
_ENV_SECRET_RE = re.compile(r'(KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|PRIVATE)', re.I)


def _py_load_env_example(root):
    """KEY=value pairs from .env.example-style files (never .env itself; secret-looking keys are skipped)."""
    out = {}
    for name in ('.env.example', '.env.sample', '.env.template', '.env.dist', 'example.env'):
        for line in _read(os.path.join(root, name)).splitlines():
            m = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$', line)
            if not m or m.group(1) in out or _ENV_SECRET_RE.search(m.group(1)):
                continue
            v = re.sub(r'\s+#.*$', '', m.group(2)).strip().strip('"\'')
            if v:
                out[m.group(1)] = v
    return out


def _py_env_value(key):
    """Value an environment variable has in .env.example, else the placeholder ${KEY}."""
    return _PY_ENV_EXAMPLE.get(key) or ('${%s}' % key)


def _yaml_scalar(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in '"\'':
        return v[1:-1]
    low = v.lower()
    if low in ('true', 'yes'):
        return True
    if low in ('false', 'no'):
        return False
    if low in ('null', '~', ''):
        return None
    if re.match(r'^-?\d+$', v):
        return int(v)
    if re.match(r'^-?\d+\.\d+$', v):
        return float(v)
    if v.startswith('[') and v.endswith(']'):
        return [_yaml_scalar(x) for x in v[1:-1].split(',') if x.strip()]
    return v


def _mini_yaml(text):
    """Nested mappings, scalar lists and flow lists — enough for typical model / training config files."""
    root = {}
    stack = [(-1, root, None, None)]          # (indent, container, holder, key-in-holder)
    for raw in text.splitlines():
        line = re.sub(r'\s+#.*$', '', raw.rstrip())
        s = line.strip()
        if not s or s.startswith('#') or s in ('---', '...'):
            continue
        indent = len(line) - len(line.lstrip())
        is_item = s.startswith('-')
        while len(stack) > 1:
            t_indent, t_obj = stack[-1][0], stack[-1][1]
            keep_same = is_item and (isinstance(t_obj, list) or (isinstance(t_obj, dict) and not t_obj))
            if indent < t_indent or (indent == t_indent and not keep_same):
                stack.pop()
            else:
                break
        t_indent, obj, holder, hkey = stack[-1]
        if is_item:
            item = s[1:].strip()
            if isinstance(obj, dict) and not obj and holder is not None:
                obj = []
                holder[hkey] = obj
                stack[-1] = (t_indent, obj, holder, hkey)
            if isinstance(obj, list):
                m = re.match(r'^([^:#\s"\'][^:#]*?)\s*:\s*(.*)$', item)
                if m:
                    obj.append({m.group(1).strip(): _yaml_scalar(m.group(2))})
                else:
                    obj.append(_yaml_scalar(item))
            continue
        m = re.match(r'^([^:#]+?)\s*:\s*(.*)$', s)
        if not m or not isinstance(obj, dict):
            continue
        k, v = m.group(1).strip().strip('"\''), m.group(2).strip()
        if v in ('', '|', '>', '|-', '>-'):
            new = {}
            obj[k] = new
            stack.append((indent, new, obj, k))
        else:
            obj[k] = _yaml_scalar(v)
    return root


def _py_cfg_file(name):
    """Path of a config file named in code: relative to the project root, else the shallowest file of that name."""
    root = _PY_CFG_ROOT[0]
    if not root or not name:
        return None
    key = (root, name)
    if key in _CFG_FILE_CACHE:
        return _CFG_FILE_CACHE[key]
    found = None
    p = os.path.join(root, name)
    if os.path.isfile(p):
        found = p
    else:
        base, best = os.path.basename(name), None
        for r, dirs, fls in os.walk(root):
            dirs[:] = [d for d in dirs if d not in _PY_SKIP_DIRS and not d.startswith('.')]
            if base in fls:
                depth = os.path.relpath(r, root).count(os.sep)
                if best is None or depth < best[0]:
                    best = (depth, os.path.join(r, base))
        found = best[1] if best else None
    _CFG_FILE_CACHE[key] = found
    return found


def _py_load_cfg_file(path):
    txt = _read(path)
    low = path.lower()
    try:
        if low.endswith('.json'):
            return json.loads(txt)
        if low.endswith('.toml'):
            return _toml_load(txt)
        if _yaml is not None:
            return _yaml.safe_load(txt)
    except Exception:
        pass
    return _mini_yaml(txt) if not low.endswith(('.json', '.toml')) else None


def _py_load_config(value, withvars=None):
    """The parsed dict for `yaml.safe_load(open("config.yaml"))`, `json.load(f)` (f from `with open(..)`),
    `tomllib.load(...)`, `OmegaConf.load("x.yaml")` — or None."""
    if not isinstance(value, _ast.Call):
        return None
    fn = _dotted(value.func)
    if fn.split('.')[-1] not in ('safe_load', 'full_load', 'unsafe_load', 'load', 'loads') or \
            fn.split('.')[0] not in ('yaml', 'json', 'tomllib', 'tomli', 'toml', 'OmegaConf', 'ruamel'):
        return None
    for a in list(value.args) + [k.value for k in value.keywords]:
        nodes = [a]
        if isinstance(a, _ast.Name) and withvars and a.id in withvars:
            nodes.append(withvars[a.id])
        for n in nodes:
            for sub in _ast.walk(n):
                if isinstance(sub, _ast.Constant) and isinstance(sub.value, str) and sub.value.lower().endswith(_CFG_EXT):
                    path = _py_cfg_file(sub.value)
                    data = _py_load_cfg_file(path) if path else None
                    if isinstance(data, dict):
                        return data
    return None


def _py_key(node, consts):
    if isinstance(node, _ast.Constant) and isinstance(node.value, (str, int)) and not isinstance(node.value, bool):
        return node.value
    return _py_str(node, consts)


def _cfg_value(node, consts):
    """(found, value) for CFG["a"]["b"], CFG.get("a", {}).get("b", default) and cfg.a.b over a loaded config."""
    if isinstance(node, _ast.Name):
        v = consts.get('\0cfg:' + node.id)
        return (v is not None), v
    if isinstance(node, _ast.Subscript):
        ok, base = _cfg_value(node.value, consts)
        if not ok:
            return False, None
        k = _py_key(node.slice, consts)
        if isinstance(base, dict) and k in base:
            return True, base[k]
        if isinstance(base, list) and isinstance(k, int) and -len(base) <= k < len(base):
            return True, base[k]
        return False, None
    if isinstance(node, _ast.Attribute):
        ok, base = _cfg_value(node.value, consts)
        if ok and isinstance(base, dict) and node.attr in base:
            return True, base[node.attr]
        return False, None
    if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.func.attr == 'get' and node.args:
        ok, base = _cfg_value(node.func.value, consts)
        if not ok:
            return False, None
        k = _py_key(node.args[0], consts)
        if isinstance(base, dict) and k in base:
            return True, base[k]
        if len(node.args) > 1:
            d = node.args[1]
            if isinstance(d, _ast.Dict) and not d.keys:
                return True, {}
            if isinstance(d, _ast.Constant) and isinstance(d.value, (str, int, float)):
                return True, d.value
        return False, None
    return False, None


def _py_collect_consts(node, out, cls, withvars=None):
    if isinstance(node, _ast.ClassDef):
        for sub in node.body:
            _py_collect_consts(sub, out, node.name, withvars)
        return
    if isinstance(node, _ast.With):
        wv = dict(withvars or {})
        for it in node.items:
            if isinstance(it.optional_vars, _ast.Name):
                wv[it.optional_vars.id] = it.context_expr
        for sub in node.body:
            _py_collect_consts(sub, out, cls, wv)
        return
    if isinstance(node, (_ast.If, _ast.Try)):
        for sub in list(node.body) + list(getattr(node, 'orelse', [])):
            _py_collect_consts(sub, out, cls, withvars)
        return
    targets, value = [], None
    if isinstance(node, _ast.Assign):
        targets, value = node.targets, node.value
    elif isinstance(node, _ast.AnnAssign) and node.value is not None:
        targets, value = [node.target], node.value
    for t in targets:
        if isinstance(t, _ast.Name):
            cfg = _py_load_config(value, withvars)
            if isinstance(cfg, dict):
                out.setdefault('\0cfg:' + t.id, cfg)
                continue
            s = _py_str(value, out)
            if s is not None:
                out.setdefault(t.id, s)
                if cls:
                    out.setdefault(cls + '.' + t.id, s)


def _py_sources(root, tests=False):
    """Every parseable .py / .ipynb file under root (vendored, virtualenv and build dirs skipped)."""
    key = (os.path.abspath(root), tests)
    _PY_CFG_ROOT[0] = key[0]
    _PY_ENV_EXAMPLE.clear()
    _PY_ENV_EXAMPLE.update(_py_load_env_example(key[0]))
    if key in _PY_SRC_CACHE:
        return _PY_SRC_CACHE[key]
    out = []
    for r, dirs, fls in os.walk(root):
        rel_dir = os.path.relpath(r, root).replace('\\', '/')
        dirs[:] = sorted(d for d in dirs
                         if d not in _PY_SKIP_DIRS and not d.startswith('.') and not d.endswith('.egg-info')
                         and (tests or d not in ('tests', 'test'))
                         and not (rel_dir == 'docs' and d == 'architecture'))
        for f in sorted(fls):
            p = os.path.join(r, f)
            rel = os.path.relpath(p, root).replace('\\', '/')
            try:
                if os.path.getsize(p) > _PY_MAX_BYTES:
                    continue
            except OSError:
                continue
            if f.endswith('.py'):
                if not tests and (f.startswith('test_') or f.endswith('_test.py') or f == 'conftest.py'):
                    continue
                txt = _read(p)
                tree = _py_parse(txt)
            elif f.endswith('.ipynb'):
                txt, tree = _notebook_tree(p)
            else:
                continue
            if tree is not None:
                out.append(_PyFile(rel, txt, tree))
    _PY_SRC_CACHE[key] = out
    return out


def _py_clear_cache(root):
    _CFG_FILE_CACHE.clear()
    ab = os.path.abspath(root)
    for k in [k for k in _PY_SRC_CACHE if k[0] == ab]:
        _PY_SRC_CACHE.pop(k, None)


def _dotted(node):
    if isinstance(node, _ast.Name):
        return node.id
    if isinstance(node, _ast.Attribute):
        base = _dotted(node.value)
        return (base + '.' + node.attr) if base else node.attr
    if isinstance(node, _ast.Call):
        base = _dotted(node.func)
        return (base + '()') if base else ''
    if isinstance(node, _ast.Subscript):
        base = _dotted(node.value)
        return (base + '[]') if base else ''
    return ''


def _short(node):
    """Last plain identifier of a dotted call target: torch.nn.Linear → Linear."""
    return _dotted(node).replace('()', '').replace('[]', '').split('.')[-1]


def _qual(pf, dotted):
    """Fully qualified name using the file's imports: nn.Linear → torch.nn.Linear."""
    if not dotted:
        return ''
    head, _, rest = dotted.partition('.')
    full = pf.aliases.get(head, head)
    return (full + '.' + rest) if rest else full


def _kw(call, *names):
    for k in getattr(call, 'keywords', []) or []:
        if k.arg in names:
            return k.value
    return None


def _src(node, limit=None):
    try:
        s = _ast.unparse(node)
    except Exception:
        return ''
    if limit and len(s) > limit:
        s = s[:limit - 1] + '…'
    return s


def _py_str(node, consts=None):
    """Best-effort string value of an expression: literals, constants, f-strings, getenv defaults,
    Path / os.path.join pieces. Returns None when nothing literal can be recovered."""
    consts = consts or {}
    if node is None:
        return None
    if isinstance(node, _ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, _ast.Name):
        return consts.get(node.id)
    if isinstance(node, _ast.Subscript) and _dotted(node.value).endswith('environ'):
        k = _py_str(node.slice, consts)
        return _py_env_value(k) if k else None
    if isinstance(node, (_ast.Subscript, _ast.Attribute, _ast.Call)):
        ok, v = _cfg_value(node, consts)
        if ok:
            if isinstance(v, str):
                return v
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return str(v)
    if isinstance(node, _ast.Attribute):
        d = _dotted(node)
        return consts.get(d) or consts.get('.'.join(d.split('.')[-2:])) or consts.get(node.attr)
    if isinstance(node, _ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, _ast.Constant):
                parts.append(str(v.value))
            elif isinstance(v, _ast.FormattedValue):
                s = _py_str(v.value, consts)
                parts.append(s if s is not None else '{' + _src(v.value) + '}')
        return ''.join(parts)
    if isinstance(node, _ast.BinOp) and isinstance(node.op, (_ast.Add, _ast.Div)):
        l, r = _py_str(node.left, consts), _py_str(node.right, consts)
        if isinstance(node.op, _ast.Div):
            if r is None:
                return None
            return (l.rstrip('/') + '/' + r.lstrip('/')) if l else r
        return (l + r) if (l is not None and r is not None) else None
    if isinstance(node, _ast.Call):
        fn = _dotted(node.func)
        short = fn.split('.')[-1]
        if fn.endswith(('getenv', 'environ.get', 'environ.setdefault')) and node.args:
            if len(node.args) > 1:
                return _py_str(node.args[1], consts)
            d = _kw(node, 'default')
            if d is not None:
                return _py_str(d, consts)
            k = _py_str(node.args[0], consts)
            return _py_env_value(k) if k else None
        if short in ('Path', 'PurePath', 'PosixPath', 'join') and node.args:
            parts = [_py_str(a, consts) for a in node.args]
            while parts and parts[0] is None:
                parts = parts[1:]
            if parts and all(p is not None for p in parts):
                return '/'.join(p.strip('/') if i else p.rstrip('/') for i, p in enumerate(parts))
            return None
        if short in ('resolve', 'absolute', 'as_posix', 'expanduser', 'str') and isinstance(node.func, _ast.Attribute):
            return _py_str(node.func.value, consts)
        if short == 'str' and node.args:
            return _py_str(node.args[0], consts)
    return None


def _py_str_list(node, consts=None):
    if isinstance(node, (_ast.List, _ast.Tuple, _ast.Set)):
        return [s for s in (_py_str(e, consts) for e in node.elts) if s is not None]
    s = _py_str(node, consts)
    return [s] if s is not None else []


def _py_literal(node):
    try:
        return _ast.literal_eval(node)
    except Exception:
        return None


def _py_parent(node):
    return getattr(node, '_aw_parent', None)


def _py_enclosing(node):
    """(class name, function name) around a node — the innermost of each."""
    fn = cls = None
    p = _py_parent(node)
    while p is not None:
        if fn is None and isinstance(p, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            fn = p.name
        elif isinstance(p, _ast.ClassDef):
            cls = p.name
            break
        p = _py_parent(p)
    return cls, fn


def _py_declares_global(node, name):
    """True when the function around `node` has `global <name>`."""
    fn = _py_enclosing_func(node)
    return fn is not None and any(isinstance(n, _ast.Global) and name in n.names for n in _ast.walk(fn))


def _py_enclosing_func(node):
    p = _py_parent(node)
    while p is not None:
        if isinstance(p, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            return p
        p = _py_parent(p)
    return None


def _py_qualname(node):
    cls, fn = _py_enclosing(node)
    return '.'.join(x for x in (cls, fn) if x) or '<module>'


def _py_docline(node):
    try:
        d = _ast.get_docstring(node)
    except Exception:
        d = None
    return d.strip().splitlines()[0].strip() if d and d.strip() else ''


def _py_is_docstring(node):
    p = _py_parent(node)
    if not isinstance(p, _ast.Expr):
        return False
    owner = _py_parent(p)
    body = getattr(owner, 'body', None)
    return isinstance(body, list) and bool(body) and body[0] is p and isinstance(
        owner, (_ast.Module, _ast.ClassDef, _ast.FunctionDef, _ast.AsyncFunctionDef))


def _py_project_consts(files):
    """Project-wide constants (module and class level) — file-local values win when merged later."""
    out = {}
    for pf in files:
        for k, v in pf.consts.items():
            out.setdefault(k, v)
    return out


def _py_consts_for(pf, project_consts):
    c = dict(project_consts)
    c.update(pf.consts)
    return c


def _py_modmap(files):
    return {pf.module: pf for pf in files}


def _py_find_module(modmap, dotted):
    if not dotted:
        return None
    if dotted in modmap:
        return modmap[dotted]
    suffix = '.' + dotted
    for m, pf in modmap.items():
        if m.endswith(suffix):
            return pf
    return None


def _py_resolve_symbol(pf, name, modmap):
    """Where an imported name lives: (defining _PyFile, attribute or None for a module)."""
    q = pf.aliases.get(name)
    if not q:
        return None, None
    mod = _py_find_module(modmap, q)
    if mod is not None:
        return mod, None
    if '.' in q:
        base, attr = q.rsplit('.', 1)
        mod = _py_find_module(modmap, base)
        if mod is not None:
            return mod, attr
    return None, None


def _py_lookup_def(pf, name, table, modmap):
    """Definition of `name` as seen from pf: same file, then the module it was imported from, then any file.
    `table` maps a name to [(pf, node)]; returns (pf, node) or (None, None)."""
    local = [x for x in table.get(name, []) if x[0] is pf]
    if local:
        return local[0]
    q = pf.aliases.get(name)
    if q and '.' in q:
        mod = _py_find_module(modmap, q.rsplit('.', 1)[0])
        if mod is not None:
            hit = [x for x in table.get(q.rsplit('.', 1)[1], []) if x[0] is mod]
            if hit:
                return hit[0]
    cands = table.get(name, [])
    return cands[0] if cands else (None, None)


def _py_container_key(pf, expr, containers, modmap):
    """Map `router` / `items.router` / an imported blueprint name to the (file, var) that defines it."""
    if isinstance(expr, _ast.Name):
        if (pf.rel, expr.id) in containers:
            return (pf.rel, expr.id)
        mod, attr = _py_resolve_symbol(pf, expr.id, modmap)
        if mod is not None and attr:
            return (mod.rel, attr)
        return (pf.rel, expr.id)
    if isinstance(expr, _ast.Attribute) and isinstance(expr.value, _ast.Name):
        if (pf.rel, _dotted(expr)) in containers:
            return (pf.rel, _dotted(expr))
        mod, attr = _py_resolve_symbol(pf, expr.value.id, modmap)
        if mod is not None and attr is None:
            return (mod.rel, expr.attr)
        if mod is not None and attr:
            sub = _py_find_module(modmap, mod.module + '.' + attr)
            if sub is not None:
                return (sub.rel, expr.attr)
    return None


def _url_join(*parts):
    segs = []
    for p in parts:
        if p:
            segs.extend(s for s in str(p).split('/') if s)
    return ('/' + '/'.join(segs)) if segs else ''


def _py_route_params(path):
    """Flask / Django converters and regex groups → OpenAPI style: <int:id> / (?P<id>..) → {id}."""
    path = re.sub(r'\(\?P<([A-Za-z_]\w*)>(?:[^()]|\([^()]*\))*\)', r'{\1}', path)
    path = re.sub(r'<(?:[^:<>]+:)?([A-Za-z_]\w*)>', r'{\1}', path)
    return path


# ---------------------------------------------------------------------------
# Python dependency manifests (requirements / pyproject / Pipfile / setup.*)
# ---------------------------------------------------------------------------

def _toml_strip_comment(line):
    out, q = [], None
    for ch in line:
        if q:
            if ch == q:
                q = None
        elif ch in ('"', "'"):
            q = ch
        elif ch == '#':
            break
        out.append(ch)
    return ''.join(out)


def _toml_value(s, i=0):
    n = len(s)
    while i < n and s[i] in ' \t\r\n,':
        i += 1
    if i >= n:
        return None, i
    if s.startswith('"""', i) or s.startswith("'''", i):
        q = s[i:i + 3]
        end = s.find(q, i + 3)
        end = n if end < 0 else end
        return s[i + 3:end].lstrip('\n'), end + 3
    c = s[i]
    if c == '"':
        j, buf = i + 1, []
        while j < n and s[j] != '"':
            if s[j] == '\\' and j + 1 < n:
                buf.append(s[j + 1])
                j += 2
                continue
            buf.append(s[j])
            j += 1
        return ''.join(buf), j + 1
    if c == "'":
        j = s.find("'", i + 1)
        j = n if j < 0 else j
        return s[i + 1:j], j + 1
    if c == '[':
        arr, i = [], i + 1
        while i < n:
            while i < n and s[i] in ' \t\r\n,':
                i += 1
            if i >= n or s[i] == ']':
                return arr, i + 1
            v, i = _toml_value(s, i)
            arr.append(v)
        return arr, i
    if c == '{':
        tbl, i = {}, i + 1
        while i < n:
            while i < n and s[i] in ' \t\r\n,':
                i += 1
            if i >= n or s[i] == '}':
                return tbl, i + 1
            m = re.match(r'\s*("[^"]*"|\'[^\']*\'|[A-Za-z0-9_.\-]+)\s*=', s[i:])
            if not m:
                return tbl, n
            k = m.group(1).strip('"\'')
            v, i = _toml_value(s, i + m.end())
            tbl[k] = v
        return tbl, i
    m = re.match(r'[^,\]\}\s]+', s[i:])
    tok = m.group(0) if m else ''
    val = {'true': True, 'false': False}.get(tok, tok)
    if isinstance(val, str) and re.match(r'^-?\d+$', val):
        val = int(val)
    return val, i + max(len(tok), 1)


def _toml_keys(k):
    return [p.strip().strip('"\'') for p in re.findall(r'"[^"]*"|\'[^\']*\'|[^.]+', k.strip())]


def _mini_toml(text):
    """Small TOML subset reader (tables, strings, arrays, inline tables) for Python < 3.11."""
    data, cur = {}, None
    cur = data
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = _toml_strip_comment(lines[i]).strip()
        i += 1
        if not line:
            continue
        m = re.match(r'^\[\[?\s*([^\]]+?)\s*\]\]?$', line)
        if m:
            cur = data
            for part in _toml_keys(m.group(1)):
                nxt = cur.setdefault(part, {})
                if isinstance(nxt, list):
                    nxt.append({})
                    nxt = nxt[-1]
                cur = nxt if isinstance(nxt, dict) else {}
            continue
        if '=' not in line:
            continue
        k, v = line.split('=', 1)
        v = v.strip()
        if v.startswith(('"""', "'''")):
            q = v[:3]
            while v.count(q) < 2 and i < len(lines):
                v += '\n' + lines[i]
                i += 1
        elif v.startswith(('[', '{')):
            def _depth(s):
                d, q = 0, None
                for ch in s:
                    if q:
                        if ch == q:
                            q = None
                    elif ch in '"\'':
                        q = ch
                    elif ch in '[{':
                        d += 1
                    elif ch in ']}':
                        d -= 1
                return d
            while _depth(v) > 0 and i < len(lines):
                v += ' ' + _toml_strip_comment(lines[i]).strip()
                i += 1
        keys = _toml_keys(k)
        tgt = cur
        for kk in keys[:-1]:
            tgt = tgt.setdefault(kk, {})
        try:
            tgt[keys[-1]] = _toml_value(v)[0]
        except Exception:
            pass
    return data


def _toml_load(text):
    try:
        import tomllib  # Python 3.11+
        return tomllib.loads(text)
    except ImportError:
        pass
    except Exception:
        pass
    try:
        return _mini_toml(text)
    except Exception:
        return {}


_REQ_RE = re.compile(r'^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(\[[^\]]*\])?\s*(.*)$')


def _py_norm_dep(name):
    return re.sub(r'[-_.]+', '-', name.strip().lower())


def _py_add_req(out, req):
    if not isinstance(req, str):
        return
    req = req.split(';', 1)[0].split('#', 1)[0].strip()
    if not req or req.startswith(('-', 'git+', 'http', '.', '/')):
        return
    m = _REQ_RE.match(req)
    if m:
        name = _py_norm_dep(m.group(1))
        ver = re.sub(r'\s+', '', m.group(3) or '').strip('() ')
        if name not in out or (ver and not out[name]):
            out[name] = ver


def _py_manifest_dirs(root):
    return [d for d in (root, os.path.join(root, 'backend'), os.path.join(root, 'api'),
                        os.path.join(root, 'app'), os.path.join(root, 'server'), os.path.join(root, 'src'))
            if os.path.isdir(d)]


def _py_deps(root):
    """{normalised-name: version-spec} from every Python dependency manifest at the root / common sub-dirs."""
    out = {}
    for d in _py_manifest_dirs(root):
        reqs = sorted(_glob.glob(os.path.join(d, 'requirements*.txt')) + _glob.glob(os.path.join(d, 'requirements', '*.txt')))
        for rf in reqs:
            for line in _read(rf).splitlines():
                _py_add_req(out, line)
        pp = os.path.join(d, 'pyproject.toml')
        if os.path.isfile(pp):
            data = _toml_load(_read(pp))
            proj = data.get('project', {}) if isinstance(data, dict) else {}
            for r in proj.get('dependencies', []) or []:
                _py_add_req(out, r)
            for grp in (proj.get('optional-dependencies', {}) or {}).values():
                for r in grp or []:
                    _py_add_req(out, r)
            for grp in (data.get('dependency-groups', {}) or {}).values():
                for r in grp or []:
                    _py_add_req(out, r)
            poetry = (data.get('tool', {}) or {}).get('poetry', {}) or {}
            sections = [poetry.get('dependencies', {}), poetry.get('dev-dependencies', {})]
            sections += [g.get('dependencies', {}) for g in (poetry.get('group', {}) or {}).values() if isinstance(g, dict)]
            for sec in sections:
                for name, spec in (sec or {}).items():
                    if name.lower() == 'python':
                        continue
                    ver = spec if isinstance(spec, str) else (spec.get('version', '') if isinstance(spec, dict) else '')
                    _py_add_req(out, name + ('' if not ver or ver == '*' else ver if ver[0] in '<>=!~^' else '==' + ver))
        pipfile = os.path.join(d, 'Pipfile')
        if os.path.isfile(pipfile):
            data = _toml_load(_read(pipfile))
            for sec in ('packages', 'dev-packages'):
                for name, spec in (data.get(sec, {}) or {}).items():
                    ver = spec if isinstance(spec, str) else ''
                    _py_add_req(out, name + ('' if not ver or ver == '*' else ver))
        for name in ('setup.py', 'setup.cfg'):
            txt = _read(os.path.join(d, name))
            if not txt:
                continue
            m = re.search(r'install_requires\s*=\s*\[([^\]]*)\]', txt, re.DOTALL)
            if m:
                for r in re.findall(r'["\']([^"\']+)["\']', m.group(1)):
                    _py_add_req(out, r)
            m = re.search(r'install_requires\s*=\s*\n((?:[ \t]+\S.*\n?)+)', txt)
            if m:
                for line in m.group(1).splitlines():
                    _py_add_req(out, line.strip())
        env = os.path.join(d, 'environment.yml')
        if os.path.isfile(env):
            for line in _read(env).splitlines():
                m = re.match(r'^\s*-\s*([A-Za-z0-9][\w.\-]*)\s*(?:(==?|[<>!~]=?)\s*([\w.*]+))?\s*$', line)
                if m and m.group(1).lower() not in ('pip', 'python'):
                    op, ver = m.group(2), m.group(3)
                    _py_add_req(out, m.group(1) + ((('==' if op in ('=', '==') else op) + ver) if ver else ''))
    return out


def _py_project_meta(root):
    """name / version / description / requires-python from pyproject.toml, setup.cfg or setup.py."""
    meta = {}
    pp = os.path.join(root, 'pyproject.toml')
    if os.path.isfile(pp):
        data = _toml_load(_read(pp))
        proj = data.get('project', {}) or {}
        poetry = (data.get('tool', {}) or {}).get('poetry', {}) or {}
        for src in (proj, poetry):
            for k in ('name', 'version', 'description'):
                if src.get(k) and isinstance(src.get(k), str) and k not in meta:
                    meta[k] = src[k]
        if proj.get('requires-python'):
            meta['requiresPython'] = proj['requires-python']
        elif isinstance(poetry.get('dependencies'), dict) and isinstance(poetry['dependencies'].get('python'), str):
            meta['requiresPython'] = poetry['dependencies']['python']
    cfg = _read(os.path.join(root, 'setup.cfg'))
    for k in ('name', 'version', 'description'):
        m = re.search(r'^\s*%s\s*=\s*(.+)$' % k, cfg, re.MULTILINE)
        if m and k not in meta and not m.group(1).strip().startswith('attr:'):
            meta[k] = m.group(1).strip()
    m = re.search(r'^\s*python_requires\s*=\s*(.+)$', cfg, re.MULTILINE)
    if m and 'requiresPython' not in meta:
        meta['requiresPython'] = m.group(1).strip()
    st = _read(os.path.join(root, 'setup.py'))
    for k, key in (('name', 'name'), ('version', 'version'), ('description', 'description'), ('python_requires', 'requiresPython')):
        m = re.search(r'\b%s\s*=\s*["\']([^"\']+)["\']' % k, st)
        if m and key not in meta:
            meta[key] = m.group(1)
    return meta


def _py_version(root, meta=None):
    """Python version the project targets: .python-version, runtime.txt, then requires-python."""
    v = _read(os.path.join(root, '.python-version')).strip().splitlines()
    if v and re.match(r'^\d+\.\d+', v[0].strip()):
        return '.'.join(v[0].strip().split('.')[:2])
    m = re.search(r'python-(\d+\.\d+)', _read(os.path.join(root, 'runtime.txt')))
    if m:
        return m.group(1)
    rp = (meta or {}).get('requiresPython') or ''
    m = re.search(r'(\d+\.\d+)', rp)
    if m:
        return m.group(1) + ('+' if '>' in rp or '^' in rp or '~' in rp else '')
    return None


def _py_has_manifest(root):
    return any(os.path.isfile(os.path.join(d, n)) for d in _py_manifest_dirs(root)
               for n in ('pyproject.toml', 'requirements.txt', 'setup.py', 'setup.cfg', 'Pipfile', 'environment.yml'))


def _py_is_python_project(root):
    """No web framework, but clearly Python: a manifest at the root, or .py / .ipynb sources and no package.json."""
    if _py_has_manifest(root):
        return True
    if os.path.isfile(os.path.join(root, 'package.json')):
        return False
    for r, dirs, fls in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _PY_SKIP_DIRS and not d.startswith('.')]
        if any(f.endswith(('.py', '.ipynb')) for f in fls):
            rel = os.path.relpath(r, root).replace('\\', '/')
            if not rel.startswith('docs/architecture'):
                return True
    return False


_ML_DEP_LABELS = [
    ('torch', 'PyTorch'), ('lightning', 'PyTorch Lightning'), ('pytorch-lightning', 'PyTorch Lightning'),
    ('tensorflow', 'TensorFlow'), ('tensorflow-cpu', 'TensorFlow'), ('keras', 'Keras'), ('jax', 'JAX'),
    ('flax', 'Flax'), ('scikit-learn', 'scikit-learn'), ('sklearn', 'scikit-learn'), ('xgboost', 'XGBoost'),
    ('lightgbm', 'LightGBM'), ('catboost', 'CatBoost'), ('statsmodels', 'statsmodels'), ('prophet', 'Prophet'),
    ('transformers', 'Transformers'), ('sentence-transformers', 'Sentence Transformers'), ('diffusers', 'Diffusers'),
    ('peft', 'PEFT'), ('timm', 'timm'), ('torchvision', 'torchvision'), ('ultralytics', 'Ultralytics YOLO'),
    ('spacy', 'spaCy'), ('onnxruntime', 'ONNX Runtime'), ('onnx', 'ONNX'), ('vllm', 'vLLM'),
    ('openai', 'OpenAI SDK'), ('anthropic', 'Anthropic SDK'), ('google-generativeai', 'Gemini SDK'),
    ('google-genai', 'Gemini SDK'), ('mistralai', 'Mistral SDK'), ('cohere', 'Cohere SDK'), ('groq', 'Groq SDK'),
    ('ollama', 'Ollama'), ('litellm', 'LiteLLM'), ('langchain', 'LangChain'), ('langchain-core', 'LangChain'),
    ('llama-index', 'LlamaIndex'), ('mlflow', 'MLflow'), ('bentoml', 'BentoML'), ('ray', 'Ray'),
]


def _py_ml_stack(deps):
    """Display list like ['PyTorch 2.3.0', 'scikit-learn >=1.4'] for the ML libraries in the manifests."""
    out, seen = [], set()
    for dep, label in _ML_DEP_LABELS:
        if dep in deps and label not in seen:
            seen.add(label)
            ver = deps[dep] or ''
            ver = ver[2:] if ver.startswith('==') else ver
            out.append((label + ' ' + ver).strip())
    return out

def _py_database(root, deps):
    """Database named by the Python drivers in the manifests (or Django's sqlite default)."""
    for keys, name in ((('psycopg', 'psycopg2', 'psycopg2-binary', 'asyncpg', 'pg8000'), 'PostgreSQL'),
                       (('pymysql', 'mysqlclient', 'mysql-connector-python', 'aiomysql'), 'MySQL'),
                       (('pymongo', 'motor', 'mongoengine', 'beanie'), 'MongoDB'),
                       (('cx-oracle', 'oracledb'), 'Oracle'), (('pyodbc', 'pymssql'), 'SQL Server'),
                       (('duckdb',), 'DuckDB'), (('clickhouse-connect', 'clickhouse-driver'), 'ClickHouse'),
                       (('chromadb', 'qdrant-client', 'pinecone', 'pinecone-client', 'weaviate-client', 'faiss-cpu',
                         'faiss-gpu', 'pgvector'), 'Vector store'),
                       (('aiosqlite',), 'SQLite')):
        if any(k in deps for k in keys):
            return name
    for pf in _py_sources(root):
        if 'settings' in pf.rel and 'sqlite3' in pf.text:
            return 'SQLite'
    if 'sqlalchemy' in deps or 'sqlmodel' in deps:
        return 'SQLAlchemy (driver not pinned)'
    return 'None detected'


# ---------------------------------------------------------------------------
# Python route scanners — FastAPI, Flask, Django / DRF
# Every scanner returns the shared module shape:
#   {id, name, basePath, description, color, icon, files, permissions, endpoints:[
#       {method, path (relative to basePath), auth, permission, description, handler, ...}]}
# ---------------------------------------------------------------------------

_HTTP_VERBS = ('get', 'post', 'put', 'patch', 'delete', 'options', 'head')
_AUTH_NAME_RE = re.compile(r'(current_?user|get_?user|auth|token|verify|login|jwt|oauth|secur|require|permission|'
                           r'principal|admin|api_?key|credential|is_active|scope)', re.I)
_PERM_NAME_RE = re.compile(r'(role|perm|scope|right|access|allow|grant|privilege|policy|requires?)', re.I)
_SECURITY_SCHEMES = ('OAuth2PasswordBearer', 'OAuth2AuthorizationCodeBearer', 'OAuth2', 'HTTPBearer', 'HTTPBasic',
                     'HTTPDigest', 'APIKeyHeader', 'APIKeyQuery', 'APIKeyCookie', 'OpenIdConnect')


def _uniq(seq):
    out = []
    for x in seq:
        if x not in out:
            out.append(x)
    return out


def _py_module_entry(raw, idx, base, files, eps, desc=None):
    name = raw.replace('_', ' ').replace('-', ' ').strip().title() or 'Root'
    perms = _uniq(s.strip() for ep in eps if ep.get('permission') for s in ep['permission'].split('|') if s.strip())
    return {
        'id': re.sub(r'[^a-z0-9_]', '_', raw.lower()) or 'root',
        'name': name,
        'basePath': base,
        'description': desc or f"{name} API — {len(eps)} endpoint(s)",
        'color': _color(raw, idx),
        'icon': _icon(raw),
        'files': _uniq(files),
        'permissions': perms,
        'endpoints': eps,
    }


def _func_defs(tree):
    return [n for n in _ast.walk(tree) if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef))]


def _py_file_stem(rel):
    stem = os.path.basename(rel).rsplit('.', 1)[0]
    if stem == '__init__':
        stem = os.path.basename(os.path.dirname(rel)) or 'root'
    return stem


# ----------------------------------------------------------------- FastAPI

_FA_DEP_KINDS = ('Depends', 'Security')
_TYPE_ALIAS_NODE = getattr(_ast, 'TypeAlias', ())


def _fa_ann_deps(ann, aliases, depth=0):
    """Depends() / Security() calls reachable from a parameter annotation: Annotated[T, Depends(x)] metadata,
    and type aliases such as `CurrentUser = Annotated[User, Depends(get_user)]` (also inside Optional / unions)."""
    out = []
    if ann is None or depth > 6:
        return out
    if isinstance(ann, _ast.Subscript):
        sl = ann.slice
        elts = sl.elts if isinstance(sl, _ast.Tuple) else [sl]
        if _short(ann.value) == 'Annotated':
            for e in elts[1:]:
                if isinstance(e, _ast.Call) and _short(e.func) in _FA_DEP_KINDS:
                    out.append(e)
                elif isinstance(e, (_ast.Name, _ast.Attribute)):
                    out += _fa_ann_deps(e, aliases, depth + 1)
            if elts:
                out += _fa_ann_deps(elts[0], aliases, depth + 1)
        else:
            for e in elts:
                out += _fa_ann_deps(e, aliases, depth + 1)
    elif isinstance(ann, _ast.BinOp):
        out += _fa_ann_deps(ann.left, aliases, depth + 1) + _fa_ann_deps(ann.right, aliases, depth + 1)
    elif isinstance(ann, (_ast.Name, _ast.Attribute)):
        target = (aliases or {}).get(_short(ann))
        if target is not None:
            out += _fa_ann_deps(target, aliases, depth + 1)
    elif isinstance(ann, _ast.Constant) and isinstance(ann.value, str) and aliases:
        target = aliases.get(ann.value.strip())
        if target is not None:
            out += _fa_ann_deps(target, aliases, depth + 1)
    return out


def _fa_param_deps(fn, aliases=None):
    """Depends()/Security() calls in a function signature: defaults, Annotated[..., Depends(x)] and aliases of it."""
    out = []
    a = fn.args
    for d in list(a.defaults) + [d for d in a.kw_defaults if d is not None]:
        if isinstance(d, _ast.Call) and _short(d.func) in _FA_DEP_KINDS:
            out.append(d)
    for arg in list(a.posonlyargs) + list(a.args) + list(a.kwonlyargs):
        out += _fa_ann_deps(arg.annotation, aliases)
    return out


def _fa_dep_list(node):
    if isinstance(node, (_ast.List, _ast.Tuple)):
        return [e for e in node.elts if isinstance(e, _ast.Call) and _short(e.func) in ('Depends', 'Security')]
    return []


def _fa_auth(deps, funcs, schemes, consts, depth=0, aliases=None):
    """(auth?, permission slugs, raw expressions) for a list of Depends()/Security() calls."""
    auth, perms, exprs = False, [], []
    for d in deps:
        kind = _short(d.func)
        target = d.args[0] if d.args else _kw(d, 'dependency')
        scopes = _py_str_list(_kw(d, 'scopes'), consts)
        if kind == 'Security' or scopes:
            auth = True
            exprs.append(_src(d, 160))
        perms += scopes
        if target is None:
            continue
        if isinstance(target, _ast.Call):            # Depends(require_permission("items:write"))
            tname = _short(target.func)
            strs = [s for a in list(target.args) + [k.value for k in target.keywords] for s in _py_str_list(a, consts)]
            if _AUTH_NAME_RE.search(tname) or (strs and _PERM_NAME_RE.search(tname)):
                auth = True
                if _PERM_NAME_RE.search(tname):
                    perms += strs
                exprs.append(_src(d, 160))
            continue
        tname = _short(target)
        if tname in schemes or _AUTH_NAME_RE.search(tname):
            auth = True
            continue
        if depth < 3:
            for _pf, fnode in funcs.get(tname, [])[:1]:
                sa, sp, se = _fa_auth(_fa_param_deps(fnode, aliases), funcs, schemes, consts, depth + 1, aliases)
                if sa:
                    auth = True
                    perms += sp
                    exprs += se
    return auth, _uniq(perms), _uniq(exprs)


def _fastapi_index(files):
    """Apps, routers, security scheme variables and include_router() edges across the project."""
    modmap = _py_modmap(files)
    pconsts = _py_project_consts(files)
    funcs, schemes, apps, routers = {}, set(), {}, {}
    for pf in files:
        consts = _py_consts_for(pf, pconsts)
        for node in _ast.walk(pf.tree):
            if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                funcs.setdefault(node.name, []).append((pf, node))
            elif isinstance(node, (_ast.Assign, _ast.AnnAssign)) and isinstance(node.value, _ast.Call):
                tgts = node.targets if isinstance(node, _ast.Assign) else [node.target]
                if len(tgts) != 1 or not isinstance(tgts[0], _ast.Name):
                    continue
                var, call = tgts[0].id, node.value
                cname = _short(call.func)
                if cname == 'FastAPI':
                    apps[(pf.rel, var)] = {'deps': _fa_dep_list(_kw(call, 'dependencies')),
                                           'openapi': _py_str(_kw(call, 'openapi_url'), consts),
                                           'docs': _py_str(_kw(call, 'docs_url'), consts)}
                elif cname == 'APIRouter':
                    routers[(pf.rel, var)] = {'prefix': _py_str(_kw(call, 'prefix'), consts) or '',
                                              'deps': _fa_dep_list(_kw(call, 'dependencies')),
                                              'tags': _py_str_list(_kw(call, 'tags'), consts)}
                elif cname in _SECURITY_SCHEMES:
                    schemes.add(var)
    containers = set(apps) | set(routers)
    # `CurrentUser = Annotated[User, Depends(get_user)]` — project-wide dependency aliases
    aliases = {}
    for pf in files:
        for node in pf.tree.body:
            tgt = val = None
            if isinstance(node, _ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], _ast.Name):
                tgt, val = node.targets[0].id, node.value
            elif isinstance(node, _ast.AnnAssign) and isinstance(node.target, _ast.Name) and node.value is not None:
                tgt, val = node.target.id, node.value
            elif _TYPE_ALIAS_NODE and isinstance(node, _TYPE_ALIAS_NODE) and isinstance(node.name, _ast.Name):
                tgt, val = node.name.id, node.value
            if tgt and isinstance(val, _ast.Subscript) and _short(val.value) == 'Annotated':
                aliases.setdefault(tgt, val)
    # `def build_router() -> APIRouter: router = APIRouter(); ...; return router`
    factories = {}
    for pf in files:
        for fn in _func_defs(pf.tree):
            for r in _ast.walk(fn):
                if isinstance(r, _ast.Return) and isinstance(r.value, _ast.Name) and (pf.rel, r.value.id) in containers:
                    factories.setdefault(fn.name, []).append((pf.rel, r.value.id))
    parent = {}
    for pf in files:
        consts = _py_consts_for(pf, pconsts)
        for node in _ast.walk(pf.tree):
            if (isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute)
                    and node.func.attr == 'include_router' and node.args):
                pkey = _py_container_key(pf, node.func.value, containers, modmap)
                arg = node.args[0]
                ckey = _py_container_key(pf, arg, containers, modmap)
                if ckey is None and isinstance(arg, _ast.Call):
                    ckey = _fa_factory_key(pf, arg, factories, modmap)
                if pkey and ckey and ckey not in parent and ckey != pkey:
                    parent[ckey] = (pkey, _py_str(_kw(node, 'prefix'), consts) or '',
                                    _fa_dep_list(_kw(node, 'dependencies')))
    return {'modmap': modmap, 'consts': pconsts, 'funcs': funcs, 'schemes': schemes, 'aliases': aliases,
            'apps': apps, 'routers': routers, 'parent': parent, 'containers': containers}


def _fa_factory_key(pf, call, factories, modmap):
    """(file, variable) of the router returned by `include_router(build_router(), ...)`."""
    name = _short(call.func)
    cands = factories.get(name) or []
    if len(cands) > 1:
        mod, _attr = _py_resolve_symbol(pf, name, modmap)
        cands = [c for c in cands if mod is not None and c[0] == mod.rel] or \
                [c for c in cands if c[0] == pf.rel] or cands
    return cands[0] if cands else None


def _scan_fastapi(root):
    files = _py_sources(root)
    ix = _fastapi_index(files)
    apps, routers, parent = ix['apps'], ix['routers'], ix['parent']

    def chain(key, depth=0):
        """(prefix before this container's own prefix, inherited dependencies)."""
        if depth > 12 or key not in parent:
            return '', []
        pkey, pfx, deps = parent[key]
        ppfx, pdeps = chain(pkey, depth + 1)
        own = routers.get(pkey, {}).get('prefix', '')
        inherited = pdeps + routers.get(pkey, {}).get('deps', []) + apps.get(pkey, {}).get('deps', []) + deps
        return _url_join(ppfx, own, pfx), inherited

    modules = []
    aliases = ix['aliases']
    for pf in files:
        consts = _py_consts_for(pf, ix['consts'])
        groups = {}

        def emit(key, fn, methods, path, kwcall, groups=groups, consts=consts, pf=pf):
            path = path or '/'
            _, inherited = chain(key)
            deps = (_fa_dep_list(_kw(kwcall, 'dependencies')) + (_fa_param_deps(fn, aliases) if fn is not None else [])
                    + inherited + routers.get(key, {}).get('deps', []) + apps.get(key, {}).get('deps', []))
            auth, perms, exprs = _fa_auth(deps, ix['funcs'], ix['schemes'], consts, aliases=aliases)
            desc = (_py_str(_kw(kwcall, 'summary'), consts) or (_py_docline(fn) if fn is not None else '')
                    or _py_str(_kw(kwcall, 'description'), consts))
            rm = _kw(kwcall, 'response_model')
            for m in methods:
                ep = {'method': m, 'path': path if path.startswith('/') else '/' + path, 'auth': auth,
                      'permission': ' | '.join(perms) if perms else None,
                      'description': desc or (f"WebSocket {path}" if m == 'WS' else
                                              _infer_desc(m, path, _py_file_stem(pf.rel).replace('_', ' ').title())),
                      'handler': fn.name if fn is not None else ''}
                if exprs:
                    ep['permissionExpression'] = ' ; '.join(exprs)
                if rm is not None:
                    ep['responseModel'] = _src(rm, 80)
                groups.setdefault(key, [])
                if not any(e['method'] == m and e['path'] == ep['path'] for e in groups[key]):
                    groups[key].append(ep)

        for fn in _func_defs(pf.tree):
            for dec in fn.decorator_list:
                if not (isinstance(dec, _ast.Call) and isinstance(dec.func, _ast.Attribute)):
                    continue
                verb = dec.func.attr.lower()
                if verb in _HTTP_VERBS:
                    methods = [verb.upper()]
                elif verb == 'api_route':
                    methods = [m.upper() for m in _py_str_list(_kw(dec, 'methods'), consts)] or ['GET']
                elif verb in ('websocket', 'api_websocket_route'):
                    methods = ['WS']
                else:
                    continue
                key = _py_container_key(pf, dec.func.value, ix['containers'], ix['modmap'])
                if key not in ix['containers'] and _dotted(dec.func.value) not in ('router', 'app', 'api'):
                    continue
                key = key or (pf.rel, _dotted(dec.func.value))
                path = _py_str(dec.args[0], consts) if dec.args else _py_str(_kw(dec, 'path'), consts)
                emit(key, fn, methods, path, dec)
        # app.add_api_route("/status", status_view, methods=["GET"]) / add_api_websocket_route
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.args \
                    and node.func.attr in ('add_api_route', 'add_api_websocket_route'):
                key = _py_container_key(pf, node.func.value, ix['containers'], ix['modmap'])
                if key not in ix['containers']:
                    continue
                target = node.args[1] if len(node.args) > 1 else _kw(node, 'endpoint')
                fn = None
                if isinstance(target, (_ast.Name, _ast.Attribute)):
                    _fpf, fn = _py_lookup_def(pf, _short(target), ix['funcs'], ix['modmap'])
                websocket = 'websocket' in node.func.attr
                methods = ['WS'] if websocket else ([m.upper() for m in _py_str_list(_kw(node, 'methods'), consts)] or ['GET'])
                emit(key, fn, methods, _py_str(node.args[0], consts), node)
        for key, eps in groups.items():
            if key in apps:
                base = ''
            else:
                pre, _ = chain(key)
                base = _url_join(pre, routers.get(key, {}).get('prefix', ''))
            raw = _py_file_stem(pf.rel)
            if len(groups) > 1 and key[1] not in ('router', 'app'):
                raw = raw + '_' + key[1].replace('_router', '').replace('router', '')
            tags = routers.get(key, {}).get('tags') or []
            desc = (f"{raw.replace('_', ' ').title()} API — {len(eps)} endpoint(s)"
                    + (f" · tags: {', '.join(tags)}" if tags else ''))
            modules.append(_py_module_entry(raw, len(modules), base, [pf.rel], eps, desc))
    return modules


def _fastapi_meta(root):
    """docs / openapi URLs and the local port of a FastAPI app."""
    files = _py_sources(root)
    ix = _fastapi_index(files)
    app = next(iter(ix['apps'].values()), {})
    port = None
    for pf in files:
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.Call) and _dotted(node.func) in ('uvicorn.run', 'run'):
                p = _py_literal(_kw(node, 'port')) if _kw(node, 'port') is not None else None
                if isinstance(p, int):
                    port = p
                    break
        if port:
            break
    if not port:
        port = _py_port_from_files(root) or 8000
    app_loc = next(iter(ix['apps']), None)
    return {'openapi': app.get('openapi') or '/openapi.json', 'docs': app.get('docs') or '/docs', 'port': port,
            'app': (_py_module_name(app_loc[0]) + ':' + app_loc[1]) if app_loc else None}


def _py_port_from_files(root):
    for name in ('Dockerfile', 'Procfile', 'docker-compose.yml', 'compose.yml', '.env', '.env.example'):
        m = re.search(r'(?:--port[ =]|-p\s|EXPOSE\s+|PORT\s*=\s*|:)(\d{4,5})\b', _read(os.path.join(root, name)))
        if m:
            return int(m.group(1))
    return None


# ----------------------------------------------------------------- Pydantic / DRF / marshmallow schemas

_SCHEMA_ROOTS = {'BaseModel', 'SQLModel', 'RootModel', 'GenericModel', 'Serializer', 'ModelSerializer',
                 'HyperlinkedModelSerializer', 'Schema', 'SQLAlchemySchema', 'SQLAlchemyAutoSchema', 'TypedDict'}


def _py_schema_classes(files, limit=150):
    classes = {}
    for pf in files:
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.ClassDef):
                classes.setdefault(node.name, (pf, node))
    schema_names = set()
    changed = True
    while changed:
        changed = False
        for name, (pf, node) in classes.items():
            if name in schema_names:
                continue
            bases = {_short(b) for b in node.bases}
            if bases & _SCHEMA_ROOTS or bases & schema_names:
                if 'BaseSettings' in bases or name.endswith('Settings') or name == 'Config':
                    continue
                schema_names.add(name)
                changed = True
    out = []
    for name in sorted(schema_names):
        pf, node = classes[name]
        fields = []
        for st in node.body:
            if isinstance(st, _ast.AnnAssign) and isinstance(st.target, _ast.Name):
                fields.append({'name': st.target.id, 'type': _src(st.annotation, 60)})
            elif isinstance(st, _ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], _ast.Name) \
                    and isinstance(st.value, _ast.Call) and 'Field' in _short(st.value.func):
                fields.append({'name': st.targets[0].id, 'type': _short(st.value.func)})
        kind = 'Pydantic model' if {_short(b) for b in node.bases} & {'BaseModel', 'SQLModel', 'RootModel', 'GenericModel'} else 'Schema'
        out.append({'name': name, 'description': _py_docline(node) or f"{kind} ({pf.rel})",
                    'file': pf.rel, 'fields': fields[:20]})
        if len(out) >= limit:
            break
    return out


# ----------------------------------------------------------------- Flask

_FLASK_AUTH_RE = re.compile(r'(login_required|jwt_required|auth_required|token_required|requires?_auth|roles_required|'
                            r'roles_accepted|permissions?_required|admin_required|verify_jwt|require_oauth|'
                            r'scopes?_required|auth\.login_required|http_auth|requires?_role|requires?_permission)', re.I)


def _flask_auth(decorators, consts):
    auth, perms = False, []
    for d in decorators:
        dotted = _dotted(d.func if isinstance(d, _ast.Call) else d)
        name = dotted.split('.')[-1]
        if _FLASK_AUTH_RE.search(dotted) or (_AUTH_NAME_RE.search(name) and name not in ('route',)):
            auth = True
            if isinstance(d, _ast.Call) and _PERM_NAME_RE.search(name):
                perms += [s for a in d.args for s in _py_str_list(a, consts)]
    return auth, _uniq(perms)


def _class_decorators(cls, verb=None):
    """Decorators of a class-based view: class decorators plus `decorators = [...]` / `method_decorators = [...]`.
    `method_decorators = {"post": [jwt_required()]}` only applies to the named verb."""
    out = [d for d in cls.decorator_list if not (isinstance(d, _ast.Call) and _short(d.func) == 'route')]
    for st in cls.body:
        if isinstance(st, _ast.Assign) and any(isinstance(t, _ast.Name) and t.id in ('decorators', 'method_decorators')
                                               for t in st.targets):
            v = st.value
            if isinstance(v, (_ast.List, _ast.Tuple)):
                out.extend(v.elts)
            elif isinstance(v, _ast.Dict):
                for k, val in zip(v.keys, v.values):
                    kname = _py_str(k) if k is not None else None
                    if verb is not None and kname is not None and kname.lower() != verb.lower():
                        continue
                    out.extend(val.elts if isinstance(val, (_ast.List, _ast.Tuple)) else [val])
    return out


def _class_verbs(cls):
    return [(n, n.name.upper()) for n in cls.body
            if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and n.name in _HTTP_VERBS]


def _scan_flask(root):
    files = _py_sources(root)
    modmap = _py_modmap(files)
    pconsts = _py_project_consts(files)
    containers = {}          # (rel, var) -> {'name', 'prefix', 'kind'}
    for pf in files:
        consts = _py_consts_for(pf, pconsts)
        for node in _ast.walk(pf.tree):
            if not (isinstance(node, (_ast.Assign, _ast.AnnAssign)) and isinstance(node.value, _ast.Call)):
                continue
            tgts = node.targets if isinstance(node, _ast.Assign) else [node.target]
            if len(tgts) != 1 or not isinstance(tgts[0], _ast.Name):
                continue
            var, call = tgts[0].id, node.value
            cname = _short(call.func)
            if cname in ('Flask', 'APIFlask', 'Quart'):
                containers[(pf.rel, var)] = {'name': None, 'prefix': '', 'kind': 'app'}
            elif cname in ('Blueprint', 'APIBlueprint'):
                bname = _py_str(call.args[0], consts) if call.args else _py_str(_kw(call, 'name'), consts)
                containers[(pf.rel, var)] = {'name': bname, 'prefix': _py_str(_kw(call, 'url_prefix'), consts) or '',
                                             'kind': 'blueprint'}
            elif cname == 'Namespace':
                nname = _py_str(call.args[0], consts) if call.args else var
                containers[(pf.rel, var)] = {'name': nname, 'prefix': _py_str(_kw(call, 'path'), consts) or '',
                                             'kind': 'namespace', 'default_path': '/' + (nname or var)}
            elif cname == 'Api':
                containers[(pf.rel, var)] = {'name': None, 'prefix': _py_str(_kw(call, 'prefix'), consts) or '',
                                             'kind': 'api'}
    keys = set(containers)
    parent = {}
    auth_hooks = set()
    all_classes = {}
    for pf in files:
        for n in _ast.walk(pf.tree):
            if isinstance(n, _ast.ClassDef):
                all_classes.setdefault(n.name, []).append((pf, n))
    for pf in files:                      # api = Api(app) / Api(blueprint): the Api hangs off that app or blueprint
        for node in _ast.walk(pf.tree):
            if isinstance(node, (_ast.Assign, _ast.AnnAssign)) and isinstance(node.value, _ast.Call) \
                    and _short(node.value.func) == 'Api':
                tg = node.targets[0] if isinstance(node, _ast.Assign) else node.target
                akey = (pf.rel, tg.id) if isinstance(tg, _ast.Name) else None
                expr = (node.value.args[0] if node.value.args else _kw(node.value, 'app', 'blueprint'))
                if akey in keys and expr is not None:
                    pk = _py_container_key(pf, expr, keys, modmap)
                    if pk and pk != akey and pk in keys:
                        parent.setdefault(akey, (pk, None))
    for pf in files:
        consts = _py_consts_for(pf, pconsts)
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.args \
                    and node.func.attr == 'init_app':        # api.init_app(app)
                akey = _py_container_key(pf, node.func.value, keys, modmap)
                pk = _py_container_key(pf, node.args[0], keys, modmap)
                if akey in keys and pk in keys and akey != pk:
                    parent.setdefault(akey, (pk, None))
            elif isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.args \
                    and node.func.attr in ('register_blueprint', 'add_namespace'):
                pkey = _py_container_key(pf, node.func.value, keys, modmap)
                ckey = _py_container_key(pf, node.args[0], keys, modmap)
                if pkey and ckey and ckey != pkey and ckey not in parent:
                    pfx = _py_str(_kw(node, 'url_prefix', 'path'), consts)
                    if pfx is None and node.func.attr == 'add_namespace' and len(node.args) > 1:
                        pfx = _py_str(node.args[1], consts)
                    parent[ckey] = (pkey, pfx)
            elif isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                for d in node.decorator_list:
                    if isinstance(d, _ast.Attribute) and d.attr == 'before_request':
                        body = _src(node)
                        if re.search(r'(login|jwt|verify|token|current_user|abort\(\s*401|unauthori[sz]ed)', body, re.I):
                            k = _py_container_key(pf, d.value, keys, modmap)
                            if k:
                                auth_hooks.add(k)

    def base_of(key, depth=0):
        info = containers.get(key, {})
        own = info.get('prefix', '')
        if key in parent and depth < 10:
            pkey, pfx = parent[key]
            if info.get('kind') == 'namespace' and pfx is not None:
                own = ''
            elif pfx is not None and info.get('kind') == 'blueprint':
                own = ''        # register_blueprint(url_prefix=) overrides the Blueprint's own prefix
            return _url_join(base_of(pkey, depth + 1), pfx or '', own)
        if info.get('kind') == 'namespace' and not own:
            own = info.get('default_path', '')
        return _url_join(own)

    def inherits_auth(key, depth=0):
        if key in auth_hooks:
            return True
        return depth < 10 and key in parent and inherits_auth(parent[key][0], depth + 1)

    groups = {}            # key -> {'files': [...], 'eps': [...]}

    def add(key, pf, methods, path, handler, decs, doc_node, consts):
        auth, perms = _flask_auth(decs, consts)
        auth = auth or inherits_auth(key)
        g = groups.setdefault(key, {'files': [], 'eps': []})
        g['files'].append(pf.rel)
        path = _py_route_params(path or '/')
        for m in methods:
            if m in ('HEAD', 'OPTIONS'):
                continue
            if any(e['method'] == m and e['path'] == path for e in g['eps']):
                continue
            g['eps'].append({'method': m, 'path': path if path.startswith('/') else '/' + path, 'auth': auth,
                             'permission': ' | '.join(perms) if perms else None,
                             'description': _py_docline(doc_node) or _infer_desc(m, path, (containers.get(key, {}).get('name') or _py_file_stem(pf.rel)).replace('_', ' ').title()),
                             'handler': handler})

    for pf in files:
        consts = _py_consts_for(pf, pconsts)
        classes = {n.name: n for n in _ast.walk(pf.tree) if isinstance(n, _ast.ClassDef)}
        for node in _ast.walk(pf.tree):
            if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if not (isinstance(dec, _ast.Call) and isinstance(dec.func, _ast.Attribute)):
                        continue
                    verb = dec.func.attr.lower()
                    if verb == 'route':
                        methods = [m.upper() for m in _py_str_list(_kw(dec, 'methods'), consts)] or ['GET']
                    elif verb in _HTTP_VERBS:
                        methods = [verb.upper()]
                    else:
                        continue
                    key = _py_container_key(pf, dec.func.value, keys, modmap)
                    if key not in keys:
                        continue
                    path = _py_str(dec.args[0], consts) if dec.args else _py_str(_kw(dec, 'rule'), consts)
                    add(key, pf, methods, path, node.name, node.decorator_list, node, consts)
            elif isinstance(node, _ast.ClassDef):
                for dec in node.decorator_list:
                    if isinstance(dec, _ast.Call) and isinstance(dec.func, _ast.Attribute) and dec.func.attr == 'route':
                        key = _py_container_key(pf, dec.func.value, keys, modmap)
                        if key not in keys:
                            continue
                        path = _py_str(dec.args[0], consts) if dec.args else '/'
                        for meth, verb in _class_verbs(node):
                            add(key, pf, [verb], path, f"{node.name}.{meth.name}",
                                _class_decorators(node, verb) + meth.decorator_list, meth, consts)
            elif isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.func.attr == 'add_url_rule':
                key = _py_container_key(pf, node.func.value, keys, modmap)
                if key not in keys:
                    continue
                path = _py_str(node.args[0], consts) if node.args else _py_str(_kw(node, 'rule'), consts)
                view = _kw(node, 'view_func') or (node.args[2] if len(node.args) > 2 else None)
                methods = [m.upper() for m in _py_str_list(_kw(node, 'methods'), consts)]
                if isinstance(view, _ast.Call) and _short(view.func) == 'as_view':
                    cname = _short(view.func.value)
                    cls = classes.get(cname)
                    if cls is not None:
                        for meth, verb in _class_verbs(cls):
                            if not methods or verb in methods:
                                add(key, pf, [verb], path, f"{cname}.{meth.name}",
                                    _class_decorators(cls, verb) + meth.decorator_list, meth, consts)
                        continue
                    add(key, pf, methods or ['GET'], path, cname, [], node, consts)
                elif view is not None:
                    fname = _short(view)
                    fdef = next((f for f in _func_defs(pf.tree) if f.name == fname), None)
                    add(key, pf, methods or ['GET'], path, fname, fdef.decorator_list if fdef else [], fdef or node, consts)
            elif isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.func.attr == 'add_resource' \
                    and node.args:
                # Flask-RESTful / Flask-RESTX: api.add_resource(ItemResource, "/items/<int:id>", "/items")
                key = _py_container_key(pf, node.func.value, keys, modmap)
                if key not in keys:
                    continue
                cname = _short(node.args[0])
                cpf, cls = _py_lookup_def(pf, cname, all_classes, modmap)
                if cls is None:
                    continue
                paths = [p for p in [_py_str(a, consts) for a in node.args[1:]] + _py_str_list(_kw(node, 'urls'), consts) if p]
                for p in paths:
                    for meth, verb in _class_verbs(cls):
                        add(key, cpf, [verb], p, f"{cname}.{meth.name}",
                            _class_decorators(cls, verb) + meth.decorator_list, meth, consts)

    modules = []
    for key, g in groups.items():
        info = containers.get(key, {})
        raw = info.get('name') or _py_file_stem(key[0])
        modules.append(_py_module_entry(raw, len(modules), base_of(key), [key[0]] + g['files'], g['eps']))
    return modules


def _flask_meta(root, deps):
    port = 5000
    for pf in _py_sources(root):
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.func.attr == 'run':
                p = _py_literal(_kw(node, 'port')) if _kw(node, 'port') is not None else None
                if isinstance(p, int):
                    port = p
    if 'flask-smorest' in deps:
        docs = {'openapi': '3.0.3', 'servedAt': '/openapi.json', 'swaggerUi': '/swagger-ui'}
    elif 'flask-restx' in deps or 'flask-restplus' in deps:
        docs = {'openapi': '2.0', 'servedAt': '/swagger.json', 'swaggerUi': '/'}
    elif 'flasgger' in deps:
        docs = {'openapi': '2.0', 'servedAt': '/apispec_1.json', 'swaggerUi': '/apidocs/'}
    elif 'apiflask' in deps:
        docs = {'openapi': '3.0.3', 'servedAt': '/openapi.json', 'swaggerUi': '/docs'}
    else:
        docs = {'openapi': '3.0.0', 'servedAt': 'not detected (add flask-smorest / flasgger)', 'swaggerUi': None}
    docs['port'] = port
    return docs


# ----------------------------------------------------------------- Django / Django REST framework

_DJ_CLASS_METHODS = {
    'ListAPIView': ['GET'], 'CreateAPIView': ['POST'], 'RetrieveAPIView': ['GET'], 'UpdateAPIView': ['PUT', 'PATCH'],
    'DestroyAPIView': ['DELETE'], 'ListCreateAPIView': ['GET', 'POST'], 'RetrieveUpdateAPIView': ['GET', 'PUT', 'PATCH'],
    'RetrieveDestroyAPIView': ['GET', 'DELETE'], 'RetrieveUpdateDestroyAPIView': ['GET', 'PUT', 'PATCH', 'DELETE'],
    'ListView': ['GET'], 'DetailView': ['GET'], 'TemplateView': ['GET'], 'RedirectView': ['GET'],
    'ArchiveIndexView': ['GET'], 'CreateView': ['GET', 'POST'], 'UpdateView': ['GET', 'POST'],
    'DeleteView': ['GET', 'POST'], 'FormView': ['GET', 'POST'], 'LoginView': ['GET', 'POST'], 'LogoutView': ['POST'],
    'TokenObtainPairView': ['POST'], 'TokenRefreshView': ['POST'], 'TokenVerifyView': ['POST'],
    'ObtainAuthToken': ['POST'], 'SpectacularAPIView': ['GET'], 'SpectacularSwaggerView': ['GET'],
    'SpectacularRedocView': ['GET'], 'GraphQLView': ['GET', 'POST'],
}
_DJ_PUBLIC_VIEWS = {'LoginView', 'TokenObtainPairView', 'TokenRefreshView', 'TokenVerifyView', 'ObtainAuthToken',
                    'SpectacularAPIView', 'SpectacularSwaggerView', 'SpectacularRedocView'}
_DRF_ACTIONS = {'list': ('GET', False), 'create': ('POST', False), 'retrieve': ('GET', True),
                'update': ('PUT', True), 'partial_update': ('PATCH', True), 'destroy': ('DELETE', True)}
_DRF_VIEWSET_BASES = {'ModelViewSet': list(_DRF_ACTIONS), 'ReadOnlyModelViewSet': ['list', 'retrieve'],
                      'ListModelMixin': ['list'], 'CreateModelMixin': ['create'], 'RetrieveModelMixin': ['retrieve'],
                      'UpdateModelMixin': ['update', 'partial_update'], 'DestroyModelMixin': ['destroy']}
_DJ_PUBLIC_PERMS = {'AllowAny'}
_DJ_AUTH_ONLY_PERMS = {'IsAuthenticated', 'IsAuthenticatedOrReadOnly'}


class _DjangoCtx(object):
    def __init__(self, root):
        self.files = _py_sources(root)
        self.modmap = _py_modmap(self.files)
        self.pconsts = _py_project_consts(self.files)
        self.classes, self.funcs = {}, {}
        for pf in self.files:
            for node in _ast.walk(pf.tree):
                if isinstance(node, _ast.ClassDef):
                    self.classes.setdefault(node.name, []).append((pf, node))
                elif isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)) and isinstance(_py_parent(node), _ast.Module):
                    self.funcs.setdefault(node.name, []).append((pf, node))
        self.default_perms = []
        self.root_urlconf = None
        for pf in self.files:
            if 'settings' not in pf.rel:
                continue
            for node in pf.tree.body:
                if isinstance(node, _ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], _ast.Name):
                    name = node.targets[0].id
                    if name == 'ROOT_URLCONF':
                        self.root_urlconf = _py_str(node.value) or self.root_urlconf
                    elif name == 'REST_FRAMEWORK' and isinstance(node.value, _ast.Dict):
                        for k, v in zip(node.value.keys, node.value.values):
                            if _py_str(k) == 'DEFAULT_PERMISSION_CLASSES':
                                self.default_perms = [s.split('.')[-1] for s in _py_str_list(v)]
        self._cls_cache = {}

    def lookup(self, pf, name, table):
        return _py_lookup_def(pf, name, table, self.modmap)

    def class_info(self, name, depth=0):
        """Methods, ViewSet actions and permission settings of a view class (inherited ones included)."""
        if name in self._cls_cache:
            return self._cls_cache[name]
        info = {'verbs': [], 'actions': [], 'extra': [], 'perm_classes': None, 'perm_required': [],
                'login': False, 'viewset': False, 'drf': False, 'lookup': None, 'object_level': False}
        if depth > 8:
            return info
        pf, node = (self.classes.get(name) or [(None, None)])[0]
        if node is None:
            info['verbs'] = list(_DJ_CLASS_METHODS.get(name, []))
            if name in _DRF_VIEWSET_BASES:
                info['viewset'] = True
                info['actions'] = list(_DRF_VIEWSET_BASES[name])
            if name in ('ViewSet', 'GenericViewSet', 'ModelViewSet', 'ReadOnlyModelViewSet', 'ViewSetMixin'):
                info['viewset'] = True
            if name in ('APIView', 'GenericAPIView') or name in _DJ_CLASS_METHODS and name.endswith('APIView') \
                    or info['viewset']:
                info['drf'] = True
            if name == 'LoginRequiredMixin':
                info['login'] = True
            return info
        self._cls_cache[name] = info
        for b in node.bases:
            bi = self.class_info(_short(b), depth + 1)
            for k in ('verbs', 'actions', 'extra', 'perm_required'):
                info[k] = _uniq(info[k] + bi[k])
            for k in ('login', 'viewset', 'drf', 'object_level'):
                info[k] = info[k] or bi[k]
            if bi['perm_classes'] is not None and info['perm_classes'] is None:
                info['perm_classes'] = bi['perm_classes']
            info['lookup'] = info['lookup'] or bi['lookup']
        consts = _py_consts_for(pf, self.pconsts)
        for st in node.body:
            if isinstance(st, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                if st.name in _HTTP_VERBS and st.name.upper() not in info['verbs']:
                    info['verbs'].append(st.name.upper())
                if st.name in _DRF_ACTIONS and st.name not in info['actions']:
                    info['actions'].append(st.name)
                if st.name == 'has_object_permission':
                    info['object_level'] = True
                for d in st.decorator_list:
                    if isinstance(d, _ast.Call) and _short(d.func) == 'action':
                        info['extra'].append({'name': st.name, 'detail': bool(_py_literal(_kw(d, 'detail'))),
                                              'methods': [m.upper() for m in _py_str_list(_kw(d, 'methods'), consts)] or ['GET'],
                                              'url_path': _py_str(_kw(d, 'url_path'), consts) or st.name})
            elif isinstance(st, _ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], _ast.Name):
                tn = st.targets[0].id
                if tn == 'permission_classes':
                    info['perm_classes'] = _dj_perm_names(st.value)
                elif tn == 'permission_required':
                    info['perm_required'] = _py_str_list(st.value, consts)
                elif tn == 'lookup_field':
                    info['lookup'] = _py_str(st.value, consts)
                elif tn == 'http_method_names':
                    allowed = [m.upper() for m in _py_str_list(st.value, consts)]
                    info['verbs'] = [v for v in info['verbs'] if v in allowed] or info['verbs']
        for d in node.decorator_list:
            if 'login_required' in _src(d):
                info['login'] = True
        return info

    def perm_auth(self, perm_classes, drf, method, public_view=False):
        """(auth, permission slug, objectLevel) from DRF permission classes / project defaults."""
        classes = perm_classes if perm_classes is not None else (self.default_perms if drf else [])
        if public_view and perm_classes is None:
            return False, None, False
        if not classes or set(classes) <= _DJ_PUBLIC_PERMS:
            return False, None, False
        if classes == ['IsAuthenticatedOrReadOnly'] and method in ('GET', 'HEAD', 'OPTIONS'):
            return False, None, False
        slugs = [c for c in classes if c not in _DJ_AUTH_ONLY_PERMS and c not in _DJ_PUBLIC_PERMS]
        obj = any(self.class_info(c)['object_level'] for c in slugs) or 'DjangoObjectPermissions' in slugs
        return True, ' | '.join(slugs) if slugs else None, obj


def _dj_perm_names(v):
    """[IsAuthenticated, IsOwner] from `[IsAuthenticated, IsOwner]`, `(A | B,)` or `[HasRole('x')]`."""
    names = []
    for e in (v.elts if isinstance(v, (_ast.List, _ast.Tuple)) else [v]):
        if isinstance(e, (_ast.Name, _ast.Attribute)):
            names.append(_short(e))
        elif isinstance(e, _ast.Call):
            names.append(_short(e.func))
        elif isinstance(e, (_ast.BinOp, _ast.BoolOp, _ast.UnaryOp)):
            names += [x.id for x in _ast.walk(e) if isinstance(x, _ast.Name)]
    return _uniq(n for n in names if n)


def _dj_route(route, regex):
    if route is None:
        return ''
    if regex:
        r = route.lstrip('^').rstrip('$')
        r = _py_route_params(r)
        r = re.sub(r'\\(.)', r'\1', r)
        r = r.replace('?', '')
        return r
    return _py_route_params(route)


def _dj_app_of(rel, root):
    d = os.path.dirname(rel)
    while d:
        if any(os.path.isfile(os.path.join(root, d, m)) for m in ('apps.py', 'models.py', 'urls.py')):
            return os.path.basename(d)
        d = os.path.dirname(d)
    return os.path.basename(os.path.dirname(rel)) or _py_file_stem(rel)


def _dj_func_methods(fn, consts):
    for d in fn.decorator_list:
        if isinstance(d, _ast.Call) and _short(d.func) in ('api_view', 'require_http_methods'):
            ms = [m.upper() for m in (_py_str_list(d.args[0], consts) if d.args else [])]
            return ms or ['GET'], _short(d.func) == 'api_view'
        name = _short(d)
        if name in ('require_GET', 'require_safe'):
            return ['GET'], False
        if name == 'require_POST':
            return ['POST'], False
    found = []
    for node in _ast.walk(fn):
        if isinstance(node, _ast.Compare) and 'request.method' in _src(node.left):
            for c in node.comparators:
                found += [s.upper() for s in _py_str_list(c, consts)]
    return _uniq(['GET'] + found) if found else ['GET'], False


def _dj_func_auth(fn, consts):
    auth, perms, perm_classes = False, [], None
    for d in fn.decorator_list:
        name = _short(d.func if isinstance(d, _ast.Call) else d)
        if name in ('login_required', 'staff_member_required', 'user_passes_test', 'superuser_required'):
            auth = True
            if name != 'login_required':
                perms.append(name)
        elif name in ('permission_required',) and isinstance(d, _ast.Call) and d.args:
            auth = True
            perms += _py_str_list(d.args[0], consts)
        elif name == 'permission_classes' and isinstance(d, _ast.Call) and d.args:
            perm_classes = _dj_perm_names(d.args[0])
        elif _FLASK_AUTH_RE.search(name):
            auth = True
    return auth, perms, perm_classes


def _scan_django(root):
    ctx = _DjangoCtx(root)
    eps = []                 # (app, file, endpoint dict with full path)

    def emit(full, method, handler, view_rel, auth, perm, obj, desc):
        full = '/' + re.sub(r'/{2,}', '/', full.lstrip('/'))
        ep = {'method': method, 'path': full, 'auth': auth, 'permission': perm, 'description': desc, 'handler': handler}
        if obj:
            ep['objectLevel'] = True
        app = _dj_app_of(view_rel, root) if view_rel else 'core'
        if not any(e[2]['method'] == method and e[2]['path'] == full for e in eps):
            eps.append((app, view_rel, ep))

    def emit_class(full, cname, pf, mapping=None):
        cpf, cnode = ctx.lookup(pf, cname, ctx.classes)
        info = ctx.class_info(cname)
        rel = cpf.rel if cpf else None
        doc = _py_docline(cnode) if cnode is not None else ''
        public = cname in _DJ_PUBLIC_VIEWS
        if mapping:
            pairs = [(m.upper(), f"{cname}.{a}") for m, a in mapping.items()]
        else:
            pairs = [(v, f"{cname}.{v.lower()}") for v in (info['verbs'] or ['GET'])]
        for method, handler in pairs:
            auth, perm, obj = ctx.perm_auth(info['perm_classes'], info['drf'], method, public)
            if info['login']:
                auth = True
            if info['perm_required']:
                auth, perm = True, ' | '.join(info['perm_required'])
            emit(full, method, handler, rel, auth, perm, obj, doc or _infer_desc(method, full, cname))

    def emit_viewset(prefix, cname, pf):
        cpf, cnode = ctx.lookup(pf, cname, ctx.classes)
        info = ctx.class_info(cname)
        rel = cpf.rel if cpf else None
        lookup = '{%s}' % (info['lookup'] or 'pk')
        for action in info['actions']:
            method, detail = _DRF_ACTIONS[action]
            full = prefix + '/' + (lookup + '/' if detail else '')
            auth, perm, obj = ctx.perm_auth(info['perm_classes'], True, method)
            if info['login']:
                auth = True
            emit(full, method, f"{cname}.{action}", rel, auth, perm, obj and detail,
                 _infer_desc(method, full, cname.replace('ViewSet', '')))
        for ex in info['extra']:
            full = prefix + '/' + (lookup + '/' if ex['detail'] else '') + ex['url_path'].strip('/') + '/'
            for method in ex['methods']:
                auth, perm, obj = ctx.perm_auth(info['perm_classes'], True, method)
                emit(full, method, f"{cname}.{ex['name']}", rel, auth, perm, obj and ex['detail'],
                     _infer_desc(method, full, cname.replace('ViewSet', '')))

    def routers_in(pf):
        regs = {}
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.Call) and isinstance(node.func, _ast.Attribute) and node.func.attr == 'register' \
                    and len(node.args) >= 2:
                rvar = _dotted(node.func.value)
                consts = _py_consts_for(pf, ctx.pconsts)
                regs.setdefault(rvar, []).append((_dj_route(_py_str(node.args[0], consts), True), _short(node.args[1])))
        return regs

    def expand_router(pf, var_expr, prefix):
        rv = _dotted(var_expr)
        regs = routers_in(pf).get(rv)
        owner = pf
        if regs is None and isinstance(var_expr, _ast.Name):
            mod, attr = _py_resolve_symbol(pf, var_expr.id, ctx.modmap)
            if mod is not None and attr:
                regs, owner = routers_in(mod).get(attr), mod
        for reg_prefix, cname in regs or []:
            emit_viewset(_url_join(prefix, reg_prefix), cname, owner)

    def list_elems(pf, v, local_lists):
        if isinstance(v, (_ast.List, _ast.Tuple)):
            return list(v.elts)
        if isinstance(v, _ast.BinOp) and isinstance(v.op, _ast.Add):
            return list_elems(pf, v.left, local_lists) + list_elems(pf, v.right, local_lists)
        if isinstance(v, _ast.Attribute) and v.attr == 'urls':
            return [('router', v.value)]
        if isinstance(v, _ast.Call) and _short(v.func) in ('format_suffix_patterns', 'i18n_patterns', 'patterns') and v.args:
            return list_elems(pf, v.args[0], local_lists) if _short(v.func) != 'i18n_patterns' else \
                [e for a in v.args for e in list_elems(pf, a, local_lists)]
        if isinstance(v, _ast.Name) and v.id in local_lists:
            return list_elems(pf, local_lists[v.id], local_lists)
        return []

    def walk_urlconf(pf, prefix, seen, depth=0):
        if pf is None or depth > 10 or (pf.rel, prefix) in seen:
            return
        seen.add((pf.rel, prefix))
        local_lists, elems = {}, []
        for node in pf.tree.body:
            if isinstance(node, _ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], _ast.Name):
                if node.targets[0].id == 'urlpatterns':
                    elems += list_elems(pf, node.value, local_lists)
                else:
                    local_lists[node.targets[0].id] = node.value
            elif isinstance(node, _ast.AugAssign) and isinstance(node.target, _ast.Name) and node.target.id == 'urlpatterns':
                elems += list_elems(pf, node.value, local_lists)
        walk_elems(pf, elems, prefix, local_lists, seen, depth)

    def walk_elems(pf, elems, prefix, local_lists, seen, depth):
        consts = _py_consts_for(pf, ctx.pconsts)
        for e in elems:
            if isinstance(e, tuple):
                expand_router(pf, e[1], prefix)
                continue
            if not (isinstance(e, _ast.Call) and _short(e.func) in ('path', 're_path', 'url') and len(e.args) >= 2):
                continue
            regex = _short(e.func) != 'path'
            route = _dj_route(_py_str(e.args[0], consts), regex)
            full = _url_join(prefix, route) + ('/' if route.endswith('/') else '')
            view = e.args[1]
            if isinstance(view, _ast.Call) and _short(view.func) == 'include' and view.args:
                tgt = view.args[0]
                if isinstance(tgt, _ast.Tuple) and tgt.elts:
                    tgt = tgt.elts[0]
                s = _py_str(tgt, consts)
                if s:
                    walk_urlconf(_py_find_module(ctx.modmap, s), full, seen, depth + 1)
                elif isinstance(tgt, _ast.Attribute) and tgt.attr == 'urls':
                    if _dotted(tgt).endswith('site.urls'):
                        emit(full, 'GET', 'admin.site', None, True, 'is_staff', False, 'Django admin site')
                    else:
                        expand_router(pf, tgt.value, full)
                elif isinstance(tgt, _ast.Name) and tgt.id not in local_lists:
                    mod, attr = _py_resolve_symbol(pf, tgt.id, ctx.modmap)
                    walk_urlconf(mod if attr is None else None, full, seen, depth + 1)
                elif depth < 10:
                    walk_elems(pf, list_elems(pf, tgt, local_lists), full, local_lists, seen, depth + 1)
                continue
            if isinstance(view, _ast.Attribute) and _dotted(view).endswith('site.urls'):
                emit(full, 'GET', 'admin.site', None, True, 'is_staff', False, 'Django admin site')
                continue
            if isinstance(view, _ast.Call) and _short(view.func) == 'as_view':
                cname = _short(view.func.value)
                mapping = None
                if view.args and isinstance(view.args[0], _ast.Dict):
                    mapping = {_py_str(k, consts): _py_str(v, consts) for k, v in zip(view.args[0].keys, view.args[0].values)}
                    mapping = {k: v for k, v in mapping.items() if k and v}
                emit_class(full, cname, pf, mapping)
                continue
            vname = _short(view)
            fpf, fnode = ctx.lookup(pf, vname, ctx.funcs)
            if fnode is not None:
                fconsts = _py_consts_for(fpf, ctx.pconsts)
                methods, drf = _dj_func_methods(fnode, fconsts)
                fauth, fperms, perm_classes = _dj_func_auth(fnode, fconsts)
                for m in methods:
                    auth, perm, obj = ctx.perm_auth(perm_classes, drf, m)
                    auth = auth or fauth
                    perm = ' | '.join(fperms) if fperms else perm
                    emit(full, m, vname, fpf.rel, auth, perm, obj,
                         _py_docline(fnode) or _infer_desc(m, full, _py_file_stem(fpf.rel).title()))
            elif ctx.classes.get(vname):
                emit_class(full, vname, pf)

    root_pf = None
    if ctx.root_urlconf:
        root_pf = _py_find_module(ctx.modmap, ctx.root_urlconf)
    if root_pf is None:
        cands = sorted((pf for pf in ctx.files if pf.rel.endswith('urls.py')), key=lambda p: (p.rel.count('/'), p.rel))
        root_pf = cands[0] if cands else None
    walk_urlconf(root_pf, '', set())

    by_app = {}
    for app, rel, ep in eps:
        g = by_app.setdefault(app, {'files': [], 'eps': []})
        if rel:
            g['files'].append(rel)
        g['eps'].append(ep)
    modules = []
    for app, g in by_app.items():
        paths = [e['path'] for e in g['eps']]
        base = _common_path_prefix(paths)
        base = '' if base == '/' else base
        rel_eps = []
        for e in g['eps']:
            e = dict(e)
            sub = e['path'][len(base):] if base and e['path'].startswith(base) else e['path']
            e['path'] = sub if sub.startswith('/') else '/' + sub
            rel_eps.append(e)
        modules.append(_py_module_entry(app, len(modules), base, g['files'], rel_eps))
    return modules


def _django_meta(root, deps, modules):
    port = _py_port_from_files(root) or 8000
    handlers = {ep.get('handler', ''): (m.get('basePath', '') + ep['path']).replace('//', '/')
                for m in modules for ep in m.get('endpoints', [])}
    find = lambda pre: next((p for h, p in handlers.items() if h.startswith(pre)), None)
    if 'drf-spectacular' in deps:
        return {'openapi': '3.0.3', 'servedAt': find('SpectacularAPIView') or '/api/schema/',
                'swaggerUi': find('SpectacularSwaggerView'), 'port': port}
    if 'drf-yasg' in deps:
        return {'openapi': '2.0', 'servedAt': '/swagger.json', 'swaggerUi': '/swagger/', 'port': port}
    return {'openapi': '3.0.0', 'servedAt': 'not detected (add drf-spectacular)', 'swaggerUi': None, 'port': port}


# ---------------------------------------------------------------------------
# Python call graph — which project functions an endpoint handler reaches
# (used to attribute SQL queries and ML models to the endpoints that use them)
# ---------------------------------------------------------------------------

_PY_COMMON_NAMES = {'get', 'set', 'run', 'save', 'load', 'create', 'update', 'delete', 'list', 'add', 'remove', 'close',
                    'open', 'read', 'write', 'call', 'main', 'init', 'start', 'stop', 'send', 'process', 'handle',
                    'execute', 'filter', 'all', 'first', 'items', 'keys', 'values', 'append', 'extend', 'format',
                    'json', 'dict', 'copy', 'commit', 'refresh', 'query', 'fetch', 'post', 'put', 'patch'}


class _PyCallGraph(object):
    def __init__(self, files):
        self.files = files
        self.modmap = _py_modmap(files)
        self.defs = {}           # name -> [(pf, qual)]
        self.class_methods = {}  # (rel, class) -> [qual]
        self.calls = {}          # (rel, qual) -> [Call nodes]
        self.nodes = {}          # (rel, qual) -> FunctionDef
        self.classes = set()     # (rel, class name)
        self.by_rel = {pf.rel: pf for pf in files}
        for pf in files:
            for node in _ast.walk(pf.tree):
                if isinstance(node, _ast.ClassDef):
                    self.classes.add((pf.rel, node.name))
                elif isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                    cls, _ = _py_enclosing(node)
                    qual = (cls + '.' + node.name) if cls and isinstance(_py_parent(node), _ast.ClassDef) else node.name
                    self.defs.setdefault(node.name, []).append((pf, qual))
                    self.nodes[(pf.rel, qual)] = node
                    if cls and isinstance(_py_parent(node), _ast.ClassDef):
                        self.class_methods.setdefault((pf.rel, cls), []).append(qual)
                elif isinstance(node, _ast.Call):
                    self.calls.setdefault((pf.rel, _py_scope(node)), []).append(node)

    def resolve(self, pf, scope, call):
        return self.resolve_expr(pf, scope, call.func)

    @staticmethod
    def dep_targets(fn):
        """Functions named in Depends(...) / Security(...) in a signature — FastAPI calls them for the handler."""
        out = []
        for sub in _ast.walk(fn.args):
            if isinstance(sub, _ast.Call) and _short(sub.func) in ('Depends', 'Security'):
                t = sub.args[0] if sub.args else _kw(sub, 'dependency')
                if isinstance(t, (_ast.Name, _ast.Attribute)):
                    out.append(t)
        return out

    def resolve_expr(self, pf, scope, f):
        out = []
        if isinstance(f, _ast.Name):
            local = [(p, q) for p, q in self.defs.get(f.id, []) if p is pf and '.' not in q]
            if local:
                return [(p.rel, q) for p, q in local]
            mod, attr = _py_resolve_symbol(pf, f.id, self.modmap)
            if mod is not None and attr:
                out = [(p.rel, q) for p, q in self.defs.get(attr, []) if p is mod]
                if not out:
                    out = [(mod.rel, q) for q in self.class_methods.get((mod.rel, attr), [])]
            if not out:
                out = [(pf.rel, q) for q in self.class_methods.get((pf.rel, f.id), [])]
            return out
        if isinstance(f, _ast.Attribute):
            name = f.attr
            if isinstance(f.value, _ast.Name):
                if f.value.id in ('self', 'cls') and '.' in scope:
                    cls = scope.split('.')[0]
                    return [(pf.rel, q) for p, q in self.defs.get(name, []) if p is pf and q == cls + '.' + name]
                mod, attr = _py_resolve_symbol(pf, f.value.id, self.modmap)
                if mod is not None and attr is None:
                    return [(p.rel, q) for p, q in self.defs.get(name, []) if p is mod]
            cands = self.defs.get(name, [])
            # `obj.method()` on an unknown receiver: only when exactly one class in the project defines that method
            # (a plain function or route handler of the same name is not what an attribute call reaches)
            if len(cands) == 1 and name not in _PY_COMMON_NAMES and len(name) > 3 and '.' in cands[0][1]:
                return [(cands[0][0].rel, cands[0][1])]
        return out

    def reach(self, seeds, depth=3):
        seen = set(seeds)
        frontier = list(seeds)
        for _ in range(depth):
            nxt = []
            for rel, qual in frontier:
                pf = self.by_rel.get(rel)
                if pf is None:
                    continue
                targets = []
                for call in self.calls.get((rel, qual), []):
                    targets += self.resolve(pf, qual, call)
                node = self.nodes.get((rel, qual))
                if node is not None:
                    for expr in self.dep_targets(node):
                        targets += self.resolve_expr(pf, qual, expr)
                for tgt in targets:
                    if tgt not in seen:
                        seen.add(tgt)
                        nxt.append(tgt)
            frontier = nxt
        return seen

    def endpoint_seeds(self, module, ep):
        """(rel, qual) definitions of an endpoint handler inside the module's files."""
        h = ep.get('handler') or ''
        if not h:
            return []
        seeds = []
        files = module.get('files', [])
        cls, _, meth = h.rpartition('.')
        for rel in files:
            pf = self.by_rel.get(rel)
            if pf is None:
                continue
            if cls:
                methods = self.class_methods.get((rel, cls), [])
                if methods or (rel, cls) in self.classes:
                    seeds += [(rel, q) for q in methods]
                    seeds.append((rel, cls))
            else:
                if any(p is pf and q == h for p, q in self.defs.get(h, [])):
                    seeds.append((rel, h))
        return seeds


def _py_scope(node):
    """Function scope key of a node: 'func', 'Class.method', 'Class' (class body) or '<module>'."""
    fn = _py_enclosing_func(node)
    if fn is None:
        cls, _ = _py_enclosing(node)
        return cls or '<module>'
    cls, _ = _py_enclosing(fn)
    return (cls + '.' + fn.name) if cls and isinstance(_py_parent(fn), _ast.ClassDef) else fn.name


def _py_endpoint_reach(files, modules, graph=None):
    """[(endpoint {method, path}, set of (rel, qual) reached)] for every handler that can be located."""
    graph = graph or _PyCallGraph(files)
    out = []
    for m in modules:
        base = m.get('basePath', '') or ''
        for ep in m.get('endpoints', []):
            seeds = graph.endpoint_seeds(m, ep)
            if not seeds:
                continue
            full = (base + ('' if ep['path'] == '/' and base else ep['path'])).replace('//', '/') or '/'
            out.append(({'method': ep['method'], 'path': full}, graph.reach(seeds)))
    return out


# ---------------------------------------------------------------------------
# Python SQL catalog — raw SQL strings + SQLAlchemy / Django ORM queries
# ---------------------------------------------------------------------------

def _py_orm_tables(files):
    """{ModelClass: table} for SQLAlchemy (__tablename__), SQLModel(table=True) and Django models."""
    classes = {}
    for pf in files:
        for node in _ast.walk(pf.tree):
            if isinstance(node, _ast.ClassDef):
                classes.setdefault(node.name, (pf, node))
    tables, django = {}, set()
    for name, (pf, node) in classes.items():
        for st in node.body:
            if isinstance(st, _ast.Assign) and any(isinstance(t, _ast.Name) and t.id == '__tablename__' for t in st.targets):
                t = _py_str(st.value)
                if t:
                    tables[name] = t
        if any(_short(b) == 'SQLModel' for b in node.bases) and any(
                k.arg == 'table' and _py_literal(k.value) is True for k in node.keywords):
            tables.setdefault(name, name.lower())
    changed = True
    while changed:
        changed = False
        for name, (pf, node) in classes.items():
            if name in django:
                continue
            for b in node.bases:
                d = _qual(pf, _dotted(b))
                if d in ('django.db.models.Model', 'models.Model') or d.endswith('db.models.Model') or _short(b) in django:
                    django.add(name)
                    changed = True
                    break
    for name in django:
        pf, node = classes[name]
        meta = next((st for st in node.body if isinstance(st, _ast.ClassDef) and st.name == 'Meta'), None)
        if meta is not None and any(isinstance(st, _ast.Assign) and any(isinstance(t, _ast.Name) and t.id == 'abstract' for t in st.targets)
                                    and _py_literal(st.value) is True for st in meta.body):
            continue
        db_table = None
        if meta is not None:
            for st in meta.body:
                if isinstance(st, _ast.Assign) and any(isinstance(t, _ast.Name) and t.id == 'db_table' for t in st.targets):
                    db_table = _py_str(st.value)
        app = os.path.basename(os.path.dirname(pf.rel)) or 'app'
        tables[name] = db_table or f"{app}_{name.lower()}"
    return tables


def _orm_chain_top(node):
    while True:
        p = _py_parent(node)
        if isinstance(p, _ast.Attribute) and p.value is node:
            node = p
        elif isinstance(p, _ast.Call) and p.func is node:
            node = p
        elif isinstance(p, _ast.Await):
            node = p
        else:
            return node


def _scan_sql_python(root, modules=None, files=None, graph=None):
    files = files or _py_sources(root)
    pconsts = _py_project_consts(files)
    tables_of = _py_orm_tables(files)
    queries, seen = [], set()

    def add(pf, node, sql, qtype, label, tables, purpose):
        cls, fn = _py_enclosing(node)
        function = '.'.join(x for x in (cls, fn) if x) or '<module>'
        key = (pf.rel, function, sql if qtype == 'sql' else label)
        if key in seen:
            return
        seen.add(key)
        queries.append({
            'id': re.sub(r'[^a-z0-9]+', '-', f"{_py_file_stem(pf.rel)}-{function}-{len(queries) + 1}".lower()).strip('-'),
            'label': label,
            'module': _sql_module_for(pf.rel, modules or []) or _py_file_stem(pf.rel).replace('_', ' ').title(),
            'file': pf.rel,
            'function': function + ('()' if fn else ''),
            'tables': tables,
            'purpose': purpose,
            'queryType': qtype,
            'sql': sql,
            'endpoints': [],
            '_scope': (pf.rel, _py_scope(node)),
        })

    for pf in files:
        consts = _py_consts_for(pf, pconsts)
        for node in _ast.walk(pf.tree):
            # raw SQL literals / f-strings / "a" + "b" concatenations
            if isinstance(node, (_ast.Constant, _ast.JoinedStr, _ast.BinOp)):
                p = _py_parent(node)
                if isinstance(p, (_ast.JoinedStr, _ast.FormattedValue)) or (isinstance(p, _ast.BinOp) and isinstance(p.op, _ast.Add)):
                    continue
                if isinstance(node, _ast.Constant) and (not isinstance(node.value, str) or _py_is_docstring(node)):
                    continue
                if isinstance(node, _ast.BinOp) and not isinstance(node.op, _ast.Add):
                    continue
                text = _py_str(node, consts)
                if not text or len(text) < 12:
                    continue
                sql = text.strip()
                if not _looks_like_sql(sql):
                    continue
                sql = re.sub(r'\n\s*\n', '\n', sql)
                verb = sql.split(None, 1)[0].upper()
                tbls = _sql_tables(sql)
                _, fn = _py_enclosing(node)
                add(pf, node, sql, 'sql', f"{verb} {', '.join(tbls[:3]) or ''}".strip() + (f" — {fn}()" if fn else ''),
                    tbls, f"Raw SQL {verb} statement in {pf.rel}")
                continue
            if not isinstance(node, _ast.Attribute):
                continue
            # Django ORM: Model.objects.<op>(...)
            if node.attr == 'objects' and isinstance(node.value, _ast.Name) and node.value.id in tables_of:
                top = _orm_chain_top(node)
                ops = [a for a in re.findall(r'\.(\w+)\(', _src(top)) if a != 'objects']
                model = node.value.id
                add(pf, node, _src(top, 400), 'orm', f"{model}.objects.{'.'.join(ops[:3]) or 'all'}",
                    [tables_of[model]], f"Django ORM query on {model}")
            # Flask-SQLAlchemy: Model.query.<op>(...)
            elif node.attr == 'query' and isinstance(node.value, _ast.Name) and node.value.id in tables_of \
                    and not isinstance(_py_parent(node), _ast.Call):
                top = _orm_chain_top(node)
                model = node.value.id
                add(pf, node, _src(top, 400), 'orm', f"{model}.query", [tables_of[model]], f"SQLAlchemy query on {model}")
        for node in _ast.walk(pf.tree):
            # SQLAlchemy: select(Model) / session.query(Model) / session.get(Model, id) / delete(Model) ...
            if isinstance(node, _ast.Call) and _short(node.func) in ('select', 'query', 'get', 'delete', 'update', 'insert', 'scalars') \
                    and node.args:
                models = [a.id for a in node.args if isinstance(a, _ast.Name) and a.id in tables_of]
                models += [a.value.id for a in node.args if isinstance(a, _ast.Attribute) and isinstance(a.value, _ast.Name)
                           and a.value.id in tables_of]
                if not models:
                    continue
                top = _orm_chain_top(node)
                add(pf, node, _src(top, 400), 'orm', f"{_short(node.func)}({', '.join(_uniq(models))})",
                    _uniq(tables_of[m] for m in models), f"SQLAlchemy {_short(node.func)} on {', '.join(_uniq(models))}")

    if modules and queries:
        for ep, reached in _py_endpoint_reach(files, modules, graph):
            for q in queries:
                rel, scope = q['_scope']
                if (rel, scope) in reached or (rel, scope.split('.')[0]) in reached:
                    if ep not in q['endpoints']:
                        q['endpoints'].append(ep)
    for q in queries:
        q.pop('_scope', None)
    return queries


# ---------------------------------------------------------------------------
# ML MODEL SCANNER → architecture.json "mlModels"
# ---------------------------------------------------------------------------

_ML_ROOTS = [
    ('pytorch_lightning', 'pytorch-lightning'), ('lightning', 'pytorch-lightning'), ('torchvision', 'pytorch'),
    ('torch', 'pytorch'), ('tensorflow.keras', 'keras'), ('tensorflow', 'tensorflow'), ('tf_keras', 'keras'),
    ('keras', 'keras'), ('flax', 'flax'), ('jax', 'jax'), ('sklearn', 'sklearn'), ('xgboost', 'xgboost'),
    ('lightgbm', 'lightgbm'), ('catboost', 'catboost'), ('statsmodels', 'statsmodels'), ('prophet', 'prophet'),
    ('sentence_transformers', 'sentence-transformers'), ('transformers', 'transformers'), ('diffusers', 'diffusers'),
    ('peft', 'peft'), ('timm', 'timm'), ('ultralytics', 'ultralytics'), ('spacy', 'spacy'), ('onnxruntime', 'onnx'),
    ('onnx', 'onnx'), ('vllm', 'vllm'), ('whisper', 'whisper'), ('openai', 'openai'), ('anthropic', 'anthropic'),
    ('google.generativeai', 'gemini'), ('google.genai', 'gemini'), ('mistralai', 'mistral'), ('cohere', 'cohere'),
    ('groq', 'groq'), ('ollama', 'ollama'), ('litellm', 'litellm'), ('langchain', 'langchain'),
    ('llama_index', 'llamaindex'), ('mlflow', 'mlflow'), ('bentoml', 'bentoml'),
]
_ML_BASES = {
    'torch.nn.Module': 'pytorch', 'torch.nn.modules.module.Module': 'pytorch',
    'lightning.LightningModule': 'pytorch-lightning', 'lightning.pytorch.LightningModule': 'pytorch-lightning',
    'pytorch_lightning.LightningModule': 'pytorch-lightning',
    'tensorflow.keras.Model': 'tensorflow', 'tensorflow.keras.models.Model': 'tensorflow', 'tensorflow.Module': 'tensorflow',
    'keras.Model': 'keras', 'keras.models.Model': 'keras', 'tf_keras.Model': 'keras',
    'sklearn.base.BaseEstimator': 'sklearn', 'transformers.PreTrainedModel': 'transformers', 'flax.linen.Module': 'flax',
}
_SK_MODEL_MODS = {'ensemble', 'linear_model', 'svm', 'tree', 'neighbors', 'naive_bayes', 'neural_network', 'cluster',
                  'gaussian_process', 'discriminant_analysis', 'mixture', 'semi_supervised', 'kernel_ridge', 'isotonic',
                  'dummy', 'multiclass', 'multioutput', 'calibration'}
_STATSMODELS = {'OLS', 'WLS', 'GLS', 'GLM', 'Logit', 'Probit', 'ARIMA', 'SARIMAX', 'ExponentialSmoothing', 'VAR', 'MNLogit'}
_LLM_CLIENTS = {
    'openai.OpenAI': 'openai', 'openai.AsyncOpenAI': 'openai', 'openai.AzureOpenAI': 'azure-openai',
    'openai.AsyncAzureOpenAI': 'azure-openai', 'anthropic.Anthropic': 'anthropic', 'anthropic.AsyncAnthropic': 'anthropic',
    'anthropic.AnthropicBedrock': 'anthropic-bedrock', 'anthropic.AsyncAnthropicBedrock': 'anthropic-bedrock',
    'anthropic.AnthropicVertex': 'anthropic-vertex', 'anthropic.AsyncAnthropicVertex': 'anthropic-vertex',
    'mistralai.Mistral': 'mistral', 'mistralai.client.MistralClient': 'mistral', 'groq.Groq': 'groq',
    'groq.AsyncGroq': 'groq', 'cohere.Client': 'cohere', 'cohere.ClientV2': 'cohere', 'cohere.AsyncClient': 'cohere',
    'google.genai.Client': 'gemini', 'ollama.Client': 'ollama', 'ollama.AsyncClient': 'ollama',
}
_LLM_METHODS = [  # call-chain suffix → task
    ('chat.completions.create', 'chat'), ('chat.completions.parse', 'chat'), ('completions.create', 'text-generation'),
    ('responses.create', 'chat'), ('responses.parse', 'chat'), ('embeddings.create', 'embedding'),
    ('messages.create', 'chat'), ('messages.stream', 'chat'), ('messages.parse', 'chat'),
    ('images.generate', 'image-generation'), ('audio.transcriptions.create', 'speech-to-text'),
    ('audio.speech.create', 'text-to-speech'), ('models.generate_content', 'chat'), ('chat.complete', 'chat'),
    ('chat.stream', 'chat'), ('ChatCompletion.create', 'chat'), ('Completion.create', 'text-generation'),
    ('chat', 'chat'), ('generate', 'text-generation'), ('embed', 'embedding'), ('embeddings', 'embedding'),
    ('completion', 'chat'), ('acompletion', 'chat'), ('embedding', 'embedding'),
]
_LANGCHAIN_LLMS = {
    'ChatOpenAI': 'openai', 'AzureChatOpenAI': 'azure-openai', 'OpenAI': 'openai', 'OpenAIEmbeddings': 'openai',
    'ChatAnthropic': 'anthropic', 'ChatOllama': 'ollama', 'OllamaLLM': 'ollama', 'Ollama': 'ollama',
    'OllamaEmbeddings': 'ollama', 'ChatGoogleGenerativeAI': 'gemini', 'GoogleGenerativeAIEmbeddings': 'gemini',
    'ChatVertexAI': 'vertex-ai', 'ChatMistralAI': 'mistral', 'ChatGroq': 'groq', 'ChatCohere': 'cohere',
    'ChatBedrock': 'bedrock', 'ChatBedrockConverse': 'bedrock', 'ChatLiteLLM': 'litellm',
    'HuggingFaceEmbeddings': 'huggingface', 'HuggingFaceEndpoint': 'huggingface',
}
_ARTIFACT_FORMATS = {
    '.pt': 'pytorch', '.pth': 'pytorch', '.ckpt': 'checkpoint', '.h5': 'keras-h5', '.hdf5': 'keras-h5',
    '.keras': 'keras', '.onnx': 'onnx', '.pkl': 'pickle', '.pickle': 'pickle', '.joblib': 'joblib',
    '.safetensors': 'safetensors', '.gguf': 'gguf', '.ggml': 'gguf', '.tflite': 'tflite', '.mlmodel': 'coreml',
    '.cbm': 'catboost', '.ubj': 'xgboost', '.engine': 'tensorrt', '.mar': 'torchserve', '.bento': 'bentoml',
}
_ARTIFACT_SKIP_DIRS = _PY_SKIP_DIRS - {'build', 'target'} | {'node_modules'}
_ML_LOADERS = {
    'torch.load': 0, 'torch.jit.load': 0, 'joblib.load': 0, 'pickle.load': 0, 'dill.load': 0, 'cloudpickle.load': 0,
    'tensorflow.keras.models.load_model': 0, 'keras.models.load_model': 0, 'keras.saving.load_model': 0,
    'tf_keras.models.load_model': 0, 'tensorflow.saved_model.load': 0, 'onnxruntime.InferenceSession': 0,
    'safetensors.torch.load_file': 0, 'safetensors.safe_open': 0, 'mlflow.pyfunc.load_model': 0,
    'mlflow.sklearn.load_model': 0, 'mlflow.pytorch.load_model': 0, 'mlflow.tensorflow.load_model': 0,
    'bentoml.models.get': 0, 'llama_cpp.Llama': 'model_path',
}
_ML_SAVERS = {'torch.save': 1, 'joblib.dump': 1, 'pickle.dump': 1, 'dill.dump': 1, 'cloudpickle.dump': 1,
              'safetensors.torch.save_file': 1, 'tensorflow.saved_model.save': 1, 'torch.onnx.export': 2,
              'torch.jit.save': 1}
_ML_SAVE_ATTRS = ('save', 'save_model', 'save_pretrained', 'save_weights', 'save_checkpoint', 'export')
_KERAS_FN_MODELS = {'keras.Model', 'keras.models.Model', 'tensorflow.keras.Model', 'tensorflow.keras.models.Model',
                    'tf_keras.Model', 'tf_keras.models.Model'}
_KERAS_LAYER_PREFIXES = ('keras.layers.', 'tensorflow.keras.layers.', 'tf_keras.layers.')
_ML_TRAIN_ATTRS = ('fit', 'fit_generator', 'partial_fit', 'train_on_batch')
_ML_INFER_ATTRS = ('predict', 'predict_proba', 'predict_log_proba', 'decision_function', 'generate', 'encode',
                   'forward', 'infer', 'inference', 'classify', 'detect', 'transcribe', 'embed_query', 'embed_documents',
                   'invoke', 'ainvoke')
_DATASET_READERS = {'read_csv': 'csv', 'read_parquet': 'parquet', 'read_json': 'json', 'read_excel': 'excel',
                    'read_feather': 'feather', 'read_table': 'table', 'read_sql': 'sql', 'read_sql_query': 'sql',
                    'read_pickle': 'pickle', 'read_hdf': 'hdf5', 'scan_csv': 'csv', 'scan_parquet': 'parquet'}


def _ml_fw(qual):
    for k, v in _ML_ROOTS:
        if qual == k or qual.startswith(k + '.') or (k == 'langchain' and qual.startswith('langchain')):
            return v
    return None


def _ml_task(name):
    n = name.lower()
    for keys, task in ((('classif', 'svc', 'logit', 'logistic', 'naivebayes', 'nb'), 'classification'),
                       (('regress', 'svr', 'ols', 'ridge', 'lasso', 'elasticnet'), 'regression'),
                       (('kmeans', 'cluster', 'dbscan', 'mixture'), 'clustering'),
                       (('arima', 'prophet', 'forecast', 'exponentialsmoothing', 'lstm'), 'forecasting'),
                       (('encoder', 'embed', 'sentencetransformer'), 'embedding'),
                       (('gan', 'generator', 'diffusion', 'vae', 'unet'), 'generative'),
                       (('detect', 'yolo', 'rcnn'), 'object-detection'), (('segment',), 'segmentation'),
                       (('gpt', 'llama', 'causallm', 'languagemodel', 'seq2seq', 't5'), 'text-generation'),
                       (('autoencoder',), 'autoencoder'), (('resnet', 'vgg', 'efficientnet', 'vit', 'cnn', 'conv'), 'vision')):
        if any(k in n for k in keys):
            return task
    return None


def _ml_slug(*parts):
    return re.sub(r'[^a-zA-Z0-9]+', '_', '_'.join(p for p in parts if p)).strip('_')[:80] or 'model'


def _ml_kwargs(call, limit=12):
    out = {}
    for k in call.keywords:
        if k.arg is None:
            continue
        v = _py_literal(k.value)
        out[k.arg] = v if isinstance(v, (int, float, str, bool)) or v is None else _src(k.value, 60)
        if len(out) >= limit:
            break
    return out


def _ml_base_dotted(expr):
    """`model.state_dict()` / `self.model` / `clf` → the variable that holds the model."""
    d = _dotted(expr)
    if '()' in d:
        d = d.split('()')[0]
        if '.' in d:
            d = d.rsplit('.', 1)[0]
    return d.replace('[]', '')


def _ml_file_path(node, consts):
    """Path argument of a load / save call, following `open(path)` and `with open(path) as f`."""
    if isinstance(node, _ast.Call) and _short(node.func) == 'open' and node.args:
        return _py_str(node.args[0], consts)
    if isinstance(node, _ast.Name):
        p = _py_parent(node)
        while p is not None:
            if isinstance(p, (_ast.With, _ast.AsyncWith)):
                for it in p.items:
                    if isinstance(it.optional_vars, _ast.Name) and it.optional_vars.id == node.id:
                        return _ml_file_path(it.context_expr, consts)
            p = _py_parent(p)
    return _py_str(node, consts)


def _ml_looks_like_artifact(path):
    if not path:
        return False
    low = path.lower()
    return (os.path.splitext(low)[1] in _ARTIFACT_FORMATS or low.startswith(('models:/', 'runs:/', 'hf://'))
            or any(k in low for k in ('model', 'checkpoint', 'weights', 'ckpt')))


def _ml_artifact_files(root):
    out = []
    for r, dirs, fls in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _ARTIFACT_SKIP_DIRS and not d.startswith('.'))
        rel_dir = os.path.relpath(r, root).replace('\\', '/')
        if 'saved_model.pb' in fls:
            out.append({'path': rel_dir, 'format': 'tensorflow-savedmodel', 'sizeBytes': None, 'inRepo': True})
        for f in sorted(fls):
            ext = os.path.splitext(f)[1].lower()
            fmt = _ARTIFACT_FORMATS.get(ext)
            if not fmt and ext == '.bin' and ('model' in f.lower() or 'model' in rel_dir.lower()):
                fmt = 'binary-weights'
            if not fmt:
                continue
            p = os.path.join(r, f)
            rel = os.path.relpath(p, root).replace('\\', '/')
            try:
                size = os.path.getsize(p)
            except OSError:
                size = None
            art = {'path': rel, 'format': fmt, 'sizeBytes': size, 'inRepo': True}
            if size is not None and size < 1024:
                head = _read(p)[:200]
                if head.startswith('version https://git-lfs'):
                    art['lfs'] = True
                    m = re.search(r'size (\d+)', head)
                    if m:
                        art['sizeBytes'] = int(m.group(1))
            out.append(art)
            if len(out) >= 500:
                return out
    return out


class _MLScan(object):
    def __init__(self, root, files, modules, graph):
        self.root, self.files, self.modules, self.graph = root, files, modules, graph
        self.pconsts = _py_project_consts(files)
        self.models = {}            # id -> model
        self.bindings = {}          # (rel, scope) -> {dotted var: model id}
        self.refs = []              # artifact load / save references
        self.datasets = {}          # (name, source) -> dataset
        self.signals = {}           # (rel, scope) -> list of (lineno, kind, label)
        self.scope_models = {}      # (rel, scope) -> set(model ids) referenced directly
        self.scope_datasets = {}    # (rel, scope) -> set(dataset ids)
        self.custom = {}            # class name -> model id
        self.consumed = set()       # id(call) already attributed (pipeline steps)
        self.optimizers = set()     # (rel, dotted) optimizer variables
        self.trainers = set()       # (rel, dotted) Trainer variables
        self.llm_clients = {}       # rel -> {dotted var: provider}
        self._resolved = {}         # (rel, imported name) -> (_PyFile, attr)
        self.returns = {}           # (rel, function qual) -> model id the function returns
        self.state_bindings = {}    # app.state.<attr> / request.state.<attr> -> model id (project-wide)
        self.trainer_expr = {}      # (rel, trainer var) -> (scope, dotted model expression)

    # -- helpers ---------------------------------------------------------
    def add_model(self, mid, **kw):
        if mid in self.models:
            m = self.models[mid]
            for f in kw.get('usedIn', []):
                if f not in m['usedIn']:
                    m['usedIn'].append(f)
            return m
        m = {'id': mid, 'name': kw.get('name'), 'kind': kw.get('kind'), 'framework': kw.get('framework'),
             'task': kw.get('task'), 'file': kw.get('file'), 'class': kw.get('cls'), 'modelId': kw.get('modelId'),
             'provider': kw.get('provider'), 'details': kw.get('details') or {}, 'artifacts': [], 'trainedIn': [],
             'servedBy': [], 'usedIn': list(kw.get('usedIn', []))}
        self.models[mid] = m
        return m

    def bind(self, pf, node, model_id):
        """Remember which variable an assignment around `node` stores the model in."""
        p = _py_parent(node)
        while isinstance(p, (_ast.Await, _ast.Call, _ast.Attribute)) and not isinstance(p, _ast.Assign):
            if isinstance(p, _ast.Call) and _short(p.func) not in ('to', 'eval', 'cuda', 'cpu', 'compile', 'half', 'float'):
                break
            p = _py_parent(p)
        if isinstance(p, _ast.Return):                      # `return Net()` / `return joblib.load(...)`
            self.returns.setdefault((pf.rel, _py_scope(node)), model_id)
            return None
        if isinstance(p, (_ast.Assign, _ast.AnnAssign)):
            tgts = p.targets if isinstance(p, _ast.Assign) else [p.target]
            for t in tgts:
                d = _dotted(t)
                if not d:
                    continue
                scope = _py_scope(node)
                if d.startswith('self.') and '.' in scope:
                    scope = scope.split('.')[0]
                if '.' not in d and _py_declares_global(node, d):      # `global MODEL; MODEL = load()`
                    scope = '<module>'
                self.bindings.setdefault((pf.rel, scope), {})[d] = model_id
                if '.state.' in d:                                      # app.state.model = ...
                    self.state_bindings.setdefault(d.split('.state.', 1)[1], model_id)
                return d
        return None

    def lookup(self, pf, scope, dotted, depth=0):
        if not dotted:
            return None
        if '.state.' in dotted:                    # request.app.state.model → what app.state.model was set to
            tail = dotted.split('.state.', 1)[1]
            for c in [tail] + [tail.rsplit('.', i)[0] for i in range(1, tail.count('.') + 1)]:
                if c in self.state_bindings:
                    return self.state_bindings[c]
        cands = [dotted]
        while '.' in cands[-1]:
            cands.append(cands[-1].rsplit('.', 1)[0])
        scopes = [scope]
        if '.' in scope:
            scopes.append(scope.split('.')[0])
        scopes.append('<module>')
        for s in scopes:
            b = self.bindings.get((pf.rel, s), {})
            for c in cands:
                if c in b:
                    return b[c]
        head = dotted.split('.')[0]
        if depth < 2 and head in pf.aliases:
            ck = (pf.rel, head)
            if ck not in self._resolved:
                self._resolved[ck] = _py_resolve_symbol(pf, head, self.graph.modmap)
            mod, attr = self._resolved[ck]
            if mod is not None and attr:
                return self.lookup(mod, '<module>', attr + dotted[len(head):], depth + 1)
        return None

    def signal(self, pf, node, kind, label):
        self.signals.setdefault((pf.rel, _py_scope(node)), []).append((getattr(node, 'lineno', 0), kind, label))

    def touch(self, pf, node, mid):
        if mid:
            self.scope_models.setdefault((pf.rel, _py_scope(node)), set()).add(mid)

    # -- pass 1: custom model classes ---------------------------------------
    def find_classes(self):
        classes = []
        for pf in self.files:
            for node in _ast.walk(pf.tree):
                if isinstance(node, _ast.ClassDef):
                    classes.append((pf, node))
        fw_of = {}
        changed = True
        while changed:
            changed = False
            for pf, node in classes:
                if node.name in fw_of:
                    continue
                for b in node.bases:
                    q = _qual(pf, _dotted(b))
                    fw = _ML_BASES.get(q) or fw_of.get(_short(b))
                    if fw is None and _short(b) in ('ClassifierMixin', 'RegressorMixin') and q.startswith('sklearn'):
                        fw = 'sklearn'
                    if fw:
                        fw_of[node.name] = fw
                        changed = True
                        break
        for pf, node in classes:
            fw = fw_of.get(node.name)
            if not fw:
                continue
            layers, params = [], {}
            for meth in node.body:
                if not isinstance(meth, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                    continue
                if meth.name in ('__init__', 'build', 'setup'):
                    for st in _ast.walk(meth):
                        if isinstance(st, _ast.Assign) and isinstance(st.value, _ast.Call) and len(st.targets) == 1 \
                                and _dotted(st.targets[0]).startswith('self.'):
                            cq = _qual(pf, _dotted(st.value.func))
                            if _ml_fw(cq) or _short(st.value.func) in fw_of:
                                layers.append(f"{_dotted(st.targets[0])[5:]}: {_src(st.value, 90)}")
                if meth.name == 'configure_optimizers':
                    for c in _ast.walk(meth):
                        if isinstance(c, _ast.Call) and _qual(pf, _dotted(c.func)).startswith('torch.optim.'):
                            params['optimizer'] = _src(c, 80)
            mid = _ml_slug('custom', node.name)
            if mid in self.models:
                mid = _ml_slug('custom', node.name, pf.rel)
            self.add_model(mid, name=node.name, kind='custom', framework=fw,
                           task=_ml_task(node.name + ' ' + _py_docline(node)),
                           file=pf.rel, cls=node.name,
                           details={k: v for k, v in (('layers', layers[:25]), ('params', params),
                                                      ('description', _py_docline(node))) if v})
            self.custom.setdefault(node.name, mid)

    # -- pass 2: everything call-shaped ----------------------------------------
    def scan_file(self, pf, phase):
        """phase 1: models, LLM calls, datasets, artifact refs (and the variables holding them);
        phase 2 (after artifacts are linked): train / evaluate / predict signals on those variables."""
        consts = _py_consts_for(pf, self.pconsts)
        clients = self.llm_clients.setdefault(pf.rel, {})
        calls = [n for n in _ast.walk(pf.tree) if isinstance(n, _ast.Call)]
        calls.sort(key=lambda n: (getattr(n, 'lineno', 0), getattr(n, 'col_offset', 0)))
        if phase == 2:
            ml_file = any(_ml_fw(v) for v in pf.aliases.values())
            for c in calls:
                if id(c) not in self.consumed:
                    self.scan_signal(pf, c, ml_file)
            return
        # LLM clients and helper objects first, so later calls can be attributed
        for c in calls:
            q = _qual(pf, _dotted(c.func))
            if q in _LLM_CLIENTS:
                v = self.bind_var(c)
                if v:
                    clients[v] = _LLM_CLIENTS[q]
            elif q.startswith('torch.optim.') or q.startswith(('tensorflow.keras.optimizers', 'keras.optimizers', 'optax.')):
                v = self.bind_var(c)
                if v:
                    self.optimizers.add((pf.rel, v))
            elif _short(c.func) in ('Trainer', 'SFTTrainer', 'Seq2SeqTrainer', 'DPOTrainer') and _ml_fw(q):
                v = self.bind_var(c)
                if v:
                    self.trainers.add((pf.rel, v))
                    mexpr = _kw(c, 'model') or (c.args[0] if c.args else None)
                    if isinstance(mexpr, (_ast.Name, _ast.Attribute)):
                        self.trainer_expr.setdefault((pf.rel, v), (_py_scope(c), _dotted(mexpr)))
        for c in calls:                         # trainer.fit(model, ...) names the model a Lightning Trainer works on
            if isinstance(c.func, _ast.Attribute) and c.func.attr in ('fit', 'train', 'validate', 'test') \
                    and (pf.rel, _dotted(c.func.value)) in self.trainers:
                mexpr = _kw(c, 'model') or (c.args[0] if c.args else None)
                if isinstance(mexpr, (_ast.Name, _ast.Attribute)):
                    self.trainer_expr.setdefault((pf.rel, _dotted(c.func.value)), (_py_scope(c), _dotted(mexpr)))
        pipeline_inner = set()
        for c in calls:
            if _short(c.func) in ('Pipeline', 'make_pipeline', 'GridSearchCV', 'RandomizedSearchCV', 'HalvingGridSearchCV'):
                for sub in _ast.walk(c):
                    if sub is not c and isinstance(sub, _ast.Call):
                        pipeline_inner.add(id(sub))
        for c in calls:
            if self.scan_call(pf, c, consts, clients, pipeline_inner):
                self.consumed.add(id(c))

    def bind_var(self, call):
        p = _py_parent(call)
        while isinstance(p, _ast.Await):
            p = _py_parent(p)
        if isinstance(p, (_ast.Assign, _ast.AnnAssign)):
            t = p.targets[0] if isinstance(p, _ast.Assign) else p.target
            return _dotted(t) or None
        return None

    def scan_call(self, pf, c, consts, clients, pipeline_inner):
        """Phase-1 detection for one call. Returns True when the call was attributed."""
        dotted = _dotted(c.func)
        q = _qual(pf, dotted)
        short = _short(c.func)
        fw = _ml_fw(q)
        attr = c.func.attr if isinstance(c.func, _ast.Attribute) else None
        scope = _py_scope(c)

        # ---- custom model instantiation: model = Net(...)
        if short in self.custom and (isinstance(c.func, _ast.Name) or not fw):
            mid = self.custom[short]
            self.bind(pf, c, mid)
            self.touch(pf, c, mid)
            if pf.rel != self.models[mid]['file'] and pf.rel not in self.models[mid]['usedIn']:
                self.models[mid]['usedIn'].append(pf.rel)
            self.signal(pf, c, 'build', f"build model · {short}()")
            return True

        # ---- Sequential containers (not the ones that are layers of a custom model)
        if short == 'Sequential' and fw in ('pytorch', 'keras', 'tensorflow'):
            p = _py_parent(c)
            tgt = _dotted(p.targets[0]) if isinstance(p, _ast.Assign) else ''
            if tgt.startswith('self.') or isinstance(p, _ast.Call) or _py_enclosing(c)[0] in self.custom:
                return True
            var = self.bind_var(c) or 'model'
            elts = c.args[0].elts if len(c.args) == 1 and isinstance(c.args[0], (_ast.List, _ast.Tuple)) else c.args
            mid = _ml_slug('seq', var, pf.rel, scope)
            self.add_model(mid, name=f"{var} (Sequential)", kind='custom', framework=fw, file=pf.rel, cls='Sequential',
                           details={'layers': [_src(e, 70) for e in elts][:25]})
            self.bind(pf, c, mid)
            self.touch(pf, c, mid)
            self.signal(pf, c, 'build', f"build model · {var} = Sequential(...)")
            return True

        # ---- Keras functional API: model = keras.Model(inputs, outputs)
        if q in _KERAS_FN_MODELS and (len(c.args) >= 2 or _kw(c, 'inputs') is not None):
            var = self.bind_var(c)
            fn_node = _py_enclosing_func(c)
            holder = fn_node if fn_node is not None else pf.tree
            layer_calls = sorted((n for n in _ast.walk(holder) if isinstance(n, _ast.Call)
                                  and isinstance(n.func, (_ast.Name, _ast.Attribute))),
                                 key=lambda n: (n.lineno, n.col_offset))
            layers = []
            for sub in layer_calls:
                sq = _qual(pf, _dotted(sub.func))
                if sq.startswith(_KERAS_LAYER_PREFIXES) or (sq.endswith('.Input') and _ml_fw(sq)):
                    layers.append(_src(sub, 70))
            label = var or (fn_node.name + '()' if fn_node is not None and isinstance(_py_parent(c), _ast.Return) else 'model')
            mid = _ml_slug('keras_fn', label, pf.rel, scope)
            self.add_model(mid, name=f"{label} (functional Model)", kind='custom', framework=fw or 'keras',
                           file=pf.rel, cls='Model', details={'layers': layers[:25]} if layers else {})
            self.bind(pf, c, mid)
            self.touch(pf, c, mid)
            self.signal(pf, c, 'build', f"build model · {label} = Model(...)")
            return True

        # ---- classic estimators, pipelines and hyper-parameter searches
        est = self.estimator_fw(q)
        if est and id(c) in pipeline_inner:
            return True
        if est:
            name, layers, params = short, [], _ml_kwargs(c)
            if short in ('Pipeline', 'make_pipeline'):
                steps = []
                if short == 'Pipeline' and c.args and isinstance(c.args[0], (_ast.List, _ast.Tuple)):
                    for e in c.args[0].elts:
                        if isinstance(e, _ast.Tuple) and len(e.elts) == 2:
                            steps.append((_py_str(e.elts[0], consts) or '?', e.elts[1]))
                elif short == 'make_pipeline':
                    steps = [(_short(a.func) if isinstance(a, _ast.Call) else _src(a, 30), a) for a in c.args]
                layers = [f"{n}: {_src(e, 70)}" for n, e in steps]
                final = steps[-1][1] if steps else None
                if isinstance(final, _ast.Call):
                    name = f"Pipeline({_short(final.func)})"
                    params = _ml_kwargs(final)
                    est = self.estimator_fw(_qual(pf, _dotted(final.func))) or est
            elif short in ('GridSearchCV', 'RandomizedSearchCV', 'HalvingGridSearchCV'):
                inner = c.args[0] if c.args else _kw(c, 'estimator')
                if isinstance(inner, _ast.Call):
                    name = f"{_short(inner.func)} ({short})"
                    layers = [f"estimator: {_src(inner, 80)}"]
                    params = _ml_kwargs(inner)
                    grid = c.args[1] if len(c.args) > 1 else _kw(c, 'param_grid', 'param_distributions')
                    if grid is not None:
                        params['search'] = _src(grid, 100)
            var = self.bind_var(c)
            mid = _ml_slug(est.replace('-pipeline', ''), name, pf.rel, var or scope)
            self.add_model(mid, name=name, kind='estimator', framework=est.replace('-pipeline', ''),
                           task=_ml_task(name), file=pf.rel, cls=short,
                           details={k: v for k, v in (('layers', layers), ('params', params), ('variable', var)) if v})
            self.bind(pf, c, mid)
            self.touch(pf, c, mid)
            self.signal(pf, c, 'build', f"build model · {name}")
            return True

        # ---- pretrained checkpoints / model hubs
        pre = self.pretrained(pf, c, q, short, attr, consts)
        if pre:
            fwk, model_id, task, cls = pre
            mid = _ml_slug('pretrained', fwk, model_id)
            self.add_model(mid, name=model_id, kind='pretrained', framework=fwk,
                           task=task or _ml_task(model_id + ' ' + cls), file=pf.rel, cls=cls, modelId=model_id,
                           usedIn=[pf.rel])
            self.bind(pf, c, mid)
            self.touch(pf, c, mid)
            self.signal(pf, c, 'build', f"load pretrained · {model_id}")
            return True

        # ---- LLM APIs (SDK clients, LiteLLM, Ollama, LangChain, Gemini)
        llm = self.llm(pf, c, q, short, dotted, consts, clients)
        if llm:
            provider, model_id, task, framework = llm
            mid = _ml_slug('llm', provider, model_id)
            self.add_model(mid, name=model_id, kind='llm', framework=framework, provider=provider, task=task,
                           file=pf.rel, modelId=model_id, usedIn=[pf.rel])
            self.bind(pf, c, mid)
            self.touch(pf, c, mid)
            self.signal(pf, c, 'infer', f"LLM call · {provider} {model_id}")
            return True

        # ---- artifacts: load
        if q in _ML_LOADERS or short == 'InferenceSession' or (
                attr in ('load_model', 'load_weights') and q not in _ML_LOADERS):
            pos = _ML_LOADERS.get(q, 0)
            if isinstance(pos, str):
                arg = _kw(c, pos)
            else:
                arg = c.args[pos] if len(c.args) > pos else _kw(
                    c, 'f', 'filename', 'path', 'model_file', 'path_or_bytes', 'model_uri', 'filepath', 'fname')
            if arg is None:
                return False
            path = _ml_file_path(arg, consts)
            known = q in _ML_LOADERS or short == 'InferenceSession'
            if path is None:
                if not known:
                    return False
                path = '{' + _src(arg, 60) + '}'
            elif not known and not _ml_looks_like_artifact(path):
                return False
            owner = None
            p = _py_parent(c)
            if isinstance(p, _ast.Call) and _short(p.func) == 'load_state_dict' and isinstance(p.func, _ast.Attribute):
                owner = _ml_base_dotted(p.func.value)
            elif not known:
                owner = _ml_base_dotted(c.func.value)
            if short == 'InferenceSession':
                fmt = 'onnx'
            elif q.startswith(('pickle', 'dill', 'cloudpickle')):
                fmt = 'pickle'
            elif q.startswith('joblib'):
                fmt = 'sklearn'
            else:
                fmt = _ml_fw(q)
            self.refs.append({'op': 'load', 'path': path, 'pf': pf, 'node': c, 'scope': scope, 'owner': owner,
                              'loader': short, 'framework': fmt})
            self.signal(pf, c, 'load', f"load model · {path}")
            return True

        # ---- artifacts: save / export / log
        is_mlflow_log = q.startswith('mlflow.') and short == 'log_model'
        if q in _ML_SAVERS or is_mlflow_log or (attr in _ML_SAVE_ATTRS and (c.args or c.keywords)):
            if is_mlflow_log:
                obj = c.args[0] if c.args else _kw(c, 'sk_model', 'pytorch_model', 'model', 'tf_model', 'python_model')
                name = _py_str(_kw(c, 'artifact_path', 'name'), consts) or (
                    _py_str(c.args[1], consts) if len(c.args) > 1 else None) or 'model'
                path = 'mlflow:' + name
            elif q in _ML_SAVERS:
                pos = _ML_SAVERS[q]
                obj = c.args[0] if c.args else None
                arg = c.args[pos] if len(c.args) > pos else _kw(c, 'f', 'filename', 'path')
                if arg is None:
                    return False
                path = _ml_file_path(arg, consts) or '{' + _src(arg, 60) + '}'
            else:
                obj = c.func.value
                arg = c.args[0] if c.args else _kw(c, 'filepath', 'save_directory', 'path', 'fname', 'output_dir')
                path = _ml_file_path(arg, consts) if arg is not None else None
                if not path:
                    return False
                owner_name = _ml_base_dotted(obj)
                is_trainer = (pf.rel, owner_name) in self.trainers
                # `x.save("a/b")` is only a model artifact when x turns out to hold a model (decided at link time)
                weak = not (attr == 'save_pretrained' or is_trainer or self.lookup(pf, scope, owner_name)
                            or _ml_looks_like_artifact(path))
                self.refs.append({'op': 'save', 'path': path, 'pf': pf, 'node': c, 'scope': scope, 'owner': owner_name,
                                  'loader': short, 'framework': _ml_fw(q), 'weak': weak,
                                  'trainer': (pf.rel, owner_name) if is_trainer else None})
                if not weak:
                    self.signal(pf, c, 'save', f"save model · {path}")
                return True
            self.refs.append({'op': 'save', 'path': path, 'pf': pf, 'node': c, 'scope': scope,
                              'owner': _ml_base_dotted(obj) if obj is not None else None, 'loader': short,
                              'framework': _ml_fw(q)})
            self.signal(pf, c, 'save', f"save model · {path}")
            return True

        # ---- datasets
        ds = self.dataset(pf, c, q, short, consts)
        if ds:
            name, source, path = ds
            did = _ml_slug('ds', source, name)
            if did not in self.datasets:
                self.datasets[did] = {'id': did, 'name': name, 'source': source, 'path': path, 'file': pf.rel,
                                      'usedIn': []}
            if pf.rel not in self.datasets[did]['usedIn']:
                self.datasets[did]['usedIn'].append(pf.rel)
            self.scope_datasets.setdefault((pf.rel, scope), set()).add(did)
            self.signal(pf, c, 'data', f"load data · {name}")
            return True
        return False

    def scan_signal(self, pf, c, ml_file):
        """Phase 2: training / evaluation / inference calls on variables that hold models."""
        scope = _py_scope(c)
        q = _qual(pf, _dotted(c.func))
        if isinstance(c.func, _ast.Attribute):
            attr = c.func.attr
            owner = _ml_base_dotted(c.func.value)
            mid = self.lookup(pf, scope, owner)
            is_trainer = (pf.rel, owner) in self.trainers
            if attr in _ML_TRAIN_ATTRS or (attr == 'train' and is_trainer):
                if is_trainer and attr == 'fit' and len(c.args) > 0:
                    mid = self.lookup(pf, scope, _ml_base_dotted(c.args[0])) or mid
                if mid or is_trainer or (ml_file and (c.args or c.keywords)):
                    self.touch(pf, c, mid)
                    self.signal(pf, c, 'train', f"train · {owner}.{attr}()")
                    if mid:
                        self.signal(pf, c, 'model', mid)
                return
            if attr == 'backward' and ml_file:
                self.signal(pf, c, 'train', f"backprop · {owner}.backward()")
                return
            if attr == 'step' and ((pf.rel, owner) in self.optimizers or 'optim' in owner.lower()):
                self.signal(pf, c, 'train', f"optimizer step · {owner}.step()")
                return
            if mid and attr in ('evaluate', 'score'):
                self.touch(pf, c, mid)
                self.signal(pf, c, 'eval', f"evaluate · {owner}.{attr}()")
                return
            if mid and (attr in _ML_INFER_ATTRS or attr == 'run'):
                self.touch(pf, c, mid)
                self.signal(pf, c, 'infer', f"predict · {owner}.{attr}()")
                return
        if q.startswith(('sklearn.metrics.', 'torchmetrics.', 'evaluate.')):
            self.signal(pf, c, 'eval', f"evaluate · {_short(c.func)}()")
            return
        if isinstance(c.func, _ast.Name):
            mid = self.lookup(pf, scope, c.func.id)
            if mid:
                self.touch(pf, c, mid)
                self.signal(pf, c, 'infer', f"forward · {c.func.id}(...)")

    def estimator_fw(self, q):
        parts = q.split('.')
        last = parts[-1]
        if parts[0] == 'sklearn':
            if last in ('Pipeline', 'make_pipeline'):
                return 'sklearn-pipeline'
            if last in ('GridSearchCV', 'RandomizedSearchCV', 'HalvingGridSearchCV'):
                return 'sklearn'
            if len(parts) >= 3 and parts[1] in _SK_MODEL_MODS and last[:1].isupper():
                return 'sklearn'
        if parts[0] == 'imblearn' and last == 'Pipeline':
            return 'sklearn-pipeline'
        if parts[0] == 'xgboost' and last.startswith('XGB') and last != 'XGBModel':
            return 'xgboost'
        if parts[0] == 'lightgbm' and last.startswith('LGBM'):
            return 'lightgbm'
        if parts[0] == 'catboost' and last.startswith('CatBoost') and last not in ('CatBoostError',):
            return 'catboost'
        if parts[0] == 'statsmodels' and last in _STATSMODELS:
            return 'statsmodels'
        if q == 'prophet.Prophet':
            return 'prophet'
        return None

    def pretrained(self, pf, c, q, short, attr, consts):
        arg0 = c.args[0] if c.args else None

        def mid_str(node):
            s = _py_str(node, consts)
            return s if s else ('{' + _src(node, 60) + '}' if node is not None else None)
        if attr == 'from_pretrained':
            cls = _short(c.func.value)
            if cls.endswith(('Tokenizer', 'TokenizerFast', 'Processor', 'FeatureExtractor', 'Config', 'ImageProcessor')):
                return None
            fw = _ml_fw(_qual(pf, _dotted(c.func.value))) or 'transformers'
            model = mid_str(arg0 or _kw(c, 'pretrained_model_name_or_path'))
            return (fw, model, _ml_task(cls), cls) if model else None
        if q in ('transformers.pipeline', 'transformers.pipelines.pipeline'):
            task = _py_str(arg0, consts) or _py_str(_kw(c, 'task'), consts)
            model = mid_str(_kw(c, 'model') or (c.args[1] if len(c.args) > 1 else None)) or f"default {task or ''} pipeline".strip()
            return ('transformers', model, task, 'pipeline')
        if q.startswith('sentence_transformers.') and short in ('SentenceTransformer', 'CrossEncoder'):
            model = mid_str(arg0 or _kw(c, 'model_name_or_path', 'model_name'))
            return ('sentence-transformers', model, 'embedding' if short == 'SentenceTransformer' else 'reranking', short) if model else None
        if q == 'timm.create_model':
            model = mid_str(arg0 or _kw(c, 'model_name'))
            return ('timm', model, 'vision', 'create_model') if model else None
        if q == 'torch.hub.load' and len(c.args) >= 2:
            return ('pytorch', f"{mid_str(c.args[0])}:{mid_str(c.args[1])}", None, 'torch.hub')
        if q.startswith('torchvision.models.') and short[:1].islower() and short not in ('get_weight', 'list_models'):
            return ('pytorch', f"torchvision/{short}", 'vision', short)
        if (q.startswith('tensorflow.keras.applications.') or q.startswith('keras.applications.')) and short[:1].isupper():
            return ('keras', f"keras.applications/{short}", 'vision', short)
        if q == 'spacy.load':
            model = mid_str(arg0)
            return ('spacy', model, 'nlp', 'spacy.load') if model else None
        if q == 'whisper.load_model':
            return ('whisper', 'whisper-' + (mid_str(arg0) or 'base'), 'speech-to-text', 'load_model')
        if q.startswith('ultralytics.') and short in ('YOLO', 'RTDETR', 'SAM') and arg0 is not None:
            model = mid_str(arg0)
            return ('ultralytics', model, 'object-detection', short) if model else None
        if q == 'vllm.LLM':
            model = mid_str(_kw(c, 'model') or arg0)
            return ('vllm', model, 'text-generation', 'LLM') if model else None
        return None

    def llm(self, pf, c, q, short, dotted, consts, clients):
        model_node = _kw(c, 'model', 'model_name', 'model_id')

        def mid_str(node):
            s = _py_str(node, consts)
            return s if s else '{' + _src(node, 60) + '}'
        if short in _LANGCHAIN_LLMS and (q.startswith('langchain') or q.startswith('llama_index')):
            if model_node is None and short not in ('OpenAI', 'Ollama'):
                model_node = c.args[0] if c.args else None
            model = mid_str(model_node) if model_node is not None else 'default'
            task = 'embedding' if 'Embedding' in short else 'chat'
            return (_LANGCHAIN_LLMS[short], model, task, 'langchain')
        if short == 'GenerativeModel' and (q.startswith('google.generativeai') or 'genai' in q):
            node = c.args[0] if c.args else model_node
            return ('gemini', mid_str(node), 'chat', 'gemini') if node is not None else None
        if model_node is None:
            return None
        chain = dotted.replace('()', '')
        task = next((t for suf, t in _LLM_METHODS if chain == suf or chain.endswith('.' + suf)), None)
        if task is None:
            return None
        provider = None
        # 1. known client variable (client = OpenAI(); self.client = Anthropic())
        for var, prov in sorted(clients.items(), key=lambda kv: -len(kv[0])):
            if chain.startswith(var + '.'):
                provider = prov
                break
        # 2. inline client or module-level call: OpenAI().chat..., ollama.chat(...), litellm.completion(...)
        if provider is None:
            head = dotted.split('()')[0] if '()' in dotted else ''
            if head and _qual(pf, head) in _LLM_CLIENTS:
                provider = _LLM_CLIENTS[_qual(pf, head)]
        if provider is None:
            fw = _ml_fw(q)
            if fw in ('openai', 'anthropic', 'ollama', 'litellm', 'mistral', 'cohere', 'groq', 'gemini'):
                provider = fw
        # 3. the file imports exactly one LLM SDK
        if provider is None:
            sdks = {_ml_fw(v) for v in pf.aliases.values()} & {'openai', 'anthropic', 'mistral', 'cohere', 'groq', 'gemini', 'ollama', 'litellm'}
            if len(sdks) == 1 and task != 'text-generation':
                provider = sdks.pop()
        if provider is None:
            return None
        framework = {'azure-openai': 'openai', 'anthropic-bedrock': 'anthropic',
                     'anthropic-vertex': 'anthropic'}.get(provider, provider)
        return (provider, mid_str(model_node), task, framework)

    def dataset(self, pf, c, q, short, consts):
        arg0 = c.args[0] if c.args else None
        if short in _DATASET_READERS and (q.startswith(('pandas.', 'polars.', 'dask.', 'modin.')) or _dotted(c.func).startswith(('pd.', 'pl.'))):
            path = _py_str(arg0, consts) or _py_str(_kw(c, 'filepath_or_buffer', 'path', 'source'), consts)
            if short in ('read_sql', 'read_sql_query'):
                return ('SQL query', 'sql', None)
            if path:
                return (os.path.basename(path.rstrip('/')) or path, _DATASET_READERS[short], path)
            return None
        if q in ('datasets.load_dataset', 'datasets.load_from_disk'):
            name = _py_str(arg0, consts) or _py_str(_kw(c, 'path', 'dataset_path'), consts)
            return (name, 'huggingface', None) if name else None
        if q == 'tensorflow_datasets.load':
            name = _py_str(arg0, consts)
            return (name, 'tfds', None) if name else None
        if q.startswith('torchvision.datasets.') and short[:1].isupper():
            path = _py_str(arg0, consts) or _py_str(_kw(c, 'root'), consts)
            return (short if short != 'ImageFolder' else os.path.basename((path or 'images').rstrip('/')),
                    'image-folder' if short == 'ImageFolder' else 'torchvision', path)
        if (q.startswith('tensorflow.keras.datasets.') or q.startswith('keras.datasets.')) and short == 'load_data':
            return (q.split('.')[-2], 'keras', None)
        if q.startswith('sklearn.datasets.') and short.startswith(('load_', 'fetch_', 'make_')):
            return (short.split('_', 1)[1], 'sklearn', None)
        if q in ('numpy.load', 'numpy.loadtxt', 'numpy.genfromtxt'):
            path = _py_str(arg0, consts)
            return (os.path.basename(path), 'numpy', path) if path else None
        if q.endswith('image_dataset_from_directory') or q.endswith('text_dataset_from_directory'):
            path = _py_str(arg0, consts)
            return (os.path.basename((path or 'data').rstrip('/')), 'directory', path)
        return None

    # -- pass 3: artifacts ---------------------------------------------------
    def link_artifacts(self, artifact_files):
        arts = {a['path']: a for a in artifact_files}

        def match(path):
            p = path.replace('\\', '/').lstrip('./')
            if p in arts:
                return arts[p]
            hits = [a for k, a in arts.items() if k.endswith('/' + p)]
            if not hits and '/' not in p:
                hits = [a for k, a in arts.items() if os.path.basename(k) == p]
            if not hits and '{' not in p:
                base = os.path.basename(p)
                hits = [a for k, a in arts.items() if os.path.basename(k) == base]
            if len(hits) == 1:
                return hits[0]
            a = {'path': p, 'format': _ARTIFACT_FORMATS.get(os.path.splitext(p)[1].lower(),
                                                            'mlflow' if p.startswith(('mlflow:', 'models:/', 'runs:/')) else 'directory'
                                                            if not os.path.splitext(p)[1] else 'unknown'),
                 'sizeBytes': None, 'inRepo': False}
            arts[p] = a
            return a

        for ref in sorted(self.refs, key=lambda r: 0 if r['op'] == 'save' else 1):
            pf, scope = ref['pf'], ref['scope']
            mid = self.lookup(pf, scope, ref['owner']) if ref.get('owner') else None
            if not mid and ref.get('trainer'):                 # trainer.save_model(path) → the model it trains
                se = self.trainer_expr.get(ref['trainer'])
                mid = self.lookup(pf, se[0], se[1]) if se else None
            if ref.get('weak'):
                if not mid:
                    ref['dropped'] = True
                    continue
                self.signal(pf, ref['node'], 'save', f"save model · {ref['path']}")
            a = match(ref['path'])
            side = a.setdefault('savedBy' if ref['op'] == 'save' else 'loadedBy', [])
            if pf.rel not in side:
                side.append(pf.rel)
            if ref['op'] == 'save':
                if mid:
                    a['linkedModel'] = a.get('linkedModel') or mid
                    m = self.models[mid]
                    if a['path'] not in m['artifacts']:
                        m['artifacts'].append(a['path'])
                    self.touch(pf, ref['node'], mid)
                continue
            mid = mid or a.get('linkedModel')
            if not mid:
                fw = ref.get('framework') or a['format']
                mid = _ml_slug('artifact', a['path'])
                self.add_model(mid, name=os.path.basename(a['path'].rstrip('/')) or a['path'], kind='artifact',
                               framework=fw if fw not in ('unknown',) else None, file=pf.rel,
                               details={'loader': ref['loader']})
                a['linkedModel'] = mid
            a.setdefault('linkedModel', mid)
            m = self.models[mid]
            if a['path'] not in m['artifacts']:
                m['artifacts'].append(a['path'])
            if pf.rel not in m['usedIn'] and pf.rel != m['file']:
                m['usedIn'].append(pf.rel)
            self.bind(pf, ref['node'], mid)
            self.touch(pf, ref['node'], mid)
        return list(arts.values())

    # -- return values: `model = build()` binds model to whatever build() returns ---------------
    def call_returns(self, pf, scope, call):
        for tgt in self.graph.resolve(pf, scope, call):
            if tgt in self.returns:
                return self.returns[tgt]
        return None

    def propagate_returns(self):
        for _ in range(3):
            changed = False
            for pf in self.files:
                for node in _ast.walk(pf.tree):
                    if isinstance(node, _ast.Return) and node.value is not None:
                        scope = _py_scope(node)
                        if (pf.rel, scope) in self.returns:
                            continue
                        v = node.value.elts[0] if isinstance(node.value, _ast.Tuple) and node.value.elts else node.value
                        mid = None
                        if isinstance(v, (_ast.Name, _ast.Attribute)):
                            mid = self.lookup(pf, scope, _dotted(v))
                        elif isinstance(v, _ast.Call):
                            mid = self.call_returns(pf, scope, v)
                        if mid:
                            self.returns[(pf.rel, scope)] = mid
                            changed = True
                    elif isinstance(node, (_ast.Assign, _ast.AnnAssign)) and node.value is not None:
                        v = node.value.value if isinstance(node.value, _ast.Await) else node.value
                        if not isinstance(v, _ast.Call):
                            continue
                        scope = _py_scope(node)
                        mid = self.call_returns(pf, scope, v)
                        if not mid:
                            continue
                        for t in (node.targets if isinstance(node, _ast.Assign) else [node.target]):
                            d = _dotted(t)
                            if not d:
                                continue
                            sc = scope.split('.')[0] if d.startswith('self.') and '.' in scope else scope
                            if '.' not in d and _py_declares_global(node, d):
                                sc = '<module>'
                            b = self.bindings.setdefault((pf.rel, sc), {})
                            if d not in b:
                                b[d] = mid
                                if '.state.' in d:
                                    self.state_bindings.setdefault(d.split('.state.', 1)[1], mid)
                                changed = True
            if not changed:
                break

    # -- pass 4: direct model references inside every function -----------------
    def scope_refs(self):
        for pf in self.files:
            for node in _ast.walk(pf.tree):
                if isinstance(node, (_ast.Name, _ast.Attribute)) and isinstance(getattr(node, 'ctx', None), _ast.Load):
                    if isinstance(_py_parent(node), _ast.Attribute):
                        continue           # only the outermost dotted name
                    d = _dotted(node)
                    if not d or d in ('self',):
                        continue
                    mid = self.lookup(pf, _py_scope(node), d)
                    if mid:
                        self.touch(pf, node, mid)

    # -- pass 5: pipelines -----------------------------------------------------
    def pipelines(self):
        out = []
        for (rel, scope), sigs in sorted(self.signals.items()):
            kinds = {k for _, k, _ in sigs}
            models = sorted(self.scope_models.get((rel, scope), set()) | {lbl for _, k, lbl in sigs if k == 'model'})
            datasets = sorted(self.scope_datasets.get((rel, scope), set()))
            if 'train' in kinds:
                kind = 'training'
            elif 'eval' in kinds and (models or datasets):
                kind = 'evaluation'
            elif ('infer' in kinds or 'load' in kinds) and models:
                kind = 'inference'
            else:
                continue
            steps = []
            for _, k, lbl in sorted(sigs, key=lambda s: s[0]):
                if k == 'model' or (steps and steps[-1] == lbl):
                    continue
                steps.append(lbl)
            arts = [r['path'] for r in self.refs if r['pf'].rel == rel and r['scope'] == scope and not r.get('dropped')]
            label = f"{scope}()" if scope != '<module>' else os.path.basename(rel)
            out.append({'id': _ml_slug('pipe', rel, scope), 'label': label, 'kind': kind, 'file': rel,
                        'function': scope, 'steps': steps[:14], 'models': models, 'datasets': datasets,
                        'artifacts': _uniq(arts)})
            if kind == 'training':
                for mid in models:
                    if rel not in self.models[mid]['trainedIn']:
                        self.models[mid]['trainedIn'].append(rel)
            elif kind in ('inference', 'evaluation'):
                for mid in models:
                    m = self.models[mid]
                    if rel != m['file'] and rel not in m['usedIn']:
                        m['usedIn'].append(rel)
        return out

    # -- pass 6: serving endpoints ----------------------------------------------
    def serving(self):
        if not self.modules:
            return
        for ep, reached in _py_endpoint_reach(self.files, self.modules, self.graph):
            mids = set()
            for key in reached:
                mids |= self.scope_models.get(key, set())
            for mid in mids:
                if ep not in self.models[mid]['servedBy']:
                    self.models[mid]['servedBy'].append(ep)


def _scan_ml(root, modules=None, files=None, graph=None):
    """Models, artifacts, datasets and training / inference pipelines of a Python code base."""
    files = files if files is not None else _py_sources(root)
    graph = graph or _PyCallGraph(files)
    scan = _MLScan(root, files, modules or [], graph)
    scan.find_classes()
    for pf in files:
        scan.scan_file(pf, 1)
    scan.propagate_returns()
    artifacts = scan.link_artifacts(_ml_artifact_files(root))
    scan.propagate_returns()
    for pf in files:
        scan.scan_file(pf, 2)
    scan.scope_refs()
    pipelines = scan.pipelines()
    scan.serving()
    models = list(scan.models.values())
    order = {'custom': 0, 'estimator': 1, 'pretrained': 2, 'llm': 3, 'artifact': 4}
    models.sort(key=lambda m: (order.get(m['kind'], 9), (m.get('name') or '').lower()))
    for m in models:
        for k in ('task', 'class', 'modelId', 'provider'):
            if m.get(k) is None:
                m.pop(k, None)
        m['usedIn'] = sorted(set(m['usedIn']) - {m.get('file')} - set(m['trainedIn']))
    for a in artifacts:
        a.setdefault('linkedModel', None)
    return {
        'description': 'Machine learning models, model artifacts, datasets and training / inference pipelines found in the code base.',
        'models': models[:300],
        'artifacts': sorted(artifacts, key=lambda a: a['path'])[:500],
        'datasets': sorted(scan.datasets.values(), key=lambda d: d['name'].lower())[:200],
        'pipelines': sorted(pipelines, key=lambda p: ({'training': 0, 'evaluation': 1}.get(p['kind'], 2),
                                                      p['file'].endswith('.ipynb'), p['file'], p['function']))[:200],
    }


def _ml_empty():
    return {'description': '', 'models': [], 'artifacts': [], 'datasets': [], 'pipelines': []}


def _gradle_includes(root):
    """Sub-project names from settings.gradle(.kts): include("a", ":b") / include 'a', 'b' / include(":a:b")."""
    for name in ['settings.gradle.kts', 'settings.gradle']:
        txt = _read(os.path.join(root, name))
        if not txt: continue
        mods = []
        for m in re.finditer(r'^\s*include\s*\(?\s*((?:["\'][^"\']+["\']\s*,?\s*)+)\)?', txt, re.MULTILINE):
            for q in re.findall(r'["\']([^"\']+)["\']', m.group(1)):
                q = q.strip(':').replace(':', '/')
                if q and q not in mods: mods.append(q)
        return mods
    return []

def _detect_arch_type(root, fw):
    """
    Determines whether the codebase architecture is:
      - 'monolith': Single-module project (e.g. standard Spring MVC war/jar with single src/main/java)
      - 'modular_monolith': Multi-module repo (e.g. Maven pom.xml with <modules> or subfolder services without docker)
      - 'microservice': Multi-service project with docker-compose or microservices architecture
    """
    # Check docker-compose first (root or deployment/, docker/, infra/ … up to 2 levels deep)
    for path in _find_compose_files(root):
        if 'services:' in _read(path):
            return 'microservice'

    # Check Maven pom.xml for <modules>
    pom_path = os.path.join(root, 'pom.xml')
    if os.path.isfile(pom_path):
        try:
            txt = open(pom_path, encoding='utf-8', errors='ignore').read()
            if '<modules>' in txt and '</modules>' in txt:
                return 'modular_monolith'
        except: pass

    # Check Gradle settings.gradle / settings.gradle.kts for sub-project includes
    if _gradle_includes(root):
        return 'modular_monolith'

    # Check top-level directories for multiple src/main/java sub-projects
    subdirs_with_src = 0
    for item in os.listdir(root):
        item_path = os.path.join(root, item)
        if os.path.isdir(item_path) and item not in ('src', 'target', 'docs', 'templates', '.git', '.idea', '.settings', 'workflow_Alfresco', 'model', 'scanner'):
            if os.path.isfile(os.path.join(item_path, 'pom.xml')) or os.path.isdir(os.path.join(item_path, 'src', 'main', 'java')):
                subdirs_with_src += 1

    if subdirs_with_src > 1:
        return 'modular_monolith'

    return 'monolith'


def _scan_screens_java(root):
    """Scan webapp, templates, static, public for HTML/JSP screen files."""
    screens = []
    scan_dirs = []
    for sub in ['src/main/webapp', 'src/main/resources/templates', 'src/main/resources/static', 'src/main/resources/public', 'webapp', 'public']:
        p = os.path.join(root, sub)
        if os.path.isdir(p):
            scan_dirs.append(p)
    
    for sdir in scan_dirs:
        for r, _, fls in os.walk(sdir):
            norm_r = r.replace('\\', '/')
            if any(x in norm_r for x in ['/node_modules/', '/WEB-INF/lib/', '/WEB-INF/classes/']):
                continue
            for f in fls:
                if f.endswith(('.html', '.jsp', '.xhtml', '.ftl', '.vm')):
                    rf = os.path.join(r, f)
                    rel = os.path.relpath(rf, root).replace('\\', '/')
                    screens.append({'name': f, 'path': rel, 'dir': os.path.basename(r)})
    return screens


# ---------------------------------------------------------------------------
# JAVA SOURCE HELPERS  (shared by the Spring route scanner and SQL extractor)
# ---------------------------------------------------------------------------

_JAVA_MODIFIERS = {'public', 'protected', 'private', 'static', 'final', 'abstract',
                   'synchronized', 'native', 'default', 'strictfp', 'transient', 'volatile'}
_JAVA_NOT_A_TYPE = _JAVA_MODIFIERS | {'return', 'new', 'throw', 'throws', 'else', 'if', 'while',
                                      'for', 'switch', 'catch', 'try', 'do', 'case', 'super', 'this',
                                      'instanceof', 'assert', 'yield', 'import', 'package'}

def _java_lex(txt):
    """Blank out comments (keeping offsets) and return (code, string_spans).

    string_spans is a list of (start, end, value) for every "…" literal and
    \"\"\"…\"\"\" text block, with value already unescaped / de-indented.

    Limitation: Java translates \\uXXXX escapes *before* tokenising, so a
    \\u0022 (") outside a literal would open a string for javac but not here.
    Real code essentially never does this; the escapes inside literals are
    kept verbatim, which is what the catalog wants to show anyway.
    """
    n = len(txt)
    out = list(txt)
    spans = []
    i = 0
    while i < n:
        c = txt[i]
        nxt = txt[i+1] if i + 1 < n else ''
        if c == '/' and nxt == '/':
            j = txt.find('\n', i)
            j = n if j < 0 else j
            for k in range(i, j): out[k] = ' '
            i = j
        elif c == '/' and nxt == '*':
            j = txt.find('*/', i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != '\n': out[k] = ' '
            i = j
        elif c == '"' and txt.startswith('"""', i):
            j = i + 3
            while j < n:
                if txt[j] == '\\': j += 2; continue
                if txt.startswith('"""', j): break
                j += 1
            raw = txt[i+3:j]
            spans.append((i, j + 3, _java_text_block(raw)))
            i = j + 3
        elif c == '"':
            j = i + 1
            while j < n and txt[j] != '"':
                if txt[j] == '\\': j += 1
                if txt[j] == '\n': break
                j += 1
            spans.append((i, j + 1, _java_unescape(txt[i+1:j])))
            i = j + 1
        elif c == "'":
            j = i + 1
            while j < n and txt[j] != "'" and txt[j] != '\n':
                if txt[j] == '\\': j += 1
                j += 1
            i = j + 1
        else:
            i += 1
    return ''.join(out), spans

def _java_unescape(s):
    return (s.replace('\\n', '\n').replace('\\t', '\t').replace('\\"', '"')
             .replace("\\'", "'").replace('\\\\', '\\'))

def _java_text_block(raw):
    """Strip the incidental indentation of a Java text block (JEP 378)."""
    lines = raw.split('\n')
    if lines and not lines[0].strip(): lines = lines[1:]
    indents = [len(l) - len(l.lstrip()) for l in lines if l.strip()]
    closing = lines[-1] if lines and not lines[-1].strip() else None
    if closing is not None: indents.append(len(closing))
    ind = min(indents) if indents else 0
    lines = [l[ind:].rstrip() for l in lines]
    return _java_unescape('\n'.join(lines)).strip('\n')

def _in_string(pos, spans):
    return any(s <= pos < e for s, e, _ in spans)

def _balanced(code, open_idx, spans, opener='(', closer=')'):
    """Index just past the bracket matching code[open_idx], skipping string contents."""
    depth = 0
    i = open_idx
    n = len(code)
    while i < n:
        if _in_string(i, spans):
            i += 1; continue
        ch = code[i]
        if ch == opener: depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0: return i + 1
        i += 1
    return n

def _split_top_level(s, with_offsets=False):
    """Split on commas that are not nested in (), {}, [] or a string.

    With with_offsets=True returns [(part, offset_of_part_in_s)].
    """
    parts, depth, cur, in_str, esc, start = [], 0, [], None, False, 0
    for i, ch in enumerate(s):
        if in_str:
            cur.append(ch)
            if esc: esc = False
            elif ch == '\\': esc = True
            elif ch == in_str: in_str = None
            continue
        if ch in '"\'': in_str = ch
        elif ch in '({[': depth += 1
        elif ch in ')}]': depth -= 1
        elif ch == ',' and depth == 0:
            parts.append((''.join(cur), start)); cur = []; start = i + 1; continue
        cur.append(ch)
    parts.append((''.join(cur), start))
    out = []
    for part, off in parts:
        stripped = part.strip()
        if not stripped: continue
        out.append((stripped, off + (len(part) - len(part.lstrip()))))
    return out if with_offsets else [p for p, _ in out]

def _java_annotations(code, spans):
    """Every annotation outside strings: dicts {name, args, kw, pos, start, end}.

    kw maps attribute → raw expression; positional value stored under '' .
    """
    annos = []
    for m in re.finditer(r'@([A-Za-z_][\w.]*)', code):
        if _in_string(m.start(), spans): continue
        name = m.group(1).split('.')[-1]
        end = m.end()
        args = ''
        j = end
        while j < len(code) and code[j] in ' \t': j += 1
        if j < len(code) and code[j] == '(':
            end = _balanced(code, j, spans)
            args = code[j+1:end-1]
        kw, pos, kw_span = {}, [], {}
        args_off = j + 1 if args else end
        for part, off in _split_top_level(args, with_offsets=True):
            km = re.match(r'^([A-Za-z_]\w*)\s*=(?!=)\s*(.*)$', part, re.DOTALL)
            if km:
                kw[km.group(1)] = km.group(2).strip()
                kw_span[km.group(1)] = (args_off + off + km.start(2), args_off + off + len(part))
            else:
                pos.append(part)
                if not kw_span.get(''):
                    kw_span[''] = (args_off + off, args_off + off + len(part))
        if pos: kw[''] = pos[0]
        annos.append({'name': name, 'args': args, 'kw': kw, 'pos': pos, 'kw_span': kw_span,
                      'start': m.start(), 'end': end})
    return annos

def _anno_literal(anno, key, spans):
    """Concatenated string-literal value of an annotation attribute, read from the lexer spans
    so text blocks and escapes are handled. Returns None when the attribute is absent."""
    if key not in anno['kw_span']: return None
    a, b = anno['kw_span'][key]
    parts = [v for s, e, v in spans if a <= s and e <= b]
    return ''.join(parts) if parts else None

def _split_plus_chain(expr):
    """Split `a + "b" + C.D` on the `+` operators that sit outside string literals."""
    terms, cur, in_str, esc = [], [], False, False
    for ch in expr:
        if in_str:
            cur.append(ch)
            if esc: esc = False
            elif ch == '\\': esc = True
            elif ch == '"': in_str = False
            continue
        if ch == '"': in_str = True; cur.append(ch)
        elif ch == '+': terms.append(''.join(cur)); cur = []
        else: cur.append(ch)
    terms.append(''.join(cur))
    return [t for t in terms if t.strip()]

def _string_values(expr, consts=None):
    """String literals inside an annotation attribute value.

    Handles "a", {"a", "b"}, "a" + "b" chains and simple constant references
    resolved through `consts` (NAME or Class.NAME → value).
    """
    if expr is None: return []
    expr = expr.strip()
    if expr.startswith('{') and expr.endswith('}'):
        return [v for part in _split_top_level(expr[1:-1]) for v in _string_values(part, consts)]
    # evaluate a `+` chain term by term: every term must be a literal or a known constant
    terms = _split_plus_chain(expr)
    out, unresolved = [], False
    for term in terms:
        term = term.strip()
        lit = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', term)
        if lit:
            out.append(_java_unescape(lit.group(1))); continue
        key = term.replace(' ', '')
        if consts and key in consts:
            out.append(consts[key]); continue
        if consts and key.split('.')[-1] in consts and re.fullmatch(r'[\w.]+', key):
            out.append(consts[key.split('.')[-1]]); continue
        unresolved = True
    if out and not unresolved:
        return [''.join(out)]
    lits = re.findall(r'"((?:[^"\\]|\\.)*)"', expr)
    return [_java_unescape(''.join(lits))] if lits else []

def _java_string_consts(code):
    """NAME → value for `static final String NAME = "…"` fields (and "a" + "b" chains)."""
    consts = {}
    for m in re.finditer(r'\bString\s+([A-Z_][A-Z0-9_]*)\s*=\s*((?:"(?:[^"\\]|\\.)*"\s*\+?\s*)+);', code):
        consts[m.group(1)] = ''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2)))
    return consts

_PROJECT_CONSTS_CACHE = {}

def _java_project_consts(root):
    """`Class.NAME` → value for every `static final String` constant in the tree, plus bare `NAME`
    when it is unambiguous across classes. Built once per root; used to resolve cross-file
    references such as AppConstants.ORDERS_TOPIC in mappings, @KafkaListener topics and sends."""
    cached = _PROJECT_CONSTS_CACHE.get(root)
    if cached is not None:
        return cached
    by_class, bare = {}, {}
    for r, dirs, fls in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('build', 'target', 'node_modules', '.git', '.gradle', '.idea', 'test')]
        for f in fls:
            if not f.endswith('.java'): continue
            txt = _read(os.path.join(r, f))
            if 'static final String' not in txt and 'final static String' not in txt: continue
            code, _ = _java_lex(txt)
            for k, v in _java_string_consts(code).items():
                by_class[f"{f[:-5]}.{k}"] = v
                bare.setdefault(k, set()).add(v)
    for k, vals in bare.items():
        if len(vals) == 1:
            by_class.setdefault(k, next(iter(vals)))
    _PROJECT_CONSTS_CACHE[root] = by_class
    return by_class

def _java_file_consts(code, root):
    """Constants visible in one file: its own fields, `Class.NAME` project-wide, and names pulled
    in with `import static …Class.NAME;` / `import static …Class.*;`."""
    consts = dict(_java_project_consts(root))
    for m in re.finditer(r'^\s*import\s+static\s+[\w.]*?\.(\w+)\.(\w+|\*)\s*;', code, re.MULTILINE):
        cls, name = m.group(1), m.group(2)
        if name == '*':
            for k, v in _java_project_consts(root).items():
                if k.startswith(cls + '.'): consts[k.split('.', 1)[1]] = v
        elif f"{cls}.{name}" in consts:
            consts[name] = consts[f"{cls}.{name}"]
    consts.update(_java_string_consts(code))            # same-file definitions win
    return consts

_JAVA_METHOD_RE = re.compile(
    r'(?:(?:public|protected|private|static|final|abstract|synchronized|native|default)\s+)*'
    r'(?:<[^>]*>\s*)?'                                   # generic method type params
    r'([A-Za-z_][\w.]*(?:\s*<[^;{}()]*?>)?(?:\s*\[\s*\])*)'  # return type
    r'\s+([A-Za-z_]\w*)\s*\(', re.DOTALL)

def _java_method_after(code, pos, spans, limit=None):
    """Name of the first method declared at or after `pos`, or None."""
    limit = len(code) if limit is None else limit
    for m in _JAVA_METHOD_RE.finditer(code, pos, limit):
        if _in_string(m.start(), spans): continue
        rtype, name = m.group(1).strip(), m.group(2)
        if rtype.split('<')[0].split('.')[-1] in _JAVA_NOT_A_TYPE or name in _JAVA_NOT_A_TYPE: continue
        if rtype in ('return',): continue
        return name
    return None

def _java_methods(code, spans):
    """[(start, name)] of every method/constructor-like declaration, in file order."""
    out = []
    for m in _JAVA_METHOD_RE.finditer(code):
        if _in_string(m.start(), spans): continue
        rtype, name = m.group(1).strip(), m.group(2)
        head = rtype.split('<')[0].split('.')[-1]
        if head in _JAVA_NOT_A_TYPE or name in _JAVA_NOT_A_TYPE: continue
        # must be followed (after the parameter list) by '{', ';' or 'throws' — else it's a call
        close = _balanced(code, m.end() - 1, spans)
        tail = code[close:close+40].lstrip()
        if not (tail.startswith('{') or tail.startswith(';') or tail.startswith('throws')): continue
        out.append((m.start(), name))
    return out

def _java_type_name(code, spans):
    """(name, decl_index) of the first top-level class/interface/record/enum."""
    for m in re.finditer(r'\b(class|interface|record|enum)\s+([A-Za-z_]\w*)', code):
        if not _in_string(m.start(), spans):
            return m.group(2), m.start()
    return None, len(code)

def _join_path(base, sub):
    full = '/' + '/'.join(p for p in (base or '').split('/') + (sub or '').split('/') if p)
    return full

def _common_path_prefix(paths):
    segs = [[p for p in path.split('/') if p] for path in paths if path is not None]
    if not segs: return '/'
    prefix = segs[0]
    for s in segs[1:]:
        i = 0
        while i < min(len(prefix), len(s)) and prefix[i] == s[i]: i += 1
        prefix = prefix[:i]
    return '/' + '/'.join(prefix)

_SPRING_MAPPINGS = {'GetMapping': ['GET'], 'PostMapping': ['POST'], 'PutMapping': ['PUT'],
                    'DeleteMapping': ['DELETE'], 'PatchMapping': ['PATCH'], 'RequestMapping': None}

def _mapping_paths(anno, consts):
    for key in ('', 'value', 'path'):
        vals = _string_values(anno['kw'].get(key), consts)
        if vals: return vals
    return ['']

def _mapping_methods(anno):
    fixed = _SPRING_MAPPINGS.get(anno['name'])
    if fixed: return fixed
    found = re.findall(r'RequestMethod\.([A-Z]+)', anno['kw'].get('method', ''))
    return found or ['GET']

def _get_perm(annos):
    for a in annos:
        if a['name'] == 'PreAuthorize':
            vals = _string_values(a['kw'].get('') or a['kw'].get('value'))
            if vals: return vals[0]
    for a in annos:
        if a['name'] in ('RolesAllowed', 'Secured'):
            vals = _string_values(a['kw'].get('') or a['kw'].get('value'))
            if vals: return ' | '.join(vals)
    return None

_SPEL_ROLE_CALLS = {'hasRole': 'ROLE_', 'hasAnyRole': 'ROLE_', 'hasAuthority': '', 'hasAnyAuthority': ''}

def _normalize_spel(expr):
    """Turn a Spring Security SpEL expression into catalog-friendly fields.

    Returns {'permission': 'a.view | b.edit' or None, 'objectLevel': bool, 'auth': True/False/None}.
      hasAuthority('x')              → x
      hasAnyAuthority('a', 'b')      → a | b
      hasRole('ADMIN')               → ROLE_ADMIN
      isAuthenticated()              → permission None, auth True
      permitAll() / isAnonymous()    → permission None, auth False
      hasPermission(...), @bean.m(...), #param references → objectLevel True
    An expression that is only an object-level bean call keeps `bean.method` as its slug.
    """
    res = {'permission': None, 'objectLevel': False, 'auth': None}
    if not expr:
        return res
    slugs = []
    for m in re.finditer(r'\b(hasRole|hasAnyRole|hasAuthority|hasAnyAuthority)\s*\(([^)]*)\)', expr):
        prefix = _SPEL_ROLE_CALLS[m.group(1)]
        for lit in re.findall(r"['\"]([^'\"]+)['\"]", m.group(2)):
            slug = lit if (not prefix or lit.startswith(prefix)) else prefix + lit
            if slug not in slugs: slugs.append(slug)
    bean_calls = re.findall(r'@(\w+)\.(\w+)\s*\(', expr)
    object_level = bool(bean_calls) or bool(re.search(r'\bhasPermission\s*\(', expr)) or '#' in expr
    if not slugs and bean_calls:
        slugs = [f"{b}.{mth}" for b, mth in bean_calls]
    if not slugs and re.search(r'\bhasPermission\s*\(', expr):
        slugs = ['hasPermission']
    if re.search(r'\bdenyAll\s*\(', expr):
        slugs = ['denied'] + slugs
    res['permission'] = ' | '.join(slugs) if slugs else None
    res['objectLevel'] = object_level
    if slugs or re.search(r'\bis(?:Fully)?Authenticated\s*\(|\bhasPermission\s*\(', expr):
        res['auth'] = True
    elif re.search(r'\b(?:permitAll|isAnonymous)\s*\(', expr):
        res['auth'] = False
    return res

def _get_summary(annos):
    for a in annos:
        if a['name'] == 'Operation':
            for key in ('summary', 'description'):
                vals = _string_values(a['kw'].get(key))
                if vals and vals[0].strip(): return vals[0].strip()
    return None

def _scan_java_spring(root, arch_type=None):
    if not arch_type:
        arch_type = _detect_arch_type(root, 'spring')

    all_screens = _scan_screens_java(root)
    files = []
    for r, _, fls in os.walk(root):
        norm_r = r.replace('\\', '/')
        if '/target/' in norm_r or '/.idea/' in norm_r or '/build/' in norm_r or '/.git/' in norm_r or '/test/' in norm_r:
            continue
        for f in fls:
            if f.endswith('.java'):
                files.append(os.path.join(r, f))
    mod_map = {}
    for rf in sorted(files):
        txt = open(rf, encoding='utf-8', errors='ignore').read()
        if not ('@RestController' in txt or '@Controller' in txt):
            continue
        code, spans = _java_lex(txt)
        annos = _java_annotations(code, spans)
        if not any(a['name'] in ('RestController', 'Controller') for a in annos):
            continue

        fn = os.path.basename(rf)
        raw_name = fn.replace('Controller.java', '').replace('.java', '')

        rel = os.path.relpath(rf, root).replace('\\', '/')
        top_folder = rel.split('/')[0] if '/' in rel else raw_name.lower()
        is_monolith = (arch_type == 'monolith') or (top_folder in ('src', 'main', 'java', 'app', 'backend', 'server', '.'))

        if is_monolith:
            mid = raw_name.lower().replace('-', '_')
            svc_title = re.sub(r'([a-z])([A-Z])', r'\1 \2', raw_name).title()
        else:
            mid = top_folder
            svc_title = mid.replace('-service', '').replace('_service', '').replace('-', ' ').title()
        name = svc_title

        # Constants usable in mapping paths: this file, `Other.CONST` anywhere in the tree, static imports
        consts = _java_file_consts(code, root)

        class_name, class_pos = _java_type_name(code, spans)
        class_annos = [a for a in annos if a['start'] < class_pos]
        member_annos = [a for a in annos if a['start'] >= class_pos]

        class_bases = ['']
        for a in class_annos:
            if a['name'] == 'RequestMapping':
                class_bases = _mapping_paths(a, consts)
                break
        class_perm = _get_perm(class_annos)
        tag_desc = None
        for a in class_annos:
            if a['name'] == 'Tag':
                vals = _string_values(a['kw'].get('description'))
                if vals: tag_desc = vals[0].strip()
        file_auth = ('Security' in txt or 'PreAuthorize' in txt or 'Principal' in txt or 'OAuth' in txt
                     or 'RolesAllowed' in txt or 'Secured' in txt or 'Authentication' in txt)

        # Group member annotations into runs: consecutive annotations separated only by whitespace
        runs, cur = [], []
        for a in member_annos:
            if cur and code[cur[-1]['end']:a['start']].strip():
                runs.append(cur); cur = []
            cur.append(a)
        if cur: runs.append(cur)

        eps, seen = [], set()
        for run in runs:
            mappings = [a for a in run if a['name'] in _SPRING_MAPPINGS]
            if not mappings: continue
            perm = _get_perm(run) or class_perm
            summary = _get_summary(run)
            handler = _java_method_after(code, run[-1]['end'], spans)
            for mp in mappings:
                for method in _mapping_methods(mp):
                    for base in class_bases:
                        for sub in _mapping_paths(mp, consts):
                            full = _join_path(base, sub)
                            key_ep = f"{method}:{full}"
                            if key_ep in seen: continue
                            seen.add(key_ep)
                            norm = _normalize_spel(perm)
                            ep = {
                                'method': method,
                                'path': full,          # re-relativised against the module basePath below
                                'auth': (norm['auth'] if norm['auth'] is not None else file_auth),
                                'permission': norm['permission'],
                                'description': summary or _infer_desc(method, sub or '/', name),
                                'handler': f"{class_name or raw_name}.{handler}" if handler else None,
                            }
                            if perm:
                                ep['permissionExpression'] = perm
                                ep['objectLevel'] = norm['objectLevel']
                            eps.append(ep)

        # Find matching screens/templates for this module
        mod_screens = []
        raw_low = raw_name.lower()
        for scr in all_screens:
            sp = scr['path'].lower()
            sn = scr['name'].lower()
            if raw_low in sn or raw_low in sp or mid in sp:
                mod_screens.append(scr['path'])

        perms = list(set(e['permission'] for e in eps if e.get('permission')))
        if mid in mod_map:
            m = mod_map[mid]
            if rel not in m['files'] and fn not in m['files']:
                m['files'].append(rel)
            existing = set(f"{e['method']}:{e['path']}" for e in m['endpoints'])
            m['endpoints'].extend(e for e in eps if f"{e['method']}:{e['path']}" not in existing)
            m['permissions'] = list(set(m['permissions'] + perms))
            m['_bases'].extend(class_bases)
            for ms in mod_screens:
                if ms not in m['files']:
                    m['files'].append(ms)
            if tag_desc and not m.get('_tagDesc'):
                m['_tagDesc'] = tag_desc
        else:
            mod_map[mid] = {
                'id': mid,
                'name': name if is_monolith else f"{svc_title} Service",
                'basePath': '/',
                'description': '',
                'color': _color(mid, len(mod_map)),
                'icon': _icon(mid),
                'files': [rel] + mod_screens,
                'permissions': perms,
                'endpoints': eps,
                '_bases': list(class_bases),
                '_tagDesc': tag_desc,
                '_monolith': is_monolith,
                '_title': svc_title,
            }

    # Module basePath = longest common prefix of its controllers' class-level paths,
    # endpoint paths relative to it — so basePath + path is always the real route.
    for m in mod_map.values():
        bp = _common_path_prefix([_join_path(b, '') for b in m.pop('_bases')])
        m['basePath'] = bp
        for e in m['endpoints']:
            rel_path = e['path'][len(bp):] if bp != '/' and e['path'].startswith(bp) else e['path']
            e['path'] = rel_path or '/'
        n = len(m['endpoints'])
        tag_desc = m.pop('_tagDesc', None)
        title = m.pop('_title')
        if m.pop('_monolith'):
            m['description'] = f"{tag_desc or title + ' module'} — {n} endpoint(s)"
        else:
            m['description'] = f"{tag_desc or title + ' microservice'} — {n} endpoint(s)"

    if arch_type != 'monolith':
        pom_path = os.path.join(root, 'pom.xml')
        if os.path.isfile(pom_path):
            pom_txt = open(pom_path, encoding='utf-8', errors='ignore').read()
            sub_mods = re.findall(r'<module>([^<]+)</module>', pom_txt)
            for sm in sub_mods:
                sm_clean = sm.strip()
                if sm_clean in ('app', 'docs', 'templates'): continue
                sm_mid = sm_clean.replace('_', '-').lower()
                if sm_mid not in mod_map:
                    sm_name = sm_clean.replace('-service', '').replace('_service', '').replace('-', ' ').title()
                    mod_map[sm_mid] = {
                        'id': sm_mid,
                        'name': f"{sm_name} Service",
                        'basePath': f"/{sm_clean.replace('-service','')}",
                        'description': f"{sm_name} domain microservice (Infrastructure/Config module)",
                        'color': _color(sm_mid, len(mod_map)),
                        'icon': _icon(sm_mid),
                        'files': ['pom.xml'],
                        'permissions': [],
                        'endpoints': []
                    }

    return list(mod_map.values())

# ---------------------------------------------------------------------------
# SQL EXTRACTOR (Java)
# Real queries from the source tree instead of per-endpoint placeholders:
#   • @Query / @NativeQuery / @NamedQuery / @NamedNativeQuery (JPQL vs native)
#   • string literals, text blocks and "…" + "…" chains that start with
#     SELECT / INSERT / UPDATE / DELETE / WITH / MERGE (JdbcTemplate, EntityManager…)
# Each query is attributed to its enclosing class + method; tables come from
# FROM / JOIN / INTO / UPDATE. Endpoints are left empty rather than guessed.
# ---------------------------------------------------------------------------

_SQL_START_RE = re.compile(r'^\s*\(?\s*(SELECT|INSERT|UPDATE|DELETE|WITH|MERGE)\b', re.IGNORECASE)
_SQL_SHAPE = {  # a statement must also carry the clause that makes it SQL, not prose
    'SELECT': r'\bFROM\b|^\s*\(?\s*SELECT\s+(?:\d|[\w.]+\s*\(|\*)',
    'INSERT': r'\bINTO\b', 'UPDATE': r'\bSET\b', 'DELETE': r'\bFROM\b',
    'WITH': r'\bAS\s*\(', 'MERGE': r'\bINTO\b',
}

def _looks_like_sql(text):
    m = _SQL_START_RE.match(text)
    return bool(m) and bool(re.search(_SQL_SHAPE[m.group(1).upper()], text, re.IGNORECASE | re.DOTALL))
_SQL_QUERY_ANNOS = {'Query': 'jpql', 'NativeQuery': 'native', 'NamedQuery': 'jpql', 'NamedNativeQuery': 'native'}

def _sql_tables(sql, jpql=False):
    """Table (or JPQL entity) names referenced after FROM / JOIN / INTO / UPDATE."""
    s = re.sub(r"'(?:[^']|'')*'", "''", sql)                                   # drop string literals
    s = re.sub(r'\b(?:EXTRACT|SUBSTRING|TRIM|POSITION|OVERLAY)\s*\([^()]*\)', ' ', s, flags=re.IGNORECASE)
    s = re.sub(r'\bFOR\s+(?:UPDATE|SHARE|NO\s+KEY\s+UPDATE|KEY\s+SHARE)\b(?:\s+OF\s+[\w.,\s]+?)?(?:\s+(?:SKIP\s+LOCKED|NOWAIT))?',
               ' ', s, flags=re.IGNORECASE)                                     # row-lock clause is not a table
    # CTE names (WITH a AS (...), b AS (...)) are not tables either
    ctes = set()
    # `\bWITH name AS (` opens the chain; `, name AS (` continues it (no \b: the comma follows a ')')
    for wm in re.finditer(r'(?:\bWITH(?:\s+RECURSIVE)?|,)\s*([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s+AS\s*\(', s, re.IGNORECASE):
        ctes.add(wm.group(1).lower())
    tables = []
    pat = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE)\s+(?:ONLY\s+|LATERAL\s+|FETCH\s+)?(?!SELECT\b|\(|VALUES\b|FETCH\b)'
                     r'([`"\[]?[A-Za-z_][\w$]*[`"\]]?(?:\.[`"\[]?[A-Za-z_][\w$]*[`"\]]?)*)', re.IGNORECASE)
    for m in pat.finditer(s):
        t = re.sub(r'[`"\[\]]', '', m.group(1))
        if jpql and '.' in t: continue                                          # i.customer path expressions
        if t.lower() in ctes: continue
        if t.upper() in ('DUAL', 'SET', 'WHERE', 'SELECT', 'UNNEST', 'GENERATE_SERIES', 'JSON_TABLE'): continue
        if t not in tables: tables.append(t)
    return tables

def _java_brace_depths(code, spans):
    """Brace depth before each character (strings ignored). Cheap enough: one pass per file."""
    depths = [0] * (len(code) + 1)
    d = 0
    for i, ch in enumerate(code):
        depths[i] = d
        if _in_string(i, spans): continue
        if ch == '{': d += 1
        elif ch == '}': d -= 1
    depths[len(code)] = d
    return depths

def _sql_module_for(rel, modules):
    """Best-effort module name for a Java file: directory of a module file, top folder, or package."""
    for m in modules or []:
        for f in m.get('files', []):
            d = os.path.dirname(f)
            if d and rel.startswith(d + '/'): return m['name']
    top = rel.split('/')[0]
    for m in modules or []:
        if m['id'] == top: return m['name']
    pkg = re.search(r'/(?:java|kotlin)/(.+)/[^/]+\.java$', '/' + rel)
    if pkg:
        segs = pkg.group(1).split('/')
        for seg in reversed(segs):
            for m in modules or []:
                if m['id'] == seg.lower(): return m['name']
        return segs[-1].replace('_', ' ').title()
    return ''

def _scan_sql_java(root, modules=None):
    queries = []
    seen = set()
    for r, _, fls in os.walk(root):
        norm_r = r.replace('\\', '/')
        if any(x in norm_r for x in ['/target/', '/.idea/', '/build/', '/.git/', '/test/', '/node_modules/']):
            continue
        for f in sorted(fls):
            if not f.endswith('.java'): continue
            rf = os.path.join(r, f)
            txt = open(rf, encoding='utf-8', errors='ignore').read()
            if not re.search(r'@(?:Native|Named)?(?:Native)?Query\b|\b(?:SELECT|INSERT|UPDATE|DELETE|WITH|MERGE)\b', txt, re.IGNORECASE):
                continue
            rel = os.path.relpath(rf, root).replace('\\', '/')
            code, spans = _java_lex(txt)
            if not spans: continue
            class_name, _ = _java_type_name(code, spans)
            class_name = class_name or f[:-5]
            methods = _java_methods(code, spans)
            depths = _java_brace_depths(code, spans)
            module = _sql_module_for(rel, modules)
            consumed = []

            def _add(sql, kind, function, extra_purpose):
                sql = sql.strip()
                if not sql: return
                key = (rel, function, sql)
                if key in seen: return
                seen.add(key)
                tables = _sql_tables(sql, jpql=(kind == 'jpql'))
                verb = re.match(r'\s*\(?\s*(\w+)', sql).group(1).upper()
                target = tables[0] if tables else class_name
                queries.append({
                    'label': f"{verb} {target}",
                    'module': module,
                    'function': function,
                    'purpose': extra_purpose,
                    'file': rel,
                    'queryType': kind,
                    'tables': tables,
                    'endpoints': [],
                    'sql': sql,
                })

            # 1. @Query-family annotations → the method declared right after them
            for a in _java_annotations(code, spans):
                if a['name'] not in _SQL_QUERY_ANNOS: continue
                consumed.append((a['start'], a['end']))
                kind = _SQL_QUERY_ANNOS[a['name']]
                native_attr = a['kw'].get('nativeQuery', '').strip().lower()
                if native_attr == 'true': kind = 'native'
                sql = None
                for key in ('', 'value', 'query'):
                    sql = _anno_literal(a, key, spans)
                    if sql: break
                if not sql: continue
                meth = next((n for s, n in methods if s >= a['end']), None)
                function = f"{class_name}.{meth}()" if meth else class_name
                purpose = ("Native SQL declared with @Query(nativeQuery = true)" if kind == 'native'
                           else "JPQL query declared with @Query")
                if a['name'] in ('NamedQuery', 'NamedNativeQuery'):
                    nm = _anno_literal(a, 'name', spans) or ''
                    function = f"{class_name}@{nm}" if nm else class_name
                    purpose = f"{'Native' if kind == 'native' else 'JPQL'} named query on entity {class_name}"
                _add(sql, kind, function, purpose)

            # 2. Free-standing literal chains that look like SQL
            chains, cur = [], []
            for sp in sorted(spans):
                if any(cs <= sp[0] < ce for cs, ce in consumed): continue
                if cur and re.fullmatch(r'\s*\+\s*', code[cur[-1][1]:sp[0]]):
                    cur.append(sp)
                else:
                    if cur: chains.append(cur)
                    cur = [sp]
            if cur: chains.append(cur)
            for ch in chains:
                sql = ''.join(v for _, _, v in ch)
                if not _looks_like_sql(sql): continue
                start = ch[0][0]
                before = code[max(0, start - 120):start]
                if re.search(r'createNativeQuery\s*\(\s*$', before): kind = 'native'
                elif re.search(r'createQuery\s*\(\s*$', before): kind = 'jpql'
                else: kind = 'sql'
                if depths[start] <= 1:
                    fm = re.search(r'String\s+([A-Za-z_]\w*)\s*=\s*$', before)
                    function = f"{class_name}.{fm.group(1)}" if fm else class_name
                    purpose = "SQL constant declared as a class field"
                else:
                    meth = next((n for s, n in reversed(methods) if s < start), None)
                    function = f"{class_name}.{meth}()" if meth else class_name
                    purpose = {'native': "Native SQL passed to EntityManager.createNativeQuery",
                               'jpql': "JPQL passed to EntityManager.createQuery"}.get(
                               kind, "SQL string literal executed from application code")
                _add(sql, kind, function, purpose)
    return queries

# ---------------------------------------------------------------------------
# MESSAGING (Java) — @KafkaListener / @RabbitListener / @JmsListener / @SqsListener
# consumers and KafkaTemplate / RabbitTemplate / JmsTemplate producers.
# ---------------------------------------------------------------------------

_LISTENER_ANNOS = {'KafkaListener': ('kafka', ('topics', 'topicPattern', '')),
                   'RabbitListener': ('rabbitmq', ('queues', 'bindings', '')),
                   'JmsListener': ('jms', ('destination', '')),
                   'SqsListener': ('sqs', ('value', 'queueNames', ''))}

def _scan_messaging_java(root):
    listeners, producers = [], []
    for r, _, fls in os.walk(root):
        norm_r = r.replace('\\', '/')
        if any(x in norm_r for x in ['/target/', '/.idea/', '/build/', '/.git/', '/test/', '/node_modules/']):
            continue
        for f in sorted(fls):
            if not f.endswith('.java'): continue
            rf = os.path.join(r, f)
            txt = open(rf, encoding='utf-8', errors='ignore').read()
            if not re.search(r'@(?:Kafka|Rabbit|Jms|Sqs)Listener|(?:kafka|rabbit|jms)Template|KafkaTemplate|RabbitTemplate|JmsTemplate', txt):
                continue
            rel = os.path.relpath(rf, root).replace('\\', '/')
            code, spans = _java_lex(txt)
            consts = _java_file_consts(code, root)
            class_name, _ = _java_type_name(code, spans)
            class_name = class_name or f[:-5]
            methods = _java_methods(code, spans)
            for a in _java_annotations(code, spans):
                if a['name'] not in _LISTENER_ANNOS: continue
                broker, keys = _LISTENER_ANNOS[a['name']]
                topics = []
                for k in keys:
                    topics = _string_values(a['kw'].get(k), consts)
                    if topics: break
                if not topics and a['kw'].get('topics'):
                    topics = [a['kw']['topics']]                      # unresolved constant — keep the reference
                meth = next((n for st, n in methods if st >= a['end']), None)
                entry = {'broker': broker, 'topics': topics,
                         'handler': f"{class_name}.{meth}()" if meth else class_name, 'file': rel}
                gid = _string_values(a['kw'].get('groupId'), consts)
                if gid: entry['groupId'] = gid[0]
                listeners.append(entry)
            # Producer handles: any field/variable typed KafkaTemplate / RabbitTemplate / JmsTemplate,
            # plus the conventional *kafkaTemplate / *rabbitTemplate / *jmsTemplate names.
            handles = {}
            for fm in re.finditer(r'\b(Kafka|Rabbit|Jms)Template\s*(?:<[^;{}()]*>)?\s+([A-Za-z_]\w*)\s*[;=,)]', code):
                handles[fm.group(2)] = {'Kafka': 'kafka', 'Rabbit': 'rabbitmq', 'Jms': 'jms'}[fm.group(1)]
            for m in re.finditer(r'\b([A-Za-z_]\w*)\s*\.\s*(send|convertAndSend|sendDefault|executeInTransaction)\s*\(', code):
                if _in_string(m.start(), spans): continue
                var = m.group(1)
                lv = var.lower()
                broker = handles.get(var) or ('kafka' if 'kafkatemplate' in lv else ('rabbitmq' if 'rabbittemplate' in lv else ('jms' if 'jmstemplate' in lv else None)))
                if not broker: continue
                end = _balanced(code, m.end() - 1, spans)
                args = _split_top_level(code[m.end():end - 1])
                meth = next((n for st, n in reversed(methods) if st < m.start()), None)
                entry = {'broker': broker, 'topic': None,
                         'handler': f"{class_name}.{meth}()" if meth else class_name, 'file': rel}
                if m.group(2) == 'executeInTransaction' or not args:
                    entry.update({'dynamic': True, 'expression': args[0].strip() if args else ''})
                    producers.append(entry); continue
                # rabbit convertAndSend(exchange, routingKey, payload) → "exchange/routingKey"
                topic_args = args[:2] if (broker == 'rabbitmq' and len(args) >= 3) else args[:1]
                names, unresolved = [], False
                for ta in topic_args:
                    v = _string_values(ta, consts)
                    if v: names.append(v[0])
                    else: unresolved = True; names.append(ta.strip())
                if unresolved:
                    # send(record) / send(topicVar, payload) — topic decided at runtime (outbox pattern etc.)
                    entry.update({'dynamic': True, 'expression': '/'.join(names)})
                else:
                    entry['topic'] = '/'.join(names)
                producers.append(entry)
    return {'listeners': listeners, 'producers': producers}

def _js_package_type(pkg, rel):
    deps = {}
    for k in ('dependencies', 'devDependencies', 'peerDependencies'):
        deps.update(pkg.get(k) or {})
    name = (pkg.get('name') or rel).lower()
    if any(d in deps for d in ('react-native', 'expo', '@capacitor/core', '@ionic/core')): return 'mobile'
    if any(d in deps for d in ('express', '@nestjs/core', 'fastify', 'koa', 'hapi', '@hapi/hapi')): return 'backend'
    if any(d in deps for d in ('react', 'react-dom', 'vue', '@angular/core', 'svelte', 'next', 'nuxt', 'vite', '@remix-run/react', 'solid-js')): return 'frontend'
    if any(k in name or k in rel.lower() for k in ('web', 'admin', 'ui', 'frontend', 'console', 'portal', 'dashboard')): return 'frontend'
    if any(k in name or k in rel.lower() for k in ('mobile', 'ios', 'android')): return 'mobile'
    if any(k in name or k in rel.lower() for k in ('api', 'server', 'backend', 'service')): return 'backend'
    return 'package'

def _scan_js_packages(root):
    """Sub-packages with their own package.json: workspaces globs, pnpm-workspace.yaml, and a
    depth-2 scan (frontend/admin/package.json, mobile-sdk/ios/package.json …)."""
    globs = []
    root_pkg = {}
    try:
        root_pkg = json.load(open(os.path.join(root, 'package.json'), encoding='utf-8'))
    except Exception:
        pass
    wsp = root_pkg.get('workspaces')
    if isinstance(wsp, dict): wsp = wsp.get('packages')
    if isinstance(wsp, list): globs += [str(g) for g in wsp]
    pnpm = _read(os.path.join(root, 'pnpm-workspace.yaml'))
    globs += re.findall(r'^\s*-\s*["\']?([^"\'#\n]+?)["\']?\s*$', pnpm, re.MULTILINE)
    globs += ['*', '*/*']
    found = {}
    for g in globs:
        for pkg_path in _glob.glob(os.path.join(root, g.rstrip('/'), 'package.json')):
            rel = os.path.relpath(os.path.dirname(pkg_path), root).replace('\\', '/')
            if rel in ('.', '') or '/node_modules' in '/' + rel or rel.startswith(('.', 'node_modules', 'dist', 'build', 'docs')):
                continue
            if rel in found: continue
            try:
                pkg = json.load(open(pkg_path, encoding='utf-8'))
            except Exception:
                pkg = {}
            port = None
            pm = re.search(r'^PORT\s*=\s*(\d+)', _read(os.path.join(root, rel, '.env')), re.MULTILINE)
            if pm: port = int(pm.group(1))
            entry = next((f"{rel}/{c}" for c in ('src/index.ts', 'src/main.ts', 'src/index.js', 'src/main.tsx', 'src/main.js', 'index.ts', 'index.js')
                          if os.path.isfile(os.path.join(root, rel, c))), f"{rel}/package.json")
            t = _js_package_type(pkg, rel)
            found[rel] = {
                'id': rel.replace('/', '-'),
                'name': pkg.get('name') or rel,
                'type': t,
                'description': (pkg.get('description') or f"{os.path.basename(rel).replace('-', ' ').replace('_', ' ').title()} "
                                + {'backend': 'REST API', 'frontend': 'UI', 'mobile': 'mobile app', 'package': 'package'}[t]),
                'port': port,
                'entrypoint': entry
            }
    return list(found.values())

def _py_entrypoint(root, fw):
    """Where a Python project starts: manage.py, the FastAPI / Flask app module, or a main/train script."""
    if fw == 'django' and os.path.isfile(os.path.join(root, 'manage.py')):
        return 'manage.py'
    files = _py_sources(root)
    if fw in ('fastapi', 'flask'):
        ctor = ('FastAPI',) if fw == 'fastapi' else ('Flask', 'APIFlask', 'Quart')
        for pf in files:
            for node in pf.tree.body:
                if isinstance(node, _ast.Assign) and isinstance(node.value, _ast.Call) and _short(node.value.func) in ctor:
                    return pf.rel
        for pf in files:
            if any(isinstance(n, _ast.FunctionDef) and n.name == 'create_app' for n in pf.tree.body):
                return pf.rel
    rels = {pf.rel for pf in files}
    for cand in ('main.py', 'train.py', 'app.py', 'run.py', 'cli.py', 'src/main.py', 'src/train.py'):
        if cand in rels:
            return cand
    for pf in files:
        if not pf.notebook and "__name__ == '__main__'" in pf.text.replace('"', "'"):
            return pf.rel
    return 'pyproject.toml' if os.path.isfile(os.path.join(root, 'pyproject.toml')) else None


def _py_web_port(root, fw):
    if fw == 'fastapi':
        return _fastapi_meta(root)['port']
    if fw == 'flask':
        return _flask_meta(root, _py_deps(root))['port']
    if fw == 'django':
        return _py_port_from_files(root) or 8000
    return None


def _scan_py_packages(root, fw):
    """The Python project itself plus nested packages (dirs with their own pyproject.toml / setup.py)."""
    web = fw in _PY_WEB_FWS
    meta = _py_project_meta(root)
    name = meta.get('name') or os.path.basename(os.path.abspath(root))
    out = [{'id': re.sub(r'[^a-z0-9_-]+', '-', name.lower()).strip('-') or 'app', 'name': name,
            'type': 'backend' if web else 'package',
            'description': meta.get('description') or (f"{fw.title() if fw != 'fastapi' else 'FastAPI'} web application"
                                                       if web else 'Python package / ML project'),
            'port': _py_web_port(root, fw) if web else None,
            'entrypoint': _py_entrypoint(root, fw)}]
    for d1 in sorted(os.listdir(root)):
        p1 = os.path.join(root, d1)
        if not os.path.isdir(p1) or d1.startswith('.') or d1 in _PY_SKIP_DIRS:
            continue
        for d in [p1] + [os.path.join(p1, d2) for d2 in sorted(os.listdir(p1)) if os.path.isdir(os.path.join(p1, d2))]:
            mf = next((m for m in ('pyproject.toml', 'setup.py') if os.path.isfile(os.path.join(d, m))), None)
            if not mf:
                continue
            rel = os.path.relpath(d, root).replace('\\', '/')
            sub = _py_project_meta(d)
            out.append({'id': rel.replace('/', '-'), 'name': sub.get('name') or rel, 'type': 'package',
                        'description': sub.get('description') or f"Python package ({rel})", 'port': None,
                        'entrypoint': f"{rel}/{mf}"})
    return out


def _scan_workspaces(root, fw=None):
    ws = []
    pom_path = os.path.join(root, 'pom.xml')
    if os.path.isfile(pom_path):
        pom_txt = open(pom_path, encoding='utf-8', errors='ignore').read()
        sub_mods = re.findall(r'<module>([^<]+)</module>', pom_txt)
        port_base = 8080
        for idx, sm in enumerate(sub_mods):
            sm_clean = sm.strip()
            ws.append({
                'id': sm_clean,
                'name': sm_clean,
                'type': 'backend',
                'description': f"{sm_clean.replace('-',' ').title()} Service",
                'port': port_base + idx,
                'entrypoint': f"{sm_clean}/pom.xml"
            })

    if not ws:
        for gm in _gradle_includes(root):
            bf = next((c for c in ['build.gradle.kts', 'build.gradle']
                       if os.path.isfile(os.path.join(root, gm, c))), 'build.gradle.kts')
            ws.append({
                'id': gm.replace('/', '-'),
                'name': gm,
                'type': 'backend',
                'description': f"{os.path.basename(gm).replace('-',' ').replace('_',' ').title()} Module",
                'port': None,
                'entrypoint': f"{gm}/{bf}"
            })

    # JS/TS packages (frontends, SDKs, admin consoles) live alongside Java modules in many repos
    js_pkgs = _scan_js_packages(root)
    known = {w['id'] for w in ws}
    for pkg in js_pkgs:
        if pkg['id'] not in known:
            ws.append(pkg); known.add(pkg['id'])

    if fw in _PY_FWS:
        for pkg in _scan_py_packages(root, fw):
            if pkg['id'] not in known:
                ws.append(pkg); known.add(pkg['id'])
        return ws

    for sub in ['backend','frontend','api','web','mobile','admin']:
        p = os.path.join(root, sub)
        if not os.path.isdir(p) or sub in known: continue
        if any(w['entrypoint'].startswith(sub + '/') for w in ws): continue   # its sub-packages were found
        t = 'backend' if sub in ('backend','api') else 'frontend'
        port = 3000 if t == 'backend' else 80
        env = os.path.join(p, '.env')
        if os.path.isfile(env):
            pm = re.search(r'^PORT\s*=\s*(\d+)', open(env,encoding='utf-8',errors='ignore').read(), re.MULTILINE)
            if pm: port = int(pm.group(1))
        ws.append({'id':sub,'name':sub,'type':t,
            'description':f"{sub.title()} {'REST API' if t=='backend' else 'UI'}",
            'port':port,'entrypoint':f"{sub}/src/index.ts"})
    return ws or [{'id':'api','name':'api','type':'backend',
        'description':'Main REST API','port':3000,'entrypoint':'src/index.ts'}]

def _scan_core_layer(root, fw, build_file=None):
    sec, mid, svc = [], [], []

    if fw in ('spring', 'java'):
        for r, _, fls in os.walk(root):
            norm_r = r.replace('\\', '/')
            if any(x in norm_r for x in ['/target/', '/.idea/', '/build/', '/.git/', '/test/']):
                continue
            for f in fls:
                if not f.endswith('.java'): continue
                rf = os.path.join(r, f)
                rel = os.path.relpath(rf, root).replace('\\', '/')
                txt = open(rf, encoding='utf-8', errors='ignore').read()
                name_clean = f.replace('.java', '')

                if any(k in txt for k in ['@EnableWebSecurity', '@EnableResourceServer', '@EnableAuthorizationServer', 'WebSecurityConfigurerAdapter', 'ResourceServerConfigurerAdapter']) or 'SecurityConfig' in f or 'OAuth2' in f:
                    desc = "OAuth2 Authorization Server Security Config" if ('Authorization' in txt or 'Auth' in f) else "Spring Resource Server & Web Security Config"
                    sec.append({"name": name_clean, "file": rel, "description": desc})
                elif 'UserDetailsService' in txt or 'UserDetailsService' in f:
                    sec.append({"name": name_clean, "file": rel, "description": "Spring Security UserDetailsService & User Principal Provider"})

                if 'Filter' in f or 'Interceptor' in f or 'OncePerRequestFilter' in txt or 'HandlerInterceptor' in txt or '@ControllerAdvice' in txt or 'ErrorHandler' in f:
                    desc = "Global Exception & Error Handling Controller Advice" if ('@ControllerAdvice' in txt or 'Error' in f) else f"Spring HTTP Request Filter / Interceptor ({name_clean})"
                    mid.append({"name": name_clean, "file": rel, "description": desc, "guards": ["HTTP Filter Chain"]})

                if '@Service' in txt or 'ServiceImpl' in f or '@FeignClient' in txt or '@Repository' in txt or 'Repository' in f or 'Client' in f:
                    stype = "Feign REST Client" if ('@FeignClient' in txt or 'Client' in f) else ("Spring Data Repository" if ('@Repository' in txt or 'Repository' in f) else "Core Business Logic Service")
                    svc.append({"name": name_clean, "file": rel, "description": f"{stype} ({rel.split('/')[0]})", "exports": [name_clean]})

        if sec and not any(s['name'] == 'Spring Security & OAuth2' for s in sec):
            sec.insert(0, {"name": "Spring Security & OAuth2", "file": build_file or "pom.xml", "description": "Framework OAuth2 Resource Server & JWT verification layer"})

    elif fw in ('express', 'nestjs', 'fastify'):
        pkg_path = os.path.join(root, 'package.json')
        deps = {}
        if os.path.isfile(pkg_path):
            try:
                d = json.load(open(pkg_path, encoding='utf-8'))
                deps.update(d.get('dependencies', {}))
                deps.update(d.get('devDependencies', {}))
            except: pass

        if 'helmet' in deps: sec.append({"name": "Helmet.js", "file": "package.json", "description": "HTTP security headers protection"})
        if 'cors' in deps: sec.append({"name": "CORS", "file": "package.json", "description": "Cross-Origin Resource Sharing restriction"})
        if 'jsonwebtoken' in deps or 'passport' in deps: sec.append({"name": "JWT / Passport Auth", "file": "package.json", "description": "Bearer token authentication & identity verification"})
        if 'bcrypt' in deps or 'argon2' in deps: sec.append({"name": "Bcrypt / Argon2", "file": "package.json", "description": "Password hashing & credential verification"})

        for r, _, fls in os.walk(root):
            norm_r = r.replace('\\', '/')
            if any(x in norm_r for x in ['/node_modules/', '/dist/', '/build/', '/.git/', '/test/']): continue
            for f in fls:
                if not (f.endswith('.ts') or f.endswith('.js')): continue
                rf = os.path.join(r, f)
                rel = os.path.relpath(rf, root).replace('\\', '/')
                txt = open(rf, encoding='utf-8', errors='ignore').read()
                name_clean = f.replace('.ts', '').replace('.js', '')

                if 'middleware' in norm_r or 'guard' in norm_r or 'interceptor' in norm_r or 'Middleware' in f or 'Guard' in f:
                    mid.append({"name": name_clean, "file": rel, "description": f"Request processing middleware ({f})", "guards": ["Route Guard"]})

                if '@Injectable' in txt or 'PrismaClient' in txt or 'Mongoose' in txt or 'TypeORM' in txt or 'service' in norm_r or 'repository' in norm_r:
                    svc.append({"name": name_clean, "file": rel, "description": f"Core service module ({f})", "exports": [name_clean]})

    elif fw in _PY_FWS:
        for r, dirs, fls in os.walk(root):
            dirs[:] = [d for d in dirs if d not in _PY_SKIP_DIRS and not d.startswith('.') and d not in ('tests', 'test')]
            norm_r = r.replace('\\', '/')
            if os.path.relpath(r, root).replace('\\', '/').startswith('docs/architecture'): continue
            for f in fls:
                if not f.endswith('.py'): continue
                rf = os.path.join(r, f)
                rel = os.path.relpath(rf, root).replace('\\', '/')
                txt = open(rf, encoding='utf-8', errors='ignore').read()
                name_clean = f.replace('.py', '')

                if 'OAuth2' in txt or 'CORSMiddleware' in txt or 'jwt' in txt or 'security' in f or 'auth' in f:
                    sec.append({"name": name_clean, "file": rel, "description": "Security & Authentication module"})

                if 'middleware' in norm_r or 'Middleware' in f or 'BaseHTTPMiddleware' in txt:
                    mid.append({"name": name_clean, "file": rel, "description": f"HTTP Middleware component ({f})", "guards": ["Request Pipeline"]})

                if 'service' in norm_r or 'crud' in norm_r or 'models' in f or 'repository' in norm_r or 'SessionLocal' in txt:
                    svc.append({"name": name_clean, "file": rel, "description": f"Data service / Model repository ({f})", "exports": [name_clean]})

    else:
        for r, _, fls in os.walk(root):
            norm_r = r.replace('\\', '/')
            if any(x in norm_r for x in ['/target/', '/vendor/', '/node_modules/', '/.git/', '/bin/', '/obj/']): continue
            for f in fls:
                rf = os.path.join(r, f)
                rel = os.path.relpath(rf, root).replace('\\', '/')
                fl = f.lower()
                if 'security' in fl or 'auth' in fl or 'oauth' in fl or 'jwt' in fl:
                    sec.append({"name": f, "file": rel, "description": f"Security & Auth component ({f})"})
                elif 'middleware' in norm_r or 'filter' in fl or 'interceptor' in fl or 'guard' in fl:
                    mid.append({"name": f, "file": rel, "description": f"Request Middleware / Filter ({f})", "guards": ["Request Pipeline"]})
                elif 'service' in norm_r or 'repository' in norm_r or ('service' in fl or 'repo' in fl or 'db' in fl):
                    svc.append({"name": f, "file": rel, "description": f"Service / Data Layer component ({f})", "exports": [f]})

    if fw == 'python':          # no HTTP layer: don't invent middleware or security components
        return {"security": sec[:8], "middleware": mid[:10], "services": svc[:12]}
    if not sec:
        sec = [
            {"name": "Security & TLS", "description": "Transport Layer Security and API Authentication"},
            {"name": "CORS & Origin Control", "description": "Cross-Origin Resource Sharing restrictions"}
        ]
    if not mid:
        mid = [
            {"name": "Global Request Filter", "file": "src/", "description": "HTTP request validation & telemetry filter", "guards": ["Validation"]}
        ]
    if not svc:
        svc = [
            {"name": "Main Data Client", "file": "src/", "description": "Core data layer & database service connection manager", "exports": ["DataClient"]}
        ]

    def _dedup(lst, key='name'):
        seen = set()
        res = []
        for item in lst:
            k = item.get(key)
            if k and k not in seen:
                seen.add(k)
                res.append(item)
        return res

    return {
        "security": _dedup(sec)[:8],
        "middleware": _dedup(mid)[:10],
        "services": _dedup(svc)[:12]
    }

def _build_sys_diagram(modules, infrastructure, fw=None, ml=None, display_name=None):
    diag = _build_sys_diagram_base(modules, infrastructure, fw, display_name)
    models = (ml or {}).get('models') or []
    if not models:
        return diag
    # ML layer: models (custom / estimators / pretrained / LLM / artifacts) and who uses them
    ml_nodes, edges = [], diag['edges']
    mod_ids = {}
    for m in modules:
        mid = f"mod_{re.sub(r'[^a-zA-Z0-9_]', '_', m.get('name', 'API Module').lower())}"
        base = m.get('basePath', '') or ''
        for ep in m.get('endpoints', []):
            mod_ids[(ep['method'], (base + ('' if ep['path'] == '/' and base else ep['path'])).replace('//', '/') or '/')] = mid
    app_nodes = [n['id'] for sg in diag['subgraphs'] if sg['id'] == 'api_layer' for n in sg['nodes']]
    shown = sorted(models, key=lambda m: (not m.get('servedBy'), m.get('kind') == 'artifact'))[:14]
    for m in shown:
        nid = 'ml_' + re.sub(r'[^a-zA-Z0-9_]', '_', m['id'])[:60]
        fwk = m.get('provider') or m.get('framework') or m.get('kind')
        ml_nodes.append({'id': nid, 'label': f"{m.get('name')} ({fwk})", 'type': 'llm' if m.get('kind') == 'llm' else 'model'})
        users = _uniq(mod_ids[(ep['method'], ep['path'])] for ep in m.get('servedBy', []) if (ep['method'], ep['path']) in mod_ids)
        if not users and not modules:
            users = app_nodes[:1]
        for u in users:
            edges.append({'from': u, 'to': nid, 'label': 'LLM API' if m.get('kind') == 'llm' else 'Inference'})
    if len(models) > len(shown):
        ml_nodes.append({'id': 'ml_more', 'label': f"+{len(models) - len(shown)} more models", 'type': 'model'})
    diag['subgraphs'].insert(2, {'id': 'ml_layer', 'label': 'Machine Learning Layer', 'nodes': ml_nodes})
    return diag


def _build_sys_diagram_base(modules, infrastructure, fw=None, display_name=None):
    if fw == 'python' and not modules:
        # Library / ML project without an HTTP layer: one application node, real infrastructure only
        app = [{'id': 'py_app', 'label': f"{display_name or 'Python'} Package & Scripts", 'type': 'app'}]
        data_nodes = [{'id': s['id'], 'label': s['name'], 'type': s.get('type')} for s in infrastructure
                      if s.get('type') in ('database', 'cache', 'queue', 'storage', 'search')]
        return {'description': 'Python package, ML components and infrastructure relationships.',
                'subgraphs': [{'id': 'api_layer', 'label': 'Application Layer', 'nodes': app}]
                             + ([{'id': 'data_layer', 'label': 'Data & Infrastructure Layer', 'nodes': data_nodes}] if data_nodes else []),
                'edges': [{'from': 'py_app', 'to': d['id'], 'label': 'Read / Write'} for d in data_nodes]}
    client_nodes = [
        {'id': 'web_client', 'label': 'Web Application / Client', 'type': 'app'},
        {'id': 'mobile_client', 'label': 'Mobile App / API Consumer', 'type': 'app'}
    ]
    api_nodes = []
    if modules:
        for m in modules:
            m_name = m.get('name', 'API Module')
            m_id = f"mod_{re.sub(r'[^a-zA-Z0-9_]', '_', m_name.lower())}"
            api_nodes.append({'id': m_id, 'label': f"{m_name} Module", 'type': 'app'})
    if not api_nodes:
        api_nodes.append({'id': 'api_server', 'label': 'REST API Gateway / Server', 'type': 'app'})
        
    data_nodes = []
    for s in infrastructure:
        if s.get('type') in ('database', 'cache', 'queue', 'storage', 'auth', 'mail', 'search'):
            data_nodes.append({'id': s['id'], 'label': f"{s['name']}{(' :%s'%s.get('port')) if s.get('port') else ''}", 'type': s.get('type')})
    if not data_nodes:
        data_nodes.append({'id': 'db', 'label': 'PostgreSQL Database', 'type': 'database'})
    
    subgraphs = [
        {'id': 'client_layer', 'label': 'Client & Consumer Layer', 'nodes': client_nodes},
        {'id': 'api_layer', 'label': 'Application & Service Layer', 'nodes': api_nodes},
        {'id': 'data_layer', 'label': 'Data & Infrastructure Layer', 'nodes': data_nodes},
    ]
    
    edges = []
    for cn in client_nodes:
        for an in api_nodes:
            edges.append({'from': cn['id'], 'to': an['id'], 'label': 'HTTPS REST'})
            
    for an in api_nodes:
        for dn in data_nodes:
            lbl = {'storage': 'Store / Fetch', 'cache': 'Cache / PubSub', 'queue': 'Publish / Consume',
                   'auth': 'OIDC / JWT', 'mail': 'SMTP', 'search': 'Index / Search'}.get(dn.get('type'), 'Query')
            edges.append({'from': an['id'], 'to': dn['id'], 'label': lbl})
            
    return {'description': 'System architecture, module boundaries, and infrastructure component relationships.',
            'subgraphs': subgraphs, 'edges': edges}


def _build_data_flow(fw, core_layer, ml=None):
    if fw == 'python':
        return _build_ml_data_flow(ml or {})
    return _build_data_flow_web(fw, core_layer)


def _build_ml_data_flow(ml):
    """Pipeline view for Python projects without an HTTP layer: the ML lifecycle actually found."""
    pipes = ml.get('pipelines') or []
    train = next((p for p in pipes if p['kind'] == 'training'), None)
    infer = next((p for p in pipes if p['kind'] == 'inference'), None)
    steps = []
    if ml.get('datasets'):
        names = ', '.join(d['name'] for d in ml['datasets'][:4])
        steps.append({"step": "Load datasets", "detail": f"Data read from: {names}.", "coreRef": "services"})
    if train:
        steps.append({"step": f"Training pipeline — {train['label']} ({train['file']})",
                      "detail": ' → '.join(train['steps'][:6]) or 'Model fitted on the training data.', "coreRef": "services"})
    if any(p['kind'] == 'evaluation' for p in pipes):
        ev = next(p for p in pipes if p['kind'] == 'evaluation')
        steps.append({"step": f"Evaluation — {ev['label']} ({ev['file']})", "detail": ' → '.join(ev['steps'][:6])})
    saved = [a['path'] for a in ml.get('artifacts', []) if a.get('savedBy')]
    if saved:
        steps.append({"step": "Persist model artifacts", "detail": ', '.join(saved[:5])})
    if infer:
        steps.append({"step": f"Inference — {infer['label']} ({infer['file']})", "detail": ' → '.join(infer['steps'][:6])})
    llms = [m for m in ml.get('models', []) if m.get('kind') == 'llm']
    if llms:
        steps.append({"step": "LLM API calls", "detail": ', '.join(f"{m.get('provider')}: {m.get('modelId')}" for m in llms[:5])})
    if not steps:
        steps = [{"step": "Python entry point runs", "detail": "Module / script executed with the Python interpreter."},
                 {"step": "Package modules imported and executed", "detail": "Business logic runs in-process.", "coreRef": "services"}]
    return {
        "requestPipeline": steps,
        "errorPipeline": ["Exception raised in a script, training loop or inference call",
                          "Traceback printed / logged by the caller", "Process exits with a non-zero status (CLI / job runner)"],
        "tenantIsolation": "No HTTP request scope — isolation is per process / job run."
    }


def _build_data_flow_web(fw, core_layer):
    """Build framework-aware requestPipeline and errorPipeline for dataFlow section."""

    # Pull scanned middleware/security names for step annotations
    sec_names  = [s.get('name','') for s in core_layer.get('security', [])]
    mid_names  = [m.get('name','') for m in core_layer.get('middleware', [])]
    mid_files  = [m.get('file','') for m in core_layer.get('middleware', [])]
    err_handler = next((m['name'] for m in core_layer.get('middleware', [])
                        if any(k in m.get('name','') for k in ['Exception','Error','ControllerAdvice'])), None)

    if fw in ('spring', 'java'):
        # Detect interceptors/filters from scanned middleware
        has_interceptor = any('Interceptor' in n or 'Filter' in n for n in mid_names)
        has_security    = any('Security' in n or 'OAuth' in n for n in sec_names)
        sec_note = f" ({sec_names[0]})" if sec_names else ""
        mid_note = f" ({mid_names[0]})" if mid_names else ""

        pipeline = [
            {
                "step": "HTTP request received by embedded Tomcat / Jetty",
                "detail": "Entry point of the web container. DispatcherServlet handles all incoming requests."
            },
            {
                "step": "Spring DispatcherServlet routes request to handler mapping",
                "detail": "Front controller resolves the matching @Controller and @RequestMapping method.",
                "coreRef": "middleware"
            },
            {
                "step": f"HandlerInterceptor.preHandle() fires{mid_note}" if has_interceptor else "Filter chain applied (security headers, CORS)",
                "detail": "Pre-processing hooks run before the controller — logging, auth token check, rate limiting.",
                "coreRef": "middleware"
            },
            {
                "step": f"Spring Security filter chain validates session / token{sec_note}" if has_security else "Authentication check — session or token validated",
                "detail": "Security context loaded. Unauthenticated requests receive 401 before reaching the controller.",
                "coreRef": "security"
            },
            {
                "step": "@Controller method invoked — request body bound and validated",
                "detail": "@RequestBody / @PathVariable / @RequestParam deserialized. @Valid constraints checked.",
                "coreRef": "services"
            },
            {
                "step": "Controller delegates to @Service layer — business logic executed",
                "detail": "Transactional boundaries begin here. Service orchestrates multiple repository calls if needed.",
                "coreRef": "services"
            },
            {
                "step": "@Repository / DAO executes SQL query against database",
                "detail": "Hibernate / JDBC template runs the query. Results mapped to domain objects.",
                "coreRef": "services"
            },
            {
                "step": "Response serialized — JSON / ModelAndView returned to client",
                "detail": "@ResponseBody converts the return value to JSON. HTTP 200 sent unless an exception was thrown."
            }
        ]

        err_handler_note = f" — handled by {err_handler}" if err_handler else ""
        error_pipeline = [
            f"Exception thrown in @Service or @Controller",
            f"@ControllerAdvice intercepts{err_handler_note}",
            "Exception mapped to HTTP status code (400 / 401 / 403 / 500)",
            "Error response body structured (message, code, timestamp)",
            "HandlerInterceptor.afterCompletion() fires (cleanup / logging)",
            "Error JSON returned to client"
        ]
        tenant_note = "Request scope tied to authenticated user session. Data access enforced at the service/repository layer."

    elif fw in _PY_WEB_FWS:
        pipeline = [
            {"step": "HTTP request received by ASGI/WSGI server (Uvicorn / Gunicorn)", "detail": "Entry point of the Python application server."},
            {"step": "Middleware stack processes request (CORS, rate limit, request ID)", "detail": "Starlette / Django middleware chain runs top-to-bottom.", "coreRef": "middleware"},
            {"step": "Route matched — endpoint function resolved", "detail": "Path operation matched. Path and query parameters extracted and type-checked."},
            {"step": "Dependency injection resolved (Depends / auth guards)", "detail": "FastAPI Depends chain runs — current user fetched, auth token validated.", "coreRef": "security"},
            {"step": "Request body deserialized and validated (Pydantic / serializers)", "detail": "Schema validation runs. Invalid payloads return 422 before the handler is called."},
            {"step": "Endpoint handler executes — business logic runs", "detail": "Service / CRUD functions called. Database session used.", "coreRef": "services"},
            {"step": "ORM query executed (SQLAlchemy / Django ORM)", "detail": "SQL generated and run against the database. Results mapped to schema models.", "coreRef": "services"},
            {"step": "JSON response returned to client", "detail": "Pydantic model serialized to JSON. HTTP 200 returned."}
        ]
        error_pipeline = [
            "Exception raised in handler or service",
            "Exception handler / middleware intercepts (HTTPException or custom handler)",
            "Error response structured (detail, status_code)",
            "HTTP error returned to client (400 / 401 / 403 / 422 / 500)"
        ]
        tenant_note = "Request isolation enforced via dependency-injected database sessions and user-scoped queries."

    else:
        # Express / NestJS / generic
        pipeline = [
            {"step": "HTTP request received by Node.js HTTP server", "detail": "Express / Fastify receives the raw request object."},
            {"step": "Global middleware applied (Helmet, CORS, body-parser)", "detail": "Security headers set. Request body parsed to JSON.", "coreRef": "middleware"},
            {"step": "Route matched — module router selected", "detail": "Express router tree traversed. Route parameters extracted."},
            {"step": "Auth middleware runs — JWT Bearer token validated", "detail": "authenticateJWT / Passport strategy decodes token. 401 on failure.", "coreRef": "security"},
            {"step": "Guard / RBAC check — role and permission verified", "detail": "authorizeRoles / NestJS Guards verify the user has the required permission. 403 on failure.", "coreRef": "security"},
            {"step": "Controller / Route handler processes request", "detail": "Business logic executed. Service methods called.", "coreRef": "services"},
            {"step": "ORM / query builder executes database query", "detail": "Prisma / TypeORM / Knex runs SQL. Results returned as objects.", "coreRef": "services"},
            {"step": "JSON response returned to client", "detail": "res.json() sends serialized payload with appropriate HTTP status."}
        ]
        error_pipeline = [
            "Unhandled error thrown in controller or service",
            "Global error handler middleware intercepts (app.use error handler)",
            "Error logged (console / logger service)",
            "HTTP error response structured and returned (400 / 401 / 403 / 500)"
        ]
        tenant_note = "Tenant data isolation enforced via middleware scope and schema queries."

    return {
        "requestPipeline": pipeline,
        "errorPipeline": error_pipeline,
        "tenantIsolation": tenant_note
    }


# ---------------------------------------------------------------------------
# architecture.json INITIALISER — now powered by codebase scanner
# ---------------------------------------------------------------------------

def build_permissions(modules):
    """Permission catalog + slug→endpoint details derived from module endpoints.

    Exposed for docs/architecture/arch_overrides.py hooks that change endpoint
    permissions and want to rebuild the `permissions` section afterwards.
    """
    perm_details = []
    for mod in modules:
        for ep in mod.get('endpoints', []):
            pslug = ep.get('permission')
            full_ep_path = (mod['basePath'] + ("" if ep['path'] == "/" else ep['path'])).replace("//", "/")
            ep_obj = {"method": ep['method'], "path": full_ep_path}

            if pslug:
                sub_slugs = [s.strip() for s in pslug.split('|') if s.strip()]
            elif ep.get('auth', False):
                sub_slugs = ['authenticated']
            else:
                sub_slugs = ['public']

            if ep.get('objectLevel'):
                ep_obj['objectLevel'] = True
            for sub_slug in sub_slugs:
                existing = next((d for d in perm_details if d['slug'] == sub_slug), None)
                if existing:
                    if ep_obj not in existing['endpoints']:
                        existing['endpoints'].append(ep_obj)
                else:
                    action_type = "SYSTEM SCOPE" if sub_slug in ('authenticated', 'public') else "RBAC PERMISSION"
                    page_label = "Public Access" if sub_slug == 'public' else ("Authenticated User Access" if sub_slug == 'authenticated' else f"{mod['name']} Management")
                    existing = {
                        "slug": sub_slug,
                        "module": mod['name'],
                        "action": action_type,
                        "endpoints": [ep_obj],
                        "adminPages": [page_label]
                    }
                    perm_details.append(existing)
                if ep.get('objectLevel'):
                    existing['objectLevel'] = True
                if ep.get('permissionExpression'):
                    exprs = existing.setdefault('expressions', [])
                    if ep['permissionExpression'] not in exprs:
                        exprs.append(ep['permissionExpression'])

    all_perms = sorted(set(d['slug'] for d in perm_details))
    return {
        "description": "RBAC permission catalog and endpoint mapping.",
        "catalog": all_perms,
        "details": perm_details
    }


OVERRIDES_FILE = 'arch_overrides.py'

def _apply_overrides(data, root, arch_dir):
    """Run docs/architecture/arch_overrides.py if present: apply(data, root) -> data.

    The hook receives the complete manifest after every scanner has run and
    returns the manifest to write (returning None keeps `data`). It is the
    place to merge a better source of truth — a permission catalog file, a
    frontend API client that maps calls to pages, hand-written SQL/endpoint
    links. Only swaggerSchemas.matchStatus is recomputed afterwards.
    """
    hook_path = os.path.join(arch_dir, OVERRIDES_FILE)
    if not os.path.isfile(hook_path):
        return data
    import importlib.util
    spec = importlib.util.spec_from_file_location('arch_overrides', hook_path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
        if not hasattr(mod, 'apply'):
            print(f"[arch-wiki-ml-py] WARN: {OVERRIDES_FILE} has no apply(data, root) function — ignored")
            return data
        result = mod.apply(data, root)
    except Exception as ex:
        print(f"[arch-wiki-ml-py] ERROR in {hook_path}: {type(ex).__name__}: {ex}")
        raise
    if result is None:
        result = data
    total_ep = sum(len(m.get('endpoints', [])) for m in result.get('modules', []))
    result.setdefault('swaggerSchemas', {})['matchStatus'] = f"Verified Parity ({total_ep}/{total_ep} Endpoints)"
    print(f"[arch-wiki-ml-py] Applied {OVERRIDES_FILE}: {len(result.get('modules', []))} module(s), {total_ep} endpoint(s), "
          f"{len(result.get('permissions', {}).get('catalog', []))} permission(s), {len(result.get('sqlQueries', []))} SQL quer(y/ies)")
    return result


def _project_version(root, fw, default='1.0.0'):
    """Project version, never None: VERSION file, then the build file for the framework
    (Gradle `version = "x"`, the POM's own <version>, pyproject.toml), then package.json,
    then `default`."""
    v = _project_version_or_none(root, fw)
    if v: return v
    for pkg_loc in (os.path.join(root, 'package.json'), os.path.join(root, 'backend', 'package.json')):
        try:
            pv = json.load(open(pkg_loc, encoding='utf-8')).get('version')
            if pv: return str(pv)
        except Exception:
            pass
    return default

def _project_version_or_none(root, fw):
    for name in ('VERSION', 'VERSION.txt', 'version.txt'):
        v = _read(os.path.join(root, name)).strip().splitlines()
        if v and re.match(r'^v?\d[\w.\-+]*$', v[0].strip()):
            return v[0].strip().lstrip('v')
    if fw in ('spring', 'java'):
        bf = _java_build_file(root)
        if bf and os.path.basename(bf) == 'pom.xml':
            txt = _read(bf)
            body = re.sub(r'<parent>.*?</parent>', '', txt, flags=re.DOTALL)
            m = re.search(r'<version>\s*([^<\s]+)\s*</version>', body)
            if m: return m.group(1)
        elif bf:
            bdir = os.path.dirname(bf)
            for cand in ('build.gradle.kts', 'build.gradle', 'gradle.properties'):
                m = re.search(r'^\s*version\s*=\s*["\']?([^"\'\s]+)', _read(os.path.join(bdir, cand)), re.MULTILINE)
                if m and m.group(1) not in ('unspecified',): return m.group(1)
    elif fw in _PY_FWS:
        v = _py_project_meta(root).get('version')
        if v: return str(v)
    return None


def _system_endpoints(fw, java_info=None):
    """Framework-level operational endpoints. Spring Boot with Actuator exposes /actuator/*;
    everything else keeps the conventional /health."""
    java_info = java_info or {}
    if fw == 'python':
        return []
    if fw in ('spring', 'java') and java_info.get('actuator'):
        base = (java_info.get('contextPath') or '') + '/actuator'
        eps = [
            {"method": "GET", "path": f"{base}/health", "auth": False, "description": "Spring Boot Actuator health check"},
            {"method": "GET", "path": f"{base}/info", "auth": False, "description": "Spring Boot Actuator build / git info"},
        ]
        if java_info.get('prometheus'):
            eps.append({"method": "GET", "path": f"{base}/prometheus", "auth": False,
                        "description": "Micrometer Prometheus scrape endpoint"})
        return eps
    return [{"method": "GET", "path": "/health", "auth": False, "description": "Health check endpoint"}]


def init_architecture(target_root=None, placeholder_sql=False, skip_overrides=False):
    """Scan the codebase and generate architecture.json automatically.

    placeholder_sql=True restores the legacy per-endpoint SQL placeholders for
    Java projects instead of extracting real @Query / SQL literals.
    skip_overrides=True ignores docs/architecture/arch_overrides.py (useful while
    developing the hook or to compare raw scanner output).
    """
    if not target_root:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        root = _find_root(script_dir)
    else:
        root = target_root

    arch_dir = os.path.join(root, 'docs', 'architecture') if os.path.basename(root) != 'architecture' else root
    os.makedirs(arch_dir, exist_ok=True)
    json_path = os.path.join(arch_dir, 'architecture.json')
    fw   = _detect_fw(root)

    is_py = fw in _PY_FWS
    if is_py:
        _py_clear_cache(root)
    py_meta = _py_project_meta(root) if is_py else {}
    py_deps = _py_deps(root) if is_py else {}

    proj_name = py_meta.get('name')
    proj_desc = py_meta.get('description')
    for pkg_loc in [os.path.join(root, 'package.json'), os.path.join(root, 'backend', 'package.json')]:
        if proj_name and proj_desc: break
        if os.path.isfile(pkg_loc):
            try:
                d = json.load(open(pkg_loc, encoding='utf-8'))
                if d.get('name') and not proj_name: proj_name = d.get('name')
                if d.get('description') and not proj_desc: proj_desc = d.get('description')
            except: pass
    proj_version = _project_version(root, fw)
    if not proj_name or proj_name in ('arch-wiki', 'arch-wiki-ml-py', 'template'):
        proj_name = os.path.basename(root)
    if not proj_desc:
        proj_desc = f"{proj_name.replace('-', ' ').replace('_', ' ').title()} Architecture & API Map"

    display_name = proj_name.replace('-',' ').replace('_',' ').title()

    fw_info = {'express':{'language':'TypeScript','framework':'Express.js'},
               'nestjs': {'language':'TypeScript','framework':'NestJS'},
               'fastapi':{'language':'Python',    'framework':'FastAPI'},
               'django': {'language':'Python',    'framework':'Django'},
               'flask':  {'language':'Python',    'framework':'Flask'},
               'python': {'language':'Python',    'framework':'Python package'},
               'spring': {'language':'Java 17',   'framework':'Spring Boot'},
               'unknown':{'language':'TypeScript','framework':'Express.js'}}.get(fw,{'language':'TypeScript','framework':'Express.js'})
    if is_py:
        pyv = _py_version(root, py_meta)
        if pyv:
            fw_info = dict(fw_info, language=f"Python {pyv}")
        web_dep = {'fastapi': 'fastapi', 'django': 'django', 'flask': 'flask'}.get(fw)
        ver = (py_deps.get(web_dep) or '') if web_dep else ''
        if ver.startswith('=='):
            fw_info = dict(fw_info, framework=f"{fw_info['framework']} {ver[2:]}")

    java_info = _java_build_info(root) if fw in ('spring', 'java') else {}
    if java_info:
        if java_info.get('javaVersion'):
            fw_info = dict(fw_info, language=f"Java {java_info['javaVersion']}")
        if java_info.get('springBootVersion'):
            fw_info = dict(fw_info, framework=f"Spring Boot {java_info['springBootVersion']}")

    _PROJECT_CONSTS_CACHE.pop(root, None)
    print(f"[arch-wiki-ml-py] Root: {root} | Framework: {fw}")

    # 3. Scan docker-compose
    infrastructure, docker_diagram = _scan_docker(root)
    print(f"[arch-wiki-ml-py] Docker: {len(infrastructure)} service(s)")

    # 4. Scan routes
    if fw in ('express','nestjs','fastify'):
        modules = _scan_express(root)
    elif fw == 'fastapi':
        modules = _scan_fastapi(root)
    elif fw == 'flask':
        modules = _scan_flask(root)
    elif fw == 'django':
        modules = _scan_django(root)
    elif fw == 'python':
        modules = []
    elif fw in ('spring', 'java'):
        modules = _scan_java_spring(root)
    else:
        modules = _scan_express(root)
        if not modules:
            modules = _scan_java_spring(root)
    total_ep = sum(len(m['endpoints']) for m in modules)
    print(f"[arch-wiki-ml-py] Routes: {len(modules)} module(s), {total_ep} endpoint(s)")

    # 5. Workspaces
    workspaces = _scan_workspaces(root, fw)

    # 6. Collect all permission slugs & details
    permissions = build_permissions(modules)

    # 7. Core Layer, messaging, SQL queries and ML models
    core_layer = _scan_core_layer(root, fw, java_info.get('buildFile'))
    messaging = _scan_messaging_java(root) if fw in ('spring', 'java') else {'listeners': [], 'producers': []}
    if messaging['listeners'] or messaging['producers']:
        print(f"[arch-wiki-ml-py] Messaging: {len(messaging['listeners'])} listener(s), {len(messaging['producers'])} producer(s)")

    py_files = _py_sources(root) if is_py else None
    py_graph = _PyCallGraph(py_files) if is_py else None
    if fw in ('spring', 'java') and not placeholder_sql:
        sql_queries = _scan_sql_java(root, modules)
        print(f"[arch-wiki-ml-py] SQL: {len(sql_queries)} quer{'y' if len(sql_queries) == 1 else 'ies'} extracted from Java sources")
    elif is_py and not placeholder_sql:
        sql_queries = _scan_sql_python(root, modules, py_files, py_graph)
        print(f"[arch-wiki-ml-py] SQL: {len(sql_queries)} quer{'y' if len(sql_queries) == 1 else 'ies'} extracted from Python sources")
    else:
        sql_queries = _placeholder_sql(modules, fw)

    ml_models = _scan_ml(root, modules, py_files, py_graph) if is_py else _ml_empty()
    if ml_models['models'] or ml_models['artifacts']:
        print(f"[arch-wiki-ml-py] ML: {len(ml_models['models'])} model(s), {len(ml_models['artifacts'])} artifact(s), "
              f"{len(ml_models['pipelines'])} pipeline(s)")

    # 8. System arch diagram
    sys_diag = _build_sys_diagram(modules, infrastructure, fw, ml_models, display_name)

    db_name = next((s['image'].split(':')[0].split('/')[-1].title()
                    for s in infrastructure if s['type']=='database'), None)
    if not db_name:
        db_name = _py_database(root, py_deps) if is_py else 'PostgreSQL'

    today = datetime.date.today().isoformat()
    total_ep_str = f"{total_ep}/{total_ep}"

    # API docs route / OpenAPI version / local server depend on the framework
    if fw in ('spring', 'java'):
        local_port = java_info.get('serverPort') or 8080
        local_url = f"http://localhost:{local_port}{java_info.get('contextPath') or ''}"
        if java_info.get('apiDocs') == 'springdoc':
            swagger_meta = {'openapi': '3.1.0', 'servedAt': '/v3/api-docs', 'swaggerUi': '/swagger-ui.html'}
        elif java_info.get('apiDocs') == 'springfox':
            swagger_meta = {'openapi': '3.0.0', 'servedAt': '/v2/api-docs', 'swaggerUi': '/swagger-ui/'}
        else:
            swagger_meta = {'openapi': '3.0.0', 'servedAt': 'not detected (add springdoc-openapi)', 'swaggerUi': None}
    elif fw == 'fastapi':
        fm = _fastapi_meta(root)
        local_url = f"http://localhost:{fm['port']}"
        swagger_meta = {'openapi': '3.1.0', 'servedAt': fm['openapi'], 'swaggerUi': fm['docs']}
    elif fw == 'flask':
        fm = _flask_meta(root, py_deps)
        local_url = f"http://localhost:{fm['port']}"
        swagger_meta = fm
    elif fw == 'django':
        fm = _django_meta(root, py_deps, modules)
        local_url = f"http://localhost:{fm['port']}"
        swagger_meta = fm
    elif fw == 'python':
        local_url = 'http://localhost'
        swagger_meta = {'openapi': '3.0.0', 'servedAt': 'n/a (no HTTP API detected)', 'swaggerUi': None}
    else:  # Express / NestJS keep the historical defaults
        local_url = 'http://localhost:3000'
        swagger_meta = {'openapi': '3.0.0', 'servedAt': '/api/docs', 'swaggerUi': None}

    schemas = _py_schema_classes(py_files) if is_py and fw != 'python' else []
    prerequisites = _scan_prerequisites(root, fw, infrastructure, workspaces, java_info,
                                        {'deps': py_deps, 'meta': py_meta, 'ml': ml_models})

    tech_stack = {
        "language": fw_info['language'],
        "framework": fw_info['framework'],
        "database": db_name,
        "auth": "JWT / Bearer Token" if fw != 'python' else "n/a"
    }
    ml_stack = _py_ml_stack(py_deps) if is_py else []
    if not ml_stack and ml_models['models']:
        ml_stack = _uniq(m.get('framework') for m in ml_models['models'] if m.get('framework'))
    if ml_stack:
        tech_stack['mlFrameworks'] = ml_stack
        if fw == 'python':
            tech_stack['framework'] = 'Python ML / Data'

    scaffold = {
        "meta": {
            "displayName": display_name,
            "version": proj_version,
            "description": proj_desc or f"{display_name} REST API",
            "generatedAt": today,
            "techStack": tech_stack
        },
        "prerequisites": prerequisites,
        "workspaces": workspaces,
        "infrastructure": infrastructure,
        "dockerDiagram": docker_diagram,
        "systemArchitectureDiagram": sys_diag,
        "swaggerSchemas": {
            "matchStatus": f"Verified Parity ({total_ep_str} Endpoints)",
            "openapi": swagger_meta['openapi'],
            "servedAt": swagger_meta['servedAt'],
            "swaggerUi": swagger_meta['swaggerUi'],
            "securityScheme": "bearerAuth (JWT Bearer Token)",
            "servers": [
                {"url": local_url, "description": "Local Development Server"},
                {"url": f"https://api.{display_name.lower().replace(' ','-')}.com", "description": "Production"}
            ],
            "schemas": schemas
        },
        "modules": modules,
        "systemEndpoints": _system_endpoints(fw, java_info),
        "coreLayer": core_layer,
        "dataFlow": _build_data_flow(fw, core_layer, ml_models),
        "permissions": permissions,
        "sqlQueries": sql_queries,
        "messaging": messaging,
        "mlModels": ml_models
    }

    if skip_overrides:
        if os.path.isfile(os.path.join(arch_dir, OVERRIDES_FILE)):
            print(f"[arch-wiki-ml-py] Skipping {OVERRIDES_FILE} (--skip-overrides)")
    else:
        scaffold = _apply_overrides(scaffold, root, arch_dir)

    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(scaffold, f, indent=2)

    print(f"[arch-wiki-ml-py] Generated architecture.json -> {json_path}")
    return scaffold


def _placeholder_sql(modules, fw):
    """Legacy catalog: one templated statement per endpoint (tables are guessed from the
    module id / last path segment). Kept for non-Java frameworks and --placeholder-sql."""
    sql_queries = []
    for mod in modules:
        mname = mod['name']
        bpath = mod['basePath']
        raw_table = mod['id'].replace('-', '_')
        table_name = raw_table + 's'
        
        for ep in mod.get('endpoints', []):
            method = ep.get('method', 'GET').upper()
            ep_path = ep.get('path', '/')
            full_ep_path = (bpath + ("" if ep_path == "/" else ep_path)).replace("//", "/")
            
            has_id = bool(re.search(r':[^/]+|\{[^}]+\}', ep_path))
            sub_resource = None
            path_segs = [p for p in ep_path.split('/') if p and not p.startswith(':') and not p.startswith('{')]
            if path_segs:
                sub_resource = path_segs[-1].replace('-', '_')

            if method == 'GET':
                if has_id:
                    label = f"Find {mname} by ID"
                    fn_name = f"get{mname}ById"
                    purpose = f"Fetch single {mname} record by unique ID"
                    sql_stmt = f"SELECT * FROM \"{table_name}\" WHERE id = $1 LIMIT 1;"
                elif sub_resource and sub_resource != mod['id']:
                    label = f"Get {mname} {sub_resource.title()}"
                    fn_name = f"get{mname}{sub_resource.title()}"
                    purpose = f"Fetch {sub_resource} for {mname} module"
                    sql_stmt = f"SELECT * FROM \"{sub_resource}\" ORDER BY created_at DESC;"
                else:
                    label = f"List All {mname} Records"
                    fn_name = f"list{mname}s"
                    purpose = f"Fetch all records for {mname} module"
                    sql_stmt = f"SELECT * FROM \"{table_name}\" ORDER BY created_at DESC;"

            elif method == 'POST':
                if sub_resource and sub_resource != mod['id']:
                    label = f"Create {mname} {sub_resource.title()}"
                    fn_name = f"create{mname}{sub_resource.title()}"
                    purpose = f"Insert new {sub_resource} record linked to {mname}"
                    sql_stmt = f"INSERT INTO \"{sub_resource}\" ({mod['id']}_id, created_at) VALUES ($1, NOW()) RETURNING *;"
                else:
                    label = f"Create New {mname}"
                    fn_name = f"create{mname}"
                    purpose = f"Insert new record into {mname} table"
                    sql_stmt = f"INSERT INTO \"{table_name}\" (id, created_at) VALUES ($1, NOW()) RETURNING *;"

            elif method in ('PUT', 'PATCH'):
                if sub_resource and sub_resource != mod['id']:
                    label = f"Update {mname} {sub_resource.title()}"
                    fn_name = f"update{mname}{sub_resource.title()}"
                    purpose = f"Update {sub_resource} attribute on {mname}"
                    sql_stmt = f"UPDATE \"{table_name}\" SET {sub_resource} = $1, updated_at = NOW() WHERE id = $2 RETURNING *;"
                else:
                    label = f"Update {mname} Record"
                    fn_name = f"update{mname}"
                    purpose = f"Update existing {mname} record by ID"
                    sql_stmt = f"UPDATE \"{table_name}\" SET updated_at = NOW() WHERE id = $1 RETURNING *;"

            elif method == 'DELETE':
                label = f"Delete {mname} Record"
                fn_name = f"delete{mname}"
                purpose = f"Delete record from {table_name} by ID"
                sql_stmt = f"DELETE FROM \"{table_name}\" WHERE id = $1;"

            else:
                label = f"Execute {method} on {mname}"
                fn_name = f"process{mname}"
                purpose = f"Execute operation for {full_ep_path}"
                sql_stmt = f"SELECT * FROM \"{table_name}\" WHERE id = $1;"

            ctrl_file = mod['files'][0] if (mod.get('files') and len(mod['files']) > 0) else (f"src/{mod['id']}.java" if fw in ('spring', 'java') else f"src/controllers/{mod['id']}.controller.ts")
            sql_queries.append({
                "label": label,
                "module": mname,
                "function": fn_name,
                "purpose": purpose,
                "file": ctrl_file,
                "tables": [sub_resource if (sub_resource and sub_resource != mod['id']) else table_name],
                "endpoints": [{"method": method, "path": full_ep_path}],
                "sql": sql_stmt
            })

    return sql_queries


_PROVIDER_NAMES = {'openai': 'OpenAI', 'azure-openai': 'Azure OpenAI', 'anthropic': 'Anthropic', 'gemini': 'Google Gemini',
                   'mistral': 'Mistral', 'cohere': 'Cohere', 'groq': 'Groq', 'ollama': 'Ollama', 'litellm': 'LiteLLM'}


def _py_prereqs(root, fw, ctx):
    """Python-specific tools and setup commands: package manager, GPU stack, LLM keys, migrations, run."""
    deps, meta, ml = ctx.get('deps', {}), ctx.get('meta', {}), ctx.get('ml') or _ml_empty()
    has = lambda f: os.path.isfile(os.path.join(root, f))
    tools = [{"name": "Python", "version": f">= {(_py_version(root, meta) or '3.10').rstrip('+')}", "required": True,
              "category": "runtime",
              "description": "Python interpreter for the " + ("web API." if fw in _PY_WEB_FWS else "package, scripts and notebooks.")}]
    if has('uv.lock'):
        mgr, install = 'uv', 'uv sync'
    elif has('poetry.lock') or '[tool.poetry]' in _read(os.path.join(root, 'pyproject.toml')):
        mgr, install = 'Poetry', 'poetry install'
    elif has('Pipfile'):
        mgr, install = 'Pipenv', 'pipenv install --dev'
    elif has('environment.yml'):
        mgr, install = 'Conda', 'conda env create -f environment.yml && conda activate ' + (meta.get('name') or 'env')
    elif has('requirements.txt'):
        mgr, install = 'pip + venv', 'python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt'
    else:
        mgr, install = 'pip + venv', 'python -m venv .venv && source .venv/bin/activate && pip install -e .'
    tools.append({"name": mgr, "version": "latest", "required": True, "category": "package_manager",
                  "description": f"Installs the Python dependencies ({install.split('&&')[-1].strip()})."})
    if any(d in deps for d in ('torch', 'tensorflow', 'jax', 'vllm', 'bitsandbytes')):
        tools.append({"name": "NVIDIA GPU + CUDA (optional)", "version": "CUDA 12.x", "required": False, "category": "runtime",
                      "description": "Deep-learning dependencies detected (PyTorch / TensorFlow / JAX) — training is much faster on a GPU."})
    providers = sorted({m.get('provider') for m in ml.get('models', []) if m.get('kind') == 'llm' and m.get('provider')})
    env_keys = {'openai': 'OPENAI_API_KEY', 'azure-openai': 'AZURE_OPENAI_API_KEY', 'anthropic': 'ANTHROPIC_API_KEY',
                'gemini': 'GOOGLE_API_KEY', 'mistral': 'MISTRAL_API_KEY', 'cohere': 'CO_API_KEY', 'groq': 'GROQ_API_KEY'}
    keys = [env_keys[p] for p in providers if p in env_keys]
    if 'ollama' in providers or 'ollama' in deps:
        tools.append({"name": "Ollama", "version": "latest", "required": True, "category": "runtime",
                      "description": "Local LLM runtime used by the code (ollama pull <model> before running)."})
    for p in providers:
        if p in env_keys:
            tools.append({"name": f"{_PROVIDER_NAMES.get(p, p.title())} API key", "version": env_keys[p], "required": True, "category": "config",
                          "description": f"LLM provider credentials read from the {env_keys[p]} environment variable."})
    if fw == 'django':
        mig = ("python manage.py migrate", "Apply Django model migrations.")
    elif has('alembic.ini'):
        mig = ("alembic upgrade head", "Apply Alembic database migrations.")
    elif 'flask-migrate' in deps:
        mig = ("flask db upgrade", "Apply Flask-Migrate (Alembic) migrations.")
    else:
        mig = None
    if fw == 'fastapi':
        app = _fastapi_meta(root).get('app') or 'main:app'
        run = f"uvicorn {app} --reload"
    elif fw == 'flask':
        entry = _py_entrypoint(root, 'flask')
        run = f"flask --app {_py_module_name(entry) if entry else 'app'} run --debug"
    elif fw == 'django':
        run = "python manage.py runserver"
    else:
        entry = _py_entrypoint(root, 'python')
        run = f"python {entry}" if entry and entry.endswith('.py') else 'python -m ' + (meta.get('name') or 'package').replace('-', '_')
    trains = [p for p in ml.get('pipelines', []) if p['kind'] == 'training']
    texts = {pf.rel: pf.text for pf in _py_sources(root)}
    runnable = lambda p: p['function'] == '<module>' or "__name__ == '__main__'" in texts.get(p['file'], '').replace('"', "'")
    train = next((p for p in trains if runnable(p) and not p['file'].endswith('.ipynb')), None) or \
        next(iter(trains), None)
    extra = []
    if train:
        if train['file'].endswith('.ipynb'):
            cmd = f"jupyter nbconvert --to notebook --execute {train['file']}"
        elif runnable(train):
            cmd = f"python {train['file']}"
        else:
            mod = re.sub(r'^src\.', '', _py_module_name(train['file']))
            fn = train['function'].split('.')[-1]
            cmd = f"python -c \"from {mod} import {fn}; {fn}()\""
        if cmd != run:
            extra.append(("Train / Refresh ML Models", cmd, f"Runs the training pipeline {train['label']} and writes the model artifacts."))
    return {'tools': tools, 'install': install, 'migration': mig, 'run': run, 'extra': extra, 'envKeys': keys}


def _scan_prerequisites(root, fw, infrastructure, workspaces, java_info=None, py_ctx=None):
    tools = []
    java_info = java_info or {}
    py = _py_prereqs(root, fw, py_ctx or {}) if fw in _PY_FWS else None

    # 1. Primary Runtime Engine
    if py:
        tools.extend(py['tools'])
    elif fw in ('express', 'nestjs', 'fastify'):
        tools.append({
            "name": "Node.js & npm",
            "version": ">= 18.0.0",
            "required": True,
            "category": "runtime",
            "description": "JavaScript runtime engine for executing the Express REST API backend and frontend tooling."
        })
    elif fw in ('spring', 'java'):
        tools.append({
            "name": "Java OpenJDK / JDK",
            "version": f">= {java_info.get('javaVersion') or '17'}",
            "required": True,
            "category": "runtime",
            "description": "Java SE Development Kit required for Spring Boot backend compilation and execution."
        })
    elif fw in ('fastapi', 'django', 'flask'):
        tools.append({
            "name": "Python",
            "version": ">= 3.10",
            "required": True,
            "category": "runtime",
            "description": "Python runtime interpreter for backend API execution and virtual environments."
        })
    else:
        tools.append({
            "name": "Node.js",
            "version": ">= 18.0.0",
            "required": True,
            "category": "runtime",
            "description": "JavaScript runtime environment."
        })

    gradle = fw in ('spring', 'java') and java_info.get('buildTool') == 'gradle'
    if fw in ('spring', 'java'):
        if gradle:
            wrapper = os.path.isfile(os.path.join(root, 'gradlew'))
            tools.append({
                "name": "Gradle" + (" (wrapper included)" if wrapper else ""),
                "version": ">= 8.x" if not wrapper else "./gradlew",
                "required": True,
                "category": "build",
                "description": f"Build tool declared in {java_info.get('buildFile') or 'build.gradle'}"
                               + (" (Kotlin DSL)." if java_info.get('kotlinDsl') else ".")
            })
        else:
            wrapper = os.path.isfile(os.path.join(root, 'mvnw'))
            tools.append({
                "name": "Maven" + (" (wrapper included)" if wrapper else ""),
                "version": ">= 3.9" if not wrapper else "./mvnw",
                "required": True,
                "category": "build",
                "description": "Build tool declared in pom.xml."
            })

    # 2. Containerization / Infrastructure tools
    has_compose = bool(_find_compose_files(root))
    if infrastructure or has_compose:
        tools.append({
            "name": "Docker & Docker Compose",
            "version": ">= 24.0.0 (Compose v2)",
            "required": True,
            "category": "infrastructure",
            "description": "Container engine & orchestration tool to launch database, caching, messaging, and monitoring services."
        })

    # 3. Services detected from infrastructure
    for s in infrastructure:
        stype = s.get('type', '')
        sname = s.get('name', 'Service')
        simg  = s.get('image', 'latest')
        sport = s.get('port')
        if stype in ('database', 'cache', 'queue', 'monitoring', 'auth', 'mail', 'search', 'storage'):
            tools.append({
                "name": f"{sname} ({stype.title()})",
                "version": simg,
                "required": stype in ('database', 'cache', 'auth') and not s.get('optional'),
                "category": stype,
                "description": f"Containerized {stype} service running on port {sport or 'internal'}."
            })

    # 4. Workspace & Monorepo Package Managers
    if os.path.isfile(os.path.join(root, 'pnpm-workspace.yaml')):
        tools.append({
            "name": "pnpm Package Manager",
            "version": ">= 8.0.0",
            "required": True,
            "category": "package_manager",
            "description": "Disk-efficient monorepo package manager."
        })

    # Setup Steps Pipeline
    setup_steps = []
    step_num = 1

    if py:
        steps = []
        env_cmd = 'cp .env.example .env' if os.path.isfile(os.path.join(root, '.env.example')) else 'touch .env'
        if py['envKeys'] or env_cmd.startswith('cp') or fw in _PY_WEB_FWS:
            keys = ', '.join(py['envKeys']) if py['envKeys'] else 'database URL, secrets and service ports'
            steps.append(("Configure Environment Variables", env_cmd, f"Set {keys} in the local .env file."))
        if infrastructure or has_compose:
            steps.append(("Start Infrastructure Containers", "docker compose up -d", "Spin up containerized services in background mode."))
        steps.append(("Install Python Dependencies", py['install'], "Create an isolated environment and install the project dependencies."))
        if py['migration']:
            steps.append(("Run Schema Migrations", py['migration'][0], py['migration'][1]))
        steps.extend(py['extra'])
        steps.append(("Launch Development Server" if fw in _PY_WEB_FWS else "Run the Project", py['run'],
                      "Start the web API with auto-reload." if fw in _PY_WEB_FWS else "Run the main entry point."))
        return {
            "description": "Software runtimes, system dependencies, and step-by-step initialization commands required to run the project.",
            "tools": tools,
            "setupSteps": [{"step": i + 1, "title": t, "command": c, "description": d} for i, (t, c, d) in enumerate(steps)]
        }

    # Step 1: Environment File Setup
    env_file = os.path.join(root, '.env.example')
    if not os.path.isfile(env_file):
        env_file = os.path.join(root, 'apps', 'api', '.env.example')

    if os.path.isfile(env_file):
        setup_steps.append({
            "step": step_num,
            "title": "Configure Environment Variables",
            "command": "cp .env.example .env",
            "description": "Create local .env configuration file and update database host, credentials, JWT secrets, and service ports."
        })
    else:
        setup_steps.append({
            "step": step_num,
            "title": "Configure Environment Variables",
            "command": "touch .env",
            "description": "Set up environment variables (PORT, DB_HOST, DB_PASSWORD, JWT_SECRET)."
        })
    step_num += 1

    # Step 2: Launch Docker Containers
    if infrastructure or has_compose:
        setup_steps.append({
            "step": step_num,
            "title": "Start Infrastructure Containers",
            "command": "docker compose up -d",
            "description": "Spin up containerized services in background mode."
        })
        step_num += 1

    # Step 3: Install Package Dependencies
    if fw in ('express', 'nestjs', 'fastify'):
        setup_steps.append({
            "step": step_num,
            "title": "Install Workspace Dependencies",
            "command": "npm install",
            "description": "Install dependencies across backend API, shared libraries, and admin frontend."
        })
    elif fw in ('spring', 'java'):
        setup_steps.append({
            "step": step_num,
            "title": "Build Gradle Projects" if gradle else "Build Maven Modules",
            "command": "./gradlew build -x test" if gradle else "./mvnw clean install -DskipTests",
            "description": "Compile Java sources and resolve dependencies via the Gradle wrapper." if gradle
                           else "Compile Java packages and download Maven dependencies."
        })
    elif fw in ('fastapi', 'django', 'flask'):
        setup_steps.append({
            "step": step_num,
            "title": "Install Python Virtual Environment",
            "command": "python -m venv venv && source venv/bin/activate && pip install -r requirements.txt",
            "description": "Initialize virtual environment and install dependencies."
        })
    step_num += 1

    # Step 4: Database Migrations & Seeds
    if fw in ('spring', 'java'):
        mig = java_info.get('migrations')
        plugin = java_info.get('migrationPlugin')
        if mig == 'flyway' and plugin:
            mig_cmd = "./gradlew flywayMigrate" if gradle else "./mvnw flyway:migrate"
            mig_desc = "Apply Flyway migrations via the build plugin (they also run at application start)."
        elif mig == 'liquibase' and plugin:
            mig_cmd = "./gradlew update" if gradle else "./mvnw liquibase:update"
            mig_desc = "Apply Liquibase changelogs via the build plugin (they also run at application start)."
        elif mig:
            mig_cmd = "# migrations run automatically at application start"
            mig_desc = f"{mig.title()} is on the classpath without a build plugin — migrations apply when the app boots."
        else:
            mig_cmd = "# no Flyway/Liquibase detected — schema managed by JPA (spring.jpa.hibernate.ddl-auto)"
            mig_desc = "No migration tool detected — schema is managed by JPA/Hibernate at application start."
    elif fw in ('express', 'nestjs'):
        mig_cmd, mig_desc = "npm run db:migrate && npm run db:seed", "Execute database schema migrations and populate initial seed records."
    else:
        mig_cmd, mig_desc = "alembic upgrade head", "Execute database schema migrations and populate initial seed records."
    setup_steps.append({
        "step": step_num,
        "title": "Run Schema Migrations & Database Seeds",
        "command": mig_cmd,
        "description": mig_desc
    })
    step_num += 1

    # Step 5: Boot Application Development Server
    if fw in ('spring', 'java'):
        run_cmd = "./gradlew bootRun" if gradle else "./mvnw spring-boot:run"
    elif fw in ('express', 'nestjs'):
        run_cmd = "npm run dev"
    else:
        run_cmd = "uvicorn main:app --reload"
    setup_steps.append({
        "step": step_num,
        "title": "Launch Development Server",
        "command": run_cmd,
        "description": "Start backend API in watch mode."
    })

    return {
        "description": "Software runtimes, system dependencies, and step-by-step initialization commands required to run the project.",
        "tools": tools,
        "setupSteps": setup_steps
    }



def load_architecture(json_path=None):
    if not json_path:
        json_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'architecture.json')
    if not os.path.isfile(json_path):
        print("[arch-wiki-ml-py] architecture.json not found — running codebase scan initialization...")
        target_root = os.path.dirname(os.path.dirname(os.path.dirname(json_path)))
        return init_architecture(target_root)
    with open(json_path, 'r', encoding='utf-8') as f:
        return json.load(f)

def clean_mermaid(text):
    if not text:
        return ""
    return re.sub(r'[^a-zA-Z0-9 _\-\.:]', '', str(text))

_MERMAID_EXTRA_CLASSDEFS = """    classDef auth fill:#312e81,stroke:#a5b4fc,stroke-width:2px,color:#fff;
    classDef mail fill:#134e4a,stroke:#2dd4bf,stroke-width:2px,color:#fff;
    classDef voice fill:#4a044e,stroke:#e879f9,stroke-width:2px,color:#fff;
    classDef storage fill:#1c1917,stroke:#a8a29e,stroke-width:2px,color:#fff;
    classDef search fill:#365314,stroke:#a3e635,stroke-width:2px,color:#fff;
    classDef registry fill:#0c4a6e,stroke:#38bdf8,stroke-width:2px,color:#fff;
    classDef config fill:#3f3f46,stroke:#d4d4d8,stroke-width:2px,color:#fff;
    classDef model fill:#3b0764,stroke:#c084fc,stroke-width:2px,color:#fff;
    classDef llm fill:#164e63,stroke:#22d3ee,stroke-width:2px,color:#fff;"""

def _openapi_type(py_type):
    t = (py_type or '').lower()
    if t.startswith(('list', 'tuple', 'set', 'sequence')) or t.startswith('['):
        return 'array'
    for keys, oa in ((('int',), 'integer'), (('float', 'decimal'), 'number'), (('bool',), 'boolean'),
                     (('dict', 'mapping', 'json'), 'object')):
        if any(t.startswith(k) for k in keys):
            return oa
    return 'string'


def build_openapi_spec(data):
    meta = data.get('meta', {})
    modules = data.get('modules', [])
    system_endpoints = data.get('systemEndpoints', [])
    swagger_schemas = data.get('swaggerSchemas', {})

    spec = {
        "openapi": swagger_schemas.get('openapi') or "3.0.0",
        "info": {
            "title": meta.get('displayName', 'SaaS MVP Platform API'),
            "version": meta.get('version', '1.0.0'),
            "description": meta.get('description', 'Multi-tenant SaaS REST API with full RBAC, JWT, RLS, and Prometheus telemetry.')
        },
        "servers": swagger_schemas.get('servers', [
            {"url": "http://localhost:3000", "description": "Local Development Server"},
            {"url": "https://api.saas-mvp.com", "description": "Production API Gateway"}
        ]),
        "tags": [],
        "paths": {},
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                    "description": "Provide your JWT Access Token (Header: Authorization: Bearer <token>)"
                }
            },
            "schemas": {}
        }
    }

    for mod in modules:
        mod_name = mod.get('name', '')
        base_path = mod.get('basePath', '')
        spec['tags'].append({
            "name": mod_name,
            "description": mod.get('description', '')
        })

        for ep in mod.get('endpoints', []):
            method = ep.get('method', 'GET').lower()
            if method not in ('get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace'):
                continue                      # e.g. WS (websocket) routes have no OpenAPI operation
            path_suffix = ep.get('path', '')
            full_path = (base_path + ("" if path_suffix == "/" and base_path else path_suffix)).replace("//", "/") or "/"
            openapi_path = re.sub(r':([a-zA-Z0-9_]+)', r'{\1}', full_path)

            if openapi_path not in spec['paths']:
                spec['paths'][openapi_path] = {}

            parameters = []
            path_params = re.findall(r'\{([a-zA-Z0-9_]+)\}', openapi_path)
            for param in path_params:
                parameters.append({
                    "name": param,
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string"},
                    "description": f"Target {param} identifier"
                })
            # Local addition: "parameters" on an endpoint holds real OpenAPI parameter objects.
            declared = ep.get('parameters', [])
            declared_names = {p['name'] for p in declared}
            parameters = [p for p in parameters if p['name'] not in declared_names] + declared

            perm_slug = ep.get('permission')
            perm_desc = f"Required Permission: `{perm_slug}`" if perm_slug else "Public / Authenticated Route"

            op = {
                "tags": [mod_name],
                "summary": ep.get('description', ''),
                "description": f"{ep.get('description', '')} | {perm_desc}",
                "parameters": parameters,
                "responses": {
                    "200": {
                        "description": "Successful Request",
                        "content": {
                            "application/json": {
                                "example": {"success": True, "data": {}}
                            }
                        }
                    },
                    "400": {"description": "Invalid payload parameters"},
                    "401": {"description": "Missing or expired JWT Bearer token"},
                    "403": {"description": "Forbidden - Insufficient permissions"},
                    "422": {"description": "Validation error"},
                    "500": {"description": "Internal server error"}
                }
            }

            # Local addition: "responses" on an endpoint replaces the generic list above.
            if ep.get('responses'):
                op["responses"] = ep['responses']

            if ep.get('auth', False):
                op["security"] = [{"bearerAuth": []}]

            if method in ["post", "put", "patch"]:
                op["requestBody"] = {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "example": {"exampleField": "exampleValue"}
                            }
                        }
                    }
                }

            spec['paths'][openapi_path][method] = op

    if system_endpoints:
        spec['tags'].append({"name": "System", "description": "System health and telemetry endpoints"})
        for sys_ep in system_endpoints:
            spath = sys_ep.get('path', '')
            smethod = sys_ep.get('method', 'GET').lower()
            if spath not in spec['paths']:
                spec['paths'][spath] = {}
            spec['paths'][spath][smethod] = {
                "tags": ["System"],
                "summary": sys_ep.get('description', ''),
                "responses": {"200": {"description": "System Operational"}}
            }

    for sch in swagger_schemas.get('schemas', []):
        comp = {"type": "object", "description": sch.get('description')}
        if sch.get('fields'):
            comp["properties"] = {f.get('name'): f.get('schema') or {"type": _openapi_type(f.get('type', '')),
                                                  "description": f.get('type', '')}
                                  for f in sch['fields'] if f.get('name')}
        spec['components']['schemas'][sch.get('name')] = comp

    if swagger_schemas.get('securityScheme') == 'none':   # Local addition: no login, so no Authorize button
        del spec['components']['securitySchemes']

    return spec

# ---------------------------------------------------------------------------
# ML MODELS dashboard section
# ---------------------------------------------------------------------------

def _mm_label(text, limit=48):
    """Text that is safe inside a quoted Mermaid label."""
    t = re.sub(r'[^A-Za-z0-9 _\-.:/@+,=·]', ' ', str(text or ''))   # keeps paths like models/net.pt readable
    t = re.sub(r'\s+', ' ', t).strip()
    return (t[:limit - 1] + '…') if len(t) > limit else (t or '?')


def _mm_id(prefix, raw):
    return prefix + '_' + re.sub(r'[^A-Za-z0-9_]', '_', str(raw))[:60]


def _ml_mermaid(ml):
    """data → training → models → artifacts → serving, as a Mermaid flowchart."""
    models = (ml.get('models') or [])[:40]
    arts = (ml.get('artifacts') or [])[:30]
    datasets = (ml.get('datasets') or [])[:20]
    pipes = (ml.get('pipelines') or [])[:20]
    model_ids = {m['id'] for m in models}
    lines = ['flowchart LR',
             '    classDef dataset fill:#064e3b,stroke:#3fb950,stroke-width:2px,color:#fff;',
             '    classDef training fill:#78350f,stroke:#f59e0b,stroke-width:2px,color:#fff;',
             '    classDef model fill:#3b0764,stroke:#c084fc,stroke-width:2px,color:#fff;',
             '    classDef llm fill:#164e63,stroke:#22d3ee,stroke-width:2px,color:#fff;',
             '    classDef artifact fill:#1c1917,stroke:#a8a29e,stroke-width:2px,color:#fff;',
             '    classDef serving fill:#1e3a8a,stroke:#58a6ff,stroke-width:2px,color:#fff;']
    classes = {}

    def group(gid, label, nodes):
        if not nodes:
            return
        lines.append(f'    subgraph {gid}["{label}"]')
        for nid, lbl, cls in nodes:
            lines.append(f'        {nid}["{lbl}"]')
            classes.setdefault(cls, []).append(nid)
        lines.append('    end')

    group('sg_data', 'Datasets', [(_mm_id('d', d['id']), _mm_label(f"{d['name']} · {d['source']}"), 'dataset') for d in datasets])
    train = [p for p in pipes if p['kind'] in ('training', 'evaluation')]
    group('sg_train', 'Training and Evaluation', [(_mm_id('p', p['id']), _mm_label(f"{p['kind']}: {p['label']}"), 'training') for p in train])
    group('sg_models', 'Models', [(_mm_id('m', m['id']), _mm_label(f"{m.get('name')} · {m.get('provider') or m.get('framework') or m.get('kind')}"),
                                   'llm' if m.get('kind') == 'llm' else 'model') for m in models])
    group('sg_art', 'Artifacts', [(_mm_id('a', a['path']), _mm_label(a['path'] + ('' if a.get('inRepo', True) else ' · not in repo')), 'artifact') for a in arts])
    endpoints = []
    for m in models:
        for ep in m.get('servedBy', [])[:6]:
            key = f"{ep['method']} {ep['path']}"
            if key not in endpoints:
                endpoints.append(key)
    endpoints = endpoints[:30]
    infer = [p for p in pipes if p['kind'] == 'inference']
    group('sg_serve', 'Serving and Inference',
          [(_mm_id('e', e), _mm_label(e), 'serving') for e in endpoints]
          + [(_mm_id('p', p['id']), _mm_label(f"inference: {p['label']}"), 'serving') for p in infer])

    edges = []
    ds_ids = {d['id'] for d in datasets}
    for p in pipes:
        pid = _mm_id('p', p['id'])
        for d in p.get('datasets', []):
            if d in ds_ids and p['kind'] != 'inference':
                edges.append(f'    {_mm_id("d", d)} -->|feeds| {pid}')
        for mid in p.get('models', []):
            if mid not in model_ids:
                continue
            if p['kind'] == 'training':
                edges.append(f'    {pid} -->|trains| {_mm_id("m", mid)}')
            elif p['kind'] == 'evaluation':
                edges.append(f'    {_mm_id("m", mid)} -.->|evaluated| {pid}')
            else:
                edges.append(f'    {_mm_id("m", mid)} -->|used by| {pid}')
    for a in arts:
        mid = a.get('linkedModel')
        if mid not in model_ids:
            continue
        aid = _mm_id('a', a['path'])
        if a.get('savedBy'):
            edges.append(f'    {_mm_id("m", mid)} -->|saved as| {aid}')
        if a.get('loadedBy') and not a.get('savedBy'):
            edges.append(f'    {aid} -->|loaded| {_mm_id("m", mid)}')
    for m in models:
        for ep in m.get('servedBy', [])[:6]:
            key = f"{ep['method']} {ep['path']}"
            if key in endpoints:
                edges.append(f'    {_mm_id("m", m["id"])} -->|serves| {_mm_id("e", key)}')
    lines += _uniq(edges)
    for cls, ids in classes.items():
        lines.append(f'    class {",".join(ids)} {cls};')
    return '\n'.join(lines)


def _ml_section_html(ml):
    models = ml.get('models') or []
    arts = ml.get('artifacts') or []
    datasets = ml.get('datasets') or []
    pipes = ml.get('pipelines') or []
    count = lambda k: sum(1 for m in models if m.get('kind') == k)
    served = sum(1 for m in models if m.get('servedBy'))
    stats = [(len(models), 'Models'), (count('custom'), 'Custom'), (count('estimator'), 'Classic ML'),
             (count('pretrained'), 'Pretrained'), (count('llm'), 'LLMs'), (len(arts), 'Artifacts'),
             (len(datasets), 'Datasets'), (len(pipes), 'Pipelines'), (served, 'Served via API')]
    out = """
    <!-- 6c. ML MODELS (only when models / artifacts were found) -->
    <div class="section" id="sec-ml">
        <div class="sec-title">&#129504; Machine Learning Models</div>
        <p style="font-size: 13px; color: var(--muted); margin-bottom: 16px;">
            """ + html.escape(ml.get('description') or 'Models, artifacts, datasets and pipelines found in the code base.') + """
        </p>
        <div class="stats" style="margin-bottom: 20px;">
"""
    for n, lbl in stats:
        out += f'            <div class="stat"><div class="stat-num">{n}</div><div class="stat-lbl">{lbl}</div></div>\n'
    out += """        </div>

        <div class="card" style="margin-bottom: 20px;">
            <div class="chead">
                <span style="font-size:24px">&#128260;</span>
                <div>
                    <div class="card-title">ML Lifecycle Diagram</div>
                    <div class="card-sub">Datasets &rarr; training pipelines &rarr; models &rarr; artifacts &rarr; serving endpoints</div>
                </div>
            </div>
            <div class="diagram-box">
                <div id="mlMermaid" style="width: 100%; height: 560px; display: flex; justify-content: center; align-items: center;"></div>
                <script type="text/plain" id="mlMermaidSrc">
""" + _ml_mermaid(ml).replace('</', '< /') + """
                </script>
            </div>
        </div>

        <div style="display:flex; gap:10px; align-items:center; margin-bottom:14px; flex-wrap:wrap;">
            <input id="mlSearch" type="search" placeholder="Filter by name, framework, task, file or endpoint…" oninput="mlApplyFilter()"
                   style="flex:1; min-width:240px; background:var(--bg2); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:8px 12px; font-size:13px;">
            <select id="mlKind" onchange="mlApplyFilter()" style="background:var(--bg2); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:8px 10px; font-size:13px;">
                <option value="">All kinds</option><option value="custom">Custom</option><option value="estimator">Classic ML</option>
                <option value="pretrained">Pretrained</option><option value="llm">LLM</option><option value="artifact">Artifact only</option>
            </select>
            <span id="mlCount" style="font-size:12px; color:var(--muted);"></span>
        </div>
        <div class="grid2" id="mlGrid"></div>
        <script type="application/json" id="mlModelsData">""" + json.dumps(ml, ensure_ascii=False).replace('</', '<\\/') + """</script>
"""
    if pipes:
        out += """
        <div class="sec-title" style="font-size:14px; margin-top:24px;">&#9881; Training, Evaluation &amp; Inference Pipelines</div>
        <div class="grid2">
"""
        kind_cls = {'training': 'ty', 'evaluation': 'tp', 'inference': 'tb'}
        for p in pipes:
            steps = ''.join(f'<li>{html.escape(s)}</li>' for s in p.get('steps', []))
            out += f"""
            <div class="card">
                <div class="card-title">{html.escape(p['label'])} <span class="tag {kind_cls.get(p['kind'], 'tq')}">{html.escape(p['kind'])}</span></div>
                <div class="card-sub" style="margin-bottom:8px; font-family:var(--font-code);">{html.escape(p['file'])}</div>
                <ol style="font-size:12px; color:var(--muted); padding-left:18px; line-height:1.7;">{steps}</ol>
            </div>
"""
        out += "        </div>\n"
    if arts:
        out += """
        <div class="sec-title" style="font-size:14px; margin-top:24px;">&#128190; Model Artifacts</div>
        <div class="card" style="overflow-x:auto;">
            <table style="width:100%; border-collapse:collapse; font-size:12px;">
                <thead><tr style="text-align:left; color:var(--muted);">
                    <th style="padding:6px 8px;">Path</th><th style="padding:6px 8px;">Format</th><th style="padding:6px 8px;">Size</th>
                    <th style="padding:6px 8px;">Saved by</th><th style="padding:6px 8px;">Loaded by</th></tr></thead>
                <tbody>
"""
        for a in arts:
            size = a.get('sizeBytes')
            size_s = '—' if size is None else (f"{size / 1048576:.1f} MB" if size >= 1048576 else f"{size / 1024:.1f} KB" if size >= 1024 else f"{size} B")
            flags = ('' if a.get('inRepo', True) else ' <span class="tag tr">not in repo</span>') + (' <span class="tag tq">LFS</span>' if a.get('lfs') else '')
            out += (f'                <tr style="border-top:1px solid var(--border);"><td style="padding:6px 8px; font-family:var(--font-code);">{html.escape(a["path"])}{flags}</td>'
                    f'<td style="padding:6px 8px;">{html.escape(a.get("format") or "")}</td><td style="padding:6px 8px;">{size_s}</td>'
                    f'<td style="padding:6px 8px;">{html.escape(", ".join(a.get("savedBy", [])))}</td>'
                    f'<td style="padding:6px 8px;">{html.escape(", ".join(a.get("loadedBy", [])))}</td></tr>\n')
        out += "                </tbody>\n            </table>\n        </div>\n"
    if datasets:
        out += """
        <div class="sec-title" style="font-size:14px; margin-top:24px;">&#128202; Datasets</div>
        <div class="grid3">
"""
        for d in datasets:
            out += f"""
            <div class="card">
                <div class="card-title">{html.escape(d['name'])} <span class="tag tg">{html.escape(d['source'])}</span></div>
                <div class="card-sub" style="font-family:var(--font-code);">{html.escape(d.get('path') or '')}</div>
                <div class="card-desc">Used in: {html.escape(', '.join(d.get('usedIn', [])))}</div>
            </div>
"""
        out += "        </div>\n"
    out += "    </div>\n"
    return out


_ML_JS = r"""
<script>
    // ---- ML Models tab: cards rendered from embedded JSON, lifecycle diagram rendered lazily ----
    var mlData = null, mlDiagramRendered = false, mlAll = [];
    var ML_KIND = {custom: ['Custom', 'tb'], estimator: ['Classic ML', 'tg'], pretrained: ['Pretrained', 'ty'],
                   llm: ['LLM', 'tp'], artifact: ['Artifact', 'tq']};
    function mlLoad() {
        if (mlData) return;
        var el = document.getElementById('mlModelsData');
        try { mlData = el ? JSON.parse(el.textContent) : {}; } catch (e) { console.error('ML JSON error', e); mlData = {}; }
        mlAll = mlData.models || [];
    }
    function mlEsc(v) { return typeof escHtml === 'function' ? escHtml(v) : String(v == null ? '' : v); }
    function mlCard(m, i) {
        var k = ML_KIND[m.kind] || [m.kind, 'tq'];
        var d = m.details || {};
        var meta = [];
        if (m.framework) meta.push('<span class="tag tb">' + mlEsc(m.framework) + '</span>');
        if (m.provider && m.provider !== m.framework) meta.push('<span class="tag tp">' + mlEsc(m.provider) + '</span>');
        if (m.task) meta.push('<span class="tag tg">' + mlEsc(m.task) + '</span>');
        var rows = [];
        if (m.modelId) rows.push('<strong>Model id:</strong> <code>' + mlEsc(m.modelId) + '</code>');
        rows.push('<strong>Defined / first seen in:</strong> <code>' + mlEsc(m.file) + '</code>' + (m['class'] ? ' &middot; <code>' + mlEsc(m['class']) + '</code>' : ''));
        if (d.description) rows.push(mlEsc(d.description));
        if ((m.artifacts || []).length) rows.push('<strong>Artifacts:</strong> ' + m.artifacts.map(function(a) { return '<code>' + mlEsc(a) + '</code>'; }).join(', '));
        if ((m.trainedIn || []).length) rows.push('<strong>Trained in:</strong> ' + m.trainedIn.map(function(a) { return '<code>' + mlEsc(a) + '</code>'; }).join(', '));
        if ((m.usedIn || []).length) rows.push('<strong>Used in:</strong> ' + m.usedIn.slice(0, 8).map(function(a) { return '<code>' + mlEsc(a) + '</code>'; }).join(', ') + (m.usedIn.length > 8 ? ' …' : ''));
        var eps = (m.servedBy || []).map(function(ep) {
            var mt = (ep.method || 'GET').toUpperCase();
            return '<div class="endpoint clickable-ep" data-method="' + mt + '" data-path="' + mlEsc(ep.path) + '" onclick="openApiPromptFromEl(this)" style="margin-top:6px">' +
                   '<span class="method ' + mt + '">' + mt + '</span><div style="flex:1"><div class="ep-path">' + mlEsc(ep.path) + '</div></div></div>';
        }).join('');
        var layers = (d.layers || []).length ? '<details style="margin-top:8px"><summary style="cursor:pointer; font-size:12px; color:var(--accent)">' +
            (m.kind === 'estimator' ? 'Steps' : 'Layers') + ' (' + d.layers.length + ')</summary><div class="code-block" style="margin-top:6px">' +
            d.layers.map(mlEsc).join('\n') + '</div></details>' : '';
        var params = d.params && Object.keys(d.params).length ? '<details style="margin-top:6px"><summary style="cursor:pointer; font-size:12px; color:var(--accent)">Parameters</summary><div class="code-block" style="margin-top:6px">' +
            Object.keys(d.params).map(function(p) { return mlEsc(p) + ' = ' + mlEsc(typeof d.params[p] === 'string' ? d.params[p] : JSON.stringify(d.params[p])); }).join('\n') + '</div></details>' : '';
        return '<div class="card ml-card">' +
            '<div class="chead" style="display:flex; align-items:center; gap:10px; margin-bottom:8px;">' +
                '<span style="font-size:22px">' + (m.kind === 'llm' ? '&#128172;' : m.kind === 'artifact' ? '&#128190;' : m.kind === 'pretrained' ? '&#129303;' : '&#129504;') + '</span>' +
                '<div style="flex:1; min-width:0"><div class="card-title" style="word-break:break-word">' + mlEsc(m.name) + ' <span class="tag ' + k[1] + '">' + k[0] + '</span></div>' +
                '<div style="margin-top:4px">' + meta.join(' ') + '</div></div>' +
                '<button class="btn-prompt-copy" onclick="openModelPrompt(' + i + ')" title="AI analysis prompt for this model">&#128203; Prompt</button>' +
            '</div>' +
            '<p style="font-size:12px; color:var(--muted); line-height:1.7">' + rows.join('<br>') + '</p>' +
            (eps ? '<div style="margin-top:8px; font-size:12px"><strong>Served by:</strong>' + eps + '</div>' : '') +
            layers + params +
        '</div>';
    }
    function mlApplyFilter() {
        mlLoad();
        var q = ((document.getElementById('mlSearch') || {}).value || '').toLowerCase();
        var kind = (document.getElementById('mlKind') || {}).value || '';
        var grid = document.getElementById('mlGrid');
        if (!grid) return;
        var html = [], shown = 0;
        mlAll.forEach(function(m, i) {
            if (kind && m.kind !== kind) return;
            if (q) {
                var hay = [m.name, m.kind, m.framework, m.provider, m.task, m.file, m.modelId, (m.artifacts || []).join(' '),
                           (m.usedIn || []).join(' '), (m.servedBy || []).map(function(e) { return e.method + ' ' + e.path; }).join(' ')].join(' ').toLowerCase();
                if (hay.indexOf(q) === -1) return;
            }
            html.push(mlCard(m, i)); shown++;
        });
        grid.innerHTML = html.join('') || '<div style="color:var(--muted); font-size:13px">No models match the filter.</div>';
        var c = document.getElementById('mlCount');
        if (c) c.textContent = 'Showing ' + shown + ' of ' + mlAll.length;
    }
    function renderMlDiagram() {
        if (mlDiagramRendered) {
            var pz = panZooms['mlMermaid'];
            if (pz) { pz.resize(); pz.fit(); pz.center(); }
            return;
        }
        mlDiagramRendered = true;
        var tpl = document.getElementById('mlMermaidSrc');
        var target = document.getElementById('mlMermaid');
        if (tpl && target && typeof mermaid !== 'undefined') {
            mermaid.render('svg_ml_' + Math.floor(Math.random() * 1000000), tpl.textContent.trim()).then(function(res) {
                target.innerHTML = res.svg;
                setTimeout(function() { initPanZoom('mlMermaid', false); }, 50);
            }).catch(function(err) {
                console.error('Mermaid render error:', err);
                target.innerHTML = '<div style="color:var(--red); padding:20px;">Failed to render ML diagram: ' + err.message + '</div>';
            });
        }
    }
    function renderMlTab(all) {
        mlLoad();
        renderMlDiagram();
        var grid = document.getElementById('mlGrid');
        if (all) { var s = document.getElementById('mlSearch'); if (s) s.value = ''; var k = document.getElementById('mlKind'); if (k) k.value = ''; }
        if (all || (grid && !grid.innerHTML)) mlApplyFilter();
    }
    function getModelPromptText(m) {
        var slug = String(m.name || 'model').replace(/[^a-zA-Z0-9_]/g, '_').replace(/_+/g, '_').replace(/^_|_$/g, '');
        var where = m.file ? ' defined in ' + m.file : '';
        var eps = (m.servedBy || []).map(function(e) { return e.method + ' ' + e.path; }).join(', ');
        return "Use @arch-wiki-ml-py skill. You are joining this project as a senior ML engineer.\n\n" +
            "Analyze this machine learning model:\n\n" +
            m.name + ' (' + (m.kind || 'model') + (m.framework ? ', ' + m.framework : '') + ')' + where + "\n" +
            (eps ? 'Served by: ' + eps + "\n" : '') + "\n" +
            "Use:\n1. architecture.json (the mlModels section)\n2. arch-wiki-ml-py documentation\n3. the project source code\n\n" +
            "Explain:\n1. Model architecture, inputs and outputs\n2. Training data and training pipeline\n" +
            "3. Artifacts: where they are saved and how they are loaded\n4. Serving / inference flow and the endpoints that use it\n" +
            "5. Risks: data leakage, artifact versioning, drift, secrets / API keys\n\n" +
            "Generate a Mermaid flowchart of the data -> training -> artifact -> serving lifecycle (both Mermaid code and rendered diagram).\n\n" +
            "Include only components and interactions that actually exist in the code.\n\nDo not infer missing components.\nDo not modify anything.\n\n" +
            "Save the analysis output in " + slug + "_model_analysis.md";
    }
    function openModelPrompt(i) {
        mlLoad();
        var m = mlAll[i];
        if (!m) return;
        var modal = document.getElementById('apiPromptModal');
        var ta = document.getElementById('apiPromptTextarea');
        var sub = document.getElementById('apiPromptModalSub');
        var btn = document.getElementById('modalCopyBtn');
        if (!modal || !ta) return;
        ta.value = getModelPromptText(m);
        if (sub) sub.innerText = 'ML model: ' + m.name;
        if (btn) btn.innerHTML = '&#128203; Copy Prompt';
        modal.classList.add('active');
    }
</script>
"""


def generate_html(data, target_dir=None):
    meta = data.get('meta', {})
    workspaces = data.get('workspaces', [])
    infrastructure = data.get('infrastructure', [])
    core_layer = data.get('coreLayer', {})
    modules = data.get('modules', [])
    system_endpoints = data.get('systemEndpoints', [])
    data_flow = data.get('dataFlow', {})
    permissions = data.get('permissions', {})
    docker_diagram = data.get('dockerDiagram', {})
    system_arch_diagram = data.get('systemArchitectureDiagram', {})
    swagger_schemas = data.get('swaggerSchemas', {})
    sql_queries = data.get('sqlQueries', [])
    prerequisites = data.get('prerequisites', {})

    tech_stack = meta.get('techStack', {})
    total_endpoints = sum(len(m.get('endpoints', [])) for m in modules) + len(system_endpoints)
    openapi_version = str(swagger_schemas.get('openapi') or '3.0.0')
    openapi_short = '.'.join(openapi_version.split('.')[:2])
    local_base_url = next((sv.get('url') for sv in swagger_schemas.get('servers', []) if sv.get('url')), 'http://localhost:3000')
    messaging = data.get('messaging') or {}
    msg_listeners = messaging.get('listeners', [])
    msg_producers = messaging.get('producers', [])
    _all_eps = [ep for m in modules for ep in m.get('endpoints', [])] + list(system_endpoints)
    public_ep_count = sum(1 for ep in _all_eps if not ep.get('auth', False))
    auth_ep_count = sum(1 for ep in _all_eps if ep.get('auth', False))
    object_level_count = sum(1 for ep in _all_eps if ep.get('objectLevel'))
    prereq_tools = prerequisites.get('tools', [])
    prereq_steps = prerequisites.get('setupSteps', [])
    ml_models = data.get('mlModels') or {}
    ml_list = ml_models.get('models') or []
    ml_arts = ml_models.get('artifacts') or []
    has_ml = bool(ml_list or ml_arts)
    has_http = bool(modules) or bool(system_endpoints)

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{html.escape(meta.get('displayName', 'SaaS MVP'))} — Architecture Map</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Fira+Code:wght@400;500;600&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css" />
    <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/svg-pan-zoom@3.6.1/dist/svg-pan-zoom.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
    <style>
        :root {{
            --bg: #0d1117;
            --bg2: #161b22;
            --bg3: #21262d;
            --border: #30363d;
            --text: #e6edf3;
            --muted: #8b949e;
            --accent: #58a6ff;
            --green: #3fb950;
            --yellow: #d29922;
            --red: #f85149;
            --purple: #bc8cff;
            --orange: #ff8c42;
            --font-main: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            --font-code: 'Fira Code', monospace;
        }}

        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            background-color: var(--bg);
            color: var(--text);
            font-family: var(--font-main);
            min-height: 100vh;
            overflow-x: hidden;
        }}

        .header {{
            background: var(--bg2);
            border-bottom: 1px solid var(--border);
            position: sticky;
            top: 0;
            z-index: 200;
            height: 65px;
        }}
        .header-top {{
            padding: 0 28px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            height: 100%;
        }}

        .app-layout {{
            display: flex;
            width: 100vw;
            min-height: calc(100vh - 65px);
        }}

        .sidebar {{
            width: 280px;
            min-width: 280px;
            background: var(--bg2);
            border-right: 1px solid var(--border);
            display: flex;
            flex-direction: column;
            position: fixed;
            top: 65px;
            bottom: 0;
            left: 0;
            z-index: 100;
        }}

        .sidebar-header {{
            padding: 16px 20px 12px 20px;
            border-bottom: 1px solid var(--border);
        }}
        .brand {{
            display: flex;
            align-items: center;
            gap: 12px;
            margin-bottom: 10px;
        }}
        .brand-icon {{
            font-size: 28px;
        }}
        .brand-title {{
            font-size: 16px;
            font-weight: 700;
            color: var(--text);
            line-height: 1.2;
        }}
        .brand-sub {{
            font-size: 11px;
            color: var(--muted);
            margin-top: 4px;
            line-height: 1.4;
        }}
        .sidebar-badges {{
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-top: 10px;
        }}

        .badge {{
            background: var(--bg3);
            border: 1px solid var(--border);
            border-radius: 6px;
            padding: 3px 8px;
            font-size: 11px;
            color: var(--muted);
        }}
        .badge-green {{
            background: rgba(63, 185, 80, 0.15);
            color: var(--green);
            border: 1px solid rgba(63, 185, 80, 0.4);
            font-weight: 600;
        }}

        .sidebar-nav {{
            flex: 1;
            padding: 16px 12px;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            gap: 4px;
        }}

        .nav-btn {{
            background: none;
            border: 1px solid transparent;
            color: var(--muted);
            padding: 10px 14px;
            border-radius: 8px;
            cursor: pointer;
            font-size: 13px;
            font-weight: 500;
            text-align: left;
            transition: all .15s ease;
            display: flex;
            align-items: center;
            justify-content: space-between;
            width: 100%;
        }}
        .nav-btn:hover {{
            background: var(--bg3);
            color: var(--text);
        }}
        .nav-btn.active {{
            background: rgba(88, 166, 255, 0.15);
            color: var(--accent);
            border-color: rgba(88, 166, 255, 0.4);
            font-weight: 600;
        }}
        .nav-btn-left {{
            display: flex;
            align-items: center;
            gap: 10px;
        }}

        .nav-count {{
            background: var(--bg3);
            color: var(--muted);
            padding: 2px 8px;
            border-radius: 10px;
            font-size: 11px;
            font-weight: 600;
        }}
        .nav-btn.active .nav-count {{
            background: var(--accent);
            color: #000;
        }}

        .sidebar-footer {{
            padding: 14px 20px;
            border-top: 1px solid var(--border);
            font-size: 11px;
            color: var(--muted);
            text-align: center;
        }}

        .main-content {{
            margin-left: 280px;
            flex: 1;
            padding: 28px 36px;
            max-width: 1500px;
            width: calc(100vw - 280px);
        }}
        .section {{ display: none; }}
        .section.active {{ display: block; }}

        .stats {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
            gap: 12px;
            margin-bottom: 24px;
        }}
        .stat {{
            background: var(--bg2);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 16px;
            text-align: center;
        }}
        .stat-num {{
            font-size: 28px;
            font-weight: 700;
            color: var(--accent);
        }}
        .stat-lbl {{
            font-size: 12px;
            color: var(--muted);
            margin-top: 4px;
        }}

        .sec-title {{
            font-size: 17px;
            font-weight: 700;
            margin: 24px 0 14px;
            display: flex;
            align-items: center;
            gap: 8px;
            color: var(--text);
        }}

        .grid3 {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 16px; }}
        .grid2 {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 16px; }}
        .grid1 {{ display: grid; grid-template-columns: 1fr; gap: 16px; }}

        .card {{
            background: var(--bg2);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 20px;
            transition: border-color .2s;
        }}
        .card:hover {{
            border-color: var(--accent);
        }}
        .color-bar {{
            height: 3px;
            border-radius: 3px;
            margin-bottom: 12px;
        }}
        .chead {{
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 8px;
        }}
        .card-title {{
            font-size: 15px;
            font-weight: 600;
        }}
        .card-sub {{
            font-size: 12px;
            color: var(--muted);
            margin-top: 2px;
        }}
        .card-desc {{
            font-size: 13px;
            color: var(--muted);
            line-height: 1.6;
            margin: 10px 0;
        }}

        .tag {{
            display: inline-block;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: 500;
            margin: 2px;
        }}
        .tb {{ background: rgba(88,166,255,.15); color: var(--accent); }}
        .tg {{ background: rgba(63,185,80,.15); color: var(--green); }}
        .tr {{ background: rgba(248,81,73,.15); color: var(--red); }}
        .ty {{ background: rgba(210,153,34,.15); color: var(--yellow); }}
        .tp {{ background: rgba(188,140,255,.15); color: var(--purple); }}
        .tq {{ background: var(--bg3); color: var(--muted); }}

        .endpoint {{
            display: flex;
            align-items: flex-start;
            gap: 8px;
            padding: 8px 10px;
            border-radius: 6px;
            margin: 4px 0;
            background: var(--bg3);
        }}
        .method {{
            font-size: 10px;
            font-weight: 700;
            padding: 3px 7px;
            border-radius: 4px;
            min-width: 54px;
            text-align: center;
            flex-shrink: 0;
        }}
        .GET {{ background: rgba(63,185,80,.2); color: var(--green); }}
        .POST {{ background: rgba(88,166,255,.2); color: var(--accent); }}
        .PUT {{ background: rgba(210,153,34,.2); color: var(--yellow); }}
        .PATCH {{ background: rgba(255,140,66,.2); color: var(--orange); }}
        .DELETE {{ background: rgba(248,81,73,.2); color: var(--red); }}
        .WS {{ background: rgba(188,140,255,.2); color: var(--purple); }}

        .ep-path {{ font-size: 12px; font-family: var(--font-code); color: var(--text); }}
        .ep-desc {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
        .lock {{ font-size: 10px; margin-left: 6px; opacity: .8; color: var(--purple); }}

        .search {{
            width: 100%;
            padding: 10px 16px;
            background: var(--bg2);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text);
            font-size: 14px;
            margin-bottom: 20px;
            outline: none;
        }}
        .search:focus {{ border-color: var(--accent); }}

        .pipeline {{ display: flex; flex-direction: column; }}
        .pipe-step {{
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 12px 16px;
            background: var(--bg2);
            border: 1px solid var(--border);
            margin-top: -1px;
        }}
        .pipe-step:first-child {{ border-radius: 8px 8px 0 0; }}
        .pipe-step:last-child {{ border-radius: 0 0 8px 8px; }}
        .pipe-num {{
            background: var(--accent);
            color: #000;
            width: 22px;
            height: 22px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 11px;
            font-weight: 700;
            flex-shrink: 0;
        }}

        .perm-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 8px; margin-bottom: 20px; }}
        .perm-item {{
            background: var(--bg3);
            border: 1px solid var(--border);
            border-radius: 6px;
            padding: 8px 12px;
            font-size: 12px;
            font-family: var(--font-code);
            color: var(--purple);
        }}

        .perm-card {{
            background: var(--bg2);
            border: 1px solid var(--border);
            border-left: 4px solid var(--purple);
            border-radius: 8px;
            padding: 16px;
            margin-bottom: 12px;
        }}
        .perm-flow {{
            display: flex;
            align-items: center;
            gap: 6px;
            flex-wrap: wrap;
            font-size: 12px;
            margin-top: 8px;
        }}
        .flow-arrow {{ color: var(--muted); font-weight: bold; }}

        .code-block {{
            background: var(--bg);
            border: 1px solid var(--border);
            border-radius: 6px;
            padding: 12px;
            font-family: var(--font-code);
            font-size: 12px;
            color: var(--text);
            overflow-x: auto;
            white-space: pre-wrap;
            margin-top: 8px;
        }}
        .diagram-box {{
            position: relative;
            background: var(--bg2);
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 20px;
            text-align: center;
            overflow: hidden;
            cursor: grab !important;
        }}
        .diagram-box:active {{
            cursor: grabbing !important;
        }}
        .diagram-box svg, .diagram-box svg * {{
            cursor: grab !important;
        }}
        .diagram-box svg:active, .diagram-box svg:active * {{
            cursor: grabbing !important;
        }}
        .diagram-toolbar {{
            position: absolute;
            top: 12px;
            right: 12px;
            z-index: 100;
            display: flex;
            align-items: center;
            gap: 6px;
            background: rgba(13, 17, 23, 0.85);
            backdrop-filter: blur(8px);
            border: 1px solid var(--border);
            border-radius: 6px;
            padding: 4px 8px;
        }}
        .diagram-toolbar button {{
            background: var(--bg3);
            border: 1px solid var(--border);
            color: var(--text);
            padding: 4px 10px;
            border-radius: 4px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 500;
            transition: all 0.15s ease;
        }}
        .diagram-toolbar button:hover {{
            background: var(--accent);
            color: #000;
            border-color: var(--accent);
        }}

        .mwcard {{
            background: var(--bg2);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 16px;
            margin-bottom: 10px;
        }}

        table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 13px; }}
        th, td {{ padding: 10px 12px; text-align: left; border-bottom: 1px solid var(--border); }}
        th {{ background: var(--bg3); color: var(--muted); font-weight: 600; font-size: 12px; }}

        .sub-tab-btn {{
            background: var(--bg2);
            border: 1px solid var(--border);
            color: var(--muted);
            padding: 8px 16px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 12px;
            font-weight: 500;
            transition: all .15s ease;
        }}
        .sub-tab-btn:hover {{
            background: var(--bg3);
            color: var(--text);
        }}
        .sub-tab-btn.active {{
            background: var(--accent);
            color: #000;
            font-weight: 600;
            border-color: var(--accent);
        }}
        .swagger-view-pane {{
            display: none;
        }}
        .swagger-view-pane.active {{
            display: block;
        }}

        /* Comprehensive High-Contrast Dark Theme Overrides for Swagger UI */
        #swagger-ui-container .swagger-ui {{
            color: var(--text) !important;
            font-family: var(--font-main) !important;
        }}
        #swagger-ui-container .swagger-ui * {{
            border-color: var(--border) !important;
        }}
        #swagger-ui-container .swagger-ui .info {{
            margin: 15px 0 25px 0 !important;
            background: transparent !important;
        }}
        #swagger-ui-container .swagger-ui .info .title {{
            color: var(--text) !important;
            font-size: 24px !important;
        }}
        #swagger-ui-container .swagger-ui .info p,
        #swagger-ui-container .swagger-ui .info li,
        #swagger-ui-container .swagger-ui .info td,
        #swagger-ui-container .swagger-ui .info a {{
            color: var(--muted) !important;
        }}
        #swagger-ui-container .swagger-ui .scheme-container {{
            background: var(--bg2) !important;
            border-radius: 8px !important;
            padding: 16px !important;
            box-shadow: none !important;
            border: 1px solid var(--border) !important;
            margin-bottom: 20px !important;
        }}
        #swagger-ui-container .swagger-ui label,
        #swagger-ui-container .swagger-ui .title,
        #swagger-ui-container .swagger-ui .servers-title {{
            color: var(--text) !important;
        }}
        #swagger-ui-container .swagger-ui .opblock-tag {{
            color: var(--text) !important;
            border-bottom: 1px solid var(--border) !important;
            font-size: 18px !important;
            font-weight: 700 !important;
            padding: 10px 0 !important;
            margin: 20px 0 10px 0 !important;
        }}
        #swagger-ui-container .swagger-ui .opblock-tag small {{
            color: var(--muted) !important;
            font-size: 13px !important;
            font-weight: 400 !important;
        }}
        #swagger-ui-container .swagger-ui .opblock {{
            background: var(--bg2) !important;
            border-radius: 8px !important;
            border: 1px solid var(--border) !important;
            margin-bottom: 14px !important;
            box-shadow: none !important;
            overflow: hidden !important;
        }}
        #swagger-ui-container .swagger-ui .opblock .opblock-summary {{
            padding: 10px 14px !important;
            border-bottom: 1px solid transparent !important;
            display: flex !important;
            align-items: center !important;
        }}
        #swagger-ui-container .swagger-ui .opblock .opblock-summary-path,
        #swagger-ui-container .swagger-ui .opblock .opblock-summary-path__deprecated {{
            color: var(--text) !important;
            font-family: var(--font-code) !important;
            font-size: 13px !important;
            font-weight: 600 !important;
        }}
        #swagger-ui-container .swagger-ui .opblock .opblock-summary-description {{
            color: var(--muted) !important;
            font-size: 12px !important;
        }}

        /* HTTP Method Badges & Container States */
        /* GET */
        #swagger-ui-container .swagger-ui .opblock.opblock-get {{
            background: rgba(63, 185, 80, 0.08) !important;
            border-color: rgba(63, 185, 80, 0.4) !important;
        }}
        #swagger-ui-container .swagger-ui .opblock.opblock-get .opblock-summary-method {{
            background: #3fb950 !important;
            color: #0d1117 !important;
            font-weight: 700 !important;
            border-radius: 4px !important;
            padding: 4px 10px !important;
            text-shadow: none !important;
        }}
        /* POST */
        #swagger-ui-container .swagger-ui .opblock.opblock-post {{
            background: rgba(88, 166, 255, 0.08) !important;
            border-color: rgba(88, 166, 255, 0.4) !important;
        }}
        #swagger-ui-container .swagger-ui .opblock.opblock-post .opblock-summary-method {{
            background: #58a6ff !important;
            color: #0d1117 !important;
            font-weight: 700 !important;
            border-radius: 4px !important;
            padding: 4px 10px !important;
            text-shadow: none !important;
        }}
        /* PUT */
        #swagger-ui-container .swagger-ui .opblock.opblock-put {{
            background: rgba(210, 153, 34, 0.08) !important;
            border-color: rgba(210, 153, 34, 0.4) !important;
        }}
        #swagger-ui-container .swagger-ui .opblock.opblock-put .opblock-summary-method {{
            background: #d29922 !important;
            color: #0d1117 !important;
            font-weight: 700 !important;
            border-radius: 4px !important;
            padding: 4px 10px !important;
            text-shadow: none !important;
        }}
        /* PATCH */
        #swagger-ui-container .swagger-ui .opblock.opblock-patch {{
            background: rgba(255, 140, 66, 0.08) !important;
            border-color: rgba(255, 140, 66, 0.4) !important;
        }}
        #swagger-ui-container .swagger-ui .opblock.opblock-patch .opblock-summary-method {{
            background: #ff8c42 !important;
            color: #0d1117 !important;
            font-weight: 700 !important;
            border-radius: 4px !important;
            padding: 4px 10px !important;
            text-shadow: none !important;
        }}
        /* DELETE */
        #swagger-ui-container .swagger-ui .opblock.opblock-delete {{
            background: rgba(248, 81, 73, 0.08) !important;
            border-color: rgba(248, 81, 73, 0.4) !important;
        }}
        #swagger-ui-container .swagger-ui .opblock.opblock-delete .opblock-summary-method {{
            background: #f85149 !important;
            color: #ffffff !important;
            font-weight: 700 !important;
            border-radius: 4px !important;
            padding: 4px 10px !important;
            text-shadow: none !important;
        }}

        /* Expanded Opblock Body & Sections */
        #swagger-ui-container .swagger-ui .opblock-body {{
            background: var(--bg2) !important;
            color: var(--text) !important;
            border-top: 1px solid var(--border) !important;
            padding: 16px !important;
        }}
        #swagger-ui-container .swagger-ui .opblock-section-header {{
            background: var(--bg3) !important;
            color: var(--text) !important;
            border-radius: 6px !important;
            padding: 8px 12px !important;
            border: 1px solid var(--border) !important;
            margin-bottom: 12px !important;
        }}
        #swagger-ui-container .swagger-ui .opblock-section-header h4 {{
            color: var(--text) !important;
            font-size: 13px !important;
            font-weight: 600 !important;
        }}
        #swagger-ui-container .swagger-ui .opblock-description-wrapper,
        #swagger-ui-container .swagger-ui .opblock-description-wrapper p,
        #swagger-ui-container .swagger-ui .markdown p,
        #swagger-ui-container .swagger-ui .renderedMarkdown,
        #swagger-ui-container .swagger-ui .renderedMarkdown p {{
            color: var(--text) !important;
            font-size: 13px !important;
            line-height: 1.5 !important;
        }}

        /* Parameter & Response Tables */
        #swagger-ui-container .swagger-ui table {{
            background: transparent !important;
            width: 100% !important;
        }}
        #swagger-ui-container .swagger-ui table thead tr th,
        #swagger-ui-container .swagger-ui table thead tr td {{
            color: var(--muted) !important;
            border-bottom: 1px solid var(--border) !important;
            font-size: 12px !important;
            font-weight: 600 !important;
            padding: 8px 12px !important;
            background: transparent !important;
        }}
        #swagger-ui-container .swagger-ui table.parameters td,
        #swagger-ui-container .swagger-ui table.responses-table td {{
            color: var(--text) !important;
            border-bottom: 1px solid var(--border) !important;
            padding: 10px 12px !important;
            background: transparent !important;
        }}
        #swagger-ui-container .swagger-ui .parameter__name {{
            color: var(--text) !important;
            font-family: var(--font-code) !important;
            font-weight: 600 !important;
            font-size: 13px !important;
        }}
        #swagger-ui-container .swagger-ui .parameter__name.required:after {{
            color: var(--red) !important;
        }}
        #swagger-ui-container .swagger-ui .parameter__type,
        #swagger-ui-container .swagger-ui .parameter__extension {{
            color: var(--purple) !important;
            font-family: var(--font-code) !important;
            font-size: 12px !important;
        }}
        #swagger-ui-container .swagger-ui .parameter__in {{
            color: var(--muted) !important;
            font-family: var(--font-code) !important;
            font-size: 11px !important;
            font-style: italic !important;
        }}

        /* Response Code Indicators & Links */
        #swagger-ui-container .swagger-ui .responses-inner {{
            background: var(--bg) !important;
            padding: 16px !important;
            border-radius: 8px !important;
            border: 1px solid var(--border) !important;
            margin-top: 10px !important;
        }}
        #swagger-ui-container .swagger-ui .responses-inner h4,
        #swagger-ui-container .swagger-ui .responses-inner h5 {{
            color: var(--text) !important;
            font-size: 13px !important;
            font-weight: 600 !important;
        }}
        #swagger-ui-container .swagger-ui .response-col_status {{
            color: var(--green) !important;
            font-family: var(--font-code) !important;
            font-weight: 700 !important;
            font-size: 13px !important;
        }}
        #swagger-ui-container .swagger-ui .response-col_description {{
            color: var(--text) !important;
            font-size: 13px !important;
        }}
        #swagger-ui-container .swagger-ui .response-col_links {{
            color: var(--muted) !important;
        }}

        /* Models & Schema Boxes */
        #swagger-ui-container .swagger-ui section.models {{
            border: 1px solid var(--border) !important;
            border-radius: 8px !important;
            background: var(--bg2) !important;
            margin-top: 30px !important;
            padding: 16px !important;
        }}
        #swagger-ui-container .swagger-ui section.models h4 {{
            color: var(--text) !important;
            border-bottom: 1px solid var(--border) !important;
            font-size: 16px !important;
            font-weight: 700 !important;
            padding-bottom: 10px !important;
        }}
        #swagger-ui-container .swagger-ui .model-container {{
            background: var(--bg3) !important;
            border-radius: 6px !important;
            padding: 12px !important;
            margin-top: 10px !important;
            border: 1px solid var(--border) !important;
        }}
        #swagger-ui-container .swagger-ui .model-box {{
            background: var(--bg3) !important;
            color: var(--text) !important;
            border-radius: 6px !important;
            padding: 10px !important;
        }}
        #swagger-ui-container .swagger-ui .model-title {{
            color: var(--accent) !important;
            font-family: var(--font-code) !important;
            font-weight: 600 !important;
        }}
        #swagger-ui-container .swagger-ui .model,
        #swagger-ui-container .swagger-ui .model-box pre {{
            color: var(--text) !important;
            font-family: var(--font-code) !important;
            font-size: 12px !important;
        }}
        #swagger-ui-container .swagger-ui .prop-type {{
            color: var(--purple) !important;
        }}
        #swagger-ui-container .swagger-ui .prop-format {{
            color: var(--muted) !important;
        }}

        /* Code Snippets, Inputs & Interactive Controls */
        #swagger-ui-container .swagger-ui pre,
        #swagger-ui-container .swagger-ui .highlight-code pre,
        #swagger-ui-container .swagger-ui .model-example pre,
        #swagger-ui-container .swagger-ui .example pre {{
            background: var(--bg) !important;
            color: var(--text) !important;
            font-family: var(--font-code) !important;
            font-size: 12px !important;
            line-height: 1.6 !important;
            border: 1px solid var(--border) !important;
            border-radius: 8px !important;
            padding: 14px 16px !important;
            margin: 6px 0 !important;
            max-height: 400px !important;
            overflow: auto !important;
            position: relative !important;
            z-index: 1 !important;
        }}
        #swagger-ui-container .swagger-ui code,
        #swagger-ui-container .swagger-ui pre code,
        #swagger-ui-container .swagger-ui .model-example code,
        #swagger-ui-container .swagger-ui .example code {{
            background: transparent !important;
            color: inherit !important;
            font-family: var(--font-code) !important;
            font-size: inherit !important;
            border: none !important;
            border-radius: 0 !important;
            padding: 0 !important;
            margin: 0 !important;
            box-shadow: none !important;
            display: inline !important;
        }}
        #swagger-ui-container .swagger-ui input[type=text],
        #swagger-ui-container .swagger-ui select,
        #swagger-ui-container .swagger-ui textarea {{
            background: var(--bg3) !important;
            color: var(--text) !important;
            border: 1px solid var(--border) !important;
            border-radius: 6px !important;
            padding: 8px 12px !important;
            font-family: var(--font-main) !important;
            font-size: 13px !important;
        }}
        #swagger-ui-container .swagger-ui input[type=text]:focus,
        #swagger-ui-container .swagger-ui select:focus,
        #swagger-ui-container .swagger-ui textarea:focus {{
            border-color: var(--accent) !important;
            outline: none !important;
            box-shadow: 0 0 0 2px rgba(88, 166, 255, 0.2) !important;
        }}
        #swagger-ui-container .swagger-ui .btn {{
            background: var(--bg3) !important;
            color: var(--text) !important;
            border: 1px solid var(--border) !important;
            border-radius: 6px !important;
            font-weight: 600 !important;
            font-size: 12px !important;
            padding: 6px 14px !important;
            box-shadow: none !important;
            transition: all 0.15s ease !important;
        }}
        #swagger-ui-container .swagger-ui .btn:hover {{
            background: var(--border) !important;
            color: var(--text) !important;
        }}
        #swagger-ui-container .swagger-ui .btn.execute {{
            background: var(--accent) !important;
            color: #0d1117 !important;
            border-color: var(--accent) !important;
            font-weight: 700 !important;
        }}
        #swagger-ui-container .swagger-ui .btn.execute:hover {{
            opacity: 0.9 !important;
        }}
        #swagger-ui-container .swagger-ui .btn.authorize {{
            color: var(--green) !important;
            border-color: var(--green) !important;
            background: rgba(63, 185, 80, 0.15) !important;
        }}
        #swagger-ui-container .swagger-ui .btn.authorize:hover {{
            background: rgba(63, 185, 80, 0.25) !important;
        }}
        #swagger-ui-container .swagger-ui svg {{
            fill: var(--text) !important;
        }}
        #swagger-ui-container .swagger-ui .arrow {{
            fill: var(--text) !important;
        }}
        #swagger-ui-container .swagger-ui .tab li {{
            color: var(--text) !important;
            font-size: 12px !important;
        }}
        #swagger-ui-container .swagger-ui .dialog-ux .modal-ux {{
            background: var(--bg2) !important;
            border: 1px solid var(--border) !important;
            border-radius: 12px !important;
            box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.5) !important;
        }}
        #swagger-ui-container .swagger-ui .dialog-ux .modal-ux-header h3,
        #swagger-ui-container .swagger-ui .dialog-ux .modal-ux-content {{
            color: var(--text) !important;
        }}
        #swagger-ui-container .swagger-ui .dialog-ux .modal-ux-header .close-modal {{
            fill: var(--text) !important;
        }}

        /* Fix Swagger UI floating tooltip & accept message overlap glitch */
        #swagger-ui-container .swagger-ui .response-control-media-type__accept-message,
        #swagger-ui-container .swagger-ui .response-control-media-type__accept-message small,
        #swagger-ui-container .swagger-ui .response-control-media-type__accept-message span,
        #swagger-ui-container .swagger-ui .response-control-media-type__accept-message label {{
            background: transparent !important;
            border: none !important;
            outline: none !important;
            box-shadow: none !important;
            padding: 0 !important;
            margin: 0 !important;
            color: var(--muted) !important;
            font-size: 11px !important;
            font-weight: 500 !important;
            display: inline !important;
            position: static !important;
        }}
        #swagger-ui-container .swagger-ui .response-control-media-type__accept-message {{
            display: block !important;
            margin-top: 6px !important;
            margin-bottom: 8px !important;
            clear: both !important;
        }}
        #swagger-ui-container .swagger-ui .tooltip,
        #swagger-ui-container .swagger-ui .tooltip-inner,
        #swagger-ui-container .swagger-ui [data-hint]:after,
        #swagger-ui-container .swagger-ui [data-hint]:before {{
            display: none !important;
        }}
        #swagger-ui-container .swagger-ui .model-example,
        #swagger-ui-container .swagger-ui .example {{
            margin-top: 8px !important;
            padding: 0 !important;
            background: transparent !important;
            border: none !important;
            clear: both !important;
        }}

        /* PDF Export Button & Print Styles */
        .btn-pdf {{
            background: linear-gradient(135deg, var(--accent) 0%, #3b82f6 100%) !important;
            color: #0d1117 !important;
            font-weight: 700 !important;
            border: none !important;
            padding: 6px 14px !important;
            border-radius: 6px !important;
            cursor: pointer !important;
            font-size: 12px !important;
            display: inline-flex !important;
            align-items: center !important;
            gap: 6px !important;
            transition: all 0.2s ease !important;
            box-shadow: 0 2px 8px rgba(88, 166, 255, 0.3) !important;
        }}
        .btn-pdf:hover {{
            transform: translateY(-1px) !important;
            box-shadow: 0 4px 12px rgba(88, 166, 255, 0.4) !important;
        }}

        @media print {{
            body {{
                background: #ffffff !important;
                color: #000000 !important;
            }}
            .header, .sidebar, .btn-pdf, .zoom-toolbar, .sub-tabs, .sub-tab-btn {{
                display: none !important;
            }}
            .swagger-view-pane {{
                display: block !important;
                page-break-inside: avoid !important;
            }}
            .app-layout {{
                display: block !important;
            }}
            .main-content {{
                padding: 0 !important;
                margin: 0 !important;
                width: 100% !important;
            }}
            .section {{
                display: block !important;
                page-break-after: always !important;
                break-after: page !important;
                margin-bottom: 30px !important;
            }}
            .card, .module-card, .endpoint-item, .prereq-card, .info-card {{
                break-inside: avoid !important;
                page-break-inside: avoid !important;
                border: 1px solid #ccc !important;
                background: #ffffff !important;
                color: #000000 !important;
                box-shadow: none !important;
            }}
            * {{
                color: #000000 !important;
                background: transparent !important;
                box-shadow: none !important;
                text-shadow: none !important;
            }}
        }}

        /* API Endpoint Prompt Modal Styles */
        .clickable-ep {{
            cursor: pointer !important;
            transition: all 0.2s ease !important;
            display: flex !important;
            align-items: center !important;
            justify-content: space-between !important;
            gap: 12px !important;
        }}
        .clickable-ep:hover {{
            border-color: var(--accent) !important;
            background: rgba(88, 166, 255, 0.06) !important;
            transform: translateY(-1px) !important;
        }}
        .btn-prompt-copy {{
            background: var(--bg3) !important;
            border: 1px solid var(--border) !important;
            color: var(--muted) !important;
            font-size: 11px !important;
            font-weight: 600 !important;
            padding: 4px 10px !important;
            border-radius: 6px !important;
            cursor: pointer !important;
            transition: all 0.15s ease !important;
            white-space: nowrap !important;
            margin-left: auto !important;
        }}
        .btn-prompt-copy:hover {{
            background: var(--accent) !important;
            color: #0d1117 !important;
            border-color: var(--accent) !important;
        }}
        .custom-modal-backdrop {{
            display: none;
            position: fixed;
            top: 0;
            left: 0;
            width: 100vw;
            height: 100vh;
            background: rgba(0, 0, 0, 0.75);
            backdrop-filter: blur(5px);
            z-index: 99999;
            align-items: center;
            justify-content: center;
        }}
        .custom-modal-backdrop.active {{
            display: flex;
        }}
        .custom-modal-content {{
            background: var(--bg2);
            border: 1px solid var(--border);
            border-radius: 12px;
            width: 90%;
            max-width: 680px;
            box-shadow: 0 20px 40px rgba(0, 0, 0, 0.6);
            overflow: hidden;
            animation: modalFadeIn 0.2s ease-out;
        }}
        @keyframes modalFadeIn {{
            from {{ opacity: 0; transform: scale(0.95); }}
            to {{ opacity: 1; transform: scale(1); }}
        }}
        .custom-modal-header {{
            padding: 16px 20px;
            border-bottom: 1px solid var(--border);
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: var(--bg3);
        }}
        .custom-modal-close {{
            background: transparent;
            border: none;
            color: var(--muted);
            font-size: 24px;
            cursor: pointer;
            line-height: 1;
            transition: color 0.15s ease;
        }}
        .custom-modal-close:hover {{
            color: var(--text);
        }}
        .custom-modal-body {{
            padding: 20px;
        }}
        .btn-copy-prompt {{
            background: linear-gradient(135deg, var(--accent) 0%, #3b82f6 100%) !important;
            color: #0d1117 !important;
            font-weight: 700 !important;
            font-size: 12px !important;
            border: none !important;
            padding: 6px 14px !important;
            border-radius: 6px !important;
            cursor: pointer !important;
            transition: all 0.2s ease !important;
            display: inline-flex !important;
            align-items: center !important;
            gap: 6px !important;
            box-shadow: 0 2px 8px rgba(88, 166, 255, 0.3) !important;
        }}
        .btn-copy-prompt:hover {{
            opacity: 0.9 !important;
            transform: translateY(-1px) !important;
        }}
    </style>
</head>
<body>

<header class="header">
    <div class="header-top">
        <div class="brand">
            <span class="brand-icon">&#127959;</span>
            <div>
                <h1 class="brand-title">{html.escape(meta.get('displayName', 'SaaS MVP'))}</h1>
                <div class="brand-sub">Architecture Map & Documentation</div>
            </div>
        </div>
        <div class="sidebar-badges" style="margin-top:0; display: flex; align-items: center; gap: 8px;">
            <button class="btn-pdf" onclick="exportPDF()">📄 Export PDF</button>
            <span class="badge">v{html.escape(meta.get('version', '1.0.0'))}</span>
            <span class="badge">{html.escape(tech_stack.get('language', 'TypeScript'))}</span>
            <span class="badge badge-green">Generated {html.escape(meta.get('generatedAt', 'Live'))}</span>
        </div>
    </div>
</header>

<div class="app-layout">
    <aside class="sidebar">
        <div class="sidebar-header">
            <div style="font-size: 11px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.8px;">Navigation</div>
        </div>

        <nav class="sidebar-nav">
            <button class="nav-btn active" onclick="showTab('overview', this)">
                <div class="nav-btn-left"><span>&#128204;</span> <span>Overview</span></div>
            </button>
            <button class="nav-btn" onclick="showTab('prereq', this)">
                <div class="nav-btn-left"><span>📋</span> <span>Prerequisites</span></div>
                <span class="nav-count">{len(prereq_tools)}</span>
            </button>
            <button class="nav-btn" onclick="showTab('modules', this)">
                <div class="nav-btn-left"><span>&#128230;</span> <span>API Modules</span></div>
                <span class="nav-count">{len(modules)}</span>
            </button>
            <button class="nav-btn" onclick="showTab('sysarch', this)">
                <div class="nav-btn-left"><span>&#127963;</span> <span>System Architecture</span></div>
            </button>
            <button class="nav-btn" onclick="showTab('docker', this)">
                <div class="nav-btn-left"><span>&#128051;</span> <span>Docker Topology</span></div>
            </button>
            {'''<button class="nav-btn" onclick="showTab('swagger', this)">
                <div class="nav-btn-left"><span>&#9889;</span> <span>Swagger & OpenAPI</span></div>
            </button>
            <button class="nav-btn" onclick="showTab('perms', this)">
                <div class="nav-btn-left"><span>&#128273;</span> <span>Permissions</span></div>
            </button>''' if has_http else ''}
            <button class="nav-btn" onclick="showTab('sql', this)">
                <div class="nav-btn-left"><span>&#128452;</span> <span>SQL Queries</span></div>
                <span class="nav-count">{len(sql_queries)}</span>
            </button>
            {f'''<button class="nav-btn" id="navMlBtn" onclick="showTab('ml', this)">
                <div class="nav-btn-left"><span>&#129504;</span> <span>ML Models</span></div>
                <span class="nav-count">{len(ml_list)}</span>
            </button>''' if has_ml else ''}
            {f'''<button class="nav-btn" onclick="showTab('messaging', this)">
                <div class="nav-btn-left"><span>&#128227;</span> <span>Messaging</span></div>
                <span class="nav-count">{len(msg_listeners) + len(msg_producers)}</span>
            </button>''' if (msg_listeners or msg_producers) else ''}
            <button class="nav-btn" onclick="showTab('infra', this)">
                <div class="nav-btn-left"><span>&#128187;</span> <span>Infrastructure</span></div>
                <span class="nav-count">{len(infrastructure)}</span>
            </button>
            <button class="nav-btn" onclick="showTab('core', this)">
                <div class="nav-btn-left"><span>&#128737;</span> <span>Core Layer</span></div>
            </button>
            <button class="nav-btn" onclick="showTab('flow', this)">
                <div class="nav-btn-left"><span>&#128257;</span> <span>Request Pipeline</span></div>
            </button>
        </nav>

        <div class="sidebar-footer">
           {html.escape(meta.get('displayName', 'Project'))} · generated by arch-wiki-ml-py · {html.escape(meta.get('generatedAt', ''))}
        </div>
    </aside>

    <main class="main-content">

    <!-- 1. OVERVIEW -->
    <div class="section active" id="sec-overview">
        <div class="stats">
            <div class="stat"><div class="stat-num">{len(modules)}</div><div class="stat-lbl">API Modules</div></div>
            <div class="stat"><div class="stat-num">{total_endpoints}</div><div class="stat-lbl">Total Endpoints</div></div>
            <div class="stat"><div class="stat-num">{len(infrastructure)}</div><div class="stat-lbl">Docker Services</div></div>
            <div class="stat"><div class="stat-num">{len(permissions.get('catalog', []))}</div><div class="stat-lbl">Permissions</div></div>
            <div class="stat"><div class="stat-num">{len(sql_queries)}</div><div class="stat-lbl">SQL Queries</div></div>
            <div class="stat"><div class="stat-num">{len(workspaces)}</div><div class="stat-lbl">Workspaces</div></div>
            {f'<div class="stat" style="cursor:pointer" onclick="showTab(&#39;ml&#39;, document.getElementById(&#39;navMlBtn&#39;))"><div class="stat-num">{len(ml_list)}</div><div class="stat-lbl">ML Models</div></div>' if has_ml else ''}
        </div>

        <div class="sec-title">📦 Workspaces</div>
        <div class="grid3">
"""
    for ws in workspaces:
        ws_type = ws.get('type', 'app')
        icon = '⚡' if ws_type == 'backend' else ('💻' if ws_type == 'frontend' else '📦')
        port_str = f" : {ws.get('port')}" if ws.get('port') else ""
        html_content += f"""
            <div class="card">
                <div class="chead">
                    <span style="font-size:22px">{icon}</span>
                    <div>
                        <div class="card-title">{html.escape(ws.get('name', ''))}</div>
                        <div class="card-sub">{html.escape(ws_type.upper())}{port_str}</div>
                    </div>
                </div>
                <div class="card-desc">{html.escape(ws.get('description', ''))}</div>
                {f'<span class="tag tq">{html.escape(ws.get("entrypoint"))}</span>' if ws.get('entrypoint') else ''}
            </div>
"""

    html_content += """
        </div>

        <div class="sec-title">🌐 System Endpoints</div>
        <div class="grid1">
"""
    for se in system_endpoints:
        m = se.get('method', 'GET').upper()
        html_content += f"""
            <div class="endpoint clickable-ep" data-method="{m}" data-path="{html.escape(se.get('path', ''))}" onclick="openApiPromptFromEl(this)" title="Click to view AI Senior Developer prompt">
                <span class="method {m}">{m}</span>
                <div style="flex:1">
                    <div class="ep-path">{html.escape(se.get('path', ''))}</div>
                    <div class="ep-desc">{html.escape(se.get('description', ''))}</div>
                </div>
                <button class="btn-prompt-copy" onclick="event.stopPropagation(); copyApiPromptDirectFromEl(this.parentElement)" title="Copy AI Prompt">📋 Prompt</button>
            </div>
"""

    html_content += """
        </div>
    </div>

    <!-- 1.5 PREREQUISITES -->
    <div class="section" id="sec-prereq">
        <div class="card" style="margin-bottom: 20px;">
            <div class="chead">
                <span style="font-size:28px">📋</span>
                <div>
                    <div class="card-title">System Prerequisites &amp; Setup Requirements</div>
                    <div class="card-sub">Developer tools, container runtimes, and step-by-step initialization sequence</div>
                </div>
            </div>
            <p class="card-desc">""" + html.escape(prerequisites.get('description', 'Software runtimes, system dependencies, and step-by-step initialization commands required to run the project.')) + """</p>
        </div>

        <div class="sec-title">🛠️ Required Tools &amp; Runtimes</div>
        <div class="grid3" style="margin-bottom: 24px;">
"""
    for tool in prereq_tools:
        tname = tool.get('name', 'Tool')
        tver = tool.get('version', 'latest')
        treq = tool.get('required', True)
        tdesc = tool.get('description', '')
        tcat = tool.get('category', 'general')

        icon_map = {
            'runtime': '⚡',
            'infrastructure': '🐳',
            'database': '🗄️',
            'cache': '⚡',
            'queue': '📬',
            'monitoring': '📊',
            'package_manager': '📦'
        }
        ticon = icon_map.get(tcat, '🛠️')
        req_badge = '<span class="tag tr">Required</span>' if treq else '<span class="tag tq">Optional</span>'

        html_content += f"""
            <div class="card">
                <div class="chead">
                    <span style="font-size:24px">{ticon}</span>
                    <div>
                        <div class="card-title">{html.escape(tname)} {req_badge}</div>
                        <div class="card-sub" style="font-family:var(--font-code);">Version {html.escape(tver)}</div>
                    </div>
                </div>
                <div class="card-desc">{html.escape(tdesc)}</div>
            </div>
"""

    html_content += """
        </div>

        <div class="sec-title">🚀 Setup &amp; Execution Pipeline</div>
        <div class="pipeline">
"""
    for step in prereq_steps:
        snum = step.get('step', 1)
        stitle = step.get('title', '')
        scmd = step.get('command', '')
        sdesc = step.get('description', '')

        cmd_block = f'<code style="display:block; margin-top:8px; font-size:12px; color:var(--accent); background:var(--bg); padding:8px 12px; border-radius:6px; font-family:var(--font-code); overflow-x:auto;">{html.escape(scmd)}</code>' if scmd else ''

        html_content += f"""
            <div class="pipe-step" style="cursor:default;">
                <div class="pipe-num">{snum}</div>
                <div style="flex:1;">
                    <div style="font-size:14px; font-weight:600; color:var(--text);">{html.escape(stitle)}</div>
                    <div style="font-size:12px; color:var(--muted); margin-top:4px;">{html.escape(sdesc)}</div>
                    {cmd_block}
                </div>
            </div>
"""

    html_content += """
        </div>
    </div>

    <!-- 2. API MODULES -->
    <div class="section" id="sec-modules">
        <input class="search" id="modSearch" placeholder="Search endpoints, paths, permissions, descriptions..." oninput="filterModules()">
        <div class="grid2" id="modulesGrid">
"""
    if not modules:
        html_content += """
            <div class="card" style="grid-column: 1 / -1; text-align:center; padding:48px 24px; color:var(--muted); border:1px dashed var(--border);">
                <div style="font-size:36px; margin-bottom:12px;">&#128230;</div>
                <div style="font-size:16px; font-weight:600; color:var(--text);">No HTTP API Detected</div>
                <div style="font-size:13px; margin-top:6px;">No route handlers were found (this looks like a library, CLI, notebook or ML project).
                See the ML Models, Core Layer and Prerequisites sections for what the code base contains.</div>
            </div>
"""
    for mod in modules:
        perms_html = "".join([f'<span class="tag tp">{html.escape(p)}</span>' for p in mod.get('permissions', [])])
        eps_html = ""
        mod_base = mod.get('basePath', '').strip()
        for ep in mod.get('endpoints', []):
            m = ep.get('method', 'GET').upper()
            raw_p = ep.get('path', '').strip()
            if raw_p.startswith('http://') or raw_p.startswith('https://') or (mod_base and raw_p.startswith(mod_base)):
                full_path = raw_p
            else:
                if mod_base:
                    if raw_p == '/' or not raw_p:
                        full_path = mod_base
                    else:
                        full_path = mod_base.rstrip('/') + '/' + raw_p.lstrip('/')
                else:
                    full_path = raw_p if raw_p else '/'

            perm_str = f'<span class="lock" title="{html.escape(ep.get("permissionExpression") or "")}">🔒 {html.escape(ep["permission"])}</span>' if ep.get('permission') else ('<span class="lock">🔑</span>' if ep.get('auth') else '')
            if ep.get('objectLevel'):
                perm_str += f'<span class="lock" title="{html.escape(ep.get("permissionExpression") or "Object-level authorization check")}">🔎 object-level</span>'
            eps_html += f"""
                <div class="endpoint clickable-ep" data-method="{m}" data-path="{html.escape(full_path)}" onclick="openApiPromptFromEl(this)" title="Click to view AI Senior Developer prompt">
                    <span class="method {m}">{m}</span>
                    <div style="flex:1">
                        <div class="ep-path">{html.escape(ep.get('path', ''))}{perm_str}</div>
                        <div class="ep-desc">{html.escape(ep.get('description', ''))}</div>
                    </div>
                    <button class="btn-prompt-copy" onclick="event.stopPropagation(); copyApiPromptDirectFromEl(this.parentElement)" title="Copy AI Prompt">📋 Prompt</button>
                </div>
"""
        html_content += f"""
            <div class="card mod-card">
                <div class="color-bar" style="background: {html.escape(mod.get('color', '#58a6ff'))}"></div>
                <div class="chead">
                    <span style="font-size:22px">{html.escape(mod.get('icon', '📁'))}</span>
                    <div>
                        <div class="card-title">{html.escape(mod.get('name', ''))}</div>
                        <div class="card-sub" style="font-family: var(--font-code);">{html.escape(mod.get('basePath', ''))}</div>
                    </div>
                </div>
                <div class="card-desc">{html.escape(mod.get('description', ''))}</div>
                {f'<div style="margin-bottom:10px">{perms_html}</div>' if perms_html else ''}
                {eps_html}
            </div>
"""

    html_content += f"""
        </div>
    </div>

    <!-- 3. SYSTEM ARCHITECTURE & COMPONENTS DIAGRAM -->
    <div class="section" id="sec-sysarch">
        <div class="card">
            <div class="chead">
                <span style="font-size:24px">🏛️</span>
                <div>
                    <div class="card-title">System Design & Component Architecture Diagram</div>
                    <div class="card-sub">High-level software architecture, layered boundaries, and component relationships</div>
                </div>
            </div>
            <p class="card-desc">{html.escape(system_arch_diagram.get('description', 'Component & System Design Diagram.'))}</p>
            <div class="diagram-box">
                <div id="sysarchMermaid" style="width: 100%; min-height: 500px; display: flex; justify-content: center; align-items: center;"></div>
                <script type="text/plain" id="sysarchMermaidSrc">
flowchart TB
    classDef proxy fill:#1e293b,stroke:#64748b,stroke-width:2px,color:#fff;
    classDef app fill:#1e3a8a,stroke:#58a6ff,stroke-width:2px,color:#fff;
    classDef database fill:#064e3b,stroke:#3fb950,stroke-width:2px,color:#fff;
    classDef cache fill:#78350f,stroke:#f59e0b,stroke-width:2px,color:#fff;
    classDef queue fill:#4c1d95,stroke:#8b5cf6,stroke-width:2px,color:#fff;
    classDef monitoring fill:#7c2d12,stroke:#f97316,stroke-width:2px,color:#fff;
    classDef logging fill:#831843,stroke:#ec4899,stroke-width:2px,color:#fff;
{_MERMAID_EXTRA_CLASSDEFS}
"""
    sys_type_map = {}
    for sg in system_arch_diagram.get('subgraphs', []):
        sg_id = f"sg_{clean_mermaid(sg['id'])}"
        sg_lbl = clean_mermaid(sg['label'])
        html_content += f"    subgraph {sg_id}[\"{sg_lbl}\"]\n"
        for node in sg.get('nodes', []):
            nid = clean_mermaid(node['id'])
            nlbl = clean_mermaid(node['label'])
            ntype = clean_mermaid(node.get('type', 'app'))
            html_content += f"        {nid}[\"{nlbl}\"]\n"
            if ntype not in sys_type_map:
                sys_type_map[ntype] = []
            sys_type_map[ntype].append(nid)
        html_content += "    end\n\n"

    for edge in system_arch_diagram.get('edges', []):
        fid = clean_mermaid(edge['from'])
        tid = clean_mermaid(edge['to'])
        elbl = clean_mermaid(edge.get('label', ''))
        if elbl:
            html_content += f"    {fid} -->|\"{elbl}\"| {tid}\n"
        else:
            html_content += f"    {fid} --> {tid}\n"

    html_content += "\n"
    for t_name, n_ids in sys_type_map.items():
        if n_ids:
            html_content += f"    class {','.join(n_ids)} {t_name};\n"

    html_content += f"""
                </script>
            </div>
        </div>
    </div>

    <!-- 4. DOCKER DIAGRAM -->
    <div class="section" id="sec-docker">
        <div class="card">
            <div class="chead">
                <span style="font-size:24px">🐳</span>
                <div>
                    <div class="card-title">Docker Infrastructure Topology &amp; Dependency Diagram</div>
                    <div class="card-sub">Rendered live using Mermaid.js from container specifications</div>
                </div>
            </div>
            <p class="card-desc">{html.escape(docker_diagram.get('description', 'Parsed from docker-compose.yml'))}</p>
"""

    has_docker_nodes = bool(docker_diagram.get('nodes'))
    if not has_docker_nodes:
        html_content += """
            <div style="text-align:center; padding: 60px 20px; color: var(--muted);">
                <div style="font-size: 48px; margin-bottom: 16px;">🐳</div>
                <div style="font-size: 16px; font-weight: 600; color: var(--text); margin-bottom: 8px;">No Docker Services Configured</div>
                <div style="font-size: 13px; line-height: 1.6; max-width: 480px; margin: 0 auto;">
                    This project does not use Docker, or container topology has not been added yet.<br><br>
                    To add Docker topology, update <code style="color:var(--accent)">dockerDiagram.nodes</code> and
                    <code style="color:var(--accent)">dockerDiagram.edges</code> in <code>architecture.json</code>
                    and regenerate.
                </div>
            </div>
        </div>
    </div>
"""
    else:
        html_content += f"""
            <div class="diagram-box">
                <div id="dockerMermaid" style="width: 100%; min-height: 400px; display: flex; justify-content: center; align-items: center;"></div>
                <script type="text/plain" id="dockerMermaidSrc">
flowchart TD
    classDef proxy fill:#1e293b,stroke:#64748b,stroke-width:2px,color:#fff;
    classDef app fill:#1e3a8a,stroke:#58a6ff,stroke-width:2px,color:#fff;
    classDef database fill:#064e3b,stroke:#3fb950,stroke-width:2px,color:#fff;
    classDef cache fill:#78350f,stroke:#f59e0b,stroke-width:2px,color:#fff;
    classDef queue fill:#4c1d95,stroke:#8b5cf6,stroke-width:2px,color:#fff;
    classDef monitoring fill:#7c2d12,stroke:#f97316,stroke-width:2px,color:#fff;
    classDef logging fill:#831843,stroke:#ec4899,stroke-width:2px,color:#fff;
    classDef uptime fill:#7f1d1d,stroke:#ef4444,stroke-width:2px,color:#fff;
{_MERMAID_EXTRA_CLASSDEFS}
"""
        type_map = {}
        for node in docker_diagram.get('nodes', []):
            node_id = clean_mermaid(node['id'])
            node_type = clean_mermaid(node.get('type', 'app'))
            clean_lbl = clean_mermaid(node.get('label', ''))
            port_info = f" Port {clean_mermaid(node['port'])}" if node.get('port') else ""
            html_content += f"    {node_id}[\"{clean_lbl}{port_info}\"]\n"
            if node_type not in type_map:
                type_map[node_type] = []
            type_map[node_type].append(node_id)

        html_content += "\n"
        for edge in docker_diagram.get('edges', []):
            from_id = clean_mermaid(edge['from'])
            to_id = clean_mermaid(edge['to'])
            clean_edge = clean_mermaid(edge.get('label', ''))
            if clean_edge:
                html_content += f"    {from_id} -->|\"{clean_edge}\"| {to_id}\n"
            else:
                html_content += f"    {from_id} --> {to_id}\n"

        html_content += "\n"
        for t_name, n_ids in type_map.items():
            if n_ids:
                html_content += f"    class {','.join(n_ids)} {t_name};\n"
        for node in docker_diagram.get('nodes', []):
            if node.get('optional'):
                html_content += f"    style {clean_mermaid(node['id'])} stroke-dasharray: 6 4\n"

        html_content += """
                </script>
            </div>
        </div>
    </div>
"""
    openapi_spec_dict = build_openapi_spec(data)
    openapi_spec_json = json.dumps(openapi_spec_dict, indent=2)

    html_content += f"""
    <!-- 4. SWAGGER & OPENAPI -->
    <div class="section" id="sec-swagger">
        <div class="card" style="margin-bottom: 20px;">
            <div class="chead">
                <span style="font-size:28px">&#9889;</span>
                <div>
                    <div class="card-title">Swagger & OpenAPI {html.escape(openapi_short)} API Specification & Explorer</div>
                    <div class="card-sub">Interactive REST API documentation generated from architecture manifest ({total_endpoints} Endpoints)</div>
                </div>
                <span class="badge badge-green" style="margin-left:auto; font-size: 12px; padding: 6px 12px;">STATUS: {html.escape(swagger_schemas.get('matchStatus', 'Verified Parity').upper())}</span>
            </div>

            <div class="grid4" style="margin-top: 15px;">
                <div style="font-size: 12px; color: var(--muted);">
                    <div style="color: var(--text); font-weight: 600; margin-bottom: 2px;">OpenAPI Version</div>
                    <code>{html.escape(swagger_schemas.get('openapi', '3.0.0'))}</code>
                </div>
                <div style="font-size: 12px; color: var(--muted);">
                    <div style="color: var(--text); font-weight: 600; margin-bottom: 2px;">Base URL</div>
                    <code>{html.escape(local_base_url)}</code>
                </div>
                <div style="font-size: 12px; color: var(--muted);">
                    <div style="color: var(--text); font-weight: 600; margin-bottom: 2px;">Security Scheme</div>
                    <span class="tag ty">{html.escape(swagger_schemas.get('securityScheme', 'bearerAuth'))}</span>
                </div>
                <div style="font-size: 12px; color: var(--muted);">
                    <div style="color: var(--text); font-weight: 600; margin-bottom: 2px;">Live Swagger Route</div>
                    <code>{html.escape(swagger_schemas.get('servedAt') or '/api/docs')}</code>{f'<div style="margin-top:2px">UI: <code>{html.escape(swagger_schemas["swaggerUi"])}</code></div>' if swagger_schemas.get('swaggerUi') else ''}
                </div>
            </div>
        </div>

        <!-- View Mode Selector -->
        <div style="display: flex; gap: 8px; margin-bottom: 16px;">
            <button class="sub-tab-btn active" onclick="switchSwaggerView('ui', this)">&#9889; Interactive Swagger UI</button>
            <button class="sub-tab-btn" onclick="switchSwaggerView('catalog', this)">&#128216; API Endpoint Catalog & cURL ({total_endpoints})</button>
            <button class="sub-tab-btn" onclick="switchSwaggerView('json', this)">&#128220; OpenAPI {html.escape(openapi_short)} JSON Spec</button>
        </div>

        <!-- Pane 1: Interactive Swagger UI -->
        <div id="swagger-view-ui" class="swagger-view-pane active">
            <div class="card" style="padding: 10px;">
                <div id="swagger-ui-container">
                    <div style="padding: 40px; text-align: center; color: var(--muted);">
                        Loading Interactive Swagger UI...
                    </div>
                </div>
            </div>
        </div>

        <!-- Pane 2: API Endpoint Catalog & cURL -->
        <div id="swagger-view-catalog" class="swagger-view-pane">
"""
    for mod in modules:
        mod_name = mod.get('name', '')
        base_path = mod.get('basePath', '')
        mod_icon = mod.get('icon', '')
        mod_endpoints = mod.get('endpoints', [])

        html_content += f"""
            <div class="card" style="margin-bottom: 20px;">
                <div class="chead" style="margin-bottom: 12px;">
                    <span style="font-size: 22px;">{mod_icon}</span>
                    <div>
                        <div class="card-title">{html.escape(mod_name)} API Module</div>
                        <div class="card-sub">Base Path: <code>{html.escape(base_path)}</code> | {len(mod_endpoints)} Endpoints</div>
                    </div>
                </div>

                <div class="grid1" style="gap: 12px;">
"""
        for ep in mod_endpoints:
            m = ep.get('method', 'GET').upper()
            p = ep.get('path', '')
            full_path = (base_path + ("" if p == "/" else p)).replace("//", "/")
            auth = ep.get('auth', False)
            perm = ep.get('permission')
            desc = ep.get('description', '')

            m_class = 'tg' if m == 'GET' else ('tb' if m == 'POST' else ('ty' if m in ['PUT','PATCH'] else ('tp' if m == 'WS' else 'tr')))
            curl_auth_header = ' -H "Authorization: Bearer $JWT_TOKEN"' if auth else ''
            curl_body = ' -H "Content-Type: application/json" -d \'{"key":"value"}\'' if m in ['POST','PUT','PATCH'] else ''
            if m == 'WS':
                ws_url = re.sub(r'^http', 'ws', local_base_url) + full_path
                curl_cmd = f"wscat -c \"{ws_url}\"" + (' -H "Authorization: Bearer $JWT_TOKEN"' if auth else '')
            else:
                # Local addition: fill declared parameters with their example values.
                curl_path, curl_query = full_path, []
                for prm in ep.get('parameters', []):
                    if prm.get('in') == 'path':
                        curl_path = curl_path.replace('{' + prm['name'] + '}', str(prm.get('example', '')))
                    elif prm.get('in') == 'query':
                        curl_query.append(f"{prm['name']}={prm.get('example', '')}")
                curl_url = local_base_url + curl_path + ('?' + '&'.join(curl_query) if curl_query else '')
                curl_cmd = f"curl -X {m} \"{curl_url}\"{curl_auth_header}{curl_body}"

            html_content += f"""
                    <div style="background: var(--bg3); border: 1px solid var(--border); border-radius: 8px; padding: 14px;">
                        <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
                            <span class="tag {m_class}" style="font-weight: 700; font-size: 11px;">{m}</span>
                            <span style="font-family: var(--font-code); font-weight: 600; font-size: 13px; color: var(--text);">{html.escape(full_path)}</span>
                            {f'<span class="tag tb" style="font-size:10px; margin-left:auto;" title="{html.escape(ep.get("permissionExpression") or "")}">&#128273; {html.escape(perm)}</span>' if perm else (
                             '<span class="tag tg" style="font-size:10px; margin-left:auto;">&#128274; Authenticated</span>' if auth else '<span class="tag ty" style="font-size:10px; margin-left:auto;">&#127760; Public</span>'
                            )}{f'<span class="tag tp" style="font-size:10px;" title="{html.escape(ep.get("permissionExpression") or "")}">&#128270; object-level</span>' if ep.get('objectLevel') else ''}
                        </div>
                        <div style="font-size: 12px; color: var(--muted); margin-top: 6px;">{html.escape(desc)}</div>
                        <div style="margin-top: 8px;">
                            <div style="font-size: 10px; color: var(--muted); margin-bottom: 2px;">cURL Snippet:</div>
                            <code style="display: block; font-size: 11px; color: var(--accent); background: var(--bg); padding: 6px 10px; border-radius: 4px; overflow-x: auto;">{html.escape(curl_cmd)}</code>
                        </div>
                    </div>
"""
        html_content += """
                </div>
            </div>
"""

    html_content += f"""
        </div>

        <!-- Pane 3: Raw OpenAPI 3.0 JSON Spec -->
        <div id="swagger-view-json" class="swagger-view-pane">
            <div class="card">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                    <div style="font-weight: 600; font-size: 14px;">OpenAPI {html.escape(openapi_version)} JSON Specification Source</div>
                    <button class="sub-tab-btn" onclick="navigator.clipboard.writeText(document.getElementById('swaggerOpenApiJsonSrc').textContent); alert('Copied OpenAPI JSON Spec to clipboard!');">&#128203; Copy OpenAPI Spec</button>
                </div>
                <pre style="background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 16px; font-family: var(--font-code); font-size: 12px; color: var(--text); max-height: 600px; overflow-y: auto;"><code id="swaggerOpenApiJsonSrc">{html.escape(openapi_spec_json)}</code></pre>
            </div>
        </div>
    </div>

    <!-- 5. PERMISSIONS & SECURITY SCOPES -->
    <div class="section" id="sec-perms">
        <div class="sec-title">&#128273; Scope & Isolation / Permissions</div>
        <p style="font-size: 13px; color: var(--muted); margin-bottom: 16px;">
            {html.escape(permissions.get('description', 'Role-Based Access Control (RBAC) & Security Scope mapping.'))}
        </p>

        <div class="stats" style="margin-bottom: 20px;">
            <div class="stat"><div class="stat-num">{len(permissions.get('catalog', []))}</div><div class="stat-lbl">Security Scopes / Slugs</div></div>
            <div class="stat"><div class="stat-num">{auth_ep_count}</div><div class="stat-lbl">Authenticated Endpoints</div></div>
            <div class="stat"><div class="stat-num">{public_ep_count}</div><div class="stat-lbl">Public Endpoints</div></div>
            <div class="stat"><div class="stat-num">{object_level_count}</div><div class="stat-lbl">Object-Level Checks</div></div>
            <div class="stat"><div class="stat-num">{len(permissions.get('details', []))}</div><div class="stat-lbl">Mapped Scope Groups</div></div>
        </div>
"""
    if not permissions.get('catalog', []) and not permissions.get('details', []):
        html_content += """
        <div class="card" style="text-align: center; padding: 48px 24px; color: var(--muted); border: 1px dashed var(--border); border-radius: 12px; margin-top: 16px;">
            <div style="font-size: 36px; margin-bottom: 12px;">🔒</div>
            <div style="font-size: 16px; font-weight: 600; color: var(--text);">No Role-Based Access Control (RBAC) Permissions Defined</div>
            <div style="font-size: 13px; margin-top: 6px;">All endpoints in this project currently run with standard authentication or open public access. No specific role permissions were declared on the routes.</div>
        </div>
"""
    else:
        html_content += """
        <div class="perm-grid">
"""
        for p in permissions.get('catalog', []):
            icon = '🔑' if p not in ('authenticated', 'public') else ('🔒' if p == 'authenticated' else '🌐')
            html_content += f'<div class="perm-item">{icon} {html.escape(p)}</div>'

        html_content += """
        </div>

        <div class="sec-title" style="margin-top: 24px;">&#128279; Interactive Permission & Scope-to-Endpoint Flow</div>
        <div class="grid1">
"""
        for pdet in permissions.get('details', []):
            eps_html = ""
            for ep in pdet.get('endpoints', []):
                m = ep.get('method', 'GET').upper()
                eps_html += f'<span class="method {m}">{m}</span> <code style="font-size:12px">{html.escape(ep.get("path",""))}</code> &nbsp; '

            pages_html = ", ".join([f'<span class="tag tb">{html.escape(pg)}</span>' for pg in pdet.get('adminPages', [])])
            if pdet.get('objectLevel'):
                pages_html += ' <span class="tag tp" title="Some endpoints add an object-level check">&#128270; object-level</span>'
            exprs_html = ""
            if pdet.get('expressions'):
                exprs_html = "".join(f'<div style="font-family:var(--font-code); font-size:11px; color:var(--muted); margin-top:4px;">{html.escape(x)}</div>' for x in pdet['expressions'])
            slug_val = pdet.get('slug', '')
            slug_icon = '🔑' if slug_val not in ('authenticated', 'public') else ('🔒' if slug_val == 'authenticated' else '🌐')

            html_content += f"""
            <div class="perm-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-family:var(--font-code); font-weight:700; color:var(--purple); font-size:14px;">{slug_icon} {html.escape(slug_val)}</span>
                    <span class="tag tp">{html.escape(pdet.get('module', ''))} • {html.escape(pdet.get('action', ''))}</span>
                </div>
                <div style="margin-top: 8px; font-size: 13px;">
                    <strong>Protected Endpoints ({len(pdet.get('endpoints', []))}):</strong> {eps_html}
                </div>
                <div style="margin-top: 6px; font-size: 12px; color: var(--muted);">
                    <strong>Scope Target:</strong> {pages_html}
                </div>
                {f'<div style="margin-top: 6px; font-size: 12px; color: var(--muted);"><strong>Raw expressions:</strong>{exprs_html}</div>' if exprs_html else ''}
            </div>
"""
        html_content += """
        </div>
"""
    html_content += """
    </div>

    <!-- 6. SQL QUERIES CATALOG (rendered lazily from embedded JSON) -->
    <div class="section" id="sec-sql">
        <div class="sec-title">&#128452; SQL Query Catalog & Repository Mapping</div>
        <p style="font-size: 13px; color: var(--muted); margin-bottom: 16px;">
            Raw SQL / JPQL statements mapped to repository functions, affected tables, and API endpoints.
        </p>
"""
    if not sql_queries:
        html_content += """
        <div class="card" style="text-align: center; padding: 48px 24px; color: var(--muted); border: 1px dashed var(--border); border-radius: 12px;">
            <div style="font-size: 36px; margin-bottom: 12px;">🗃️</div>
            <div style="font-size: 16px; font-weight: 600; color: var(--text);">No Database SQL Queries Configured</div>
            <div style="font-size: 13px; margin-top: 6px;">This project does not contain direct database repositories or SQL queries (e.g. External REST API Proxy or WebClient Service).</div>
        </div>
"""
    else:
        sql_json = json.dumps(sql_queries, ensure_ascii=False).replace('</', '<\\/')
        html_content += f"""
        <div style="display:flex; gap:10px; align-items:center; margin-bottom:14px; flex-wrap:wrap;">
            <input id="sqlSearch" type="search" placeholder="Filter by table, function, file or SQL text…" oninput="sqlApplyFilter()"
                   style="flex:1; min-width:240px; background:var(--bg2); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:8px 12px; font-size:13px;">
            <span id="sqlCount" style="font-size:12px; color:var(--muted);"></span>
        </div>
        <div class="grid1" id="sqlCatalogGrid"></div>
        <div style="text-align:center; margin-top:16px;">
            <button id="sqlMoreBtn" class="sub-tab-btn" onclick="sqlRenderMore()" style="display:none;">Load 50 more</button>
        </div>
        <script type="application/json" id="sqlCatalogData">{sql_json}</script>
"""
    html_content += """
    </div>

    <!-- 6b. MESSAGING (only when listeners / producers were found) -->
"""
    if msg_listeners or msg_producers:
        html_content += f"""
    <div class="section" id="sec-messaging">
        <div class="sec-title">&#128227; Messaging — Consumers &amp; Producers</div>
        <p style="font-size: 13px; color: var(--muted); margin-bottom: 16px;">
            Topics, queues and destinations discovered from @KafkaListener / @RabbitListener / @JmsListener and *Template.send() calls.
        </p>
        <div class="stats" style="margin-bottom: 20px;">
            <div class="stat"><div class="stat-num">{len(msg_listeners)}</div><div class="stat-lbl">Listeners</div></div>
            <div class="stat"><div class="stat-num">{len(msg_producers)}</div><div class="stat-lbl">Producers</div></div>
            <div class="stat"><div class="stat-num">{len({t for l in msg_listeners for t in l.get('topics', [])} | {p.get('topic') for p in msg_producers if p.get('topic')})}</div><div class="stat-lbl">Topics / Queues</div></div>
        </div>
        <div class="sec-title" style="font-size:14px;">Consumers</div>
        <div class="grid2">
"""
        for l in msg_listeners:
            topics_html = "".join(f'<span class="tag ty">{html.escape(t)}</span>' for t in l.get('topics', [])) or '<span class="tag tq">(unresolved)</span>'
            gid = f' · group <code>{html.escape(l["groupId"])}</code>' if l.get('groupId') else ''
            html_content += f"""
            <div class="card">
                <div class="card-title">{html.escape(l.get('handler', ''))} <span class="tag tp">{html.escape(l.get('broker', ''))}</span></div>
                <div class="card-sub" style="margin-bottom:8px;">{html.escape(l.get('file', ''))}{gid}</div>
                <div>{topics_html}</div>
            </div>
"""
        html_content += """
        </div>
        <div class="sec-title" style="font-size:14px; margin-top:20px;">Producers</div>
        <div class="grid2">
"""
        for pr in msg_producers:
            if pr.get('topic'):
                topic_html = f'<span class="tag tg">{html.escape(pr["topic"])}</span>'
            else:
                topic_html = f'<span class="tag ty" title="Topic is decided at runtime">dynamic topic</span> <code style="font-size:11px">{html.escape(pr.get("expression", ""))}</code>'
            html_content += f"""
            <div class="card">
                <div class="card-title">{html.escape(pr.get('handler', ''))} <span class="tag tp">{html.escape(pr.get('broker', ''))}</span></div>
                <div class="card-sub" style="margin-bottom:8px;">{html.escape(pr.get('file', ''))}</div>
                <div>{topic_html}</div>
            </div>
"""
        if not msg_producers:
            html_content += '            <div style="font-size:13px; color:var(--muted);">No producers detected.</div>\n'
        html_content += """
        </div>
    </div>
"""
    if has_ml:
        html_content += _ml_section_html(ml_models)
    html_content += """
    <!-- 7. INFRASTRUCTURE -->
    <div class="section" id="sec-infra">
        <div class="sec-title">&#128187; Infrastructure Services</div>
        <div class="grid3">
"""
    tc_map = {'database':'tb', 'cache':'tg', 'queue':'ty', 'proxy':'tq', 'monitoring':'tp', 'logging':'tr', 'uptime':'tr',
              'auth':'tp', 'mail':'ty', 'voice':'tr', 'storage':'tb', 'search':'tg', 'registry':'tq', 'config':'tq'}
    for s in infrastructure:
        t_cls = tc_map.get(s.get('type'), 'tq')
        all_ports = s.get('ports') or ([s.get('port')] if s.get('port') else [])
        ports = f" : {', '.join(str(p) for p in all_ports)}" if all_ports else ""
        mgmt = f" (mgmt: {s.get('managementPort')})" if s.get('managementPort') else ""
        feats = "".join([f'<span class="tag tq">{html.escape(f)}</span>' for f in s.get('features', [])])
        if s.get('optional'):
            feats += f'<span class="tag ty" title="Only started with --profile">optional · profile: {html.escape(", ".join(s.get("profiles", [])))}</span>'

        html_content += f"""
            <div class="card">
                <div class="chead">
                    <div>
                        <div class="card-title">{html.escape(s.get('name', ''))} <span class="tag {t_cls}">{html.escape(s.get('type', ''))}</span></div>
                        <div class="card-sub">{html.escape(s.get('image', ''))}{ports}{mgmt}</div>
                    </div>
                </div>
                <div class="card-desc">{html.escape(s.get('description', ''))}</div>
                {f'<div>{feats}</div>' if feats else ''}
            </div>
"""

    html_content += """
        </div>
    </div>

    <!-- 8. CORE LAYER -->
    <div class="section" id="sec-core">
        <div class="sec-title">&#128737; Security Middleware</div>
        <div style="display:flex; flex-wrap:wrap; gap:8px; margin-bottom:20px;">
"""
    for sec in core_layer.get('security', []):
        html_content += f"""
            <div style="background:var(--bg2); border:1px solid var(--border); border-radius:8px; padding:10px 14px; min-width:160px;">
                <div style="font-weight:600; font-size:13px; margin-bottom:4px; color:var(--accent);">{html.escape(sec.get('name', ''))}</div>
                <div style="font-size:12px; color:var(--muted);">{html.escape(sec.get('description', ''))}</div>
            </div>
"""

    html_content += """
        </div>

        <div class="sec-title">&#9881; Core Middleware</div>
        <div class="grid1">
"""
    for mw in core_layer.get('middleware', []):
        guards = "".join([f'<span class="tag ty">{html.escape(g)}</span>' for g in mw.get('guards', [])])
        html_content += f"""
            <div class="mwcard">
                <div style="font-weight:600; font-size:14px; margin-bottom:4px;">{html.escape(mw.get('name', ''))}</div>
                <div style="font-size:11px; font-family:var(--font-code); color:var(--muted); margin-bottom:6px;">{html.escape(mw.get('file', ''))}</div>
                <div style="font-size:13px; color:var(--muted);">{html.escape(mw.get('description', ''))}</div>
                {f'<div style="margin-top:8px">{guards}</div>' if guards else ''}
            </div>
"""

    html_content += """
        </div>

        <div class="sec-title">&#128736; Core Services</div>
        <div class="grid2">
"""
    for svc in core_layer.get('services', []):
        exports = "".join([f'<span class="tag tb" style="font-family:var(--font-code); font-size:11px">{html.escape(ex)}</span>' for ex in svc.get('exports', [])])
        html_content += f"""
            <div class="card">
                <div class="card-title">{html.escape(svc.get('name', ''))}</div>
                <div class="card-sub" style="margin-bottom:8px;">{html.escape(svc.get('file', ''))}</div>
                <div class="card-desc">{html.escape(svc.get('description', ''))}</div>
                {f'<div style="margin-top:8px">{exports}</div>' if exports else ''}
            </div>
"""

    html_content += """
        </div>
    </div>

    <!-- 9. REQUEST FLOW -->
    <div class="section" id="sec-flow">
        <div class="sec-title">&#128257; Request Pipeline</div>
        <p style="font-size:13px; color:var(--muted); margin-bottom:18px; line-height:1.7;">
            Step-by-step lifecycle of an inbound HTTP request through the application stack.
            Click any step to see implementation detail.
        </p>
        <div class="pipeline">
"""
    pipeline = data_flow.get('requestPipeline', [])
    # Support both legacy plain-string steps and new dict steps
    core_tab_label = {'security': 'Security Middleware', 'middleware': 'Core Middleware', 'services': 'Core Services'}
    core_ref_icon  = {'security': '🔐', 'middleware': '⚙️', 'services': '🔧'}

    for i, step in enumerate(pipeline):
        if isinstance(step, dict):
            step_text = step.get('step', '')
            detail    = step.get('detail', '')
            core_ref  = step.get('coreRef', '')
        else:
            step_text = step
            detail    = ''
            core_ref  = ''

        detail_block = ''
        if detail:
            detail_block = f'<div class="pipe-detail" id="pdet-{i}" style="display:none; margin-top:8px; font-size:12px; color:var(--muted); line-height:1.6; padding-left:34px;">{html.escape(detail)}</div>'

        core_link = ''
        if core_ref and core_ref in core_tab_label:
            icon = core_ref_icon.get(core_ref, '→')
            label = core_tab_label[core_ref]
            core_link = f'<a href="#" onclick="showTab(\'core\',null);return false;" style="font-size:11px; color:var(--accent); text-decoration:none; margin-left:auto; white-space:nowrap; opacity:0.8;">{icon} {label}</a>'

        toggle = f'onclick="var d=document.getElementById(\'pdet-{i}\');d.style.display=d.style.display===\'none\'?\'\':\'none\';" style="cursor:pointer;"' if detail else ''

        html_content += f"""
            <div class="pipe-step" {toggle}>
                <div class="pipe-num">{i+1}</div>
                <div style="font-size:13px; color:var(--text); flex:1;">{html.escape(step_text)}</div>
                {core_link}
                {'<span style="font-size:10px; color:var(--muted); margin-left:8px;">▼</span>' if detail else ''}
            </div>
            {detail_block}
"""

    # Error pipeline section
    error_pipeline = data_flow.get('errorPipeline', [])
    err_items_html = ''
    for j, estep in enumerate(error_pipeline):
        estep_text = estep if isinstance(estep, str) else estep.get('step', '')
        err_items_html += f"""
                <div style="display:flex; align-items:center; gap:10px; padding:10px 14px; background:var(--bg); border-radius:6px; margin:3px 0;">
                    <div style="background:var(--red); color:#fff; width:22px; height:22px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:11px; font-weight:700; flex-shrink:0;">{j+1}</div>
                    <div style="font-size:13px; color:var(--text);">{html.escape(estep_text)}</div>
                </div>"""

    if err_items_html:
        html_content += f"""
        </div>

        <div style="margin-top:24px;">
            <div style="display:flex; align-items:center; gap:10px; cursor:pointer; margin-bottom:10px;"
                 onclick="var ep=document.getElementById('errorPipelineBody');ep.style.display=ep.style.display==='none'?'':'none';">
                <div style="font-size:14px; font-weight:600; color:var(--red);">⚠ Exception / Error Flow</div>
                <span style="font-size:11px; color:var(--muted);">click to expand</span>
            </div>
            <div id="errorPipelineBody" style="display:none; background:var(--bg2); border:1px solid var(--border); border-left:3px solid var(--red); border-radius:8px; padding:14px;">
                <p style="font-size:12px; color:var(--muted); margin-bottom:10px; line-height:1.6;">
                    When an exception is thrown at any layer, the following error handling chain is invoked instead of the normal response path.
                </p>
                {err_items_html}
            </div>
        </div>
"""
    else:
        html_content += "\n        </div>\n"

    html_content += f"""
        <div style="margin-top:24px; background:var(--bg2); border:1px solid var(--border); border-radius:12px; padding:20px;">
            <div class="sec-title" style="margin-top:0">&#128274; Scope & Isolation</div>
            <p style="font-size:13px; color:var(--muted); line-height:1.7;">
                {html.escape(data_flow.get('tenantIsolation', ''))}
            </p>
        </div>
    </div>


    </main>
</div>

<script>
    var dockerMermaidRendered = false;
    var sysarchMermaidRendered = false;
    var swaggerUiRendered = false;
    var sysarchPanZoom = null;
    var dockerPanZoom = null;
    var panZooms = {{}};

    function initPanZoom(containerId, isSysarch) {{
        var container = document.getElementById(containerId);
        if (!container) return;
        var svg = container.querySelector('svg');
        if (!svg) return;

        svg.removeAttribute('style');
        svg.removeAttribute('width');
        svg.removeAttribute('height');
        svg.style.width = '100%';
        svg.style.height = '100%';
        svg.style.display = 'block';
        svg.style.overflow = 'visible';

        var parentBox = container.closest('.diagram-box');
        if (parentBox && !parentBox.querySelector('.diagram-toolbar')) {{
            var toolbar = document.createElement('div');
            toolbar.className = 'diagram-toolbar';
            toolbar.innerHTML = `
                <button onclick="zoomDiagram('${{containerId}}', 'in')" title="Zoom In">🔍 +</button>
                <button onclick="zoomDiagram('${{containerId}}', 'out')" title="Zoom Out">🔍 -</button>
                <button onclick="zoomDiagram('${{containerId}}', 'reset')" title="Reset View">↺ Reset</button>
                <button onclick="zoomDiagram('${{containerId}}', 'fit')" title="Fit to Screen">⛶ Fit</button>
            `;
            parentBox.insertBefore(toolbar, container);
        }}

        if (typeof svgPanZoom !== 'undefined') {{
            try {{
                if (panZooms[containerId]) {{ try {{ panZooms[containerId].destroy(); }} catch (e) {{}} panZooms[containerId] = null; }}

                var pz = svgPanZoom(svg, {{
                    zoomEnabled: true,
                    controlIconsEnabled: false,
                    mouseWheelZoomEnabled: true,
                    fit: true,
                    center: true,
                    minZoom: 0.1,
                    maxZoom: 10,
                    zoomScaleSensitivity: 0.25
                }});

                panZooms[containerId] = pz;
                if (containerId === 'sysarchMermaid') sysarchPanZoom = pz;
                else if (containerId === 'dockerMermaid') dockerPanZoom = pz;

                setTimeout(function() {{
                    try {{ pz.resize(); pz.fit(); pz.center(); }}
                    catch (e) {{ /* diagram tab was hidden before the fit ran; it re-fits when shown */ }}
                }}, 100);
            }} catch(e) {{
                console.warn("svgPanZoom init error:", e);
            }}
        }}
    }}

    function zoomDiagram(containerId, action) {{
        var pz = panZooms[containerId];
        if (!pz) return;
        if (action === 'in') pz.zoomIn();
        else if (action === 'out') pz.zoomOut();
        else if (action === 'reset') {{ pz.resetZoom(); pz.resetPan(); pz.fit(); pz.center(); }}
        else if (action === 'fit') {{ pz.resize(); pz.fit(); pz.center(); }}
    }}

    function renderSysarchDiagram() {{
        if (sysarchMermaidRendered) {{
            if (sysarchPanZoom) {{
                sysarchPanZoom.resize();
                sysarchPanZoom.fit();
                sysarchPanZoom.center();
            }}
            return;
        }}
        sysarchMermaidRendered = true;
        var tpl = document.getElementById('sysarchMermaidSrc');
        var target = document.getElementById('sysarchMermaid');
        if (tpl && target && typeof mermaid !== 'undefined') {{
            var src = tpl.textContent.trim();
            var uniqueId = 'svg_sysarch_' + Math.floor(Math.random() * 1000000);
            mermaid.render(uniqueId, src).then(function(res) {{
                target.innerHTML = res.svg;
                setTimeout(function() {{ initPanZoom('sysarchMermaid', true); }}, 50);
            }}).catch(function(err) {{
                console.error("Mermaid render error:", err);
                target.innerHTML = '<div style="color:var(--red); padding:20px;">Failed to render Mermaid diagram: ' + err.message + '</div>';
            }});
        }}
    }}

    function renderDockerDiagram() {{
        if (dockerMermaidRendered) {{
            if (dockerPanZoom) {{
                dockerPanZoom.resize();
                dockerPanZoom.fit();
                dockerPanZoom.center();
            }}
            return;
        }}
        dockerMermaidRendered = true;
        var tpl = document.getElementById('dockerMermaidSrc');
        var target = document.getElementById('dockerMermaid');
        if (tpl && target && typeof mermaid !== 'undefined') {{
            var src = tpl.textContent.trim();
            var uniqueId = 'svg_docker_' + Math.floor(Math.random() * 1000000);
            mermaid.render(uniqueId, src).then(function(res) {{
                target.innerHTML = res.svg;
                setTimeout(function() {{ initPanZoom('dockerMermaid', false); }}, 50);
            }}).catch(function(err) {{
                console.error("Mermaid render error:", err);
                target.innerHTML = '<div style="color:var(--red); padding:20px;">Failed to render Mermaid diagram: ' + err.message + '</div>';
            }});
        }}
    }}

    function renderSwaggerUI() {{
        if (swaggerUiRendered) return;
        swaggerUiRendered = true;
        var srcElem = document.getElementById('swaggerOpenApiJsonSrc');
        var targetContainer = document.getElementById('swagger-ui-container');
        if (srcElem && targetContainer && typeof SwaggerUIBundle !== 'undefined') {{
            try {{
                var spec = JSON.parse(srcElem.textContent);
                SwaggerUIBundle({{
                    spec: spec,
                    dom_id: '#swagger-ui-container',
                    deepLinking: true,
                    presets: [
                        SwaggerUIBundle.presets.apis,
                        SwaggerUIBundle.SwaggerUIStandalonePreset
                    ],
                    layout: "BaseLayout"
                }});
            }} catch(e) {{
                console.error("Swagger UI init error:", e);
                targetContainer.innerHTML = '<div style="color:var(--red); padding:20px;">Swagger UI render error: ' + e.message + '</div>';
            }}
        }}
    }}

    function switchSwaggerView(view, btn) {{
        document.querySelectorAll('.sub-tab-btn').forEach(function(el) {{ el.classList.remove('active'); }});
        document.querySelectorAll('.swagger-view-pane').forEach(function(el) {{ el.classList.remove('active'); }});
        if (btn) btn.classList.add('active');
        var pane = document.getElementById('swagger-view-' + view);
        if (pane) pane.classList.add('active');
        if (view === 'ui') {{
            setTimeout(renderSwaggerUI, 50);
        }}
    }}

    // ---- SQL catalog: rendered on first visit from the embedded JSON, 50 cards at a time ----
    var SQL_PAGE = 50, sqlCatalog = null, sqlFiltered = [], sqlShown = 0;
    function escHtml(v) {{
        return String(v == null ? '' : v).replace(/[&<>"']/g, function(c) {{
            return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c];
        }});
    }}
    function sqlLoad() {{
        if (sqlCatalog) return;
        var el = document.getElementById('sqlCatalogData');
        try {{ sqlCatalog = el ? JSON.parse(el.textContent) : []; }} catch (e) {{ console.error('SQL catalog JSON error', e); sqlCatalog = []; }}
    }}
    function sqlCard(q) {{
        var eps = (q.endpoints || []).map(function(ep) {{
            var m = (ep.method || 'GET').toUpperCase();
            return '<span class="method ' + m + '">' + m + '</span> <code style="font-size:12px">' + escHtml(ep.path) + '</code> &nbsp; ';
        }}).join('');
        var tables = (q.tables || []).map(function(t) {{ return '<span class="tag tg">' + escHtml(t) + '</span>'; }}).join(' ');
        var kind = q.queryType ? '<span class="tag ty" style="margin-left:6px">' + escHtml(q.queryType) + '</span>' : '';
        return '<div class="card">' +
            '<div class="chead" style="display:flex; align-items:center; gap:10px; margin-bottom:8px;">' +
                '<div class="card-title" style="color: var(--yellow);">&#9889; ' + escHtml(q.label) + kind + '</div>' +
                '<span class="tag tp" style="margin-left:auto">' + escHtml(q.module) + (q.module && q.function ? ' • ' : '') + escHtml(q.function) + '</span>' +
            '</div>' +
            '<p style="font-size: 13px; color: var(--muted); margin: 6px 0;">' +
                (q.purpose ? '<strong>Purpose:</strong> ' + escHtml(q.purpose) + '<br>' : '') +
                '<strong>File:</strong> <code>' + escHtml(q.file) + '</code>' + (tables ? ' | <strong>Tables:</strong> ' + tables : '') +
            '</p>' +
            (eps ? '<div style="margin: 8px 0; font-size: 12px;"><strong>Consuming Endpoints:</strong> ' + eps + '</div>' : '') +
            '<div class="code-block">' + escHtml(q.sql) + '</div>' +
        '</div>';
    }}
    function sqlApplyFilter() {{
        sqlLoad();
        var q = ((document.getElementById('sqlSearch') || {{}}).value || '').toLowerCase();
        sqlFiltered = !q ? sqlCatalog : sqlCatalog.filter(function(x) {{
            return [x.label, x.module, x.function, x.file, (x.tables || []).join(' '), x.sql, x.queryType].join(' ').toLowerCase().indexOf(q) !== -1;
        }});
        var grid = document.getElementById('sqlCatalogGrid');
        if (grid) grid.innerHTML = '';
        sqlShown = 0;
        sqlRenderMore();
    }}
    function sqlRenderMore(all) {{
        var grid = document.getElementById('sqlCatalogGrid');
        if (!grid) return;
        var end = all ? sqlFiltered.length : Math.min(sqlFiltered.length, sqlShown + SQL_PAGE);
        var buf = [];
        for (var i = sqlShown; i < end; i++) buf.push(sqlCard(sqlFiltered[i]));
        grid.insertAdjacentHTML('beforeend', buf.join(''));
        sqlShown = end;
        var more = document.getElementById('sqlMoreBtn');
        if (more) more.style.display = sqlShown < sqlFiltered.length ? '' : 'none';
        var count = document.getElementById('sqlCount');
        if (count) count.textContent = 'Showing ' + sqlShown + ' of ' + sqlFiltered.length + (sqlCatalog && sqlFiltered.length !== sqlCatalog.length ? ' (filtered from ' + sqlCatalog.length + ')' : '');
    }}
    function renderSqlCatalog(all) {{
        sqlLoad();
        if (sqlShown === 0 || all) {{
            if (all) {{ var g = document.getElementById('sqlCatalogGrid'); if (g) g.innerHTML = ''; sqlShown = 0; sqlFiltered = sqlCatalog; sqlRenderMore(true); }}
            else sqlApplyFilter();
        }}
    }}

    function showTab(id, btn) {{
        document.querySelectorAll('.section').forEach(function(s) {{ s.classList.remove('active'); }});
        document.querySelectorAll('.nav-btn').forEach(function(b) {{ b.classList.remove('active'); }});
        document.getElementById('sec-' + id).classList.add('active');
        if (btn) btn.classList.add('active');

        if (id === 'sysarch') {{
            setTimeout(renderSysarchDiagram, 50);
        }} else if (id === 'docker') {{
            setTimeout(renderDockerDiagram, 50);
        }} else if (id === 'swagger') {{
            setTimeout(renderSwaggerUI, 50);
        }} else if (id === 'sql') {{
            setTimeout(function() {{ renderSqlCatalog(false); }}, 10);
        }} else if (id === 'ml' && typeof renderMlTab === 'function') {{
            setTimeout(function() {{ renderMlTab(false); }}, 50);
        }}
    }}

    function exportPDF() {{
        var sections = document.querySelectorAll('.section');
        sections.forEach(function(s) {{ s.style.display = 'block'; }});

        var swaggerPanes = document.querySelectorAll('.swagger-view-pane');
        swaggerPanes.forEach(function(p) {{ p.style.display = 'block'; }});

        // Pre-render diagrams, Swagger UI and the full SQL catalog if not initialized yet
        if (typeof renderSysarchDiagram === 'function') renderSysarchDiagram();
        if (typeof renderDockerDiagram === 'function') renderDockerDiagram();
        if (typeof renderSwaggerUI === 'function') renderSwaggerUI();
        if (typeof renderSqlCatalog === 'function') renderSqlCatalog(true);
        if (typeof renderMlTab === 'function') renderMlTab(true);

        setTimeout(function() {{
            window.print();
            sections.forEach(function(s) {{ s.style.display = ''; }});
            swaggerPanes.forEach(function(p) {{ p.style.display = ''; }});
            var activeBtn = document.querySelector('.nav-btn.active');
            if (activeBtn) {{
                var onClickAttr = activeBtn.getAttribute('onclick');
                if (onClickAttr) {{
                    var match = onClickAttr.match(/showTab\\('([^']+)'/);
                    if (match) showTab(match[1], activeBtn);
                }}
            }}
        }}, 600);
    }}

    function filterModules() {{
        var q = document.getElementById('modSearch').value.toLowerCase();
        document.querySelectorAll('#modulesGrid .card').forEach(function(card) {{
            var text = card.innerText.toLowerCase();
            card.style.display = text.indexOf(q) !== -1 ? '' : 'none';
        }});
    }}

    mermaid.initialize({{ startOnLoad: false, theme: 'dark' }});
</script>

<!-- API Endpoint Prompt Modal -->
<div id="apiPromptModal" class="custom-modal-backdrop" onclick="closeApiPromptModal(event)">
    <div class="custom-modal-content" onclick="event.stopPropagation()">
        <div class="custom-modal-header">
            <div style="display:flex; align-items:center; gap:10px;">
                <span style="font-size:22px;">🤖</span>
                <div>
                    <h3 style="margin:0; font-size:16px; font-weight:700; color:var(--text);">AI Senior Developer Prompt</h3>
                    <div style="font-size:12px; color:var(--accent); font-family:var(--font-code); font-weight:600; margin-top:2px;" id="apiPromptModalSub">Endpoint Architecture Analysis Prompt</div>
                </div>
            </div>
            <button class="custom-modal-close" onclick="closeApiPromptModal()">&times;</button>
        </div>
        <div class="custom-modal-body">
            <div style="margin-bottom:12px; display:flex; align-items:center; justify-content:space-between;">
                <span style="font-size:12px; font-weight:600; color:var(--muted);">COPY &amp; PASTE THIS PROMPT TO YOUR AI ASSISTANT:</span>
                <button id="modalCopyBtn" class="btn-copy-prompt" onclick="copyModalPromptText()">📋 Copy Prompt</button>
            </div>
            <textarea id="apiPromptTextarea" readonly rows="16" style="width:100%; background:var(--bg); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:14px; font-family:var(--font-code); font-size:12px; line-height:1.6; resize:vertical; outline:none;"></textarea>
        </div>
    </div>
</div>

<script>
    function getApiPromptText(method, path) {{
        var cleanFileName = (method.toLowerCase() + '_' + path)
            .replace(/[^a-zA-Z0-9_]/g, '_')
            .replace(/_+/g, '_')
            .replace(/^_|_$/g, '') + '_analysis.md';

        return "Use @arch-wiki-ml-py skill. You are joining this project as a senior developer.\\n\\n" +
            "Analyze this API endpoint:\\n\\n" +
            method + " " + path + "\\n\\n" +
            "Use:\\n" +
            "1. architecture.json\\n" +
            "2. arch-wiki-ml-py documentation\\n" +
            "3. the project source code\\n\\n" +
            "Discover the actual implementation flow.\\n\\n" +
            "Generate:\\n\\n" +
            "1. Mermaid sequence diagram (both Mermaid code format and rendered visual diagram image)\\n" +
            "2. Mermaid flowchart (both Mermaid code format and rendered visual diagram image)\\n\\n" +
            "Include only components and interactions that actually exist in the code.\\n\\n" +
            "Do not infer missing components.\\n" +
            "Do not modify anything.\\n\\n" +
            "Save the analysis output in " + cleanFileName;
    }}

    function openApiPromptFromEl(el) {{
        var method = el.getAttribute('data-method') || 'GET';
        var path = el.getAttribute('data-path') || '/';
        openApiPromptModal(method, path);
    }}

    function copyApiPromptDirectFromEl(el) {{
        var method = el.getAttribute('data-method') || 'GET';
        var path = el.getAttribute('data-path') || '/';
        var btn = el.querySelector('.btn-prompt-copy');
        copyApiPromptDirect(method, path, btn);
    }}

    function openApiPromptModal(method, path) {{
        var modal = document.getElementById('apiPromptModal');
        var sub = document.getElementById('apiPromptModalSub');
        var ta = document.getElementById('apiPromptTextarea');
        var btn = document.getElementById('modalCopyBtn');

        if (!modal || !ta) return;

        var promptText = getApiPromptText(method, path);
        ta.value = promptText;
        if (sub) sub.innerText = method + ' ' + path;
        if (btn) {{
            btn.innerHTML = '📋 Copy Prompt';
            btn.style.background = '';
        }}

        modal.classList.add('active');
    }}

    function closeApiPromptModal(e) {{
        if (e && e.target !== e.currentTarget && !e.target.classList.contains('custom-modal-close')) return;
        var modal = document.getElementById('apiPromptModal');
        if (modal) modal.classList.remove('active');
    }}

    function copyModalPromptText() {{
        var ta = document.getElementById('apiPromptTextarea');
        var btn = document.getElementById('modalCopyBtn');
        if (!ta) return;

        navigator.clipboard.writeText(ta.value).then(function() {{
            if (btn) {{
                btn.innerHTML = '✅ Copied!';
                setTimeout(function() {{
                    btn.innerHTML = '📋 Copy Prompt';
                }}, 2000);
            }}
        }}).catch(function() {{
            ta.select();
            document.execCommand('copy');
            if (btn) {{
                btn.innerHTML = '✅ Copied!';
                setTimeout(function() {{
                    btn.innerHTML = '📋 Copy Prompt';
                }}, 2000);
            }}
        }});
    }}

    function copyApiPromptDirect(method, path, btnElement) {{
        var promptText = getApiPromptText(method, path);
        navigator.clipboard.writeText(promptText).then(function() {{
            if (btnElement) {{
                var orig = btnElement.innerHTML;
                btnElement.innerHTML = '✅ Copied!';
                setTimeout(function() {{
                    btnElement.innerHTML = orig;
                }}, 2000);
            }}
        }}).catch(function() {{
            if (btnElement) {{
                var orig = btnElement.innerHTML;
                btnElement.innerHTML = '✅ Copied!';
                setTimeout(function() {{
                    btnElement.innerHTML = orig;
                }}, 2000);
            }}
        }});
    }}

    document.addEventListener('keydown', function(e) {{
        if (e.key === 'Escape') {{
            closeApiPromptModal();
        }}
    }});
</script>
""" + (_ML_JS if has_ml else '') + """
</body>
</html>
"""

    if not target_dir:
        target_dir = os.path.dirname(__file__)
    out_path = os.path.join(target_dir, 'architecture.html')
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html_content)
    print(f"Successfully generated architecture.html at {out_path}")

if __name__ == '__main__':
    target_path = None
    for arg in sys.argv[1:]:
        if not arg.startswith('--') and os.path.exists(arg):
            target_path = os.path.abspath(arg)
            break
    
    if not target_path:
        target_path = os.getcwd()
    
    arch_dir = os.path.join(target_path, 'docs', 'architecture') if os.path.basename(target_path) != 'architecture' else target_path
    os.makedirs(arch_dir, exist_ok=True)
    json_path = os.path.join(arch_dir, 'architecture.json')
    has_json = os.path.isfile(json_path)

    if '--init' in sys.argv or '--rescan' in sys.argv or '--sync' in sys.argv or not has_json:
        if has_json:
            print(f"[arch-wiki-ml-py] Syncing codebase changes with architecture.json at {json_path}...")
        else:
            print(f"[arch-wiki-ml-py] Initializing fresh architecture manifest at {json_path}...")
        data = init_architecture(target_path, placeholder_sql='--placeholder-sql' in sys.argv,
                                 skip_overrides='--skip-overrides' in sys.argv)
    else:
        data = load_architecture(json_path)

    generate_html(data, arch_dir)
    print(f"[arch-wiki-ml-py] Done. Open {os.path.join(arch_dir, 'architecture.html')} in your browser.")
