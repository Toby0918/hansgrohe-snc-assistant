import json
import io
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from tests.test_browser import make_file_portal
from tests.test_workbook import make_export


class AppTests(unittest.TestCase):
    def test_detail_local_import_and_download_have_verified_results(self):
        from snc_assistant.app import Controller
        from snc_assistant.workbook import ProcessingError
        from tests.test_browser import make_detail_portal
        from tests.test_detail import make_detail
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            controller = Controller(root / 'local', portal_url=make_detail_portal(root, source), channel=None, headless=True)
            def finished():
                deadline = time.monotonic() + 25
                while time.monotonic() < deadline:
                    state = controller.state()
                    if not state['busy']:
                        return state
                    time.sleep(.05)
                self.fail('Detail task did not finish')
            options = dict(mode='detail', location='DE01', check_date='2026-10-26',
                           output_dir=str(root / 'out'), expected_products=2)
            try:
                controller.submit('run', {**options, 'source': str(source)})
                state = finished()
                self.assertEqual(state['stage'], 'success', state['message'])
                self.assertEqual(state['result']['product_count'], 2)
                self.assertEqual(state['result']['bucket_count'], 3)
                self.assertEqual(Path(state['result']['source_copy']).read_bytes(), source.read_bytes())
                saved = Path(state['result']['output_file'])
                self.assertEqual(saved.name, 'review.json')
                self.assertFalse((saved.parent / 'detail-review.xlsx').exists())
                self.assertIn('业务周表', json.loads(saved.read_text(encoding='utf8')))
                self.assertFalse(controller.state()['busy'])
                controller.submit('browser', {})
                self.assertEqual(finished()['stage'], 'ready')
                controller.submit('run', {'mode':'detail'})
                state = finished()
                self.assertEqual(state['stage'], 'success', state['message'])
                self.assertEqual(state['result']['product_count'], 2)
                self.assertTrue(Path(state['result']['output_file']).exists())
            finally:
                controller.close()

    def test_http_protocol_authentication_without_tcp_transport(self):
        from snc_assistant.app import Handler, create_server

        class MemoryConnection:
            def __init__(self, request):
                self.input = io.BytesIO(request)
                self.output = io.BytesIO()

            def makefile(self, *args):
                return self.input

            def sendall(self, data):
                self.output.write(data)

        with tempfile.TemporaryDirectory() as folder:
            server = create_server(Path(folder))
            host = f'127.0.0.1:{server.server_port}'
            def request(path, token=None, origin=None, body=None, target_host=host):
                headers = [f'{"POST" if body is not None else "GET"} {path} HTTP/1.0', f'Host: {target_host}']
                if token:
                    headers.append(f'X-SNC-Token: {token}')
                if origin:
                    headers.append(f'Origin: {origin}')
                payload = b'' if body is None else json.dumps(body).encode()
                if body is not None:
                    headers.extend(['Content-Type: application/json', f'Content-Length: {len(payload)}'])
                connection = MemoryConnection(('\r\n'.join(headers) + '\r\n\r\n').encode() + payload)
                Handler(connection, ('127.0.0.1', 12345), server)
                return connection.output.getvalue()
            try:
                response = request('/')
                self.assertTrue(response.startswith(b'HTTP/1.0 200'))
                self.assertIn(server.token.encode(), response)
                self.assertIn(b"frame-ancestors 'none'", response)
                self.assertTrue(request('/api/state').startswith(b'HTTP/1.0 403'))
                self.assertTrue(request('/api/state', token=server.token).startswith(b'HTTP/1.0 200'))
                self.assertTrue(request('/api/browser', token=server.token, origin='https://other.example', body={}).startswith(b'HTTP/1.0 403'))
                self.assertTrue(request('/', target_host='other.example').startswith(b'HTTP/1.0 403'))
                self.assertTrue(request('/api/run', token=server.token, body={'start': '2026-10-27', 'end': '2026-10-26'}).startswith(b'HTTP/1.0 400'))
                self.assertFalse(server.controller.state()['busy'])
            finally:
                server.server_close()
                server.controller.close()

    def test_controller_downloads_and_processes_current_export(self):
        from snc_assistant.app import Controller
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [['001', '0001', '26.10.2026', 10, 'x']])
            controller = Controller(root / 'local', portal_url=make_file_portal(root, source), channel=None, headless=True)
            def finished():
                deadline = time.monotonic() + 40
                while time.monotonic() < deadline:
                    state = controller.state()
                    if not state['busy']:
                        return state
                    time.sleep(.05)
                self.fail('Controller did not finish within 40 seconds')
            try:
                # A failed export must clear busy state and allow a real retry.
                controller.submit('run', {'start': '2026-10-26', 'end': '2026-10-26', 'output_dir': str(root / 'out')})
                failed = finished()
                self.assertEqual(failed['stage'], 'error')
                self.assertIsNone(failed['result'])
                controller.submit('browser', {})
                self.assertEqual(finished()['stage'], 'ready')
                controller.submit('run', {'start': '2026-10-26', 'end': '2026-10-26', 'output_dir': str(root / 'out')})
                state = finished()
                self.assertEqual(state['stage'], 'success', state['message'])
                self.assertEqual(state['result']['matched_count'], 1)
                self.assertEqual(Path(state['result']['source_copy']).read_bytes(), source.read_bytes())
                self.assertTrue(Path(state['result']['output_file']).is_file())
                self.assertEqual(json.loads(controller.settings_file.read_text(encoding='utf-8'))['output_dir'], str(root / 'out'))
            finally:
                controller.close()

    def test_http_entry_runs_real_export_and_rejects_untrusted_requests(self):
        from snc_assistant.app import create_server
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [['001', '0001', '26.10.2026', 10, 'x']])
            server = create_server(root / 'local', portal_url=make_file_portal(root, source), channel=None, headless=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = f'http://127.0.0.1:{server.server_port}'
            try:
                try:
                    with urlopen(url, timeout=5) as response:
                        html = response.read().decode()
                except URLError as error:
                    if getattr(error.reason, 'winerror', None) == 10013:
                        self.skipTest('Environment denies loopback TCP connections (WinError 10013)')
                    raise
                token = re.search(r'const TOKEN = "([a-f0-9]+)"', html).group(1)

                def request(path, body=None, token_value=token, origin=None):
                    headers = {'X-SNC-Token': token_value}
                    if origin:
                        headers['Origin'] = origin
                    data = None if body is None else json.dumps(body).encode()
                    if data:
                        headers['Content-Type'] = 'application/json'
                    with urlopen(Request(url + path, data=data, headers=headers), timeout=5) as response:
                        return json.load(response)

                with self.assertRaises(HTTPError) as error:
                    request('/api/browser', {}, token_value='invalid')
                error.exception.close()
                self.assertEqual(error.exception.code, 403)
                with self.assertRaises(HTTPError) as error:
                    request('/api/browser', {}, origin='https://untrusted.example')
                error.exception.close()
                self.assertEqual(error.exception.code, 403)

                def finished():
                    for _ in range(180):
                        state = request('/api/state')
                        if not state['busy']:
                            return state
                        time.sleep(.2)
                    self.fail('任务没有在超时时间内结束')

                request('/api/browser', {})
                state = finished()
                self.assertEqual(state['stage'], 'ready', state['message'])
                request('/api/run', {'start': '2026-10-26', 'end': '2026-10-26', 'output_dir': str(root / 'out')})
                state = finished()
                self.assertEqual(state['stage'], 'success', state['message'])
                self.assertEqual(state['result']['matched_count'], 1)
                self.assertTrue(Path(state['result']['output_file']).is_file())
                self.assertEqual(len(request('/api/review')['筛选清单']), 2)
                with self.assertRaises(HTTPError) as error:
                    request('/api/review', token_value='bad')
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                request('/api/run', {'mode': 'due_list', 'source': str(source)})
                self.assertEqual(finished()['result']['matched_count'], 1)
                with self.assertRaises(HTTPError) as error:
                    request('/api/run', {'start': '2026-10-27', 'end': '2026-10-26', 'output_dir': str(root / 'out')})
                error.exception.close()
                self.assertEqual(error.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                server.controller.close()
                thread.join()
