from io import BytesIO

import pytest
from PIL import Image, features

from photo_swiper import images


def file(im, fmt, **save):
    f = BytesIO()
    im.save(f, fmt, **save)
    f.seek(0)
    return f


def shown(f, edge=400, max_pixels=10**8):
    return Image.open(BytesIO(images.preview(f, edge, max_pixels)))


def near(a, b):
    return all(abs(x - y) < 40 for x, y in zip(a, b, strict=True))


@pytest.mark.parametrize("orientation", range(1, 9))
def test_every_orientation_ends_up_upright(orientation):
    upright = Image.new("RGB", (120, 60), "blue")
    upright.paste("red", (0, 0, 60, 30))                # red at the top left
    T = Image.Transpose                                 # how a camera would have stored it
    stored = {1: None, 2: T.FLIP_LEFT_RIGHT, 3: T.ROTATE_180, 4: T.FLIP_TOP_BOTTOM, 5: T.TRANSPOSE,
              6: T.ROTATE_90, 7: T.TRANSVERSE, 8: T.ROTATE_270}[orientation]
    exif = Image.Exif()
    exif[0x0112] = orientation
    f = file(upright.transpose(stored) if stored is not None else upright, "JPEG", exif=exif, quality=95)
    assert images.facts(f)["size"] == (120, 60)
    f.seek(0)
    im = shown(f)
    assert im.size == (120, 60) and not im.getexif()
    assert near(im.getpixel((15, 10)), (254, 0, 0)) and near(im.getpixel((100, 50)), (0, 0, 254))


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "GIF", "WEBP", "BMP", "TIFF", "AVIF", "HEIF"])
def test_formats(fmt):
    if fmt == "AVIF" and not features.check("avif"):
        pytest.skip("this Pillow has no AVIF")
    if fmt == "HEIF":
        pytest.importorskip("pillow_heif")
    im = shown(file(Image.new("RGB", (800, 300), "green"), fmt), 400)
    assert im.format == "JPEG" and im.size == (400, 150) and near(im.getpixel((200, 70)), (0, 128, 0))


def test_a_turned_heic_is_turned_once():
    pytest.importorskip("pillow_heif")
    exif = Image.Exif()
    exif[0x0112] = 6
    f = file(Image.new("RGB", (200, 100), "green"), "HEIF", exif=exif.tobytes())
    size = images.facts(f)["size"]
    f.seek(0)
    assert size == shown(f).size == (100, 200)


@pytest.mark.parametrize("mode", ["1", "L", "LA", "P", "RGBA", "I;16", "CMYK"])
def test_colour_modes(mode):
    im = Image.new(mode, (50, 50), 30000 if mode == "I;16" else 0)
    assert shown(file(im, "TIFF" if mode == "CMYK" else "PNG")).mode == "RGB"
    if mode == "I;16":
        assert 100 < shown(file(im, "PNG")).getpixel((5, 5))[0] < 130


def test_a_very_large_jpeg_is_shown_and_a_very_large_png_is_refused():
    big = Image.new("RGB", (12000, 9000), "green")                       # 108 megapixels, over the limit of 100
    assert shown(file(big, "JPEG"), 1600).size == (1600, 1200)
    with pytest.raises(images.CannotPreview, match="too large"):
        images.preview(file(big.convert("1"), "PNG"), 1600, 10**8)


@pytest.mark.parametrize("data", [b"", b"not a picture", b"\xff\xd8\xff\xe0 cut", b"%!PS-Adobe-3.0 EPSF-3.0\n"])
def test_damaged_files_are_an_answer_not_a_crash(data):
    with pytest.raises(images.CannotPreview):
        images.preview(BytesIO(data), 400, 10**8)
    assert images.facts(BytesIO(data)) == {}


def test_a_truncated_photo():
    whole = file(Image.effect_noise((900, 900), 80).convert("RGB"), "JPEG").getvalue()
    with pytest.raises(images.CannotPreview):
        images.preview(BytesIO(whole[:len(whole) // 3]), 400, 10**8)
