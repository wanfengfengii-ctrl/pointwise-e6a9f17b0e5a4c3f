import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class Problem(Exception):
    def __init__(self, status, code, detail):
        super().__init__(detail)
        self.status = status
        self.code = code

    def wire(self):
        return {'error': self.code, 'detail': str(self)}


class Offline(Exception):
    pass


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def invalid_constant(value):
    raise ValueError(f'invalid JSON constant {value}')


def decode(value):
    return json.loads(value, parse_constant=invalid_constant)


def fields(value, required, optional=()):
    if not isinstance(value, dict):
        raise Problem(400, 'bad_fields', 'expected a JSON object')
    keys = value.keys()
    if set(required) - keys or keys - set(required) - set(optional):
        raise Problem(400, 'bad_fields', f'expected fields {list(required)} and optional {list(optional)}')
    return value


def text(value, name, limit=128):
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > limit:
        raise Problem(400, 'bad_text', f'{name} must be a nonempty string of at most {limit} characters')
    if any(0xD800 <= ord(char) <= 0xDFFF or ord(char) < 32 for char in value):
        raise Problem(400, 'bad_text', f'{name} contains an invalid character')
    return value


def strings(value, *names):
    return tuple(text(value[name], name) for name in names)


def selection(query):
    fields(query, ('session',), ('id', 'seq'))
    session = text(query['session'], 'session')
    original = text(query['id'], 'id') if 'id' in query else None
    seq = None
    if 'seq' in query:
        raw = query['seq']
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 18 or int(raw) < 1:
            raise Problem(400, 'bad_sequence', 'seq must be a positive local action number')
        seq = int(raw)
    return session, original, seq


class Database:
    def __init__(self, path, role):
        self.path = str(path)
        with self.write() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS node_role (singleton INTEGER PRIMARY KEY CHECK(singleton=1), role TEXT NOT NULL)')
            conn.execute('INSERT OR IGNORE INTO node_role VALUES (1, ?)', (role,))
            if conn.execute('SELECT role FROM node_role WHERE singleton=1').fetchone()[0] != role:
                raise ValueError('database belongs to the other endpoint')

    @contextmanager
    def connection(self, begin):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA foreign_keys=ON')
            conn.execute(begin)
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def read(self):
        return self.connection('BEGIN')

    def write(self):
        return self.connection('BEGIN IMMEDIATE')

    def install(self, *statements):
        with self.write() as conn:
            for statement in statements:
                conn.execute(statement)


_opener = build_opener(ProxyHandler({}))


def http_request(base, method, path, *, query=None, body=None, timeout=5):
    url = base + path
    if query:
        url += '?' + urlencode(query)
    data = None if body is None else encode(body).encode('utf-8')
    req = Request(url, data=data, method=method, headers={'Content-Type': 'application/json'})
    try:
        try:
            response = _opener.open(req, timeout=timeout)
        except HTTPError as error:
            response = error
        with response:
            result = decode(response.read())
            if not isinstance(result, dict):
                raise ValueError('expected a JSON object from the endpoint')
            return response.code, result
    except (URLError, OSError, ValueError) as error:
        raise Offline('endpoint did not return a usable reply') from error


def peer_request(base, method, path, **kwargs):
    status, result = http_request(base, method, path, **kwargs)
    if status != 200:
        raise Problem(status, result.get('error', 'peer_error'), result.get('detail', 'peer request failed'))
    return result


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.dispatch('GET')

    def do_POST(self):
        self.dispatch('POST')

    def dispatch(self, method):
        try:
            target = urlsplit(self.path)
            query = parse_qs(target.query, keep_blank_values=True, max_num_fields=16)
            if any(len(values) != 1 for values in query.values()):
                raise Problem(400, 'bad_query', 'each query parameter must occur once')
            query = {key: values[0] for key, values in query.items()}
            body = None
            if method == 'POST':
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 1024 * 1024:
                    raise Problem(400, 'bad_body', 'a JSON body of at most one MiB is required')
                body = decode(self.rfile.read(size))
            status, result = self.route(method, target.path, query, body)
        except Problem as error:
            status, result = error.status, error.wire()
        except Offline as error:
            status, result = 503, {'error': 'peer_unavailable', 'detail': str(error)}
        except (UnicodeError, ValueError) as error:
            status, result = 400, {'error': 'bad_request', 'detail': str(error)}
        try:
            self.send_json(status, result)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_json(self, status, result):
        data = encode(result).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


def server_for(handler, app, address):
    server = ThreadingHTTPServer(address, handler)
    server.app = app
    return server


def base_url(server):
    host, port = server.server_address
    return f'http://{host}:{port}'
