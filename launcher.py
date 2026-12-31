"""Stable launcher. Keep data and the original runtime outside version directories."""
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
updates = root / '.updates'
active = updates / 'active.txt'


def location(key):
    if re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+-[a-f0-9]{8}', key):
        path = updates / key
        if (path / 'runtime/python.exe').is_file():
            return path
    return root


def main():
    args = sys.argv[1:]
    if '--rollback' in args:
        args.remove('--rollback')
        active.unlink(missing_ok=True)
    current = location(active.read_text('ascii').strip()) if active.exists() else root
    env = dict(os.environ, SNC_INSTALL_ROOT=str(root))
    while True:
        child = subprocess.Popen([str(current / 'runtime/python.exe'), '-B', '-m', 'snc_assistant', *args],
                                 cwd=root, env=env)
        try:
            status = child.wait()
        except KeyboardInterrupt:
            return 0
        if status != 42:
            return status
        ticket = updates / f'{child.pid}.txt'
        key, port = ticket.read_text('ascii').split()
        ticket.unlink()
        current = location(key)
        args = [*args, '--no-open', '--port', port]


if __name__ == '__main__':
    raise SystemExit(main())
