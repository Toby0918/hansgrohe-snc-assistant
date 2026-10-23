"""Loopback-only desktop entry point and serial browser task worker."""

from __future__ import annotations

import hmac
import json
import os
import queue
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .browser import BrowserSession
from .workbook import ProcessingError, process_export, validate_range


class Controller:
    def __init__(self, local_dir: Path, **browser_options):
        self.local_dir = Path(local_dir)
        self.local_dir.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.local_dir / 'settings.json'
        try:
            output_dir = json.loads(self.settings_file.read_text(encoding='utf-8')).get('output_dir', '')
        except (OSError, ValueError):
            output_dir = ''
        self._lock = threading.Lock()
        self._queue = queue.SimpleQueue()
        self._state = dict(stage='idle', message='先打开 SNC 窗口，登录并完成清单查询。',
                           busy=False, result=None, output_dir=output_dir)
        self._options = browser_options
        self._thread = threading.Thread(target=self._work, daemon=True, name='snc-browser')
        self._thread.start()

    def state(self):
        with self._lock:
            return dict(self._state)

    def _update(self, **changes):
        with self._lock:
            self._state.update(changes)

    def submit(self, action: str, data: dict):
        if action == 'run':
            validate_range(data.get('start'), data.get('end'))
            if not isinstance(data.get('output_dir'), str) or not data['output_dir'].strip():
                raise ProcessingError('请先选择或填写结果保存目录。')
            if not Path(data['output_dir']).is_absolute():
                raise ProcessingError('请使用完整的本地保存目录路径。')
        with self._lock:
            if self._state['busy']:
                raise ProcessingError('已有任务正在运行，请等待结束。')
            self._state.update(busy=True, stage='queued', message='任务已开始。', result=None)
        self._queue.put((action, dict(data)))

    def _work(self):
        browser = BrowserSession(self.local_dir / 'browser', **self._options)
        try:
            while True:
                job = self._queue.get()
                if job is None:
                    return
                action, data = job
                try:
                    if action == 'browser':
                        self._update(stage='opening', message='正在打开 SNC 窗口…')
                        browser.open()
                        self._update(stage='ready', message='请在 SNC 窗口中登录，进入计划收货到期清单并完成查询。')
                    elif action == 'run':
                        output = str(Path(data['output_dir']).resolve())
                        self.settings_file.write_text(json.dumps({'output_dir': output}, ensure_ascii=False), encoding='utf-8')
                        self._update(stage='downloading', message='正在从当前清单导出表格…', output_dir=output)
                        downloaded = browser.export_due_list(self.local_dir / 'incoming')
                        self._update(stage='processing', message='正在筛选发货日期并检查结果文件…')
                        result = process_export(downloaded, Path(output), data['start'], data['end'])
                        self._update(stage='success', message=f'已完成：{result.source_count} 条来源记录，匹配 {result.matched_count} 条。', result=result.as_dict())
                    else:
                        raise ProcessingError('未知任务。')
                except Exception as error:
                    if isinstance(error, (ProcessingError, RuntimeError)):
                        message = str(error)
                    else:
                        message = '操作失败。请检查 SNC 窗口、网络连接及本地文件权限后重试。'
                    self._update(stage='error', message=message, result=None)
                finally:
                    self._update(busy=False)
        finally:
            browser.close()

    def choose_directory(self):
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        try:
            return filedialog.askdirectory(title='选择 SNC 清单保存目录', parent=root)
        finally:
            root.destroy()

    def close(self):
        self._queue.put(None)
        self._thread.join(timeout=15)


class Handler(BaseHTTPRequestHandler):
    server_version = 'SNC-Assistant'

    def log_message(self, *args):
        pass

    def _respond(self, status, body, content_type='application/json; charset=utf-8'):
        data = body.encode('utf-8') if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', f"default-src 'self'; script-src 'nonce-{self.server.token}'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self):
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            self._respond(403, {'error': '不接受此访问地址。'})
            return False
        if self.headers.get('Origin') not in (None, origin):
            self._respond(403, {'error': '请求来源不被允许。'})
            return False
        return True

    def _authenticated(self):
        if not self._allowed():
            return False
        token = self.headers.get('X-SNC-Token', '')
        if not hmac.compare_digest(token, self.server.token):
            self._respond(403, {'error': '请刷新助手页面后重试。'})
            return False
        return True

    def do_GET(self):
        if self.path == '/':
            if self._allowed():
                html = (Path(__file__).parent / 'web' / 'index.html').read_text(encoding='utf-8')
                self._respond(200, html.replace('__TOKEN__', self.server.token), 'text/html; charset=utf-8')
        elif self.path == '/api/state':
            if self._authenticated():
                self._respond(200, self.server.controller.state())
        else:
            self._respond(404, {'error': '页面不存在。'})

    def do_POST(self):
        if not self._authenticated():
            return
        try:
            if self.headers.get_content_type() != 'application/json':
                raise ProcessingError('请求内容格式不正确。')
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 16384:
                raise ProcessingError('请求大小不正确。')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ProcessingError('请求内容不正确。')
            controller = self.server.controller
            if self.path == '/api/browser':
                controller.submit('browser', {})
                self._respond(202, {'accepted': True})
            elif self.path == '/api/run':
                controller.submit('run', data)
                self._respond(202, {'accepted': True})
            elif self.path == '/api/choose-directory':
                self._respond(200, {'path': controller.choose_directory()})
            elif self.path == '/api/open-folder':
                result = controller.state().get('result')
                if not result:
                    raise ProcessingError('本次还没有已完成的结果。')
                if os.name != 'nt':
                    raise ProcessingError('请按页面显示的路径打开结果目录。')
                os.startfile(result['run_dir'])
                self._respond(200, {'opened': True})
            else:
                self._respond(404, {'error': '操作不存在。'})
        except (ProcessingError, ValueError, TypeError) as error:
            self._respond(400, {'error': str(error)})
        except Exception:
            self._respond(500, {'error': '本地操作失败，请检查目录或窗口后重试。'})


def create_server(local_dir: Path, port=0, **browser_options):
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.token = secrets.token_hex(32)
    server.controller = Controller(local_dir, **browser_options)
    return server
