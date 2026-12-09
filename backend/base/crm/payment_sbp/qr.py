import base64
import binascii
from io import BytesIO

from PIL import Image, UnidentifiedImageError

MAX_QR_BYTES = 1024 * 1024


def normalize_qr(source: str) -> str:
    """Store a bounded PNG and discard the original format and metadata."""
    if len(source) > 4 * (MAX_QR_BYTES + 2) // 3:
        raise ValueError("QR image exceeds 1 MiB")
    try:
        raw = base64.b64decode(source, validate=True)
        if len(raw) > MAX_QR_BYTES:
            raise ValueError("QR image exceeds 1 MiB")
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG")) as image:
            if max(image.size) > 1600:
                raise ValueError("QR image exceeds 1600 pixels")
            output = BytesIO()
            image.convert("RGB").save(output, "PNG")
        if output.tell() > MAX_QR_BYTES:
            raise ValueError("QR image exceeds 1 MiB")
        return base64.b64encode(output.getvalue()).decode("ascii")
    except (
        binascii.Error,
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
    ):
        raise ValueError("Invalid QR image") from None
