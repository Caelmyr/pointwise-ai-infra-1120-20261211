import argparse
import json
from pathlib import Path
import sys

from .desk import HANDLERS, Line
from .inputs import OperatorError


def options(argv):
    parser = argparse.ArgumentParser(prog='toothwatch', description='Rail phase inspection desk')
    parser.add_argument('--journal', default='toothwatch.ndjson', help='local line journal path')
    command = parser.add_subparsers(dest='command', required=True)
    action = command.add_parser('apply', help='apply one production action')
    action.add_argument('action', choices=sorted(HANDLERS))
    action.add_argument('document', help='JSON request file, or - for stdin')
    command.add_parser('demo', help='run a single known slot through the desk')
    bench = command.add_parser('bench', help='time phase and archived exposure queries')
    bench.add_argument('--rounds', type=int, default=40)
    faults = command.add_parser('fault', help='exercise repeatable validation faults')
    faults.add_argument('--seed', type=int, default=37)
    server = command.add_parser('serve', help='start the operator API')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', default=22920, type=int)
    server.add_argument('--access-log', action='store_true')
    return parser.parse_args(argv)


def main(argv=None):
    config = options(argv)
    line = Line(config.journal)
    try:
        if config.command == 'serve':
            from .endpoint import open_server

            with open_server(line, config.host, config.port, access_log=config.access_log) as server:
                print(json.dumps({'port': server.server_port}), flush=True)
                try:
                    server.serve_forever(poll_interval=0.02)
                except KeyboardInterrupt:
                    pass
            return 0
        if config.command == 'apply':
            source = sys.stdin.read() if config.document == '-' else Path(config.document).read_text(encoding='utf-8')
            result = line.perform(config.action, json.loads(source))
        else:
            from .bench import measure, misfeed, normal

            if config.command == 'demo':
                result = normal(line)
            elif config.command == 'bench':
                result = measure(line, config.rounds)
            else:
                result = misfeed(line, config.seed)
    except (OSError, ValueError, UnicodeError, OperatorError) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
