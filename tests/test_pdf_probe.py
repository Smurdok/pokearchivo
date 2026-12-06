"""Integración de diagnóstico macOS sin cartas reales ni red."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc") and Image,
                     "Requiere macOS, swiftc y Pillow")
class NativePDFProbeTests(unittest.TestCase):
    def test_render_full_page_and_keep_order(self):
        script = Path(__file__).resolve().parents[1] / "scripts/spikes/pdf_probe.swift"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / "pdf_probe"
            subprocess.run(
                ["swiftc", "-module-cache-path", str(root / "cache"), str(script), "-o", str(binary)],
                check=True, capture_output=True, timeout=120,
            )
            pdf = root / "synthetic.pdf"
            pages = [Image.new("RGB", (180, 250), color) for color in ("red", "blue")]
            pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=72)
            out = root / "renders"
            out.mkdir()
            result = subprocess.run(
                [str(binary), str(pdf), str(out), "300"], check=True,
                capture_output=True, text=True, timeout=30,
            )
            self.assertIn("Páginas: 2", result.stdout)
            renders = sorted(out.glob("*.png"))
            self.assertEqual([path.name for path in renders], ["page-0001.png", "page-0002.png"])
            for path, expected_channel in zip(renders, (0, 2)):
                with Image.open(path) as image:
                    self.assertEqual(image.size, (750, 1042))
                    for x, y in [(10, 10), (740, 1032), (375, 521)]:
                        pixel = image.convert("RGB").getpixel((x, y))
                        self.assertGreater(pixel[expected_channel], 220)
                        self.assertLess(pixel[1], 35)
            repeat = subprocess.run([str(binary), str(pdf), str(out), "300"], capture_output=True)
            self.assertNotEqual(repeat.returncode, 0)


if __name__ == "__main__":
    unittest.main()
