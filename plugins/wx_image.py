########################################
# Pinout image builder — wxPython image fallback
# Louis Barbier
# MIT License
########################################
"""Image helpers used when Pillow is not installed.

Some KiCad builds (Linux Flatpak and AppImage) ship a Python without Pillow.
wxPython is always present inside KiCad, so the plugin falls back on wx.Image
for the few raster operations it needs: reading the board image and cropping
its transparent margins.
"""

import io

try:
    import wx
except ImportError:
    wx = None

MISSING_BACKEND_MESSAGE = (
    'No image library available: install Pillow (pip install Pillow) '
    'or run the plugin from KiCad, which provides wxPython.'
)


def available():
    return wx is not None


def alpha_bbox(alpha, width, height, threshold=25):
    """Bounding box (left, top, right, bottom) of pixels whose alpha exceeds threshold.

    `alpha` is a bytes-like object of width * height values. Right and bottom
    are exclusive, like PIL's getbbox(). Returns None when nothing is visible.
    """
    table = bytes(1 if value > threshold else 0 for value in range(256))
    mask = bytes(alpha).translate(table)
    blank = bytes(width)
    rows = [mask[y * width:(y + 1) * width] for y in range(height)]
    visible = [y for y, row in enumerate(rows) if row != blank]
    if not visible:
        return None
    top, bottom = visible[0], visible[-1]
    left = min(rows[y].find(1) for y in visible)
    right = max(rows[y].rfind(1) for y in visible)
    return left, top, right + 1, bottom + 1


def _load(image_path):
    # wx.Image needs a running wx.App, which only exists inside KiCad.
    if wx is None or wx.GetApp() is None:
        raise ImportError(MISSING_BACKEND_MESSAGE)
    no_log = wx.LogNull()  # a failed load must not pop up a wx error dialog
    image = wx.Image(image_path)
    del no_log
    if not image.IsOk():
        raise OSError(f'Cannot read image: {image_path}')
    return image


def _autocrop(image, alpha_threshold):
    """Return (image, cropped) with transparent and faint shadow borders removed."""
    if not image.HasAlpha():
        return image, False
    width, height = image.GetWidth(), image.GetHeight()
    bbox = alpha_bbox(image.GetAlpha(), width, height, alpha_threshold)
    if bbox is None or bbox == (0, 0, width, height):
        return image, False
    left, top, right, bottom = bbox
    return image.GetSubImage(wx.Rect(left, top, right - left, bottom - top)), True


def _dpi(image):
    resolution = image.GetOptionInt(wx.IMAGE_OPTION_RESOLUTIONX)
    if resolution <= 0:
        return 96
    if image.GetOptionInt(wx.IMAGE_OPTION_RESOLUTIONUNIT) == wx.IMAGE_RESOLUTION_CM:
        return resolution * 2.54
    return resolution


def crop_png_in_place(png_path, alpha_threshold=25):
    """Crop the transparent borders of a PNG file, overwriting it."""
    image, cropped = _autocrop(_load(png_path), alpha_threshold)
    if cropped:
        image.SaveFile(png_path, wx.BITMAP_TYPE_PNG)


def read_image_as_png(image_path, alpha_threshold=25):
    """Read an image, autocrop it, and return (png_bytes, width, height, dpi)."""
    image = _load(image_path)
    dpi = _dpi(image)
    image, _cropped = _autocrop(image, alpha_threshold)
    buffer = io.BytesIO()
    if not image.SaveFile(buffer, wx.BITMAP_TYPE_PNG):
        raise OSError(f'Cannot encode image: {image_path}')
    return buffer.getvalue(), image.GetWidth(), image.GetHeight(), dpi
