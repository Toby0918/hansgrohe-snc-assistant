"""Preserve complete SNC Detail grids and audit stock without planning writes."""

from __future__ import annotations

import hashlib
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment

from .planning import _append, _excel_number, _number, build_review, read_cartons

from .workbook import ProcessingError, _format_sheet, _identifier_value, _read_source, _set_literal, save_review


FIGURES = {
    'Demand', 'Planned Receipts', 'Firm Receipts (Unpublished - Due)',
    'Firm Receipts (Published - Due)', 'In-Transit Quantity', 'Projected Stock',
    "Days' Supply", 'Minimum Proposal', 'Maximum Proposal', 'Minimum Stock', 'Maximum Stock',
}
STOCK_FIGURES = ('Projected Stock', 'Minimum Stock', 'Maximum Stock')


@dataclass(frozen=True)
class DetailResult:
    run_dir: Path
    source_copy: Path
    output_file: Path
    product_count: int
    bucket_count: int
    source_count: int
    issue_count: int
    risk_count: int
    changed_count: int = 0
    mode: str = 'detail'
    assessed_products: int = 0
    partial_products: int = 0
    carton_options: int = 0
    hold_count: int = 0
    compared: bool = False

    def as_dict(self):
        return {key: str(value) if isinstance(value, Path) else value
                for key, value in vars(self).items()}


@dataclass
class Metric:
    product: str
    location: str
    figure: str
    ship_from: str
    cells: tuple
    origin: str


@dataclass(frozen=True)
class Bucket:
    label: str
    start: date | None
    end: date | None
    valid: bool

    @property
    def key(self):
        return (self.start.isoformat(), self.end.isoformat()) if self.start else self.label

    @property
    def status(self):
        if self.label == 'Initial':
            return '初始桶（不作跨快照比较）'
        return '日期已明确' if self.start else '待核实周日期' if self.valid else '无法识别时间桶'


def _bucket(value):
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return Bucket(value.isoformat(), value, value, True)
    label = str(value or '').strip()
    if label == 'Initial':
        return Bucket(label, None, None, True)
    if re.fullmatch(r'W:(?:0[1-9]|[1-4]\d|5[0-3])\.\d{4}', label):
        return Bucket(label, None, None, True)
    dates = re.findall(r'\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2}', label)
    try:
        if 1 <= len(dates) <= 2:
            parsed = [datetime.strptime(item, '%d.%m.%Y').date() if '.' in item
                      else date.fromisoformat(item) for item in dates]
            if parsed[0] <= parsed[-1]:
                return Bucket(label, parsed[0], parsed[-1], True)
    except ValueError:
        pass
    return Bucket(label, None, None, False)


def _read_grid(source, location, expected_products):
    book = _read_source(source)
    try:
        matches = []
        for sheet in book:
            if sheet.max_row > 250_000 or sheet.max_column > 512:
                raise ProcessingError('Detail 工作表超过支持范围。')
            for row in sheet.iter_rows(max_row=min(20, sheet.max_row)):
                if str(row[0].value or '').strip() == 'Product/Customer Location/Key Figure':
                    matches.append((sheet, row[0].row))
        if len(matches) != 1:
            raise ProcessingError('需要唯一的 Detail/Grid 周表表头，不能使用 Due List 清单代替。')
        sheet, header_row = matches[0]
        if sheet.cell(header_row, 2).value != 'Ship-From Location':
            raise ProcessingError('Detail 发货地点列无法识别。')
        last_column = max(c.column for c in sheet[header_row] if c.value is not None)
        buckets = [_bucket(sheet.cell(header_row, col).value) for col in range(3, last_column + 1)]
        if not buckets or len({b.key for b in buckets}) != len(buckets):
            raise ProcessingError('Detail 时间桶为空或重复，无法唯一核对。')
        metrics, issues, products, paused = [], [], set(), set()
        product = customer = None
        for row in sheet.iter_rows(min_row=header_row + 1, max_col=last_column):
            if not any(c.value is not None for c in row):
                continue
            cell = row[0]
            label = str(_identifier_value(cell, 'Product') or '').strip()
            if label in FIGURES:
                if not product or not customer:
                    raise ProcessingError(f'{sheet.title}!{cell.coordinate} 指标缺少产品或地点层级。')
                ship = _identifier_value(row[1], 'Ship-From Location')
                metrics.append(Metric(product, customer, label, str(ship or ''), tuple(row[2:]),
                                      f'{sheet.title}!{cell.coordinate}'))
            elif re.fullmatch(r'[A-Z]{2}\d{2}', label) and product:
                if label != location:
                    raise ProcessingError(f'导出含客户地点 {label}，目标为 {location}；请重新确认查询范围。')
                customer = label
            elif label and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', label) and cell.data_type != 'f':
                if any(c.value is not None for c in row[1:]):
                    raise ProcessingError(f'{sheet.title}!{cell.coordinate} 产品层级含意外数据。')
                product, customer = label, None
                products.add(product)
            else:
                raise ProcessingError(f'{sheet.title}!{cell.coordinate} 出现未适配的行标签：{label!r}。')
        if not products or not metrics:
            raise ProcessingError('Detail 没有可识别的完整产品指标。')
        if expected_products is not None and len(products) != expected_products:
            raise ProcessingError(f'导出内 {len(products)} 个料号，与 SNC 总料号数 {expected_products} 不符；不报告全量成功。')
        seen = set()
        for metric in metrics:
            key = (metric.product, metric.location, metric.figure, metric.ship_from)
            if key in seen:
                paused.add(metric.product)
                issues.append([metric.product, metric.location, metric.origin, metric.figure, '', '重复指标，暂停该料号核对'])
            seen.add(key)
        for product in sorted(products):
            for figure in STOCK_FIGURES:
                rows = [m for m in metrics if m.product == product and m.figure == figure]
                if len(rows) != 1:
                    paused.add(product)
                    issues.append([product, location, '', figure, '', '库存指标缺失或不唯一，暂停该料号核对'])

        return book, sheet, header_row, buckets, metrics, issues, products, paused
    except Exception:
        book.close()
        raise


def _stock_rows(metrics, buckets, products, issues, paused):
    results = []
    for product in sorted(products):
        rows = {m.figure: m for m in metrics if m.product == product and m.figure in STOCK_FIGURES}
        pending = []
        if product in paused:
            continue
        for index, bucket in enumerate(buckets):
            try:
                if not bucket.valid:
                    raise ValueError('时间桶无法识别')
                values = []
                errors = []
                for figure in STOCK_FIGURES:
                    source_cell = rows[figure].cells[index]
                    try:
                        values.append(_number(source_cell))
                    except ValueError as exc:
                        errors.append(f'{figure} ({source_cell.coordinate}) {exc}')
                if errors:
                    raise ValueError('、'.join(errors))
                stock, minimum, maximum = values
                if minimum < 0 or maximum < 0 or minimum > maximum:
                    raise ValueError('库存上下限无效')
            except ValueError as error:
                issues.append([product, rows['Projected Stock'].location, rows['Projected Stock'].origin,
                               bucket.label, ' / '.join(str(rows[f].cells[index].value) for f in STOCK_FIGURES),
                               f'{error}，仅暂停本列库存判断'])
                continue
            if stock < 0:
                status = '负库存'
            elif stock == 0:
                status = '零库存'
            elif stock < minimum:
                status = '低于下限'
            elif stock > maximum:
                status = '超过上限'
            elif stock == minimum:
                status = '等于下限（补货边界待确认）'
            elif stock == maximum:
                status = '等于上限'
            else:
                status = '区间内'
            pending.append([product, rows['Projected Stock'].location, bucket.label,
                            *map(_excel_number, (stock, minimum, maximum)), status,
                            _excel_number(max(Decimal(0), minimum - stock)),
                            rows['Projected Stock'].origin, bucket.status])
        if not pending:
            paused.add(product)
        results.extend(pending)
    return results


def _compare(current, buckets, previous, previous_buckets):
    def points(metrics, periods):
        values = {}
        ambiguous = set()
        for metric in metrics:
            for bucket, cell in zip(periods, metric.cells):
                if bucket.label == 'Initial' or not bucket.valid:
                    continue
                key = (metric.product, metric.location, metric.figure, metric.ship_from, bucket.key)
                if key in values:
                    ambiguous.add(key)
                values[key] = (bucket.label, cell)
        return values, ambiguous

    new, new_ambiguous = points(current, buckets)
    old, old_ambiguous = points(previous, previous_buckets)
    changes = []
    for key in sorted(new.keys() | old.keys(), key=repr):
        label = (new.get(key) or old[key])[0]
        old_cell = old[key][1] if key in old else None
        new_cell = new[key][1] if key in new else None
        before = old_cell.value if old_cell else None
        after = new_cell.value if new_cell else None
        difference = percent = None
        if key in old_ambiguous | new_ambiguous:
            status = '指标重复，无法比较'
        elif key not in old:
            status = '仅当前存在（新增或窗口变化）'
        elif key not in new:
            status = '仅历史存在（缺失或窗口变化）'
        elif before is None and after is None:
            continue
        elif before is None or after is None:
            status = '空值变化（不按零处理）'
        else:
            try:
                old_number, new_number = _number(old_cell), _number(new_cell)
                if old_number == new_number:
                    continue
                delta = new_number - old_number
                difference = _excel_number(delta)
                percent = format((delta / abs(old_number) * 100).normalize(), 'f') + '%' if old_number else '零基数，无法计算'
                status = '数值变化'
            except ValueError:
                status = '数值无法解析，未判定变化'
        changes.append([*key[:4], label, before, after, difference, percent, status])
    return changes


def _save_verified(book, output):
    sizes = {s.title: (s.max_row, s.max_column) for s in book}
    partial = output.with_name('detail.partial.xlsx')
    try:
        book.save(partial)
        check = load_workbook(partial, read_only=True, data_only=False)
        try:
            if {s.title: (s.max_row, s.max_column) for s in check} != sizes:
                raise ProcessingError('Detail 结果保存后行列数核验失败。')
            if any(c.data_type == 'f' for s in check for row in s for c in row):
                raise ProcessingError('结果中出现意外公式。')
        finally:
            check.close()
        partial.replace(output)
    finally:
        if partial.exists():
            partial.unlink()


def validate_detail_options(location, check_date, expected_products):
    if location != 'DE01':
        raise ProcessingError('本阶段 Detail 客户地点限定为 DE01。')
    try:
        if check_date and (not isinstance(check_date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', check_date)):
            raise ValueError
        day = date.fromisoformat(check_date) if check_date else None
        if expected_products is not None and (type(expected_products) is not int or expected_products < 1):
            raise ValueError
    except (TypeError, ValueError):
        raise ProcessingError('核对日期须为 YYYY-MM-DD，SNC 总料号数须为正整数。') from None
    return day


def process_detail_export(source: Path, output_root: Path, *, location='DE01', check_date=None,
                          previous=None, expected_products=None, cartons=None, web=False) -> DetailResult:
    """Process an entire grid; preserve all periods and model cartons without writes."""
    day = validate_detail_options(location, check_date, expected_products)
    source = Path(source).resolve()
    saved = None
    if not source.is_file() or source.stat().st_size > 50 * 1024 * 1024:
        raise ProcessingError(f'来源不存在或超过 50 MB：{source}')
    try:
        run_dir = Path(output_root).resolve() / f'detail-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}'
        (run_dir / 'source').mkdir(parents=True)
        target = run_dir / 'source' / source.name
        shutil.copyfile(source, target)
        saved = target
        packs = {}
        pack_note = '未提供箱规，仅列缺口'
        if cartons:
            cartons = Path(cartons).resolve()
            if not cartons.is_file() or cartons.stat().st_size > 50 * 1024 * 1024:
                raise ProcessingError('箱规文件不存在或超过 50 MB。')
            pack_copy = run_dir / 'cartons' / cartons.name
            pack_copy.parent.mkdir()
            shutil.copyfile(cartons, pack_copy)
            packs = read_cartons(pack_copy)
            pack_note = f'{pack_copy} / SHA256 {hashlib.sha256(pack_copy.read_bytes()).hexdigest()}'
        book, sheet, header_row, buckets, metrics, issues, products, paused = _read_grid(saved, location, expected_products)
        result = Workbook()
        result.remove(result.active)
        try:
            result.epoch = book.epoch
            original = result.create_sheet('原始周表')
            for row in sheet.iter_rows():
                for cell in row:
                    dest = original.cell(cell.row, cell.column)
                    _set_literal(dest, cell.value)
                    dest.number_format = cell.number_format
            detail = result.create_sheet('指标明细')
            _append(detail, ['Product', 'Customer Location', 'Key Figure', 'Ship-From Location', '来源行', *[b.label for b in buckets]])
            for metric in metrics:
                _append(detail, [metric.product, metric.location, metric.figure, metric.ship_from,
                                 metric.origin, *[c.value for c in metric.cells]])
            stocks = _stock_rows(metrics, buckets, products, issues, paused)
            stock_sheet = result.create_sheet('库存核对')
            _append(stock_sheet, ['Product', 'Customer Location', '时间桶', 'Projected Stock', 'Minimum Stock',
                                  'Maximum Stock', '核对状态', '距最低库存差额（非建议补货量）', '来源行', '时间桶日期状态'])
            for row in stocks:
                _append(stock_sheet, row)
            changes = result.create_sheet('变化记录')
            _append(changes, ['Product', 'Customer Location', 'Key Figure', 'Ship-From Location', '时间桶', '旧值', '新值', '差量', '变化比例', '状态'])
            previous_note = '未提供上一份来源文件'
            changed = []
            history = None
            if previous:
                previous = Path(previous).resolve()
                if not previous.is_file() or previous.stat().st_size > 50 * 1024 * 1024:
                    raise ProcessingError('上一份来源不存在或超过 50 MB。')
                previous_folder = run_dir / 'previous'
                previous_folder.mkdir()
                previous_copy = previous_folder / previous.name
                shutil.copyfile(previous, previous_copy)
                old_book, _, _, old_buckets, old_metrics, old_issues, old_products, old_paused = _read_grid(previous_copy, location, None)
                try:
                    old_stocks = _stock_rows(old_metrics, old_buckets, old_products, [], old_paused)
                    history = (old_metrics, old_buckets, old_stocks)
                    changed = _compare(metrics, buckets, old_metrics, old_buckets)
                    for row in changed:
                        _append(changes, row)
                    for row in old_issues:
                        issues.append([*row[:5], '历史文件：' + row[5]])
                finally:
                    old_book.close()
                previous_note = f'采样差异；不代表后台修改时刻或原因。历史原件：{previous_copy}'
                previous_hash = hashlib.sha256(previous_copy.read_bytes()).hexdigest()
            if previous and not changed:
                previous_note = '未检出差异。' + previous_note
            problems = result.create_sheet('问题记录')
            _append(problems, ['Product', 'Customer Location', '来源行', '字段或时间桶', '原始值', '原因'])
            for row in issues:
                _append(problems, row)
            audit = result.create_sheet('处理记录')
            coverage = '未指定核对日期'
            if day:
                labels = [b.label for b in buckets if b.start and b.start <= day <= b.end]
                coverage = '、'.join(labels) if labels else '待核实：周表未提供可覆盖核对日期的明确起止日期'
            counts = build_review(result, metrics, buckets, products, stocks, packs, history)
            for row in [
                ['项目', '记录'], ['箱规来源', pack_note], ['部分可核料号数', counts['partial_products']],
                ['可核时间桶组合', len(stocks)], ['整箱试算条数', counts['carton_options']],
                ['有计划且超限条数', counts['hold_count']],
                ['来源文件', str(source)], ['保留原件', str(saved)],
                ['来源 SHA256', hashlib.sha256(saved.read_bytes()).hexdigest()], ['客户地点', location],
                ['处理时间', datetime.now().astimezone().isoformat(timespec='seconds')],
                ['料号数', len(products)], ['指标行数', len(metrics)], ['全部时间桶数', len(buckets)],
                ['全量核对', f'与提供的 SNC 总料号数一致（{expected_products}）' if expected_products else '未核对 SNC 总料号数；仅验证文件内数据'],
                ['核对日期', check_date or '未指定'], ['核对日期覆盖', coverage],
                ['暂停料号数', len(paused)], ['问题条数', len(issues)],
                ['数值格式', '源字符串采用 SNC 德式显示数值，点为千分位、逗号为小数点；原值另行保留'],
                ['计算边界', '直接读取 SNC 库存；差额不构成补货建议；不计算成本、提前期，不写回 SNC'],
                ['历史比较', previous_note], ['历史原件 SHA256', previous_hash if previous else '未提供'],
                ['变化记录条数', len(changed)],
            ]:
                _append(audit, row)
            for output_sheet in (original, detail, stock_sheet, changes, problems, audit):
                _format_sheet(output_sheet)
            problems.column_dimensions['F'].width = 96
            for (cell,) in problems.iter_rows(min_row=2, min_col=6, max_col=6):
                cell.alignment = Alignment(wrap_text=True, vertical='center')
                problems.row_dimensions[cell.row].height = 56
            if web:
                output = run_dir / 'review.json'
                save_review(result, output)
            else:
                output = run_dir / 'detail-review.xlsx'
                _save_verified(result, output)
            risk_count = sum(row[6] in {'低于下限', '负库存', '零库存', '超过上限'} for row in stocks)
            return DetailResult(run_dir, saved, output, len(products), len(buckets), len(metrics), len(issues), risk_count, len(changed), compared=bool(previous), **counts)
        finally:
            book.close()
            result.close()
    except Exception as error:
        message = str(error) if isinstance(error, ProcessingError) else 'Detail 文件处理或保存失败，请检查文件格式和目录权限。'
        message += f'\n原始导出位置：{saved if saved and saved.is_file() else source}'
        raise ProcessingError(message) from error
