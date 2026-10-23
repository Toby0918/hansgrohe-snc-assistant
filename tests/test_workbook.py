import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook


def make_export(path, rows, headers=None):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Data'
    sheet.append(headers or ['Product', 'Ship-From Location', 'Shipping Date', 'Planned Quantity', 'Delivery Date (ETA)'])
    for row in rows:
        sheet.append(row)
    book.save(path)
    book.close()
    return path


class WorkbookTests(unittest.TestCase):
    def test_partial_copy_failure_reports_intact_download(self):
        from snc_assistant.workbook import ProcessingError, process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [['01', '0001', '26.10.2026', 10, 'x']])
            original = source.read_bytes()
            def disk_full(source_file, target_file):
                target_file.write_bytes(b'partial')
                raise OSError('Simulated disk full')
            with patch('snc_assistant.workbook.shutil.copyfile', side_effect=disk_full):
                with self.assertRaises(ProcessingError) as error:
                    process_export(source, root / 'out', '2026-10-26', '2026-10-26')
            self.assertIn(str(source), str(error.exception))
            self.assertNotIn('原始导出已保留', str(error.exception))
            self.assertEqual(source.read_bytes(), original)

    def test_complete_problem_report_is_available_beyond_twenty_rows(self):
        from snc_assistant.workbook import ProcessingError, process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [['01', '0001', None, 1, 'x']] * 25)
            with self.assertRaises(ProcessingError) as error:
                process_export(source, root / 'out', '2026-10-26', '2026-10-26')
            report, = (root / 'out').rglob('problem-rows.txt')
            self.assertIn(str(report), str(error.exception))
            lines = report.read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(lines), 25)
            self.assertIn('26', lines[-1])
            self.assertFalse(list((root / 'out').rglob('shipping-list.xlsx')))

    def test_identifier_formats_keep_compound_and_literal_zero_padding(self):
        from snc_assistant.workbook import process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [[123, 123, '26.10.2026', 10, 'x']])
            book = load_workbook(source)
            book.active['A2'].number_format = '000000;000000'
            book.active['B2'].number_format = '"00"0000'
            book.save(source)
            book.close()
            result = process_export(source, root / 'out', '2026-10-26', '2026-10-26')
            book = load_workbook(result.output_file)
            self.assertEqual(book['筛选清单']['A2'].value, '000123')
            self.assertEqual(book['筛选清单']['B2'].value, 123)
            self.assertEqual(book['筛选清单']['B2'].number_format, '"00"0000')
            book.close()

    def test_unwritable_output_reports_existing_original_location(self):
        from snc_assistant.workbook import ProcessingError, process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [['01', '0001', '26.10.2026', 10, 'x']])
            blocked = root / 'not-a-directory'
            blocked.write_text('existing file', encoding='utf-8')
            with self.assertRaises(ProcessingError) as error:
                process_export(source, blocked, '2026-10-26', '2026-10-26')
            self.assertIn(str(source), str(error.exception))
            self.assertTrue(source.is_file())
            self.assertEqual(blocked.read_text(encoding='utf-8'), 'existing file')

    def test_date_range_zero_results_and_repeat_runs(self):
        from snc_assistant.workbook import process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [
                ['01', '0001', '26.10.2026 01:00:00', 10, '18.01.2027'],
                ['01', '0001', '27.10.2026 23:00:00', 20, '18.01.2027'],
                ['02', '0001', '28.10.2026 00:00:00', 30, '18.01.2027'],
            ])
            first = process_export(source, root / 'out', '2026-10-26', '2026-10-27')
            second = process_export(source, root / 'out', '2026-10-26', '2026-10-27')
            self.assertEqual(first.matched_count, 2)
            self.assertNotEqual(first.run_dir, second.run_dir)
            books = [load_workbook(result.output_file) for result in (first, second)]
            self.assertEqual(list(books[0]['筛选清单'].values), list(books[1]['筛选清单'].values))
            for book in books:
                book.close()
            empty = process_export(source, root / 'out', '2026-11-01', '2026-11-01')
            book = load_workbook(empty.output_file)
            self.assertEqual(book['筛选清单'].max_row, 1)
            self.assertEqual(dict(book['处理记录'].values)['匹配行数'], 0)
            book.close()

    def test_rejects_missing_duplicate_and_invalid_dates_without_success_file(self):
        from snc_assistant.workbook import ProcessingError, process_export
        cases = [(['Product', 'ETA'], [['01', '26.10.2026']], 'Shipping Date'),
                 (['Shipping Date', 'Shipping Date'], [['26.10.2026', '26.10.2026']], '重名'),
                 (None, [['01', '0001', None, 1, '18.01.2027']], '第 2 行'),
                 (None, [['01', '0001', '10/11/2026', 1, '18.01.2027']], '第 2 行')]
        for headers, rows, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                source = make_export(root / 'export.xlsx', rows, headers)
                with self.assertRaisesRegex(ProcessingError, expected):
                    process_export(source, root / 'out', '2026-10-26', '2026-10-26')
                self.assertEqual(list((root / 'out').rglob('shipping-list.xlsx')), [])
                self.assertEqual(len(list((root / 'out').rglob('source/export.xlsx'))), 1)

    def test_invalid_range_does_not_create_run(self):
        from snc_assistant.workbook import ProcessingError, process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [])
            with self.assertRaisesRegex(ProcessingError, '晚于'):
                process_export(source, root / 'out', '2026-10-27', '2026-10-26')
            self.assertFalse((root / 'out').exists())

    def test_preserves_zero_formatted_identifiers_and_does_not_execute_text(self):
        from snc_assistant.workbook import process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [[12, 123, '26.10.2026', 10, '=literal']])
            book = load_workbook(source)
            book.active['A2'].number_format = '00000'
            book.active['B2'].number_format = '0000000000'
            book.active['E2'].data_type = 's'
            book.save(source)
            book.close()
            result = process_export(source, root / 'out', '2026-10-26', '2026-10-26')
            book = load_workbook(result.output_file)
            self.assertEqual(book['筛选清单']['A2'].value, '00012')
            self.assertEqual(book['筛选清单']['B2'].value, '0000000123')
            self.assertEqual(book['筛选清单']['E2'].data_type, 's')
            book.close()

    def test_excel_date_with_1904_epoch(self):
        from openpyxl.utils.datetime import CALENDAR_MAC_1904
        from snc_assistant.workbook import process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [['01', '0001', datetime(2026, 10, 26, 1), 1, 'x']])
            book = load_workbook(source)
            book.epoch = CALENDAR_MAC_1904
            book.save(source)
            book.close()
            result = process_export(source, root / 'out', '2026-10-26', '2026-10-26')
            book = load_workbook(result.output_file)
            self.assertEqual(book['筛选清单']['C2'].value, datetime(2026, 10, 26, 1))
            book.close()

    def test_single_day_preserves_detail_and_original_file(self):
        from snc_assistant.workbook import process_export

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'export.xlsx', [
                ['001', '0001026770', '25.10.2026 23:00:00', 9, '18.01.2027'],
                ['001', '0001026770', '26.10.2026 00:00:00', 10, '18.01.2027'],
                ['001', '0001026770', datetime(2026, 10, 26, 23), 20, '18.01.2027'],
                ['002', '0001026770', '27.10.2026 00:00:00', 30, '18.01.2027'],
            ])
            original = source.read_bytes()
            result = process_export(source, root / 'results', '2026-10-26', '2026-10-26')
            self.assertEqual((result.source_count, result.matched_count), (4, 2))
            self.assertEqual(result.source_copy.read_bytes(), original)
            self.assertEqual(source.read_bytes(), original)
            book = load_workbook(result.output_file)
            self.assertEqual(book.sheetnames, ['筛选清单', '处理记录'])
            data = list(book['筛选清单'].values)
            self.assertEqual([row[3] for row in data[1:]], [10, 20])
            self.assertEqual([row[0] for row in data[1:]], ['001', '001'])
            self.assertEqual(data[1][1], '0001026770')
            self.assertEqual(data[1][2], '26.10.2026 00:00:00')
            book.close()


if __name__ == '__main__':
    unittest.main()
