"""Read SNC exports and produce a verified, traceable shipping list."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
import zipfile
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


class ProcessingError(ValueError):
    """A source or output problem that must not be reported as success."""


@dataclass(frozen=True)
class RunResult:
    run_dir: Path
    source_copy: Path
    output_file: Path
    source_count: int
    matched_count: int

    def as_dict(self) -> dict:
        return {name: str(value) if isinstance(value, Path) else value
                for name, value in vars(self).items()}


def validate_range(start: str, end: str) -> tuple[date, date]:
    try:
        if not all(re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) for value in (start, end)):
            raise ValueError
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError, TypeError):
        raise ProcessingError('请输入有效的起止日期（YYYY-MM-DD）。') from None
    if first > last:
        raise ProcessingError('开始日期不能晚于结束日期。')
    return first, last


def _shipping_day(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        for pattern in ('%d.%m.%Y %H:%M:%S', '%d.%m.%Y'):
            try:
                return datetime.strptime(text, pattern).date()
            except ValueError:
                pass
        if re.match(r'^\d{4}-\d{2}-\d{2}(?:$|[T ])', text):
            try:
                return datetime.fromisoformat(text).date()
            except ValueError:
                pass
    raise ProcessingError('日期为空或无法明确解析')


def _normalize(value) -> str:
    return ' '.join(str(value or '').split()).casefold()


def _locate_header(book):
    candidates = []
    for sheet in book.worksheets:
        if sheet.max_row > 250_000 or sheet.max_column > 512:
            raise ProcessingError('工作表超过支持的 250000 行或 512 列，请缩小导出范围。')
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 20)):
            columns = [index for index, cell in enumerate(row)
                       if _normalize(cell.value) == 'shipping date']
            if len(columns) > 1:
                raise ProcessingError('Shipping Date 列重名，无法确定筛选列。')
            if columns:
                candidates.append((sheet, row[0].row, columns[0]))
    if len(candidates) != 1:
        reason = '缺少 Shipping Date 列；请导出 Due List 清单，而不是补货周网格。' if not candidates else '多个工作表或表头含 Shipping Date，无法唯一识别清单。'
        raise ProcessingError(reason)
    return candidates[0]


def _set_literal(cell, value):
    cell.value = value
    if isinstance(value, str):
        cell.data_type = 's'


def _identifier_value(cell, header):
    value = cell.value
    identifier = _normalize(header) in {
        'product', 'ship-from location', 'customer location',
        'my ship-from location no.', 'my customer location no.', 'my product no.',
    }
    if identifier and isinstance(value, (int, float)) and not isinstance(value, bool):
        if float(value).is_integer():
            digits = str(int(value))
            sections = cell.number_format.split(';')
            selected = sections[2] if value == 0 and len(sections) >= 3 else sections[0]
            if value >= 0 and re.fullmatch(r'0{2,}', selected):
                return digits.zfill(len(selected))
            if cell.number_format in {'General', '0', '@'}:
                return digits
            # Preserve numeric value and Excel format when text rendering
            # would require guessing Excel's formatting semantics.
            return value
    return value


def _format_sheet(sheet):
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    for cell in sheet[1]:
        cell.fill = PatternFill('solid', fgColor='163A47')
        cell.font = Font(name='Aptos', bold=True, color='FFFFFF', size=11)
        cell.alignment = Alignment(wrap_text=True, vertical='center')
    sheet.row_dimensions[1].height = 32
    for index, column in enumerate(sheet.iter_cols(max_row=min(sheet.max_row, 80)), 1):
        width = max((len(str(cell.value or '')) for cell in column), default=12)
        sheet.column_dimensions[get_column_letter(index)].width = min(54, max(16, width + 2))


def _read_source(source: Path, *, data_only=False):
    if source.suffix.lower() != '.xlsx':
        raise ProcessingError('当前支持 .xlsx 导出，请使用 Export to Microsoft Excel。')
    try:
        with zipfile.ZipFile(source) as archive:
            if sum(info.file_size for info in archive.infolist()) > 128 * 1024 * 1024:
                raise ProcessingError('工作簿解压后过大，请缩小导出范围。')
        return load_workbook(source, data_only=data_only, keep_links=False)
    except ProcessingError:
        raise
    except Exception:
        raise ProcessingError('无法读取导出工作簿，请确认下载完成且文件是有效的 .xlsx。') from None


def save_review(book, output):
    """Keep a web snapshot of the same calculations, without writing an Excel result."""
    visible = {'复核总览', '业务周表', '补单试算', '出货复核', '使用与计算说明',
               '变化记录', '问题记录', '处理记录', '筛选清单', '指标明细'}
    partial = output.with_suffix('.tmp')
    try:
        with partial.open('w', encoding='utf-8') as stream:
            stream.write('{')
            comma = ''
            for sheet in book:
                if sheet.title not in visible:
                    continue
                stream.write(comma + json.dumps(sheet.title) + ':[')
                for index, row in enumerate(sheet.values):
                    if index:
                        stream.write(',')
                    stream.write(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False,
                                            separators=(',', ':')))
                stream.write(']')
                comma = ','
            stream.write('}')
        partial.replace(output)
    finally:
        partial.unlink(missing_ok=True)


def web_range(start, end):
    return validate_range(start or '0001-01-01', end or '9999-12-31')


def _create_result(source: Path, output: Path, first: date, last: date, origin_name: str) -> tuple[int, int]:
    book = _read_source(source)
    result = Workbook()
    result.epoch = book.epoch
    listing = result.active
    listing.title = '筛选清单'
    audit = result.create_sheet('处理记录')
    try:
        sheet, header_row, date_index = _locate_header(book)
        headers = [cell.value for cell in sheet[header_row]]
        for index, value in enumerate(headers, 1):
            _set_literal(listing.cell(1, index), value)
        matched, count, bad_rows = 0, 0, []
        for row in sheet.iter_rows(min_row=header_row + 1):
            if all(cell.value is None or cell.value == '' for cell in row):
                continue
            count += 1
            try:
                if any(cell.data_type == 'f' for cell in row):
                    raise ProcessingError('源数据含公式；请先在 Excel/WPS 中另存为值，以免使用过期缓存')
                day = _shipping_day(row[date_index].value)
            except ProcessingError as error:
                bad_rows.append(f'{sheet.title} 第 {row[0].row} 行：{error}')
                continue
            if first <= day <= last:
                matched += 1
                for index, cell in enumerate(row, 1):
                    target = listing.cell(matched + 1, index)
                    _set_literal(target, _identifier_value(cell, headers[index - 1]))
                    target.number_format = cell.number_format
                    target.alignment = copy(cell.alignment)
        if bad_rows:
            shown = '\n'.join(bad_rows[:20])
            if len(bad_rows) > 20:
                report = output.with_name('problem-rows.txt')
                try:
                    report.write_text('\n'.join(bad_rows), encoding='utf-8')
                    shown += f'\n完整问题行清单：{report}'
                except OSError:
                    shown = '\n'.join(bad_rows)
            raise ProcessingError(f'发现 {len(bad_rows)} 条问题记录，未生成成功清单：\n{shown}')
        metadata = [
            ('项目', '记录'), ('来源文件', origin_name), ('保留原表', str(source)),
            ('来源 SHA256', hashlib.sha256(source.read_bytes()).hexdigest()),
            ('来源工作表', sheet.title), ('开始发货日（含）', '不限' if first == date.min else first.isoformat()),
            ('结束发货日（含）', '不限' if last == date.max else last.isoformat()), ('筛选字段', 'Shipping Date'),
            ('日期解释', '按导出显示日期；不转换时区'), ('来源记录数', count),
            ('匹配行数', matched), ('处理结果', '无匹配记录' if not matched else '已完成'),
            ('处理时间', datetime.now().astimezone().isoformat(timespec='seconds')),
        ]
        for row_index, values in enumerate(metadata, 1):
            for column, value in enumerate(values, 1):
                _set_literal(audit.cell(row_index, column), value)
        _format_sheet(listing)
        _format_sheet(audit)
        audit.column_dimensions['A'].width = 25
        audit.column_dimensions['B'].width = 90
        if output.suffix == '.json':
            save_review(result, output)
            return count, matched
        temporary = output.with_name('result.partial.xlsx')
        try:
            result.save(temporary)
            check = load_workbook(temporary, read_only=True, data_only=True)
            try:
                if check.sheetnames != ['筛选清单', '处理记录'] or check['筛选清单'].max_row != matched + 1:
                    raise ProcessingError('保存后的工作簿检查失败。')
                checked_count = dict(check['处理记录'].values).get('匹配行数')
                if checked_count != matched:
                    raise ProcessingError('保存后的记录行数检查失败。')
            finally:
                check.close()
            temporary.replace(output)
        finally:
            if temporary.exists():
                temporary.unlink()
        return count, matched
    finally:
        book.close()
        result.close()


def process_export(source: Path, output_root: Path, start: str, end: str, *, web=False) -> RunResult:
    """Preserve this export and create a new verified workbook, or raise clearly."""
    first, last = web_range(start, end) if web else validate_range(start, end)
    source, output_root = Path(source).resolve(), Path(output_root).resolve()
    if not source.is_file():
        raise ProcessingError('找不到本次导出文件。')
    if source.stat().st_size > 50 * 1024 * 1024:
        raise ProcessingError('导出文件超过 50 MB，请缩小查询范围。')
    source_copy = None
    copy_completed = False
    try:
        run_dir = output_root / f'snc-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}'
        (run_dir / 'source').mkdir(parents=True, exist_ok=False)
        source_copy = run_dir / 'source' / source.name
        shutil.copyfile(source, source_copy)
        copy_completed = True
        output = run_dir / ('review.json' if web else 'shipping-list.xlsx')
        count, matched = _create_result(source_copy, output, first, last, source.name)
        return RunResult(run_dir, source_copy, output, count, matched)
    except Exception as error:
        message = str(error) if isinstance(error, ProcessingError) else '无法保存或处理文件，请检查输出目录权限及文件状态。'
        if copy_completed and source_copy.is_file():
            message += f'\n原始导出已保留：{source_copy}'
        else:
            message += f'\n原始导出仍位于：{source}'
        raise ProcessingError(message) from error
