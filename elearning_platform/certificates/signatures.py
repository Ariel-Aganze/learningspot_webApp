"""Turn an uploaded or drawn signature into a clean, transparent PNG."""
import base64
import binascii
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 30_000_000
INK = (20, 32, 74)          # deep navy, like a fountain pen
OUT_MAX = (1200, 420)


class SignatureError(ValueError):
    pass


def _open(data):
    if len(data) > MAX_UPLOAD_BYTES:
        raise SignatureError("The image is too large (5 MB maximum).")
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:
            raise SignatureError("The image is too large. Please use a smaller photo.")
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise SignatureError("This file isn't an image we can read. Please upload a PNG or JPG.")
    return ImageOps.exif_transpose(img)


def clean(data: bytes) -> bytes:
    """Remove the paper background, recolour the ink and crop to the signature."""
    img = _open(data)
    if img.width > 3000 or img.height > 3000:
        img.thumbnail((3000, 3000))
    rgba = img.convert("RGBA")
    gray = rgba.convert("L")

    # Paper = a bright level most pixels reach; ink = the darkest strokes.
    hist = gray.histogram()
    total = sum(hist)

    def percentile(p):
        running = 0
        for level, count in enumerate(hist):
            running += count
            if running >= total * p:
                return level
        return 255

    paper = percentile(0.60)
    ink = percentile(0.001)
    if paper - ink < 40:
        raise SignatureError("We couldn't find a signature in this image. Sign in dark ink on white paper.")
    top = paper - 18
    span = max(1, top - ink)
    alpha = gray.point(lambda v: 0 if v >= top else min(255, int((top - v) * 255 / span * 1.25)))
    # Keep any transparency the file already had.
    alpha = Image.composite(alpha, Image.new("L", alpha.size, 0), rgba.getchannel("A"))

    box = alpha.point(lambda a: 255 if a > 40 else 0).getbbox()
    if not box:
        raise SignatureError("We couldn't find a signature in this image. Sign in dark ink on white paper.")
    pad = 12
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(alpha.width, box[2] + pad), min(alpha.height, box[3] + pad))
    alpha = alpha.crop(box)
    if alpha.width < 30 or alpha.height < 12:
        raise SignatureError("The signature is too small. Please sign larger.")

    out = Image.new("RGBA", alpha.size, INK + (0,))
    out.putalpha(alpha)
    out.thumbnail(OUT_MAX, Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def from_data_url(value: str) -> bytes:
    """Decode the PNG data URL sent by the drawing pad."""
    prefix = "data:image/png;base64,"
    if not value.startswith(prefix):
        raise SignatureError("Please draw your signature again.")
    try:
        data = base64.b64decode(value[len(prefix):], validate=True)
    except (binascii.Error, ValueError):
        raise SignatureError("Please draw your signature again.")
    # Drawn on a transparent canvas: put it on white so clean() treats it like paper.
    img = _open(data).convert("RGBA")
    page = Image.new("RGBA", img.size, (255, 255, 255, 255))
    page.alpha_composite(img)
    buf = io.BytesIO()
    page.convert("RGB").save(buf, "PNG")
    return clean(buf.getvalue())
