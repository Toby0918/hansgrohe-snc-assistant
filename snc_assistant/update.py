"""Opt-in Windows updates from the project's published GitHub releases."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__
from .workbook import ProcessingError

REPO = 'Toby0918/hansgrohe-snc-assistant'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
PAGE = f'https://github.com/{REPO}/releases'
LIMIT = 200 * 1024**2


def version(tag):
    if not isinstance(tag, str) or not re.fullmatch(r'v[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}', tag):
        raise ProcessingError('发布版本号无效。')
    return tuple(map(int, tag[1:].split('.')))


def fetch(url):
    response = urllib.request.urlopen(urllib.request.Request(url, headers={
        'User-Agent': 'SNC-Assistant/' + __version__}), timeout=30)
    dest = urlsplit(response.url)
    if dest.scheme != 'https' or dest.hostname not in {
            'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
            'objects.githubusercontent.com'}:
        response.close()
        raise ProcessingError('更新来源异常，已取消。')
    return response


def latest():
    with fetch(API) as response:
        info = json.loads(response.read(1024**2))
    tag = info['tag_name']
    if info.get('draft') or info.get('prerelease'):
        raise ProcessingError('暂未找到稳定版本。')
    available = version(tag) > version('v' + __version__)
    result = dict(current=__version__, latest=tag, available=available,
                  installable=bool(os.environ.get('SNC_INSTALL_ROOT')), page=PAGE + '/tag/' + tag)
    if available:
        name = f'SNC-Assistant-{tag[1:]}-win-x64.zip'
        asset = next((a for a in info['assets'] if a['name'] == name), {})
        if not (asset.get('state') == 'uploaded' and 0 < asset.get('size', 0) <= LIMIT
                and re.fullmatch('sha256:[0-9a-f]{64}', asset.get('digest') or '')):
            raise ProcessingError('新版安装包或校验值尚未就绪，请稍后重试。')
        result.update(size=asset['size'], digest=asset['digest'][7:],
                      url=f'{PAGE}/download/{tag}/{name}')
    return result


def extract(archive, folder, tag):
    version(tag)
    prefix = f'SNC-Assistant-{tag[1:]}-win-x64'
    with zipfile.ZipFile(archive) as z:
        if sum(i.file_size for i in z.infolist()) > 800 * 1024**2:
            raise ProcessingError('安装包解压大小异常。')
        for entry in z.infolist():
            parts = entry.filename.rstrip('/').split('/')
            if (parts[0] != prefix or any(p in ('', '.', '..') or ':' in p or '\\' in p
                    or p.endswith((' ', '.')) or p.lower() in ('.local', '.updates') for p in parts)):
                raise ProcessingError('安装包目录异常。')
        z.extractall(folder)
    base = folder / prefix
    if not all((base / f).is_file() for f in ('runtime/python.exe', 'snc_assistant/__main__.py',
                                               'snc_assistant/web/app.js', 'Start.cmd')):
        raise ProcessingError('安装包文件不完整。')
    return base


def install(tag, digest):
    root = os.environ.get('SNC_INSTALL_ROOT')
    if not root:
        raise ProcessingError('请通过 Windows 完整版的 Start.cmd 更新。')
    info = latest()
    if not info['available'] or tag != info['latest'] or digest != info['digest']:
        raise ProcessingError('发布信息已变化，请重新检查更新。')
    updates = Path(root) / '.updates'
    updates.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=updates) as tmp:
        archive = Path(tmp) / 'package.zip'
        sha = hashlib.sha256()
        with fetch(info['url']) as source, archive.open('wb') as target:
            while chunk := source.read(1024**2):
                if target.tell() + len(chunk) > info['size']:
                    raise ProcessingError('下载大小异常。')
                target.write(chunk)
                sha.update(chunk)
        if archive.stat().st_size != info['size'] or sha.hexdigest() != digest:
            raise ProcessingError('安装包校验未通过，已取消更新。')
        base = extract(archive, Path(tmp), tag)
        check = ('import snc_assistant.app, snc_assistant.update, snc_assistant; '
                 f'assert snc_assistant.__version__ == {tag[1:]!r}')
        subprocess.run([str(base / 'runtime/python.exe'), '-B', '-c', check],
                       cwd=base, timeout=45, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        # A new directory also permits retry after an interrupted restart.
        key = tag + '-' + os.urandom(4).hex()
        base.rename(updates / key)
        return key
