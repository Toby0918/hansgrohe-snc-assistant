import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook


def make_detail(path, products=('000123', '000124'), periods=('Initial', 'W:44.2026', 'W:01.2027')):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Data'
    sheet.append(['Product/Customer Location/Key Figure', 'Ship-From Location', *periods])
    for product in products:
        sheet.append([product])
        sheet.append(['DE01'])
        sheet.append(['Demand', None, '0', '22', None])
        sheet.append(['Planned Receipts', '0001026770', None, None, None])
        sheet.append(['Projected Stock', None, '272', '50', '2.177'])
        sheet.append(['Minimum Stock', None, '61', '61', '61'])
        sheet.append(['Maximum Stock', None, '122', '122', '122'])
    book.save(path)
    book.close()
    return path


class DetailTests(unittest.TestCase):
    def test_this_release_rejects_a_non_de01_target(self):
        from snc_assistant.detail import process_detail_export
        from snc_assistant.workbook import ProcessingError
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'other-location.xlsx')
            book = load_workbook(source)
            for row in book.active:
                if row[0].value == 'DE01':
                    row[0].value = 'DE02'
            book.save(source)
            book.close()
            with self.assertRaisesRegex(ProcessingError, 'DE01'):
                process_detail_export(source, root / 'out', location='DE02', expected_products=2)

    def test_full_grid_is_preserved_and_stock_is_read_directly(self):
        from snc_assistant.detail import process_detail_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            result = process_detail_export(source, root / 'out', check_date='2026-10-26', expected_products=2)
            self.assertEqual(result.product_count, 2)
            self.assertEqual(result.bucket_count, 3)
            self.assertEqual(result.source_copy.read_bytes(), source.read_bytes())
            book = load_workbook(result.output_file, data_only=False)
            try:
                self.assertEqual(book['原始周表'].max_row, 15)
                self.assertEqual(book['指标明细'].max_row, 11)
                self.assertEqual(book['指标明细']['A2'].value, '000123')
                rows = list(book['库存核对'].values)
                self.assertIn(('000123', 'DE01', 'W:44.2026', 50, 61, 122, '低于下限', 11, 'Data!A6', '待核实周日期'), rows)
                self.assertTrue(any(row[3] == 2177 and row[6] == '超过上限' for row in rows[1:]))
                audit = dict(book['处理记录'].values)
                self.assertEqual(audit['核对日期'], '2026-10-26')
                self.assertIn('待核实', audit['核对日期覆盖'])
                self.assertEqual(audit['全量核对'], '与提供的 SNC 总料号数一致（2）')
                self.assertIn('不构成补货建议', audit['计算边界'])
            finally:
                book.close()

    def test_bad_cell_pauses_only_its_own_period(self):
        from snc_assistant.detail import process_detail_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            book = load_workbook(source)
            book.active['D6'] = '=1+1'
            book.save(source)
            book.close()
            result = process_detail_export(source, root / 'out')
            book = load_workbook(result.output_file, data_only=False)
            try:
                valid = list(book['库存核对'].values)[1:]
                self.assertEqual([r[2] for r in valid if r[0] == '000123'], ['Initial', 'W:01.2027'])
                self.assertEqual(sum(r[0] == '000124' for r in valid), 3)
                self.assertEqual(result.partial_products, 1)
                self.assertIn('000123', {r[0] for r in list(book['问题记录'].values)[1:]})
                self.assertEqual(book['原始周表']['D6'].value, '=1+1')
                self.assertEqual(book['原始周表']['D6'].data_type, 's')
            finally:
                book.close()

    def test_wrong_scope_count_and_duplicate_periods_never_report_success(self):
        from snc_assistant.detail import process_detail_export
        from snc_assistant.workbook import ProcessingError
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            with self.assertRaisesRegex(ProcessingError, '总料号数'):
                process_detail_export(source, root / 'out', expected_products=3)
            book = load_workbook(source)
            book.active['A3'] = 'DE02'
            book.save(source)
            book.close()
            with self.assertRaisesRegex(ProcessingError, 'DE02'):
                process_detail_export(source, root / 'out')
            source = make_detail(source, periods=('Initial', 'W:44.2026', 'W:44.2026'))
            with self.assertRaisesRegex(ProcessingError, '时间桶'):
                process_detail_export(source, root / 'out')
            self.assertEqual(list((root / 'out').rglob('detail-review.xlsx')), [])

    def test_changes_align_period_keys_and_exclude_rolling_initial(self):
        from snc_assistant.detail import process_detail_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = make_detail(root / 'old.xlsx', products=('000123',))
            new = make_detail(root / 'new.xlsx', products=('000123',))
            book = load_workbook(new)
            sheet = book.active
            sheet['C6'] = '999'  # Initial changes must not be compared.
            sheet['D6'] = '40'   # Known 50 -> 40, independent -10 / -20%.
            sheet['D4'] = '0'    # Known Demand 22 -> 0.
            for row in sheet:
                row[3].value, row[4].value = row[4].value, row[3].value
            book.save(new)
            book.close()
            result = process_detail_export(new, root / 'out', previous=old)
            self.assertEqual(result.changed_count, 2)
            book = load_workbook(result.output_file)
            try:
                rows = list(book['变化记录'].values)[1:]
                stock = next(r for r in rows if r[2] == 'Projected Stock')
                self.assertEqual(stock[4:10], ('W:44.2026', '50', '40', -10, '-20%', '数值变化'))
                self.assertTrue(all(r[4] != 'Initial' for r in rows))
                self.assertTrue((result.run_dir / 'previous' / 'old.xlsx').is_file())
            finally:
                book.close()

    def test_explicit_snc_ranges_zero_base_and_missing_values(self):
        from snc_assistant.detail import process_detail_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            periods = ('Initial', '26.10.2026-01.11.2026', '28.12.2026-03.01.2027')
            old = make_detail(root / 'old.xlsx', products=('000123',), periods=periods)
            new = make_detail(root / 'new.xlsx', products=('000123',), periods=periods)
            for path, value in ((old, '0'), (new, '10')):
                book = load_workbook(path)
                book.active['D4'] = value
                book.save(path)
                book.close()
            book = load_workbook(new)
            book.active['E4'] = '10'  # Missing is distinct from zero.
            book.active['D6'] = '-5'
            book.active['E6'] = '61'
            book.save(new)
            book.close()
            result = process_detail_export(new, root / 'out', previous=old, check_date='2026-10-26')
            book = load_workbook(result.output_file)
            try:
                audit = dict(book['处理记录'].values)
                self.assertEqual(audit['核对日期覆盖'], '26.10.2026-01.11.2026')
                changes = list(book['变化记录'].values)[1:]
                self.assertTrue(any(row[8] == '零基数，无法计算' for row in changes))
                self.assertTrue(any(row[9] == '空值变化（不按零处理）' and row[5] is None for row in changes))
                stocks = list(book['库存核对'].values)[1:]
                self.assertEqual(stocks[1][6], '负库存')
                self.assertEqual(stocks[2][6], '等于下限（补货边界待确认）')
            finally:
                book.close()

    def test_duplicate_stock_metric_pauses_only_affected_product(self):
        from snc_assistant.detail import process_detail_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            book = load_workbook(source)
            book.active.insert_rows(7)
            for index, value in enumerate(['Projected Stock', None, '272', '50', '2.177'], 1):
                book.active.cell(7, index, value)
            book.save(source)
            book.close()
            result = process_detail_export(source, root / 'out')
            book = load_workbook(result.output_file)
            try:
                self.assertEqual(dict(book['处理记录'].values)['暂停料号数'], 1)
                self.assertEqual({r[0] for r in list(book['库存核对'].values)[1:]}, {'000124'})
            finally:
                book.close()
