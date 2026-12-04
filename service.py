import argparse
import threading
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.http import DeskApplication, DeskRequestHandler
from protocol import base_url, fields, server_for
from wing.http import serve_wing


class RuntimeDeskHandler(DeskRequestHandler):
    def route(self, method, path, query, body):
        if method == 'GET' and path == '/health':
            fields(query, ())
            return 200, {'status': 'ready'}
        return super().route(method, path, query, body)


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal desk and wing JSON services')
    storage = parser.add_mutually_exclusive_group()
    storage.add_argument('--state', type=Path, default=Path('state'))
    storage.add_argument('--temp-state', action='store_true')
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--desk-port', type=int, default=8101)
    parser.add_argument('--wing-port', type=int, default=8102, help='use 0 for a free loopback port')
    args = parser.parse_args()
    if not 1 <= args.desk_port <= 65535 or not 0 <= args.wing_port <= 65535 or args.desk_port == args.wing_port:
        parser.error('choose distinct valid ports, or use 0 for the wing')
    with ExitStack() as stack:
        state = args.state
        if args.temp_state:
            state = Path(stack.enter_context(TemporaryDirectory(prefix='rehearsal-service-')))
        state.mkdir(parents=True, exist_ok=True)
        desk_path, wing_path = state / 'desk.sqlite', state / 'wing.sqlite'
        if desk_path.resolve() == wing_path.resolve():
            parser.error('desk and wing databases must be distinct')
        app = DeskApplication(desk_path, '')
        desk = stack.enter_context(server_for(RuntimeDeskHandler, app, (args.host, args.desk_port)))
        wing = stack.enter_context(serve_wing(wing_path, (args.host, args.wing_port), base_url(desk)))
        app.peer = base_url(wing)
        thread = threading.Thread(target=wing.serve_forever, name='wing-http')
        thread.start()
        try:
            print(f'desk {base_url(desk)}\nwing {base_url(wing)}', flush=True)
            desk.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            wing.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
