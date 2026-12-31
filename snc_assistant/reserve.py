"""Read a supplied target list without following external Excel references."""
from math import isfinite
from pathlib import Path

import uuid

from .workbook import ProcessingError, _identifier_value, _read_source


def read_reserve(path):
    path = Path(path)
    book = _read_source(path, data_only=True)
    try:
        required = ('型号', '最小备库数量', '装箱率')
        matches = []
        for sheet in book:
            if sheet.max_column > 512 or sheet.max_row > 100000:
                continue
            aliases = {'product':'型号', 'material':'型号', '料号':'型号', '单箱数量':'装箱率',
                       '每箱套数':'装箱率', '每箱数量':'装箱率', '最小备库量':'最小备库数量'}
            headers = [''.join(str(c.value).split()).lower() for c in sheet[1]]
            headers = [aliases.get(h, h) for h in headers]
            if all(k in headers for k in required):
                if any(headers.count(k) != 1 for k in required):
                    raise ProcessingError('备库表有重复列，请先核对。')
                matches.append((sheet, [headers.index(k) for k in required]))
        if len(matches) != 1:
            raise ProcessingError('请提供一张含型号或 Product、最小备库数量、装箱率或单箱数量的备库工作表。')
        sheet, columns = matches[0]
        names = [str(c.value).strip() for c in sheet[1]]
        if names.count('单价/套') > 1:
            raise ProcessingError('单价/套列重复，请确认价格来源。')
        index = names.index('单价/套') if '单价/套' in names else None
        items = {}
        for row in sheet.iter_rows(min_row=2):
            code, target, pack = (row[i] for i in columns)
            if all(c.value is None for c in row):
                continue
            if code.value in ('合计', '总计'):
                continue
            key = str(_identifier_value(code, 'Product') or '').strip()
            if not key or code.data_type == 'e' or key in items:
                raise ProcessingError(f'第 {code.row} 行型号缺失、错误或重复，请核对。')
            def number(cell, integer=False):
                v = cell.value
                if integer and isinstance(v, str) and v.strip().isascii() and v.strip().isdigit() and len(v.strip()) <= 13:
                    v = int(v.strip())
                if type(v) in (float, int) and isfinite(v) and 0 <= v <= 10**12:
                    if not integer or (v > 0 and int(v) == v):
                        return v
                return None
            items[key] = dict(target=number(target), pack=number(pack, True), row=code.row, pack_cell=pack.coordinate)
            if index is not None:
                price = row[index]
                items[key].update(price=str(price.value) if number(price) else None,
                                  price_cell=price.coordinate)
        if not items:
            raise ProcessingError('没有可读取的备库型号。')
        return dict(file=path.name, sheet=sheet.title, items=items,
                    has_prices=index is not None, revision=uuid.uuid4().hex)
    finally:
        book.close()
