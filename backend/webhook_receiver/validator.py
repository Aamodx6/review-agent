"""GitHub webhook HMAC-SHA256 signature verification."""

import hashlib
import hmac

from core.exceptions import WebhookSignatureError


def verify_github_signature(secret: str, body: bytes, signature_header: str | None) -> None:
    """Verify X-Hub-Signature-256 header against payload bytes."""
    if not signature_header or not signature_header.startswith("sha256="):
        raise WebhookSignatureError("Missing or malformed X-Hub-Signature-256 header")
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header):
        raise WebhookSignatureError("Invalid GitHub webhook signature")
