"""Exercise the extracted package without system Python/Node on PATH."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def check(archive):
    cache = ROOT / '.local'
    cache.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='业务 试用-', dir=cache) as folder:
        with ZipFile(archive) as src:
            assert src.testzip() is None
            assert not any(set(Path(n).parts) & {'.local', '.git', 'materials', 'outputs', '.venv'}
                           or n.endswith(('.xlsx', '.mp4', '.log', '.env', '.pyc')) for n in src.namelist())
            src.extractall(folder)
        base, = Path(folder).iterdir()
        env = os.environ.copy()
        env['PATH'] = os.pathsep.join([str(Path(env['SYSTEMROOT']) / 'System32'), env['SYSTEMROOT']])
        env['TMP'] = env['TEMP'] = folder
        python = str(base / 'runtime/python.exe')

        def run(*args):
            subprocess.run(args, cwd=base, env=env, check=True, stdin=subprocess.DEVNULL, timeout=180)

        run(python, '-B', '-c', "import tkinter as tk, tkinter.filedialog, sys; "
            "assert sys.version_info[:4] == (3,15,3,'final'); "
            "r=tk.Tk(); r.withdraw(); print('Tk',r.tk.call('info','patchlevel')); r.destroy()")
        run(env['COMSPEC'], '/d', '/c', 'Start.cmd', '--help')
        # Copy only test code into the disposable extraction after checking the unmodified app.
        shutil.copytree(ROOT / 'tests', base / 'tests', ignore=shutil.ignore_patterns('__pycache__'))
        run(python, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-t', '.', '-v')
        run(python, '-B', '-c', "from tests.test_detail import make_detail; from pathlib import Path; "
            "make_detail(Path('测试周表.xlsx'))")
        run(env['COMSPEC'], '/d', '/c', 'Start.cmd', '--mode', 'detail', '--source', '测试周表.xlsx',
            '--expected-products', '2', '--output', '结果')
        report, = (base / '结果').glob('*/detail-review.xlsx')
        assert report.stat().st_size > 0
        print('PASS:', archive.name)


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
