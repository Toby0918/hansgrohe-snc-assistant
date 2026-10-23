import tempfile
import base64
import unittest
from pathlib import Path

from tests.test_workbook import make_export


def make_file_portal(root: Path, source: Path, wrong=False):
    import html
    if wrong:
        frame = '<h1>Min/Max Replenishment Details</h1><button>Export</button>'
    else:
        payload = base64.b64encode(source.read_bytes()).decode()
        frame = f'''<h1>Due List for Planned Receipts (SMI)</h1>
            <label>Customer Location <input value="TEST01"></label>
            <button onclick="document.querySelector('a').hidden=false">Export</button>
            <a hidden download="export.xlsx" href="data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,{payload}">Export to Microsoft Excel</a>'''
    page = root / ('wrong.html' if wrong else 'portal.html')
    page.write_text(f'<title>SNC Portal Test Fixture</title><iframe srcdoc="{html.escape(frame, quote=True)}"></iframe>', encoding='utf-8')
    return page.as_uri()


class BrowserTests(unittest.TestCase):
    def test_exports_current_due_list_in_iframe_and_processes_download(self):
        from snc_assistant.browser import BrowserSession
        from snc_assistant.workbook import process_export
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'fixture.xlsx', [['001', '0001', '26.10.2026 00:00:00', 10, 'x']])
            browser = BrowserSession(root / 'profile', make_file_portal(root, source), channel=None, headless=True)
            try:
                browser.open()
                downloaded = browser.export_due_list(root / 'incoming')
                result = process_export(downloaded, root / 'out', '2026-10-26', '2026-10-26')
                self.assertEqual(result.matched_count, 1)
                self.assertEqual(result.source_copy.read_bytes(), source.read_bytes())
                self.assertTrue(result.output_file.exists())
                browser.close()
                browser = BrowserSession(root / 'wrong-profile', make_file_portal(root, source, wrong=True), channel=None, headless=True)
                browser.open()
                with self.assertRaisesRegex(RuntimeError, '清单'):
                    browser.export_due_list(root / 'incoming')
            finally:
                browser.close()
