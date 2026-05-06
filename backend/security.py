import base64
import hashlib
import hmac
import json
import os
import secrets
import time


SECRET_KEY = os.environ.get("APP_SECRET_KEY", "change-this-development-secret")
TOKEN_TTL_SECONDS = 60 * 60 * 8


def hash_secret(value: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 120_000)
    return f"{salt}${digest.hex()}"


def verify_secret(value: str, stored: str) -> bool:
    salt, _ = stored.split("$", 1)
    return hmac.compare_digest(hash_secret(value, salt), stored)


def create_token(payload: dict) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + TOKEN_TTL_SECONDS
    encoded = base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode()).decode()
    signature = hmac.new(SECRET_KEY.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def decode_token(token: str) -> dict:
    try:
        encoded, signature = token.split(".", 1)
    except ValueError as exc:
        raise ValueError("Invalid token") from exc

    expected = hmac.new(SECRET_KEY.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError("Invalid token signature")

    payload = json.loads(base64.urlsafe_b64decode(encoded.encode()).decode())
    if payload.get("exp", 0) < int(time.time()):
        raise ValueError("Token expired")
    return payload

