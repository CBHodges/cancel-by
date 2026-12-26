"""Hand-checked validation of the frozen input contract and of the raw bytes it describes."""

import re

from .envelope import sha256_hex
from .errors import ReaderFailure
from .limits import CONTRACT_VERSION, MAX_DOCUMENT_BYTES, MEDIA_TYPES

JOB_PATTERN = re.compile(r"^[A-Z][A-Z0-9_-]{1,63}$")
SHA_PATTERN = re.compile(r"^[a-f0-9]{64}$")
FIELDS = {"version", "job", "original_sha256", "media", "byte_length"}
INVALID_JOB = "INVALID-JOB"


def safe_job(request):
    """The request job when it is contract-valid, else a fixed placeholder job ID."""
    job = request.get("job") if isinstance(request, dict) else None
    return job if isinstance(job, str) and JOB_PATTERN.fullmatch(job) else INVALID_JOB


def _check_shape(request):
    if not isinstance(request, dict) or set(request) != FIELDS:
        raise ReaderFailure("corrupt", "input metadata does not match the input contract")
    if request["version"] != CONTRACT_VERSION:
        raise ReaderFailure("corrupt", "unsupported contract version")
    if not isinstance(request["job"], str) or not JOB_PATTERN.fullmatch(request["job"]):
        raise ReaderFailure("corrupt", "invalid job identifier")
    sha = request["original_sha256"]
    if not isinstance(sha, str) or not SHA_PATTERN.fullmatch(sha):
        raise ReaderFailure("corrupt", "invalid original_sha256")
    length = request["byte_length"]
    if isinstance(length, bool) or not isinstance(length, int) or length < 1:
        raise ReaderFailure("corrupt", "invalid byte_length")


def validate(request, content):
    """Validate metadata, size, media and digest before any parsing; return the media type."""
    if not isinstance(content, (bytes, bytearray)):
        raise ReaderFailure("corrupt", "content is not bytes")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise ReaderFailure("resource_limit", "document exceeds 10 MiB")
    _check_shape(request)
    if request["byte_length"] > MAX_DOCUMENT_BYTES:
        raise ReaderFailure("resource_limit", "declared length exceeds 10 MiB")
    if request["media"] not in MEDIA_TYPES:
        raise ReaderFailure("unsupported", "media type is not supported")
    if request["byte_length"] != len(content):
        raise ReaderFailure("corrupt", "byte length does not match the input metadata")
    if sha256_hex(bytes(content)) != request["original_sha256"]:
        raise ReaderFailure("corrupt", "SHA-256 does not match the input metadata")
    return request["media"]
