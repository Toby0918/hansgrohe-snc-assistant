from pathlib import Path
import tempfile
import unittest

from snc_assistant.reserve import read_reserve
from snc_assistant.workbook import ProcessingError
from tests.test_blg import workbook


class ReserveTests(unittest.TestCase):
    def load(self, *rows):
        with tempfile.TemporaryDirectory() as tmp:
            return read_reserve(workbook(Path(tmp) / 'targets.xlsx',
                                [['型号', '最小备库数量', '装箱率'], *rows]))['items']

    def test_fraction_and_no_cached_formula(self):
        items = self.load(['001', 2.5, 8], ['002', None, '=1+1'], ['合计', 2.5, None])
        self.assertEqual(set(items), {'001', '002'})
        self.assertEqual(items['001']['target'], 2.5)
        self.assertIsNone(items['002']['target'])
        self.assertIsNone(items['002']['pack'])

    def test_ambiguous_model(self):
        with self.assertRaises(ProcessingError):
            self.load(['001', 10, 8], ['001', 20, 8])

    def test_shared_pack_headers(self):
        from snc_assistant.planning import read_cartons
        with tempfile.TemporaryDirectory() as tmp:
            file = workbook(Path(tmp) / 'plan.xlsx',
                            [['Product','最小备库数量','单箱数量'],['001',22,'24'],['002',8,'=1+1']])
            self.assertEqual(read_reserve(file)['items']['001']['pack'],24)
            self.assertEqual(read_cartons(Path(file))['001'][0],24)
            self.assertIsNone(read_cartons(Path(file))['002'][0])
