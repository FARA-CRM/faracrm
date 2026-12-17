"""Bounded file reads for incoming photos and operator-selected QR images."""

from io import BytesIO

from PIL import Image, UnidentifiedImageError

MAX_IMAGE = 8 * 1024 * 1024


async def load_private_file(models, attachment_id, parent, parent_id, *, privileged=True):
    model = models.attachment.sudo() if privileged else models.attachment
    source = await model.search_one(filter=[
        ("id", "=", attachment_id), ("res_model", "=", parent), ("res_id", "=", parent_id),
    ], fields=["id", "size", "storage_id", "storage_file_id", "storage_file_url", "storage_parent_id",
               "name", "mimetype", "res_model", "res_id", "public"])
    if not source or source.public or not source.size or not 0 < source.size <= MAX_IMAGE:
        return None
    data = await (source.sudo() if privileged else source).read_content()
    return data if data and len(data) <= MAX_IMAGE else None


def picture_info(data):
    if not data:
        return None
    try:
        with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
            if image.width * image.height > 16_000_000:
                return None
            result = ("png", "image/png") if image.format == "PNG" else ("jpg", "image/jpeg")
            image.verify()
            return result
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def receipt_info(data):
    image = picture_info(data)
    if image:
        return image
    if data and data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"):
        return "pdf", "application/pdf"
    return None
