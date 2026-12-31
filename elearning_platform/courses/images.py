"""Course images: checked, turned upright, cropped to the 16:10 card shape and compressed."""
import io

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.text import slugify

MAX_UPLOAD_MB = 10
MAX_PIXELS = 40_000_000
MIN_SIZE = (480, 300)
OUTPUT_WIDTH = 1600          # 1600x1000 is sharp on large screens and stays small
RATIO = 16 / 10


def prepare_course_image(uploaded, title=""):
    """Return a ContentFile (JPEG) ready to save, or raise ValidationError."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValidationError(f"The image is too large. Please use one under {MAX_UPLOAD_MB} MB.")
    try:
        uploaded.seek(0)
        image = Image.open(uploaded)
        if image.width * image.height > MAX_PIXELS:
            raise ValidationError("The image has too many pixels. Please use a smaller one.")
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationError("This file isn't an image we can read. Please upload a JPG, PNG or WebP photo.")

    image = ImageOps.exif_transpose(image)
    if image.width < MIN_SIZE[0] or image.height < MIN_SIZE[1]:
        raise ValidationError(f"The image is too small ({image.width}×{image.height}). "
                              f"Please use one at least {MIN_SIZE[0]}×{MIN_SIZE[1]} pixels.")
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.getchannel("A"))
        image = background
    else:
        image = image.convert("RGB")

    # Largest 16:10 area of the photo, kept centred, never enlarged.
    width = min(OUTPUT_WIDTH, image.width, int(image.height * RATIO))
    image = ImageOps.fit(image, (width, round(width / RATIO)), Image.LANCZOS, centering=(0.5, 0.5))

    out = io.BytesIO()
    image.save(out, "JPEG", quality=82, optimize=True, progressive=True)
    name = f"{slugify(title)[:60] or 'course'}.jpg"
    return ContentFile(out.getvalue(), name=name)
