"""Comprobación de logotipos por su contenido, compartida por el portal y el panel."""

LOGO_MAX_BYTES = 300 * 1024
LOGO_TYPES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def logo_type(data):
    """Tipo de imagen por sus primeros bytes: PNG, JPEG o WebP. Nunca SVG."""
    for magic, kind in LOGO_TYPES:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
