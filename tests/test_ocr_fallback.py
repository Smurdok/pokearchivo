import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock

from backend.adapters.recognition.tesseract import FallbackOCR


class FallbackOCRTests(unittest.TestCase):
    def test_primary_remains_preferred_when_it_works(self):
        primary, fallback = Mock(), Mock()
        primary.read_regions.return_value = {'header': ['Pikachu']}
        bridge = FallbackOCR(primary, fallback)
        path = Path('test.png')
        self.assertEqual(bridge.read_regions(path), {'header': ['Pikachu']})
        fallback.read_regions.assert_not_called()

    def test_failed_vision_switches_for_session(self):
        primary, fallback = Mock(), Mock()
        primary.read_regions.side_effect = subprocess.CalledProcessError(1, 'vision')
        fallback.read_regions.return_value = {'footer': ['OBF EN 001/197']}
        bridge = FallbackOCR(primary, fallback)
        for _ in range(2):
            self.assertEqual(bridge.read_regions(Path('test.png')), fallback.read_regions.return_value)
        self.assertEqual(primary.read_regions.call_count, 1)
        self.assertEqual(fallback.read_regions.call_count, 2)

    def test_no_primary_binary_uses_fallback(self):
        fallback = Mock()
        bridge = FallbackOCR(None, fallback)
        self.assertEqual(bridge.read_regions(Path('test.png')), fallback.read_regions.return_value)
        self.assertTrue(bridge.primary_failed)

    def test_empty_read_retries_without_disabling_primary(self):
        primary, fallback = Mock(), Mock()
        primary.read_regions.side_effect = [{'header': [], 'footer': []}, {'header': ['Pikachu']}]
        bridge = FallbackOCR(primary, fallback)
        self.assertEqual(bridge.read_regions(Path('test.png')), fallback.read_regions.return_value)
        self.assertEqual(bridge.read_regions(Path('test.png')), {'header': ['Pikachu']})
        self.assertFalse(bridge.primary_failed)
