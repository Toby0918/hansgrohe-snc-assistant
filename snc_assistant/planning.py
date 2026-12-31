"""Read-only weekly replenishment and shipping review for SNC Detail."""
import re
from collections import defaultdict
from decimal import Decimal, ROUND_CEILING

from openpyxl.cell.cell import Cell
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink

from .workbook import ProcessingError, _format_sheet, _identifier_value, _read_source


def _number(cell):
    value = cell.value
    if cell.data_type in {'f', 'e'} or isinstance(value, bool) or value is None:
        raise ValueError('数值缺失、公式或错误值')
    if isinstance(value, (int, float)):
        result = Decimal(str(value))
    elif isinstance(value, str) and re.fullmatch(r'-?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?', value.strip()):
        result = Decimal(value.strip().replace('.', '').replace(',', '.'))
    else:
        raise ValueError('不是明确的 SNC 德式显示数值')
    if not result.is_finite() or abs(result) > Decimal('100000000000000'):
        raise ValueError('数值超出支持范围')
    return result


def _excel_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def _append(sheet, values):
    cells = []
    for value in values:
        cell = Cell(sheet, value=value)
        if isinstance(value, str):
            cell.data_type = 's'
        cells.append(cell)
    sheet.append(cells)


def _positive(value):
    if isinstance(value, bool) or not re.fullmatch(r'[0-9]+(?:\.0+)?', str(value).strip()):
        return None
    number = int(Decimal(str(value)))
    return number if 0 < number <= 10**12 else None


def read_cartons(path):
    """Match exact model identifiers; never execute spreadsheet formulas."""
    book = _read_source(path)
    entries = defaultdict(list)
    found = False
    try:
        for sheet in book:
            if sheet.max_column > 512:
                continue
            aliases = {'product':'Product', 'material':'Material', '料号p/n':'料号',
                       '每箱套数':'单箱数量', '每箱件数':'单箱数量', '每箱数量':'单箱数量'}
            names = [''.join(str(c.value).split()) for c in sheet[1]]
            if {'最小备库数量', '最小备库量'}.intersection(names) and {'装箱率','单箱数量','每箱数量','每箱套数'}.intersection(names):
                # A reserve workbook supplied in the carton field may contain external
                # lookups. Use its saved results only, without executing formulas.
                from .reserve import read_reserve
                plan = read_reserve(path)
                for product, item in plan['items'].items():
                    entries[product].append((item['pack'], f"{plan['sheet']}!{item['pack_cell']}"))
                found = True
                continue
            aliases['装箱率'] = '单箱数量'
            headers = [aliases.get(name.lower(), name) for name in names]
            if '单箱数量' not in headers:
                continue
            # The supplier template repeats a separate lookup table after dimensions.
            if '高CM' in headers[:21] and headers[-2:] == ['规格', 'T100料号']:
                headers = headers[:headers.index('高CM') + 1]
            keys = [h for h in ('Product', 'Material', '料号') if h in headers]
            if not keys:
                keys = [h for h in ('规格', '型号') if h in headers]
            if not keys:
                continue
            if any(headers.count(h) != 1 for h in keys + ['单箱数量']) or sheet.max_row > 100000:
                raise ProcessingError('箱规表头重复或数据范围过大，请核实。')
            found = True
            lookup = defaultdict(set)
            if sheet.max_column >= 22:
                for code, value in sheet.iter_rows(min_col=21, max_col=22):
                    if code.value is not None and code.data_type not in ('e', 'f'):
                        lookup[(code.data_type, code.value)].add(_positive(value.value))
            for row in sheet.iter_rows(min_row=2):
                ids = {str(_identifier_value(row[headers.index(h)], 'Product')).strip()
                       for h in keys if row[headers.index(h)].value is not None}
                ids.discard('')
                cell = row[headers.index('单箱数量')]
                qty = _positive(cell.value)
                formula = re.sub(r'[\s$]', '', str(cell.value)).upper()
                # Accept only the template's same-row quantity / cartons ratio.
                if cell.column + 2 <= len(row):
                    units_cell, boxes_cell = row[cell.column], row[cell.column + 1]
                    ratio = f'={units_cell.coordinate}/{boxes_cell.coordinate}'
                    supported = (cell.column == 8 or
                                 headers[cell.column:cell.column+2] == ['托盘总数量','箱数/托盘'])
                    if supported and formula == ratio:
                        units, boxes = _positive(units_cell.value), _positive(boxes_cell.value)
                        if units and boxes and units % boxes == 0:
                            qty = units // boxes
                if formula in (f'=VLOOKUP(C{cell.row},U:V,2,0)', f'=VLOOKUP(C{cell.row},U:V,2,FALSE)') and len(row) >= 22:
                    matches = lookup[(row[2].data_type, row[2].value)]
                    qty = next(iter(matches)) if len(matches) == 1 else None
                for product in ids:
                    entries[product].append((qty if len(ids) == 1 else None, f'{sheet.title}!{cell.coordinate}'))
        if not found:
            raise ProcessingError('箱规表首行需有 Product、Material、料号、规格或型号，以及单箱数量或每箱套数。')
    finally:
        book.close()
    result = {}
    for product, rows in entries.items():
        sizes = {q for q, _ in rows}
        size = next(iter(sizes)) if len(sizes) == 1 else None
        note = '箱规冲突' if len(sizes) > 1 else '箱规无效' if not size else '已匹配'
        result[product] = size, note, '、'.join(ref for _, ref in rows)
    return result


def _trial(stock, low, high, size, reason):
    if stock > high:
        return None, None, None, '超上限，勿补'
    if stock >= low:
        return (None, None, None, '零库存，核目标' if stock == 0 else '未低于下限')
    if not size:
        return None, None, None, reason
    gap = Decimal(str(low)) - Decimal(str(stock))
    boxes = int((gap / size).to_integral_value(rounding=ROUND_CEILING))
    units = boxes * size
    after = Decimal(str(stock)) + units
    if after > Decimal(str(high)):
        return None, None, None, f'{boxes}箱超限，转人工'
    return boxes, units, _excel_number(after), '整箱试算'


def _band(stock, low, high):
    if stock <= 0:
        return '红'
    if stock < low:
        return '橙'
    return '灰' if stock > high else '绿'


FILLS = {name: PatternFill('solid', fgColor=color) for name, color in
         [('红', 'FF9999'), ('橙', 'FFD197'), ('灰', 'BCC6D1'), ('绿', 'ADE7BF'),
          ('待核', 'FFF1BF'), ('标题', 'DCECF3'), ('间隔', 'F0F6F8')]}


def _index(metrics, buckets, stocks):
    groups = defaultdict(list)
    for m in metrics:
        groups[m.product, m.figure].append(m)
    by_label = {b.label: b.key for b in buckets}
    valid = {(r[0], by_label[r[2]]): r[3:8] for r in stocks}
    return groups, valid, {b.key: i for i, b in enumerate(buckets)}


def _point(groups, product, name, index):
    rows = groups[product, name]
    if len(rows) != 1 or index is None:
        return None
    try:
        return _excel_number(_number(rows[0].cells[index]))
    except ValueError:
        return None


def _plan(groups, product, index):
    rows = groups[product, 'Planned Receipts']
    if len(rows) != 1:
        return None, '多行待核' if rows else '缺指标'
    plan = _point(groups, product, 'Planned Receipts', index)
    if plan is not None and plan < 0:
        plan = None
    return plan, rows[0].ship_from


def _comparison(previous, product, key, current, origin):
    if previous is None:
        return '未提供历史', None
    groups, valid, columns = previous
    old = valid.get((product, key))
    plan, warehouse = _plan(groups, product, columns.get(key))
    if origin != warehouse or origin in ('多行待核', '缺指标'):
        plan = None
    if not old or not current:
        return '不可比', plan
    before = _band(*old[:3])
    now = _band(*current[:3])
    if now in ('红', '橙') and before not in ('红', '橙'):
        return '新增缺口' if current[4] else '新出现零库存', plan
    if now == '灰' and before != '灰':
        return '新增超限', plan
    if current[4] > old[4]:
        return '缺口扩大', plan
    if now == '绿' and before != '绿':
        return '恢复区间', plan
    if current[4] < old[4]:
        return '缺口缩小', plan
    return before + '→' + now, plan


def _shipping(band, plan):
    if band == '灰':
        return '暂停排柜，复核计划' if plan else '超限，勿排货'
    if band in ('红', '橙'):
        return '核自有库存，评估增发' if plan else '核库存及计划，评估补发'
    if band == '待核':
        return '库存待核，勿据此放行'
    if plan is None:
        return '计划待核'
    return '按计划复核' if plan else '区间内，无计划量'


def _style(sheet, widths, freeze):
    _format_sheet(sheet)
    sheet.freeze_panes = freeze
    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = 85
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    for i, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = width
    sheet.row_dimensions[1].height = 36


def build_review(book, metrics, buckets, products, stocks, packs, history):
    groups, valid, _ = _index(metrics, buckets, stocks)
    previous = _index(*history) if history else None
    overview = book.create_sheet('复核总览', 0)
    grid = book.create_sheet('业务周表', 1)
    orders = book.create_sheet('补单试算', 2)
    shipping = book.create_sheet('出货复核', 3)
    guide = book.create_sheet('使用与计算说明', 4)
    _append(overview, ['料号', '数据覆盖', '可核列数', '首个低库存周', '首个超限周', '有计划且超限', '可试算周数',
                       '每箱件数', '箱规状态', '箱规出处', '周表行'])
    _append(grid, ['料号', '指标 / SNC 原周列', *[b.label for b in buckets]])
    _append(orders, ['料号', '目标周', '试算结果', '预计库存', '下限', '上限', '缺口', '每箱件数', '箱数',
                     '本周独立增量', '补后库存', '同周计划收货', '后续复核', '箱规出处'])
    _append(shipping, ['料号', 'SNC 目标周', '复核动作', '原表计划收货', '发货地点', '预计库存', '下限', '上限',
                       '库存状态', '与上次相比', '上次计划收货', '当前需求', '在途'])
    counts = dict(assessed_products=0, partial_products=0, carton_options=0, hold_count=0)
    # Place products with known risks ahead of unassessable products.
    risk = {p for (p, _), v in valid.items() if _band(*v[:3]) != '绿'}
    labels = ['预计库存', '最低库存', '最高库存', '计划收货', '需求', '在途', '独立增量（件）', '试算后库存', '补单判断', '出货复核']
    dispatch = []
    order_row = 1
    for product in sorted(products, key=lambda p: (p not in risk, p)):
        size, reason, refs = packs.get(product, (None, '缺箱规', ''))
        first_low = first_high = None
        holds = options = checked = 0
        start = grid.max_row + 1
        for label in labels:
            _append(grid, [product, label])
        for col in (1, 2):
            grid.cell(start, col).fill = FILLS['标题']
            grid.cell(start, col).font = Font(bold=True, color='163A47')
        points = [valid.get((product, b.key)) for b in buckets]
        for i, (bucket, point) in enumerate(zip(buckets, points)):
            plan, origin = _plan(groups, product, i)
            demand = _point(groups, product, 'Demand', i)
            transit = _point(groups, product, 'In-Transit Quantity', i)
            stock, low, high = point[:3] if point else (
                _point(groups, product, f, i) for f in ('Projected Stock', 'Minimum Stock', 'Maximum Stock'))
            band = _band(stock, low, high) if point else '待核'
            checked += int(point is not None)
            boxes = units = after = None
            action = _shipping(band, plan)
            trial = '库存待核'
            if bucket.label == 'Initial':
                action = trial = '初始值'
            else:
                if point:
                    boxes, units, after, trial = _trial(stock, low, high, size, reason)
                    if band in ('橙', '红'):
                        first_low = first_low or bucket.label
                        follow = ''
                        if units:
                            options += 1
                            # Check later projected levels if this one addition is carried forward.
                            later = points[i + 1:]
                            breach = next((b.label for b, v in zip(buckets[i + 1:], later)
                                           if v and v[0] + units > v[2]), None)
                            follow = f'{breach} 超限' if breach else '后续有缺值' if None in later else '表内未见超限'
                            if breach or None in later:
                                trial = '后续超限，转人工' if breach else '后续缺值，转人工'
                        order_row += 1
                        _append(orders, [product, bucket.label, trial, stock, low, high, point[4], size, boxes,
                                         units, after, plan, follow, refs])
                        orders.cell(order_row, 4).fill = FILLS[band]
                        if after is not None:
                            orders.cell(order_row, 11).fill = FILLS[_band(after, low, high)]
                        if follow and follow != '表内未见超限':
                            orders.cell(order_row, 13).fill = FILLS['待核']
                    if band == '灰':
                        first_high = first_high or bucket.label
                        holds += int(bool(plan))
                change, old_plan = _comparison(previous, product, bucket.key, point, origin)
                priority = (0 if band == '灰' and plan else 1 if plan and band == '待核' else
                            2 if band == '红' else 3 if band == '橙' else 4 if band == '灰' else
                            5 if plan else 6 if band == '绿' else 7)
                dispatch.append((priority, band, [product, bucket.label, action, plan if plan is not None else '待核',
                                                  origin, stock, low, high, point[3] if point else '待核',
                                                  change, old_plan, demand, transit]))
            values = [stock, low, high, plan, demand, transit, units, after, trial, action]
            for offset, value in enumerate(values):
                if value is None and offset in (6, 7):
                    continue
                cell = grid.cell(start + offset, 3 + i, value if value is not None else '—')
                if isinstance(value, str):
                    cell.data_type = 's'
                if offset in (0, 9):
                    cell.fill = FILLS[band]
                elif offset == 7:
                    cell.fill = FILLS[_band(after, low, high)]
                    cell.comment = Comment(f'原预计库存 {stock}，本周独立增加 {boxes} 箱 × {size} 件。不可跨周相加。', 'SNC')
                elif offset == 6:
                    cell.fill = FILLS['标题']
                elif offset % 2:
                    cell.fill = FILLS['间隔']
                if offset >= 8:
                    cell.alignment = Alignment(wrap_text=True, vertical='center')
                    grid.row_dimensions[start + offset].height = 34
        counts['assessed_products'] += int(checked > 0)
        counts['partial_products'] += int(0 < checked < len(buckets))
        counts['carton_options'] += options
        counts['hold_count'] += holds
        coverage = '全部可核' if checked == len(buckets) else '部分可核' if checked else '全部待核'
        _append(overview, [product, coverage, checked, first_low, first_high, holds, options, size, reason, refs, start])
        row = overview.max_row
        overview.cell(row, 11).hyperlink = Hyperlink(ref=f'K{row}', location=f"'业务周表'!A{start}")
        overview.cell(row, 11).style = 'Hyperlink'
        if checked < len(buckets):
            overview.cell(row, 2).fill = FILLS['待核']
        if holds:
            overview.cell(row, 6).fill = FILLS['灰']
        if first_low:
            first = next(v for b, v in zip(buckets, points) if b.label == first_low)
            overview.cell(row, 4).fill = FILLS[_band(*first[:3])]
    for index, (_, band, fields) in enumerate(sorted(dispatch, key=lambda item: item[0]), 2):
        _append(shipping, fields)
        shipping.cell(index, 3).fill = FILLS[band]
    for row in [
        ('使用与计算说明', 'DE01   /   补单与出货复核'),
        ('核对顺序', '总览按料号筛选，点周表行。补单试算按目标周筛选，出货复核先筛目标周再筛复核动作。'),
        ('红', '预计库存 ≤ 0，优先检查缺货。下限也为零时需先确认目标。'),
        ('橙', '预计库存为正且低于最低库存。'),
        ('灰', '预计库存超过上限，暂停安排新货。有计划时先核对是否需要撤减。'),
        ('绿', '预计库存为正且在上下限内，含边界。颜色按导出时的数值生成，改数后请重新处理源表。'),
        ('待核', '淡黄表示待核。横线表示未取得可靠值，不按零处理。缺值仅影响该列，指标不唯一须核查整项。'),
        ('目标周', '保留 SNC 原列顺序。Initial 仅作初值。周号不推算日期，收货周不能直接当作装柜周。'),
        ('取数', '直接使用 Projected Stock，不再次加在途或扣需求。计划取 Planned Receipts，非已发数量。'),
        ('补单', '逐周独立试算。缺口为下限减预计库存的正值，除以每箱件数向上取整。超上限不出数量。'),
        ('防重复', '每次只看一个目标周，严禁把各周增量相加。采用一笔后先更新计划并重导。未评估成本、交期。'),
        ('后续复核', '假设此笔增量延续到后续各列，列出首个超限周。仅检查表内可核列，超限或缺值需人工核实。'),
        ('箱规', 'Product 与箱规 Product、规格或型号精确匹配。接受正整件、同行 I/J 及表内 U:V 精确匹配，冲突不试算。'),
        ('出货', '超限先暂停排柜。缺口先查自有库存和原计划，无货不强制增发。所有动作仅提示，不写回 SNC。'),
        ('历史比较', '同料号、地点和目标周对照库存状态。计划另核发货地点。未提供上一份时只报当前风险。'),
    ]:
        _append(guide, row)
        if row[0] in FILLS:
            guide.cell(guide.max_row, 1).fill = FILLS[row[0]]
    _style(overview, [18, 16, 14, 20, 20, 18, 16, 14, 16, 40, 14], 'B2')
    _style(grid, [18, 23] + [19] * len(buckets), 'C2')
    _style(orders, [18, 19, 28, 15, 13, 13, 13, 13, 12, 18, 14, 18, 24, 42], 'C2')
    _style(shipping, [18, 19, 29, 18, 18, 15, 12, 12, 34, 20, 18, 14, 14], 'C2')
    _style(guide, [20, 108], 'A2')
    for row in guide.iter_rows(min_row=2):
        row[1].alignment = Alignment(wrap_text=True, vertical='center')
        guide.row_dimensions[row[0].row].height = 32
    guide.auto_filter.ref = None
    book.active = overview
    return counts
