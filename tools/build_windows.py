"""Build a clean Windows x64 archive using official CPython and binary wheels."""
import hashlib
import platform
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import urllib.request
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / '.local' / 'release315'
VERSION = runpy.run_path(str(ROOT / 'snc_assistant/__init__.py'))['__version__']
EMBED = 'python-3.15.3-embed-amd64.zip'
SHA256 = '7a81e95e5d28752c0a22b3eb6511738ce22749c78d58785bcd41678477b1be50'
APP_FILES = ('__init__.py', '__main__.py', 'app.py', 'update.py', 'reserve.py', 'browser.py', 'browser_driver.cjs',
             'detail.py', 'planning.py', 'workbook.py', 'blg.py', 'web/index.html', 'web/style.css',
             'web/shared.js', 'web/matrix.js', 'web/scenario.js', 'web/valuation.js', 'web/app.js')


def build():
    if (sys.platform != 'win32' or platform.machine().upper() != 'AMD64'
            or sys.version_info[:4] != (3, 15, 3, 'final') or sysconfig.get_config_var('Py_GIL_DISABLED')):
        raise SystemExit('Use the regular Windows x64 CPython 3.15.3 build with Tcl/Tk.')
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / EMBED
    if not archive.exists():
        urllib.request.urlretrieve('https://www.python.org/ftp/python/3.15.3/' + EMBED, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit('Unexpected CPython ZIP checksum. Check ' + str(archive))
    name = f'SNC-Assistant-{VERSION}-win-x64'
    out = ROOT / 'outputs' / 'releases' / f'v{VERSION}'
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as temp:
        base = Path(temp) / name
        runtime = base / 'runtime'
        with ZipFile(archive) as src:
            src.extractall(runtime)
        # The embeddable runtime omits the native Windows file dialog bindings.
        prefix = Path(sys.base_prefix)
        for lib in ('_tkinter.pyd', 'tcl90.dll', 'tcl9tk90.dll', 'zlib1.dll'):
            shutil.copy2(prefix / 'DLLs' / lib, runtime)
        shutil.copytree(prefix / 'Lib' / 'tkinter', runtime / 'tkinter',
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        (runtime / 'python315._pth').write_text('python315.zip\n.\npackages\n..\n', encoding='ascii')
        subprocess.run([sys.executable, '-I', '-m', 'pip', 'install', '--disable-pip-version-check',
                        '--only-binary=:all:', '--no-compile', '--no-warn-script-location',
                        '--target', str(runtime / 'packages'), '-r', str(ROOT / 'requirements.txt')], check=True)
        for file in APP_FILES:
            target = base / 'snc_assistant' / file
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / 'snc_assistant' / file, target)
        for file in ('Start.cmd', 'launcher.py', 'requirements.txt', 'docs/业务试用说明.txt', 'docs/试用反馈表.txt',
                     'docs/周表操作指南.md', 'docs/技术说明与部署指南.md'):
            shutil.copy2(ROOT / file, base)
        subprocess.run([str(runtime / 'python.exe'), '-B', '-c',
                        'import tkinter as tk, tkinter.filedialog, snc_assistant.app; '
                        'assert tk.Tcl().eval("info patchlevel")'], cwd=base, check=True)
        with ZipFile(Path(temp) / 'build.zip', 'w', ZIP_DEFLATED, compresslevel=6) as dest:
            for file in sorted(base.rglob('*')):
                if not file.is_file() or file.suffix == '.pyc':
                    continue
                rel = file.relative_to(base)
                if rel.parent == Path('runtime/packages/bin') or rel.parent == Path('runtime/packages/Scripts'):
                    continue
                if '.local' in rel.parts or file.suffix.lower() in {'.xlsx', '.log', '.mp4', '.env'}:
                    raise ValueError(f'Unexpected file: {rel}')
                dest.write(file, file.relative_to(temp))
        result = out / (name + '.zip')
        (Path(temp) / 'build.zip').replace(result)
        digest = hashlib.sha256(result.read_bytes()).hexdigest()
        (out / 'SHA256SUMS.txt').write_text(f'{digest}  {result.name}\n', encoding='ascii')
        print(result, digest)


if __name__ == '__main__':
    build()
