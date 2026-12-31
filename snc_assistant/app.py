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

from . import update, __version__
from .browser import BrowserSession
from .reserve import read_reserve
from .blg import amend_prices, history, store_snapshot
from .detail import process_detail_export, validate_detail_options
from .workbook import ProcessingError, process_export, web_range


class Controller:
    def __init__(self, local_dir: Path, **browser_options):
        self.local_dir = Path(local_dir)
        self.local_dir.mkdir(parents=True, exist_ok=True)
        self.download_dir = (self.local_dir / 'downloads').resolve()
        self.settings_file = self.local_dir / 'settings.json'
        try:
            output_dir = json.loads(self.settings_file.read_text(encoding='utf-8')).get('output_dir', '')
        except (OSError, ValueError):
            output_dir = ''
        self._lock = threading.Lock()
        self._queue = queue.SimpleQueue()
        self._state = dict(stage='idle', message='选择本地 Detail 文件，或打开 SNC 窗口并完成人工查询。',
                           busy=False, result=None, output_dir=output_dir)
        self.latest = self.local_dir / 'last-review.json'
        try:
            result = json.loads(self.latest.read_text(encoding='utf-8'))
            if Path(result['output_file']).is_file() and Path(result['output_file']).name == 'review.json':
                self._state.update(result=result, stage='success', message='已恢复上次复核结果。')
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.blg_dir = self.local_dir / 'blg'
        self.reference = self.local_dir / 'cartons.json'
        try:
            cached = Path(json.loads(self.reference.read_text(encoding='utf-8'))['path'])
            if cached.is_file():
                self._state['cartons'] = str(cached)
        except (OSError, ValueError, KeyError, TypeError):
            pass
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
            mode = data.get('mode', 'due_list')
            if mode not in {'detail', 'due_list'}:
                raise ProcessingError('请选择 Detail 或 Due List 模式。')
            if mode == 'detail':
                validate_detail_options(data.get('location', 'DE01'), data.get('check_date'), data.get('expected_products'))
            else:
                web_range(data.get('start'), data.get('end'))
            data = dict(data)
            data.setdefault('output_dir', str((self.local_dir / 'runs').resolve()))
            if mode == 'detail' and 'cartons' not in data:
                data['cartons'] = self.state().get('cartons')
            for key in ('source', 'previous', 'cartons', 'reserve_file'):
                if data.get(key) and (not isinstance(data[key], str) or not Path(data[key]).is_absolute()):
                    raise ProcessingError('来源文件请使用完整的本地文件路径。')
            if not isinstance(data.get('output_dir'), str) or not data['output_dir'].strip():
                raise ProcessingError('请先选择或填写结果保存目录。')
            if not Path(data['output_dir']).is_absolute():
                raise ProcessingError('请使用完整的本地保存目录路径。')
        with self._lock:
            if self._state['busy']:
                raise ProcessingError('已有任务正在运行，请等待结束。')
            self._state.update(busy=True, stage='queued', message='任务已开始。')
        self._queue.put((action, dict(data)))

    def save_reserve(self, targets, review):
        report = json.loads(Path(review['output_file']).read_text(encoding='utf-8'))
        if not any(row[0] in targets['items'] for row in report.get('复核总览', [])[1:]):
            raise ProcessingError('备库表与当前周表没有匹配的型号，请检查文件。')
        dest = self.local_dir / 'reserve-preview.json'
        temp = dest.with_suffix('.tmp')
        temp.write_text(json.dumps(targets, ensure_ascii=False), encoding='utf-8')
        temp.replace(dest)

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
                        self._update(stage='ready', message='请在 SNC 窗口中登录，进入所选视图并完成查询；Detail 需查询全部目标料号。')
                    elif action == 'run':
                        output = str(Path(data['output_dir']).resolve())
                        self.settings_file.write_text(json.dumps({'output_dir': output}, ensure_ascii=False), encoding='utf-8')
                        detail = data.get('mode') == 'detail'
                        self._update(stage='downloading', message='正在读取本地原件…' if data.get('source') else '正在从所选视图导出 Excel…', output_dir=output)
                        if data.get('source'):
                            downloaded = Path(data['source'])
                        elif detail:
                            downloaded = browser.export_detail(self.local_dir / 'incoming')
                        else:
                            downloaded = browser.export_due_list(self.local_dir / 'incoming')
                        self._update(stage='processing', message='正在核对库存、箱规和出货计划…' if detail else '正在核对发货记录…')
                        if detail:
                            targets = read_reserve(data['reserve_file']) if data.get('reserve_file') else None
                            result = process_detail_export(downloaded, Path(output), location=data.get('location', 'DE01'),
                                                           check_date=data.get('check_date'), previous=data.get('previous'),
                                                           cartons=data.get('cartons'),
                                                           expected_products=data.get('expected_products'), web=True)
                            if targets:
                                self.save_reserve(targets, result.as_dict())
                            if data.get('cartons') and data['cartons'] != self.state().get('cartons'):
                                saved = str(result.run_dir / 'cartons' / Path(data['cartons']).name)
                                self.reference.write_text(json.dumps({'path':saved}), encoding='utf-8')
                                self._update(cartons=saved)
                            message = f'已读取 {result.product_count} 个不同料号。'
                            if result.product_count == 1:
                                message += '仅含一个料号，请确认查询范围。'
                        else:
                            result = process_export(downloaded, Path(output), data.get('start'), data.get('end'), web=True)
                            message = f'已完成：{result.source_count} 条来源记录，匹配 {result.matched_count} 条。'
                        summary = dict(result.as_dict(), mode=data.get('mode', 'due_list'),
                                       source_name=Path(downloaded).name, run_id=result.run_dir.name)
                        temp = self.latest.with_suffix('.tmp')
                        temp.write_text(json.dumps(summary, ensure_ascii=False), encoding='utf-8')
                        temp.replace(self.latest)
                        self._update(stage='success', message=message, result=summary)
                    else:
                        raise ProcessingError('未知任务。')
                except Exception as error:
                    if isinstance(error, (ProcessingError, RuntimeError)):
                        message = str(error)
                    else:
                        message = '操作失败。请检查 SNC 窗口、网络连接及本地文件权限后重试。'
                    self._update(stage='error', message=message)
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

    def choose_file(self):
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        try:
            return filedialog.askopenfilename(title='选择 Excel 文件', parent=root,
                                              initialdir=self.download_dir if self.download_dir.is_dir() else None,
                                              filetypes=[('Excel 导出', '*.xlsx')])
        finally:
            root.destroy()

    def close(self):
        self._queue.put(None)
        self._thread.join(timeout=15)


def export_table(data):
    from io import BytesIO
    from math import isfinite
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    rows = data.get('rows')
    if (not isinstance(rows, list) or not 2 <= len(rows) <= 60000
            or not isinstance(rows[0], list) or not 1 <= len(rows[0]) <= 110
            or len(rows) * len(rows[0]) > 600000):
        raise ProcessingError('没有可导出的记录或范围过大，请调整筛选。')
    book = Workbook()
    sheet = book.active
    sheet.title = '筛选结果'
    sheet.freeze_panes = 'B2'
    header = PatternFill('solid', fgColor='175B99')
    white = Font(color='FFFFFF', bold=True)
    widths = [14] * len(rows[0])
    for i, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != len(widths):
            raise ProcessingError('导出列数不一致。')
        for j, value in enumerate(row, 1):
            if value is None:
                continue
            cell = sheet.cell(i, j)
            if isinstance(value, str) and len(value) <= 32767:
                cell.value = value
                cell.data_type = 's'
                widths[j-1] = max(widths[j-1], min(56, 3 + 2*len(value)))
            elif type(value) in (int,float) and isfinite(value):
                cell.value = value
            else:
                raise ProcessingError('导出数据类型有误。')
            if i == 1:
                cell.fill, cell.font = header, white
    for j, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(j)].width = width
    sheet.auto_filter.ref = sheet.dimensions
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


class Handler(BaseHTTPRequestHandler):
    server_version = 'SNC-Assistant'

    def log_message(self, *args):
        pass

    def _respond(self, status, body, content_type='application/json; charset=utf-8'):
        data = body if isinstance(body, bytes) else (body.encode('utf-8') if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode('utf-8'))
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
                web = Path(__file__).parent / 'web'
                html = (web / 'index.html').read_text(encoding='utf-8')
                scripts = ('shared', 'matrix', 'scenario', 'valuation', 'app')
                js = '\n'.join((web / (name+'.js')).read_text(encoding='utf-8') for name in scripts)
                html = html.replace('/*CSS*/', (web / 'style.css').read_text(encoding='utf-8')).replace('/*JS*/', js)
                self._respond(200, html.replace('__TOKEN__', self.server.token), 'text/html; charset=utf-8')
        elif self.path == '/api/blg':
            if self._authenticated():
                self._respond(200, history(self.server.controller.blg_dir))
        elif self.path == '/api/reserve':
            if self._authenticated():
                sample = self.server.controller.local_dir / 'reserve-preview.json'
                self._respond(200, sample.read_text(encoding='utf-8') if sample.exists() else None)
        elif self.path == '/api/review':
            if not self._authenticated():
                return
            result = self.server.controller.state().get('result')
            if result:
                path = Path(result['output_file'])
                if path.name == 'review.json':
                    try:
                        self._respond(200, path.read_text(encoding='utf-8'))
                        return
                    except OSError:
                        pass
            self._respond(404, {'error': '复核记录不存在，请重新导入。'})
        elif self.path == '/api/state':
            if self._authenticated():
                self._respond(200, dict(self.server.controller.state(), version=__version__))
        else:
            self._respond(404, {'error': '页面不存在。'})

    def _update_app(self, data):
        try:
            if self.path == '/api/update-check':
                self._respond(200, update.latest())
                return
            if self.server.controller.state()['busy']:
                raise ProcessingError('请等当前任务结束后再更新。')
            key = update.install(data.get('tag'), data.get('digest'))
        except ProcessingError:
            raise
        except Exception as exc:
            raise ProcessingError('更新未完成，请检查 GitHub 连接和目录写入权限。原版本仍可使用。') from exc
        self.server.restart_key = key
        try:
            self._respond(200, {'restarting': True})
        finally:
            self.server.shutdown()

    def do_POST(self):
        if not self._authenticated():
            return
        if self.path == '/api/update-check':
            return self._post()
        if not self.server.write_lock.acquire(blocking=False):
            self._respond(409, {'error':'正在处理其他操作，请稍后重试。'})
            return
        try:
            if self.server.restart_key:
                self._respond(409, {'error':'正在重启。'})
                return
            self._post()
        finally:
            self.server.write_lock.release()

    def _post(self):
        try:
            if self.headers.get_content_type() != 'application/json':
                raise ProcessingError('请求内容格式不正确。')
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= (12_000_000 if self.path == '/api/export' else 16384):
                raise ProcessingError('请求大小不正确。')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ProcessingError('请求内容不正确。')
            controller = self.server.controller
            if self.path in ('/api/update-check', '/api/update-install'):
                self._update_app(data)
            elif self.path == '/api/export':
                self._respond(200, export_table(data), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            elif self.path == '/api/reserve':
                targets = read_reserve(data.get('file', ''))
                review = controller.state().get('result')
                if not review:
                    raise ProcessingError('请先导入周表。')
                controller.save_reserve(targets, review)
                self._respond(200, targets)
            elif self.path == '/api/blg':
                reserve = None
                if data.get('useReserve'):
                    saved = controller.local_dir / 'reserve-preview.json'
                    if not saved.is_file():
                        raise ProcessingError('请先通过「备库对照」导入含单价/套的备库计划。')
                    reserve = json.loads(saved.read_text(encoding='utf-8'))
                elif not data.get('price'):
                    data['price'] = controller.state().get('cartons')
                snapshot = store_snapshot(controller.blg_dir, data, reserve=reserve)
                self._respond(200, {'day':snapshot['day']})
            elif self.path == '/api/blg-prices':
                self._respond(200, amend_prices(controller.blg_dir, data))
            elif self.path == '/api/browser':
                controller.submit('browser', {})
                self._respond(202, {'accepted': True})
            elif self.path == '/api/run':
                controller.submit('run', data)
                self._respond(202, {'accepted': True})
            elif self.path == '/api/choose-directory':
                self._respond(200, {'path': controller.choose_directory()})
            elif self.path == '/api/choose-file':
                self._respond(200, {'path': controller.choose_file()})
            elif self.path == '/api/open-downloads':
                if os.name != 'nt':
                    raise ProcessingError(f'请打开下载目录：{controller.download_dir}')
                controller.download_dir.mkdir(parents=True, exist_ok=True)
                os.startfile(controller.download_dir)
                self._respond(200, {'opened': True})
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
    server.restart_key = None
    server.write_lock = threading.Lock()
    server.token = secrets.token_hex(32)
    server.controller = Controller(local_dir, **browser_options)
    return server
