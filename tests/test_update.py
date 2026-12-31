import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from snc_assistant import update
from snc_assistant.workbook import ProcessingError


class UpdateTests(unittest.TestCase):
    def test_version(self):
        self.assertGreater(update.version('v1.10.0'), update.version('v1.9.9'))
        with self.assertRaises(ProcessingError):
            update.version('v1.2.3/../x')

    def test_reject_unsafe_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'test.zip'
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('SNC-Assistant-1.0.0-win-x64/../.local/data', 'x')
            with self.assertRaises(ProcessingError):
                update.extract(archive, Path(tmp), 'v1.0.0')
            self.assertFalse((Path(tmp) / '.local').exists())

    def test_corrupt_download_keeps_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / '.updates/active.txt'
            marker.parent.mkdir()
            marker.write_text('previous')
            info = dict(available=True, latest='v1.0.0', size=3, digest='0'*64, url='test')
            with patch.dict(os.environ, SNC_INSTALL_ROOT=tmp), patch.object(update, 'latest', return_value=info), \
                    patch.object(update, 'fetch', return_value=io.BytesIO(b'bad')):
                with self.assertRaises(ProcessingError):
                    update.install(info['latest'], info['digest'])
            self.assertEqual(marker.read_text(), 'previous')
            self.assertEqual(list(marker.parent.iterdir()), [marker])
