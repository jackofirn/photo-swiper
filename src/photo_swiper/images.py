"""Phone-sized previews. Originals are only ever read."""
from __future__ import annotations

import threading
from datetime import datetime
from io import BytesIO
from typing import BinaryIO

from PIL import Image, ImageOps, features

Image.MAX_IMAGE_PIXELS = None       # replaced by the explicit check in _open(), which works after JPEG downscaling

FORMATS = {"JPEG": (".jpg", ".jpeg"), "PNG": (".png",), "GIF": (".gif",), "WEBP": (".webp",),
           "BMP": (".bmp",), "TIFF": (".tif", ".tiff")}
if features.check("avif"):
    FORMATS["AVIF"] = (".avif",)
try:
    from pillow_heif import register_heif_opener
except ImportError:
    pass
else:
    register_heif_opener()
    FORMATS["HEIF"] = (".heic", ".heif")

SUFFIXES = frozenset(s for group in FORMATS.values() for s in group)
# seen in a library but not shown: they stay where they are
OTHER = frozenset({".heic", ".heif", ".avif", ".mov", ".mp4", ".m4v", ".avi", ".3gp", ".mkv", ".webm", ".dng", ".cr2",
                   ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2", ".psd", ".jxl", ".svg"}) - SUFFIXES
_DECODING = threading.BoundedSemaphore(2)       # big pictures need a lot of memory: two at a time
_ORIENTATION, _DATE, _EXIF, _DATE_TAKEN = 0x0112, 0x0132, 0x8769, 0x9003


class CannotPreview(Exception):
    pass


def _open(file: BinaryIO, edge: int, max_pixels: int) -> Image.Image:
    im = Image.open(file, formats=list(FORMATS))        # only these decoders, whatever the file claims to be
    if im.width * im.height > max_pixels * 10:
        raise CannotPreview("This picture is too large to preview.")
    im.draft("RGB", (edge, edge))                       # a JPEG can be decoded at 1/2, 1/4 or 1/8 of its size
    if im.width * im.height > max_pixels:
        raise CannotPreview("This picture is too large to preview.")
    return im


def _plain_rgb(im: Image.Image) -> tuple[Image.Image, bytes | None]:
    """-> (an RGB picture, its colour profile if that still applies)."""
    icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None
    if im.mode.startswith("I;16"):                      # 16-bit grey: scale it, or it comes out white
        im = im.point(lambda v: v / 256, "L")
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        im = im.convert("RGBA")
        back = Image.new("RGBA", im.size, "white")
        back.alpha_composite(im)
        im = back
    return im.convert("RGB"), icc


def preview(file: BinaryIO, edge: int, max_pixels: int) -> bytes:
    """A JPEG at most `edge` pixels long, turned the right way up, without the original's metadata."""
    with _DECODING:
        try:
            with _open(file, edge, max_pixels) as im:
                turned = im.getexif().get(_ORIENTATION, 1)
                im.load()                               # the first frame of an animation
                if im.mode in ("P", "PA"):              # palette pictures can't be scaled smoothly
                    im = im.convert("RGBA")
                im.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                small, icc = _plain_rgb(im)
                small.getexif()[_ORIENTATION] = turned
                small = ImageOps.exif_transpose(small)
                out = BytesIO()
                small.save(out, "JPEG", quality=84, icc_profile=icc, exif=b"")
                return out.getvalue()
        except CannotPreview:
            raise
        except MemoryError:
            raise CannotPreview("This picture is too large to preview.") from None
        except Exception as e:      # decoders raise many kinds of error on damaged files
            raise CannotPreview("This file can't be read as a picture. It may be damaged.") from e


def facts(file: BinaryIO) -> dict:
    """Size and date taken from the header, without decoding the picture. {} if it can't be read."""
    try:
        with Image.open(file, formats=list(FORMATS)) as im:
            exif = im.getexif()
            size = im.size[::-1] if exif.get(_ORIENTATION, 1) in (5, 6, 7, 8) else im.size
            stamp = exif.get_ifd(_EXIF).get(_DATE_TAKEN) or exif.get(_DATE)
    except Exception:
        return {}
    found: dict = {"size": size}
    try:
        found["taken"] = datetime.strptime(str(stamp)[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        pass
    return found
