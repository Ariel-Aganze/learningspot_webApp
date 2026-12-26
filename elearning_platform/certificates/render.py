"""Draw a certificate (A4 landscape) with Pillow.

The drawing only depends on `CertificateArt`, a plain bundle of text and
signature images, so it can be used for previews, PDFs and tests alike.
Everything is laid out on a 3508 × 2480 canvas (A4 at 300 dpi) and scaled.
"""
import io
import math
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

W, H = 3508, 2480
FONT_DIR = Path(__file__).resolve().parent / "fonts"
LOGO_MARK = Path(settings.BASE_DIR) / "static" / "images" / "site" / "logo-mark.png"

PAPER = (252, 251, 246)
INK = (34, 30, 58)
MUTED = (104, 100, 120)
PURPLE = (46, 32, 109)
PURPLE_SOFT = (88, 70, 160)
GREEN = (47, 140, 10)
GOLD = (176, 141, 62)
GOLD_LIGHT = (214, 186, 120)


@dataclass
class CertificateArt:
    student_name: str
    course_title: str
    completed_on: date
    level: str = ""
    code: str = ""                 # shown masked when empty
    issued_on: date | None = None
    verify_url: str = ""           # QR code target; no QR when empty
    teacher_name: str = ""         # no teacher block when empty
    teacher_title: str = ""
    teacher_signature: bytes | None = None
    signer_name: str = ""
    signer_title: str = ""
    signer_signature: bytes | None = None
    watermark: str = ""            # e.g. "PREVIEW" or "REVOKED"


# --- Helpers ---------------------------------------------------------------------

@lru_cache(maxsize=64)
def _font(name, size, weight=None):
    font = ImageFont.truetype(str(FONT_DIR / name), max(1, int(size)))
    if weight:
        axes = font.get_variation_axes()
        font.set_variation_by_axes([weight if a["name"] == b"Weight" else a["default"] for a in axes])
    return font


def long_date(value):
    return f"{value.day} {value:%B %Y}" if value else ""


def _tracked_width(text, font, tracking):
    if not text:
        return 0
    return sum(font.getlength(ch) for ch in text) + tracking * (len(text) - 1)


def _draw_tracked(draw, cx, y, text, font, fill, tracking):
    """Letter-spaced text centred on cx (top of the line at y)."""
    x = cx - _tracked_width(text, font, tracking) / 2
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill, anchor="la")
        x += font.getlength(ch) + tracking
    return x


def _fit(text, name, size, max_width, weight=None, min_size=20):
    """Largest font (up to size) for which text fits max_width."""
    while size > min_size and _font(name, size, weight).getlength(text) > max_width:
        size -= 4
    return _font(name, size, weight)


def _wrap(text, font, max_width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if line and font.getlength(trial) > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def _signature_image(data):
    if not data:
        return None
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        return img.convert("RGBA")
    except Exception:  # a broken signature must never break the certificate
        return None


# --- Pieces ----------------------------------------------------------------------

def _background(img):
    """Paper with a faint security pattern (guilloche waves) and a big logo."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for k in range(34):
        phase = k * 0.37
        amp = 120 + 4 * k
        pts = [(x, H / 2 + amp * math.sin(x / 260 + phase) * math.cos(x / 900 - phase / 2))
               for x in range(150, W - 150, 12)]
        d.line(pts, fill=GOLD + (22,), width=2)
    try:
        mark = Image.open(LOGO_MARK).convert("RGBA").resize((1250, 1250), Image.LANCZOS)
        alpha = mark.getchannel("A").point(lambda a: a * 0.03)
        mark.putalpha(alpha)
        layer.alpha_composite(mark, ((W - 1250) // 2, (H - 1250) // 2 + 60))
    except OSError:
        pass
    img.alpha_composite(layer)


def _frame(d):
    m = 70
    d.rectangle([m, m, W - m, H - m], outline=PURPLE, width=46)
    d.rectangle([m + 46, m + 46, W - m - 46, H - m - 46], outline=GREEN, width=6)
    g = 150
    d.rectangle([g, g, W - g, H - g], outline=GOLD, width=5)
    d.rectangle([g + 18, g + 18, W - g - 18, H - g - 18], outline=GOLD_LIGHT, width=2)
    # Corner ornaments: a gold diamond with short brackets.
    for cx, cy, sx, sy in ((g, g, 1, 1), (W - g, g, -1, 1), (g, H - g, 1, -1), (W - g, H - g, -1, -1)):
        x, y = cx + sx * 18, cy + sy * 18
        d.line([(x, y + sy * 150), (x, y), (x + sx * 150, y)], fill=GOLD, width=12)
        r = 30
        dx, dy = cx + sx * 70, cy + sy * 70
        d.polygon([(dx, dy - r), (dx + r, dy), (dx, dy + r), (dx - r, dy)], fill=PURPLE, outline=GOLD, width=5)


def _header(img, d):
    try:
        mark = Image.open(LOGO_MARK).convert("RGBA").resize((160, 160), Image.LANCZOS)
        img.alpha_composite(mark, ((W - 160) // 2, 215))
    except OSError:
        pass
    brand = _font("Inter.ttf", 38, 700)
    x = W / 2 - (_tracked_width("LEARNINGSPOT", brand, 16)) / 2
    for i, ch in enumerate("LEARNINGSPOT"):
        d.text((x, 392), ch, font=brand, fill=PURPLE if i < 8 else GREEN, anchor="la")
        x += brand.getlength(ch) + 16

    _draw_tracked(d, W / 2, 470, "CERTIFICATE", _font("Cinzel.ttf", 176, 700), PURPLE, 26)
    sub = _font("Cinzel.ttf", 58, 600)
    text = "OF COMPLETION"
    half = _tracked_width(text, sub, 22) / 2
    _draw_tracked(d, W / 2, 678, text, sub, GOLD, 22)
    for side in (-1, 1):
        x1 = W / 2 + side * (half + 40)
        x2 = W / 2 + side * (half + 330)
        d.line([(x1, 711), (x2, 711)], fill=GOLD, width=4)
        tip = x2 + side * 22
        d.polygon([(x2, 711 - 10), (tip, 711), (x2, 711 + 10)], fill=GOLD)


def _body(d, art):
    italic = _font("CormorantGaramond-Italic.ttf", 70, 500)
    d.text((W / 2, 800), "This is to certify that", font=italic, fill=MUTED, anchor="ma")

    name = art.student_name.strip() or "Student name"
    if re.search(r"[A-Z]{3,}", name):  # capitals are unreadable in a script font
        name_font = _fit(name, "CormorantGaramond-Italic.ttf", 190, 2500, 600)
    else:
        name_font = _fit(name, "GreatVibes-Regular.ttf", 215, 2500)
    d.text((W / 2, 1125), name, font=name_font, fill=PURPLE, anchor="ms")
    line_half = max(700, min(1250, name_font.getlength(name) / 2 + 120))
    d.line([(W / 2 - line_half, 1190), (W / 2 + line_half, 1190)], fill=GOLD, width=4)
    d.ellipse([W / 2 - 11, 1190 - 11, W / 2 + 11, 1190 + 11], fill=GOLD)

    d.text((W / 2, 1235), "has successfully completed", font=italic, fill=MUTED, anchor="ma")

    title = art.course_title.strip() or "Course title"
    title_font = _font("CormorantGaramond.ttf", 118, 700)
    lines = _wrap(title, title_font, 2600)
    if len(lines) > 2:
        title_font = _fit(title, "CormorantGaramond.ttf", 118, 2600 * 2, 700, min_size=60)
        lines = _wrap(title, title_font, 2600)[:2]
    y = 1330
    for line in lines:
        d.text((W / 2, y), line, font=title_font, fill=INK, anchor="ma")
        y += int(title_font.size * 1.08)

    y += 22
    if art.level.strip():
        _draw_tracked(d, W / 2, y, art.level.strip().upper(), _font("Inter.ttf", 40, 600), GREEN, 10)
        y += 76
    d.text((W / 2, y), f"Completed on {long_date(art.completed_on)}",
           font=_font("Inter.ttf", 44, 400), fill=MUTED, anchor="ma")


def _signature_block(img, d, cx, name, title, signature, line_y=1995):
    sig = _signature_image(signature)
    box_w, box_h = 600, 210
    if sig is not None:
        sig.thumbnail((box_w, box_h), Image.LANCZOS)
        img.alpha_composite(sig, (int(cx - sig.width / 2), int(line_y - 12 - sig.height)))
    else:
        d.text((cx, line_y - 30), "Signature pending", font=_font("CormorantGaramond-Italic.ttf", 50, 500),
               fill=(190, 186, 200), anchor="ms")
    d.line([(cx - 330, line_y), (cx + 330, line_y)], fill=INK, width=3)
    d.text((cx, line_y + 30), name, font=_fit(name, "Inter.ttf", 44, 700, 600), fill=INK, anchor="ma")
    if title:
        d.text((cx, line_y + 92), title, font=_fit(title, "Inter.ttf", 34, 700, 400), fill=MUTED, anchor="ma")


def _date_block(d, cx, value, line_y=1995):
    d.text((cx, line_y - 30), long_date(value), font=_font("CormorantGaramond.ttf", 70, 600), fill=INK, anchor="ms")
    d.line([(cx - 330, line_y), (cx + 330, line_y)], fill=INK, width=3)
    d.text((cx, line_y + 30), "Date of issue", font=_font("Inter.ttf", 44, 600), fill=INK, anchor="ma")


def _seal(img, cx, cy, r=175):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    # Ribbon tails.
    for side, colour in ((-1, PURPLE), (1, GREEN)):
        x0 = cx + side * 55
        d.polygon([(x0 - 55, cy + 60), (x0 + 55, cy + 60), (x0 + 55 + side * 30, cy + r + 150),
                   (x0 + side * 15, cy + r + 105), (x0 - 55 + side * 30, cy + r + 150)], fill=colour)
    # Scalloped gold edge.
    points = []
    for i in range(96):
        a = 2 * math.pi * i / 96
        rr = r + (14 if i % 2 else 0)
        points.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(points, fill=GOLD)
    d.ellipse([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], fill=(198, 165, 88), outline=(250, 240, 210), width=4)
    inner = r - 62
    d.ellipse([cx - inner, cy - inner, cx + inner, cy + inner], outline=(250, 240, 210), width=3)
    img.alpha_composite(layer)

    # Text around the ring, one rotated letter at a time.
    text = "LEARNINGSPOT · CERTIFIED · "
    font = _font("Inter.ttf", 30, 700)
    ring = r - 38
    step = 360 / len(text)
    for i, ch in enumerate(text):
        angle = -90 + i * step
        glyph = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
        ImageDraw.Draw(glyph).text((30, 30), ch, font=font, fill=(255, 250, 235), anchor="mm")
        glyph = glyph.rotate(-(angle + 90), resample=Image.BICUBIC)
        x = cx + ring * math.cos(math.radians(angle)) - 30
        y = cy + ring * math.sin(math.radians(angle)) - 30
        img.alpha_composite(glyph, (int(x), int(y)))
    try:
        mark = Image.open(LOGO_MARK).convert("RGBA").resize((130, 130), Image.LANCZOS)
        disc = Image.new("RGBA", (130, 130), (0, 0, 0, 0))
        ImageDraw.Draw(disc).ellipse([0, 0, 129, 129], fill=(255, 252, 242, 255))
        disc.alpha_composite(mark)
        img.alpha_composite(disc, (cx - 65, cy - 65))
    except OSError:
        pass


def _footer(img, d, art):
    small = _font("Inter.ttf", 32, 500)
    label = _font("Inter.ttf", 26, 700)
    x, y = 290, 2175
    d.text((x, y), "CERTIFICATE NO.", font=label, fill=MUTED, anchor="la")
    d.text((x, y + 38), art.code or "Given when issued", font=_font("Inter.ttf", 40, 700), fill=PURPLE, anchor="la")

    if art.verify_url:
        import qrcode
        qr = qrcode.QRCode(border=1, box_size=10, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(art.verify_url)
        qr.make(fit=True)
        code_img = qr.make_image(fill_color=PURPLE, back_color="white").convert("RGBA")
        code_img = code_img.resize((210, 210), Image.NEAREST)
        img.alpha_composite(code_img, (W - 290 - 210, 2050))
        d.text((W - 290 - 240, 2190), "Scan to verify", font=label, fill=MUTED, anchor="ra")
        d.text((W - 290 - 240, 2228), art.verify_url.split("://", 1)[-1], font=_fit(
            art.verify_url, "Inter.ttf", 28, 900, 500), fill=PURPLE, anchor="ra")
    else:
        d.text((W - 290, 2190), "QR code added when issued", font=small, fill=MUTED, anchor="ra")


def _watermark(img, text):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    font = _font("Inter.ttf", 120, 800)
    line = f"{text} · NOT VALID  " if text == "PREVIEW" else f"{text}  "
    tile = Image.new("RGBA", (W * 2, 260), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    td.text((0, 60), line * 12, font=font, fill=(200, 30, 60, 52), anchor="la")
    for row in range(-3, 9):
        rotated = tile.rotate(24, expand=True, resample=Image.BICUBIC)
        layer.alpha_composite(rotated, (-W // 2, row * 520 - 600))
        if row > 6:
            break
    big = _font("Inter.ttf", 330, 900)
    band = Image.new("RGBA", (W, 500), (0, 0, 0, 0))
    ImageDraw.Draw(band).text((W / 2, 250), text, font=big, fill=(200, 30, 60, 70), anchor="mm")
    band = band.rotate(24, expand=True, resample=Image.BICUBIC)
    layer.alpha_composite(band, ((W - band.width) // 2, (H - band.height) // 2))
    img.alpha_composite(layer)


# --- Public API --------------------------------------------------------------------

def render(art: CertificateArt) -> Image.Image:
    img = Image.new("RGBA", (W, H), PAPER + (255,))
    _background(img)
    d = ImageDraw.Draw(img)
    _frame(d)
    _header(img, d)
    _body(d, art)

    signer = art.signer_name or "LearningSpot"
    if art.teacher_name:
        _signature_block(img, d, 950, art.teacher_name, art.teacher_title, art.teacher_signature)
        _signature_block(img, d, W - 950, signer, art.signer_title, art.signer_signature)
        _seal(img, W // 2, 1930)
    else:
        _date_block(d, 950, art.issued_on or art.completed_on)
        _signature_block(img, d, W - 950, signer, art.signer_title, art.signer_signature)
        _seal(img, W // 2, 1930)
    d = ImageDraw.Draw(img)
    _footer(img, d, art)
    if art.watermark:
        _watermark(img, art.watermark)
    return img.convert("RGB")


def render_png(art: CertificateArt, width=1600) -> bytes:
    img = render(art)
    img = img.resize((width, round(H * width / W)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def render_jpeg(art: CertificateArt, width=1600, quality=88) -> bytes:
    img = render(art)
    img = img.resize((width, round(H * width / W)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def render_pdf(art: CertificateArt) -> bytes:
    img = render(art)
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=300, quality=95,
             title=f"Certificate – {art.student_name} – {art.course_title}",
             author="LearningSpot", subject="Certificate of completion", creator="LearningSpot")
    return buf.getvalue()
