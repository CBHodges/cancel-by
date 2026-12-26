"""Hard resource limits and feature constants for the offline reader (one place for every bound)."""

MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 1_000_000
MAX_PDF_PAGES = 50
MAX_IMAGE_PIXELS = 40_000_000
OCR_TIME_LIMIT_SECONDS = 60.0
SUBPROCESS_TIMEOUT_SECONDS = 60.0
PAGE_SEPARATOR = "\n\f\n"
CONTRACT_VERSION = "1.0"
MEDIA_TYPES = ("text/plain", "message/rfc822", "application/pdf", "image/png", "image/jpeg")
