import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

from snc_assistant.detail import process_detail_export
from snc_assistant.planning import _trial, read_cartons
from tests.test_detail import make_detail


class PlanningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = make_detail(self.root / 'grid.xlsx', products=('000123',))
        self.cartons = self.root / 'packs.xlsx'
        book = Workbook()
        book.active.append(['Product', '单箱数量'])
        book.active.append(['000123', 10])
        book.save(self.cartons)
        book.close()

    def edit(self, path, changes):
        book = load_workbook(path)
        for cell, value in changes.items():
            book.active[cell] = value
        book.save(path)
        book.close()

    def review(self, **kwargs):
        result = process_detail_export(self.source, self.root, **kwargs)
        book = load_workbook(result.output_file)
        self.addCleanup(book.close)
        return result, book

    def test_carton_round_up_timeline_and_hold(self):
        self.edit(self.source, {'E5': '100'})
        result, book = self.review(cartons=self.cartons)
        self.assertEqual((result.carton_options, result.hold_count), (1, 1))
        self.assertEqual(book.active.title, '复核总览')
        self.assertEqual(book.active['K2'].hyperlink.location, "'业务周表'!A2")
        order, = list(book['补单试算'].values)[1:]
        self.assertEqual(order[6:11], (11, 10, 2, 20, 70))
        self.assertIn('后续超限', order[2])
        self.assertIn('W:01.2027', order[12])
        self.assertIn('暂停排柜', book['出货复核']['C2'].value)
        self.assertEqual(book['出货复核']['J2'].value, '未提供历史')
        self.assertIn('原预计库存 50', book['业务周表']['D9'].comment.text)
        self.assertEqual(book['业务周表']['D2'].fill.fgColor.rgb[-6:], 'FFD197')
        self.assertEqual(book['业务周表']['D9'].fill.fgColor.rgb[-6:], 'ADE7BF')
        self.assertEqual(book['业务周表']['E2'].fill.fgColor.rgb[-6:], 'BCC6D1')
        self.assertEqual(book['出货复核'].max_row, 3)

    def test_zero_is_red_missing_is_unknown_and_no_carton_no_quantity(self):
        self.edit(self.source, {'D6': 0, 'E6': None})
        result, book = self.review()
        self.assertEqual(result.partial_products, 1)
        self.assertEqual(book['业务周表']['D2'].fill.fgColor.rgb[-6:], 'FF9999')
        self.assertEqual(book['业务周表']['E2'].value, '—')
        self.assertEqual(book['补单试算']['C2'].value, '缺箱规')
        self.assertIsNone(book['补单试算']['J2'].value)
        self.assertIn('E6', book['问题记录']['F2'].value)
        self.assertEqual(book['出货复核']['I3'].value, '待核')

    def test_all_missing_and_invalid_limits_preserve_product(self):
        self.edit(self.source, {'C6': None, 'D7': 200, 'E8': None})
        result, book = self.review(cartons=self.cartons)
        self.assertEqual(result.assessed_products, 0)
        self.assertEqual(book.active['B2'].value, '全部待核')
        self.assertEqual(book['补单试算'].max_row, 1)
        self.assertEqual(book['出货复核'].max_row, 3)
        self.assertEqual(book['业务周表']['D2'].value, 50)

    def test_history_uses_week_key_and_warehouse(self):
        old = make_detail(self.root / 'old.xlsx', products=('000123',),
                          periods=('Initial', 'W:01.2027', 'W:44.2026'))
        self.edit(old, {'D6': 80, 'E6': 80, 'D5': 10, 'E5': 20})
        result, book = self.review(previous=old)
        self.assertTrue(result.compared)
        rows = {r[1]: r[9:11] for r in list(book['出货复核'].values)[1:]}
        self.assertEqual(rows['W:44.2026'], ('新增缺口', 20))
        self.assertEqual(rows['W:01.2027'], ('新增超限', 10))
        self.edit(old, {'B5': 'other'})
        _, book = self.review(previous=old)
        self.assertIsNone(book['出货复核']['K2'].value)

    def test_conflict_formulas_and_literal_ids(self):
        book = load_workbook(self.cartons)
        sheet = book.active
        sheet.append(['000123', 12])
        sheet.append(['123', 5])
        sheet.append(['bad', '=1+1'])
        sheet.append(['zero', 0])
        template = book.create_sheet('箱率表')
        template.append(['规格', None, '型号', None, None, None, None, '单箱数量'])
        template.append([101, None, 101, None, None, None, None, '=I2/J2', 60, 3])
        template.append([102, None, 102, None, None, None, None, '=VLOOKUP(C3,U:V,2,0)'])
        template['U1'], template['V1'] = 102, 24
        book.save(self.cartons)
        book.close()
        packs = read_cartons(self.cartons)
        self.assertEqual(packs['000123'][1], '箱规冲突')
        self.assertEqual([packs[k][0] for k in ('123', 'bad', 'zero', '101', '102')], [5, None, None, 20, 24])
        _, book = self.review(cartons=self.cartons)
        self.assertIsNone(book['补单试算']['J2'].value)

    def test_carton_alias_and_absolute_ratio(self):
        self.edit(self.cartons, {'A1':'料号 P/N', 'B1':'每箱套数', 'A2':'000123 ',
                                 'C1':'托盘总数量', 'D1':'箱数/托盘',
                                 'B2':'=$C$2 / $D$2', 'C2':60, 'D2':3})
        self.assertEqual(read_cartons(self.cartons)['000123'][0], 20)

    def test_ceiling_limits_and_negative_stock(self):
        self.assertEqual(_trial(-5, 10, 20, 10, '')[:3], (2, 20, 15))
        self.assertEqual(_trial(9, 10, 12, 10, '')[:3], (None, None, None))
        self.assertEqual(_trial(0, 0, 10, 5, '')[:3], (None, None, None))
        self.assertEqual(_trial(10, 10, 12, 1, '')[:3], (None, None, None))
