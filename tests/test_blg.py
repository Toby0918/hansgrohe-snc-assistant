import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from snc_assistant.blg import amend_prices, history, store_snapshot
from snc_assistant.workbook import ProcessingError


def workbook(path, rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    book.save(path)
    book.close()
    return str(path)


class StockTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.stock = [['Material', 'Plant', 'Base Unit', 'BLG在库', '冻结', '在途'],
                      ['001', 'DE01', 'EA', 3, 900, 2], ['002', 'DE01', 'EA', 0, 0, 10]]
        self.price = [['料号\nP/N', 'DE01 USD price /100pcs'], ['001', 125]]

    def save(self, day='2026-12-28'):
        return store_snapshot(self.root / 'history', dict(day=day,
            stock=workbook(self.root / 's.xlsx', self.stock),
            price=workbook(self.root / 'p.xlsx', self.price)))

    def test_balance_and_replacement(self):
        x = self.save()
        self.assertEqual((x['total'], x['omitted'], x['missing']), ('6.25', 10, 1))
        self.price.append(['002', 30])
        self.assertEqual(self.save()['total'], '9.25')
        self.save('2027-01-01')
        latest, prior = history(self.root / 'history')
        self.assertEqual(latest['week'], prior['week'])
        self.assertGreater(latest['month'], prior['month'])

    def test_price_trace_and_units(self):
        self.price[0].append('USD/件')
        self.price[1].append(1.25)
        result = self.save()
        self.assertEqual(result['total'], '6.25')
        self.assertEqual(result['price_sources']['001'],
                         ['Sheet!B2 · 125 美元/百件', 'Sheet!C2 · 1.25 美元/件'])
        self.price[1][-1] = 125
        self.assertEqual(self.save()['missing'], 2)

    def test_shared_reserve_prices(self):
        from snc_assistant.reserve import read_reserve
        plan = read_reserve(workbook(self.root / 'r.xlsx', [
            ['型号', '最小备库数量', '装箱率', '单价/套'], ['001', 4, 2, 1.257], ['合计',4,None,None]]))
        args = dict(day='2026-12-28', stock=workbook(self.root / 's.xlsx', self.stock),
                    reserveRevision=plan['revision'])
        folder = self.root / 'history'
        result = store_snapshot(folder, args, reserve=plan)
        self.assertEqual((result['total'], result['excluded'], result['missing']), ('6.29', 1, 0))
        self.assertEqual((result['on'], result['transit'], len(result['rows'])), (3, 2, 1))
        self.assertEqual(result['price_sources']['001'], ['Sheet!D2 · 1.257 美元/PCS'])
        args['reserveRevision'] = 'stale'
        with self.assertRaises(ProcessingError):
            store_snapshot(folder, args, reserve=plan)
        self.assertEqual(history(folder)[0]['revision'], result['revision'])

    def test_conflict_and_invalid(self):
        self.price.extend([['001', 300], ['002', 0]])
        self.assertEqual(self.save()['omitted'], 15)
        self.stock[1][3] = None
        with self.assertRaises(ProcessingError):
            self.save()
        self.stock[1][3] = 2
        self.stock.append(self.stock[1])
        with self.assertRaises(ProcessingError):
            self.save()

    def test_price_correction(self):
        snap = self.save()
        folder = self.root / 'history'
        body = dict(day=snap['day'], rates={'002': '1.80'}, revision=snap['revision'])
        amend_prices(folder, body)
        self.assertEqual(history(folder)[0]['total'], '24.25')
        with self.assertRaises(ProcessingError):
            amend_prices(folder, body)
        body.update(revision=history(folder)[0]['revision'], rates={'001': '999'})
        with self.assertRaises(ProcessingError):
            amend_prices(folder, body)
        body['rates'] = {'002': ''}
        amend_prices(folder, body)
        self.assertEqual(history(folder)[0]['total'], snap['total'])
