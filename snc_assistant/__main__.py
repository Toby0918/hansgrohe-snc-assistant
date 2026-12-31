import argparse
import json
import os
import tempfile
import webbrowser
from pathlib import Path

from .workbook import ProcessingError, process_export
from .detail import process_detail_export


def main():
    parser = argparse.ArgumentParser(description='Hansgrohe SNC 周表与发货清单助手')
    parser.add_argument('--mode', choices=('due_list', 'detail'), default='due_list')
    parser.add_argument('--source', type=Path, help='处理已有的 .xlsx 导出（离线模式）')
    parser.add_argument('--start', help='开始发货日 YYYY-MM-DD')
    parser.add_argument('--end', help='结束发货日 YYYY-MM-DD')
    parser.add_argument('--output', type=Path, help='结果保存目录')
    parser.add_argument('--location', default='DE01', help='Detail 客户地点')
    parser.add_argument('--check-date', help='Detail 核对日期（不裁剪周表）')
    parser.add_argument('--cartons', type=Path, help='补单整箱试算用的箱规表')
    parser.add_argument('--previous', type=Path, help='上一份 Detail 原始导出，用于变化比较')
    parser.add_argument('--expected-products', type=int, help='SNC 查询的目标料号总数')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-open', action='store_true')
    parser.add_argument('--portal-url', default='https://portal1.hansgrohe.com/')
    args = parser.parse_args()
    base = Path(__file__).resolve().parent.parent
    root = Path(os.environ.get('SNC_INSTALL_ROOT', base))
    local = root / '.local'
    (local / 'tmp').mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(local / 'tmp')
    os.environ['TEMP'] = os.environ['TMP'] = tempfile.tempdir
    if args.source:
        if not args.output:
            parser.error('离线模式需要 --output。')
        if args.mode == 'due_list' and not all((args.start, args.end)):
            parser.error('离线模式需要 --start、--end 和 --output。')
        try:
            if args.mode == 'detail':
                result = process_detail_export(args.source, args.output, location=args.location,
                                               check_date=args.check_date, previous=args.previous, cartons=args.cartons,
                                               expected_products=args.expected_products)
            else:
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
    if base.parent == root / '.updates':
        marker = base / 'active.tmp'
        marker.write_text(base.name, encoding='ascii')
        marker.replace(base.parent / 'active.txt')
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.controller.close()
    if server.restart_key:
        ticket = root / '.updates' / f'{os.getpid()}.txt'
        ticket.write_text(f'{server.restart_key} {server.server_port}', encoding='ascii')
        return 42
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
