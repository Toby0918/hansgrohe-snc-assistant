import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

import openpyxl
import playwright

from snc_assistant.app import create_server
from tests.test_blg import workbook
from tests.test_detail import make_detail


class WebTests(unittest.TestCase):
    def test_local_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_detail(root / 'grid.xlsx')
            book = openpyxl.load_workbook(source)
            book.active['E5'] = 20
            book.save(source)
            book.close()
            stock = workbook(root / 'stock.xlsx', [
                ['Material', 'Plant', 'Base Unit', 'BLG在库', '在途'],
                ['001', 'DE01', 'EA', 3, 2], ['002', 'DE01', 'EA', 0, 10]])
            price = workbook(root / 'prices.xlsx', [['Material', 'USD/件'], ['001', 1.25]])
            targets = workbook(root / 'targets.xlsx', [['型号', '最小备库数量', '装箱率', '单价/套'],
                                                         ['000123', 52.5, 2, 5], ['001', 10, 2, 3.25]])
            server = create_server(root, channel=None, headless=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                driver = Path(playwright.__file__).parent / 'driver'
                node = driver / 'node.exe'
                subprocess.run([node if node.exists() else driver / 'node',
                                Path(__file__).with_name('review_ui.cjs'), driver / 'package',
                                f'http://127.0.0.1:{server.server_port}/', source, stock, price, targets],
                               check=True, timeout=45)
            finally:
                server.shutdown()
                server.server_close()
                server.controller.close()
