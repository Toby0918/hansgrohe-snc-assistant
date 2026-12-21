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


def make_detail_portal(root: Path, source: Path, ambiguous=False, no_menu=False, mixed=False, confirm=False):
    import html
    payload = base64.b64encode(source.read_bytes()).decode()
    frame = f'''<h1>Min/Max Replenishment Details</h1><h2>Key Figures</h2>
        <button onclick="throw Error('Print must not be clicked')">Print Version</button>
        <span title="Export" tabindex="0" onclick="setTimeout(()=>document.querySelector('a').hidden=false,1800)">&#8659;</span>
        <button onclick="throw Error('Save must not be clicked')">Save Planned Receipts</button>
        <a hidden download="export.xlsx" href="data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,{payload}">Export to Microsoft Excel</a>'''
    if no_menu:
        frame = frame.replace("setTimeout(()=>document.querySelector('a').hidden=false,1800)", "void 0")
    if ambiguous:
        frame += '<span title="Export">another export</span>'
    if mixed:
        frame += '<button onclick="setTimeout(()=>document.querySelector(\'a\').hidden=false,1800)">Export</button>'
    if confirm:
        frame = frame.replace('<a hidden download=', '<a hidden onclick="if (!window.confirmed) { event.preventDefault(); this.hidden=true; document.querySelector(\'section\').hidden=false; }" download=')
        frame += '''<button onclick="throw Error('Unrelated OK must not be clicked')">OK</button>
            <section hidden><h3>Export to Microsoft Excel</h3>
            <p>196.625 table cells are to be exported. This means the export may take a while or fail.</p>
            <p>Do you want to continue?</p>
            <div onclick="window.confirmed=true; this.parentElement.hidden=true; document.querySelector('a').click()"><span>OK</span></div>
            <div><span>Cancel</span></div></section>'''
    page = root / ('detail-mixed.html' if mixed else 'detail-ambiguous.html' if ambiguous else 'detail-no-menu.html' if no_menu else 'detail.html')
    page.write_text(f'<title>Detail local fixture</title><iframe srcdoc="{html.escape(frame, quote=True)}"></iframe>', encoding='utf-8')
    return page.as_uri()


class BrowserTests(unittest.TestCase):
    def test_detail_export_confirms_only_excel_large_export_prompt(self):
        from snc_assistant.browser import BrowserSession
        from tests.test_detail import make_detail
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            browser = BrowserSession(root / 'profile', make_detail_portal(root, source, confirm=True), channel=None, headless=True)
            try:
                browser.open()
                downloaded = browser.export_detail(root / 'incoming')
                self.assertEqual(downloaded.read_bytes(), source.read_bytes())
            finally:
                browser.close()

    def test_manual_browser_download_keeps_excel_name_after_closing(self):
        import time
        from snc_assistant.browser import BrowserSession
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_export(root / 'fixture.xlsx', [['001', '0001', '26.10.2026', 10, 'x']])
            payload = base64.b64encode(source.read_bytes()).decode()
            portal = root / 'manual.html'
            portal.write_text(f'''<a download="manual-export.xlsx"
                href="data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,{payload}">Excel</a>
                <script>setTimeout(() => document.querySelector('a').click(), 500)</script>''', encoding='utf-8')
            browser = BrowserSession(root / 'profile', portal.as_uri(), channel='msedge', headless=True)
            downloaded = root / 'downloads' / 'manual-export.xlsx'
            try:
                browser.open()
                deadline = time.monotonic() + 6
                while (not downloaded.is_file() or downloaded.stat().st_size != source.stat().st_size) and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertEqual(downloaded.read_bytes(), source.read_bytes())
                time.sleep(2)
            finally:
                browser.close()
            self.assertEqual(downloaded.read_bytes(), source.read_bytes())

    def test_export_ambiguity_is_rejected_across_different_control_types(self):
        from snc_assistant.browser import BrowserSession
        from tests.test_detail import make_detail
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            browser = BrowserSession(root / 'profile', make_detail_portal(root, source, mixed=True), channel=None, headless=True)
            try:
                browser.open()
                with self.assertRaisesRegex(RuntimeError, '唯一'):
                    browser.export_detail(root / 'incoming')
            finally:
                browser.close()

    def test_detail_sap_icon_and_delayed_menu_export_only_downloads_excel(self):
        from snc_assistant.browser import BrowserSession
        from tests.test_detail import make_detail
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            browser = BrowserSession(root / 'profile', make_detail_portal(root, source), channel=None, headless=True)
            try:
                browser.open()
                downloaded = browser.export_detail(root / 'incoming')
                self.assertEqual(downloaded.read_bytes(), source.read_bytes())
                browser.close()
                browser = BrowserSession(root / 'ambiguous', make_detail_portal(root, source, ambiguous=True), channel=None, headless=True)
                browser.open()
                with self.assertRaisesRegex(RuntimeError, 'Export'):
                    browser.export_detail(root / 'incoming')
            finally:
                browser.close()

    def test_missing_excel_menu_fails_before_waiting_for_download(self):
        import time
        from snc_assistant.browser import BrowserSession
        from tests.test_detail import make_detail
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = make_detail(root / 'grid.xlsx')
            browser = BrowserSession(root / 'profile', make_detail_portal(root, source, no_menu=True), channel=None, headless=True)
            try:
                browser.open()
                start = time.monotonic()
                with self.assertRaisesRegex(RuntimeError, '菜单未出现'):
                    browser.export_detail(root / 'incoming')
                self.assertLess(time.monotonic() - start, 20)
                self.assertEqual(list((root / 'incoming').rglob('*.xlsx')), [])
            finally:
                browser.close()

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
