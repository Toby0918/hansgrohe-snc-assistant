"""Dated consignment snapshots. Never sum multiple stock balances across dates."""
import json
import re
from threading import RLock

import shutil
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from .workbook import ProcessingError, _identifier_value, _read_source


_snapshot_lock = RLock()


def _positive_price(value):
    try:
        price = Decimal(str(value))
        if price.is_finite() and 0 < price <= 10**10:
            return price
    except InvalidOperation:
        pass
    return None


def _tables(path, required, identifiers=(), prices=()):
    book = _read_source(path)
    try:
        for sheet in book:
            if sheet.max_column > 512:
                continue
            h = [' '.join(str(c.value).split()) for c in sheet[1]]
            if identifiers:
                name = next((key for key in identifiers if key in h), None)
                fields = [key for key in prices if key in h]
                field = fields[0] if fields else None
                if not name or not field:
                    continue
                required = {name, field}
            if not required.issubset(h):
                continue
            if any(h.count(k) != 1 for k in required) or sheet.max_row > 100000:
                raise ProcessingError('列名重复或行数异常，请检查库存表和价格表。')
            for row in sheet.iter_rows(min_row=2):
                if any(c.value is not None for c in row):
                    if identifiers:
                        for price_field in fields:
                            if h.count(price_field) != 1:
                                raise ProcessingError('价格列重复，请核对表头。')
                            yield row[h.index(name)], row[h.index(price_field)], price_field
                    else:
                        yield {k:row[h.index(k)] for k in required}
    finally:
        book.close()


def _key(cell):
    if cell.data_type in ('f','e') or cell.value is None:
        raise ProcessingError(f'料号缺失或无效，请检查 {cell.coordinate}。')
    code = str(_identifier_value(cell, 'Product')).strip()
    if not code:
        raise ProcessingError(f'空料号 {cell.coordinate}。')
    return code


def prices(path, sources=None):
    options = defaultdict(set)
    factors = {'DE01 USD price /100pcs':100, 'USD/件':1}
    for code, cell, field in _tables(path, set(), ('料号 P/N','Material','Product','料号'), factors):
        value = _positive_price(cell.value)
        item = _key(code)
        if sources is not None:
            unit = '美元/百件' if factors[field] == 100 else '美元/件'
            raw = format(value, 'f') if value else '无有效价格'
            sources[item].append(f'{cell.parent.title}!{cell.coordinate} · {raw} {unit}')
        options[item].add(value / factors[field] if value else None)
    if not options:
        raise ProcessingError('价格表需含料号和 DE01 USD price /100pcs 或 USD/件。')
    return options


def _qty(cell):
    q = cell.value
    if type(q) not in (float, int) or q < 0 or q > 10**12 or int(q) != q:
        raise ProcessingError(f'{cell.coordinate} 数量缺失或无效，未将空值当作零。')
    return int(q)


def money(value):
    return str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def calculate(stock, price_file, day, reserve=None):
    sources = defaultdict(list)
    if reserve is None:
        rates = prices(price_file, sources)
        name = price_file.name
    else:
        name = reserve['file']
        rates = {}
        for code, item in reserve['items'].items():
            price = _positive_price(item.get('price'))
            rates[code] = {price}
            value = f'{price} 美元/PCS' if price else '无有效价格'
            sources[code].append(f"{reserve['sheet']}!{item['price_cell']} · {value}")
    records = []
    seen = set()
    on = transit = omitted = missing = excluded = 0
    on_usd = transit_usd = Decimal(0)
    for row in _tables(stock, {'Material','BLG在库','在途','Plant','Base Unit'}):
        item = _key(row['Material'])
        if row['Plant'].value != 'DE01' or row['Base Unit'].value != 'EA':
            raise ProcessingError('仅支持 DE01、EA 的寄售库存表，请确认地点和计量单位。')
        if item in seen:
            raise ProcessingError(f'存在重复料号 {item}，请先核实库存来源。')
        seen.add(item)
        if reserve is not None and item not in rates:
            excluded += 1
            continue
        a, b = _qty(row['BLG在库']), _qty(row['在途'])
        on += a
        transit += b
        values = rates.get(item, set())
        rate = next(iter(values)) if len(values) == 1 else None
        if rate is None:
            omitted += a + b
            missing += 1
        else:
            on_usd += a * rate
            transit_usd += b * rate
        records.append([item, a, b, a+b, format(rate.normalize(), "f") if rate else None,
                        money((a+b)*rate) if rate else None,
                        '已计价' if rate else '价格冲突' if len(values)>1 else '缺价或无效'])
    if reserve is not None and not any(r[5] is not None for r in records):
        raise ProcessingError('备库表未匹配到有效单价，请核对型号和单价/套列。原记录未改变。')
    if not records:
        raise ProcessingError('库存表需有 Material、BLG在库、在途、Plant、Base Unit 和数据行。')
    return dict(revision=uuid.uuid4().hex, day=day.isoformat(), week=day.strftime('%G-W%V'), month=day.strftime('%Y-%m'),
                stock=stock.name, price=name, reserve_price=reserve is not None, excluded=excluded, price_sources={k:v for k,v in sources.items() if k in seen}, rows=records, missing=missing,
                on=on, transit=transit, omitted=omitted, on_usd=money(on_usd),
                transit_usd=money(transit_usd), total=money(on_usd + transit_usd))


def store_snapshot(folder, data, *, reserve=None):
    try:
        day = date.fromisoformat(data['day'])
    except (KeyError, TypeError, ValueError):
        raise ProcessingError('请选择寄售库存表实际取数日期。') from None
    batch = folder / (day.isoformat()+'-'+uuid.uuid4().hex)
    def preserve(key):
        path = Path(data.get(key) or '')
        if not path.is_absolute() or not path.is_file() or path.stat().st_size > 50*1024*1024:
            raise ProcessingError('请选择本机有效的寄售库存表和价格表。')
        target = batch / key / path.name
        target.parent.mkdir(parents=True)
        shutil.copyfile(path, target)
        return target
    if reserve is not None:
        if not reserve.get('has_prices') or not reserve.get('revision') or data.get('reserveRevision') != reserve['revision']:
            raise ProcessingError('备库表已变更或缺少单价，请刷新后核对。')
        snap = calculate(preserve('stock'), None, day, reserve)
        (batch / 'reserve.json').write_text(json.dumps(reserve, ensure_ascii=False), encoding='utf8')
    else:
        snap = calculate(preserve('stock'), preserve('price'), day)
    # A correction supersedes this date only. Original files stay in their batch.
    temp = batch / 'snapshot.tmp'
    temp.write_text(json.dumps(snap,ensure_ascii=False),encoding='utf8')
    with _snapshot_lock:
        temp.replace(folder / (day.isoformat()+'.json'))
    return snap


def history(folder):
    return [json.loads(path.read_text(encoding='utf8'))
            for path in sorted(folder.glob('????-??-??.json'),reverse=True)]

def amend_prices(folder, body):
    """Apply confirmed USD unit prices only to previously unpriced snapshot lines."""
    day = date.fromisoformat(body.get('day', '')).isoformat()
    path = folder / (day + '.json')
    changes = body.get('rates')
    if not isinstance(changes, dict) or not changes:
        raise ProcessingError('请填写已确认的单件美元价格。')
    with _snapshot_lock:
        snap = json.loads(path.read_text(encoding='utf8'))
        if snap.get('revision') != body.get('revision'):
            raise ProcessingError('记录已变动，请重新打开 BLG 金额。')
        rows = {r[0]: r for r in snap['rows'] if r[5] is None or r[6] == '手工补价'}
        for code, raw in changes.items():
            if code not in rows or not isinstance(raw, str):
                raise ProcessingError('只允许补录本期缺价料号。')
            row = rows[code]
            if not raw and row[6] == '手工补价':
                row[4:] = [None, None, snap['original_status'][code]]
                continue
            rate = _positive_price(raw)
            if not rate or not re.fullmatch(r'[0-9]{1,10}(?:[.][0-9]{1,12})?', raw):
                raise ProcessingError(f'{code} 请输入正数美元单价，最多 12 位小数。')
            snap.setdefault('original_status', {}).setdefault(code, row[6])
            row[4:] = [str(rate), money(rate * row[3]), '手工补价']
        missing = [r for r in snap['rows'] if r[5] is None]
        a, b = [sum((Decimal(r[4]) * r[i] for r in snap['rows'] if r[4]), Decimal(0))
                for i in (1, 2)]
        snap.update(missing=len(missing), omitted=sum(r[3] for r in missing),
                    on_usd=money(a), transit_usd=money(b), total=money(a+b),
                    revision=uuid.uuid4().hex)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(snap, ensure_ascii=False), encoding='utf8')
        tmp.replace(path)
    return {'day': day}
