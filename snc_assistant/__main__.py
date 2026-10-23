import argparse
import json
import os
import tempfile
import webbrowser
from pathlib import Path

from .workbook import ProcessingError, process_export


def main():
    parser = argparse.ArgumentParser(description='Hansgrohe SNC 发货清单助手')
    parser.add_argument('--source', type=Path, help='处理已有的 .xlsx 导出（离线模式）')
    parser.add_argument('--start', help='开始发货日 YYYY-MM-DD')
    parser.add_argument('--end', help='结束发货日 YYYY-MM-DD')
    parser.add_argument('--output', type=Path, help='结果保存目录')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-open', action='store_true')
    parser.add_argument('--portal-url', default='https://portal1.hansgrohe.com/')
    args = parser.parse_args()
    local = Path(__file__).resolve().parent.parent / '.local'
    (local / 'tmp').mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(local / 'tmp')
    os.environ['TEMP'] = os.environ['TMP'] = tempfile.tempdir
    if args.source:
        if not all((args.start, args.end, args.output)):
            parser.error('离线模式需要 --start、--end 和 --output。')
        try:
            result = process_export(args.source, args.output, args.start, args.end)
            print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
            return 0
        except ProcessingError as error:
            print(str(error))
            return 1
    from .app import create_server
    server = create_server(local, port=args.port, portal_url=args.portal_url)
    url = f'http://127.0.0.1:{server.server_port}'
    print(f'SNC 助手已启动：{url}', flush=True)
    (local / 'server.json').write_text(json.dumps({'url': url, 'pid': os.getpid()}), encoding='utf-8')
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.controller.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
