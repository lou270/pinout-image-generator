"""Tests for the Pillow-less code path (KiCad Linux Flatpak / AppImage)."""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGINS_DIR = os.path.join(ROOT_DIR, 'plugins')
sys.path.insert(0, PLUGINS_DIR)

import wx_image  # noqa: E402


def _run_without_pillow(script, *args):
    """Run a script in a fresh interpreter where `import PIL` fails."""
    prelude = (
        'import sys\n'
        "sys.modules['PIL'] = None\n"
        f'sys.path.insert(0, {PLUGINS_DIR!r})\n'
    )
    return subprocess.run(
        [sys.executable, '-c', prelude + textwrap.dedent(script), *args],
        capture_output=True, text=True, timeout=120,
    )


class TestAlphaBbox(unittest.TestCase):

    def _alpha(self, width, height, box, value=255):
        left, top, right, bottom = box
        alpha = bytearray(width * height)
        for y in range(top, bottom):
            for x in range(left, right):
                alpha[y * width + x] = value
        return alpha

    def test_bbox_of_opaque_box(self):
        alpha = self._alpha(100, 80, (20, 10, 70, 60))
        self.assertEqual(wx_image.alpha_bbox(alpha, 100, 80), (20, 10, 70, 60))

    def test_faint_pixels_are_ignored(self):
        alpha = self._alpha(50, 50, (10, 10, 40, 40))
        alpha[0] = 25  # faint shadow, at the threshold
        self.assertEqual(wx_image.alpha_bbox(alpha, 50, 50), (10, 10, 40, 40))
        alpha[0] = 26
        self.assertEqual(wx_image.alpha_bbox(alpha, 50, 50), (0, 0, 40, 40))

    def test_fully_transparent(self):
        self.assertIsNone(wx_image.alpha_bbox(bytes(30 * 20), 30, 20))

    def test_fully_opaque(self):
        self.assertEqual(wx_image.alpha_bbox(b'\xff' * 600, 30, 20), (0, 0, 30, 20))


class TestWithoutPillow(unittest.TestCase):

    def test_plugin_modules_import(self):
        result = _run_without_pillow("""
            import function, board_render
            assert function.Image is None and board_render.Image is None
        """)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_svg_only_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_svg = os.path.join(tmp, 'out.svg')
            result = _run_without_pillow("""
                import function
                from Pin import Pin
                pin = Pin(cx=5.0, cy=10.0, r=0.85, number=1, side='left')
                pin.add_function('VCC', '#E83131')
                function.render_pinout([pin], None, (30.0, 30.0), sys.argv[1], export_png=False)
            """, out_svg)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertGreater(os.path.getsize(out_svg), 0)


@unittest.skipUnless(wx_image.available(), 'wxPython not installed')
class TestWxFallback(unittest.TestCase):
    """Runs under KiCad's Python, which bundles wxPython."""

    def setUp(self):
        import wx
        self.wx = wx
        self.app = wx.GetApp() or wx.App(False)
        self.tmp = tempfile.TemporaryDirectory()
        self.png = os.path.join(self.tmp.name, 'board.png')
        image = wx.Image(100, 80)
        image.SetRGB(wx.Rect(0, 0, 100, 80), 34, 139, 34)
        image.InitAlpha()
        for y in range(80):
            for x in range(100):
                image.SetAlpha(x, y, 255 if 20 <= x < 70 and 10 <= y < 60 else 0)
        image.SaveFile(self.png, wx.BITMAP_TYPE_PNG)

    def tearDown(self):
        self.tmp.cleanup()

    def test_crop_png_in_place(self):
        wx_image.crop_png_in_place(self.png)
        image = self.wx.Image(self.png)
        self.assertEqual((image.GetWidth(), image.GetHeight()), (50, 50))

    def test_read_image_as_png(self):
        data, width, height, dpi = wx_image.read_image_as_png(self.png)
        self.assertEqual((width, height), (50, 50))
        self.assertTrue(data.startswith(b'\x89PNG'))
        self.assertGreater(dpi, 0)

    def test_render_embeds_board_image(self):
        out_svg = os.path.join(self.tmp.name, 'out.svg')
        result = _run_without_pillow("""
            import wx
            app = wx.App(False)
            import function
            from Pin import Pin
            pin = Pin(cx=5.0, cy=10.0, r=0.85, number=1, side='left')
            pin.add_function('VCC', '#E83131')
            function.render_pinout([pin], sys.argv[1], (30.0, 30.0), sys.argv[2], export_png=True)
        """, self.png, out_svg)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(out_svg, encoding='utf-8') as handle:
            self.assertIn('data:image/png;base64,', handle.read())


if __name__ == '__main__':
    unittest.main()
