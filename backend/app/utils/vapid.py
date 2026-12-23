"""The key that identifies this server to the push services (VAPID, RFC 8292)."""

import base64
import binascii
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

# Push services accept at most 24 hours
_TOKEN_LIFETIME_SECONDS = 12 * 60 * 60


def b64url_decode(value: str) -> bytes:
    """Decode either base64 alphabet, padded or not; ValueError if it is neither."""
    value = value.strip().rstrip("=").replace("+", "-").replace("/", "_")
    try:
        return base64.b64decode(
            value + "=" * (-len(value) % 4), altchars=b"-_", validate=True
        )
    except binascii.Error as error:
        raise ValueError("Not base64") from error


def b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def load_private_key(value: str) -> ec.EllipticCurvePrivateKey:
    raw = b64url_decode(value)
    if len(raw) != 32:
        raise ValueError("Not 32 bytes")
    return ec.derive_private_key(int.from_bytes(raw), ec.SECP256R1())


def encode_public_key(key: ec.EllipticCurvePrivateKey) -> str:
    """The public key as browsers and push services take it."""
    return b64url_encode(
        key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )


def authorization(key: ec.EllipticCurvePrivateKey, origin: str, subject: str) -> str:
    """The Authorization header for requests to a push service."""
    token = jwt.encode(
        {
            "aud": origin,
            "exp": int(time.time()) + _TOKEN_LIFETIME_SECONDS,
            "sub": subject,
        },
        key,
        algorithm="ES256",
    )
    return f"vapid t={token}, k={encode_public_key(key)}"
