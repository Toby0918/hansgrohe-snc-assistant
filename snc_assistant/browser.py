"""Small browser interface; the bundled Node driver owns browser communication."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlparse

import playwright


class BrowserSession:
    def __init__(self, profile_dir: Path, portal_url='https://portal1.hansgrohe.com/',
                 *, channel='msedge', headless=False):
        parsed = urlparse(portal_url)
        local = parsed.hostname in {'127.0.0.1', 'localhost'}
        if parsed.scheme != 'https' and not (parsed.scheme == 'http' and local) and parsed.scheme != 'file':
            raise ValueError('登录地址必须使用 HTTPS。')
        self.profile_dir = Path(profile_dir)
        self.download_dir = self.profile_dir.parent / 'downloads'
        self.portal_url, self.channel, self.headless = portal_url, channel, headless
        self._process = None
        self._responses = queue.Queue()

    def _start(self):
        driver = Path(playwright.__file__).parent / 'driver'
        node = str(driver / ('node.exe' if os.name == 'nt' else 'node'))
        self._process = subprocess.Popen(
            [node, str(Path(__file__).with_name('browser_driver.cjs')), str(driver / 'package')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', bufsize=1,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        responses, process = self._responses, self._process

        def read_responses():
            for line in process.stdout:
                try:
                    responses.put(json.loads(line))
                except ValueError:
                    responses.put({'error': '浏览器驱动返回了无法识别的响应。'})
            responses.put({'error': '浏览器连接已关闭，请重新打开 SNC 窗口。'})

        threading.Thread(target=read_responses, daemon=True).start()

    def _call(self, action, *, timeout=75, **arguments):
        if self._process is None or self._process.poll() is not None:
            self._responses = queue.Queue()
            self._start()
        try:
            self._process.stdin.write(json.dumps({'action': action, **arguments}, ensure_ascii=False) + '\n')
            self._process.stdin.flush()
            response = self._responses.get(timeout=timeout)
        except (OSError, queue.Empty):
            self._terminate()
            raise RuntimeError('浏览器驱动没有及时响应，请重新打开 SNC 窗口。') from None
        if 'error' in response:
            raise RuntimeError(response['error'])
        return response.get('result')

    def open(self):
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        return self._call('open', profile=str(self.profile_dir.resolve()), url=self.portal_url,
                          channel=self.channel, headless=self.headless,
                          downloads=str(self.download_dir.resolve()))

    def export_due_list(self, incoming_root: Path) -> Path:
        incoming_root = Path(incoming_root).resolve()
        incoming_root.mkdir(parents=True, exist_ok=True)
        return Path(self._call('export', timeout=240, incoming=str(incoming_root)))

    def export_detail(self, incoming_root: Path) -> Path:
        incoming_root = Path(incoming_root).resolve()
        incoming_root.mkdir(parents=True, exist_ok=True)
        return Path(self._call('export', timeout=240, mode='detail', incoming=str(incoming_root)))

    def _terminate(self):
        if self._process:
            process, self._process = self._process, None
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()

    def close(self):
        if self._process and self._process.poll() is None:
            try:
                self._call('close')
            except RuntimeError:
                pass
        self._terminate()
