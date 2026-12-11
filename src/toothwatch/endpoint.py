from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

from .desk import HANDLERS, Line
from .inputs import OperatorError


MAX_LOAD = 2**20


class Gateway(BaseHTTPRequestHandler):
    prefix = '/control/'

    def log_message(self, template, *args):
        if self.server.access_log:
            super().log_message(template, *args)

    def reply(self, code, content):
        encoded = json.dumps(content, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path == '/routes':
            return self.reply(HTTPStatus.OK, {'get': ['/routes', '/healthz'],
                                             'post': [self.prefix + action for action in sorted(HANDLERS)]})
        if self.path == '/healthz':
            try:
                result = self.server.line.health()
            except (OperatorError, OSError) as exc:
                return self.reply(HTTPStatus.SERVICE_UNAVAILABLE, {'status': 'unavailable', 'error': str(exc)})
            return self.reply(HTTPStatus.OK, result)
        return self.reply(HTTPStatus.NOT_FOUND, {'error': 'unknown path'})

    def do_POST(self):
        if not self.path.startswith(self.prefix) or self.path[len(self.prefix):] not in HANDLERS:
            return self.reply(HTTPStatus.NOT_FOUND, {'error': 'unknown action route'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 1 <= length <= MAX_LOAD:
                raise OperatorError('invalid request body length')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise OperatorError('body ended before its declared length')
            value = json.loads(raw)
            result = self.server.line.perform(self.path[len(self.prefix):], value)
        except (ValueError, UnicodeError, OperatorError) as exc:
            return self.reply(HTTPStatus.BAD_REQUEST, {'error': str(exc)})
        except OSError as exc:
            return self.reply(HTTPStatus.SERVICE_UNAVAILABLE, {'error': str(exc)})
        return self.reply(HTTPStatus.OK, result)


def open_server(line, host, port, *, access_log=False):
    server = ThreadingHTTPServer((host, port), Gateway)
    server.line = line
    server.access_log = access_log
    return server
