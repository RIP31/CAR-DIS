"""Authenticated encryption for personally identifiable information (PII).

Values are encrypted with AES-256-GCM. The stored format is::

    enc:v1:<key-id>:<base64url(nonce || ciphertext || tag)>

* ``key-id`` is a short fingerprint of the key so that keys can be rotated:
  new values are always written with ``PII_ENCRYPTION_KEY`` while values
  written with a key listed in ``PII_ENCRYPTION_OLD_KEYS`` remain readable.
* Values without the ``enc:v1:`` prefix are legacy plaintext rows written
  before encryption was introduced. They are returned unchanged so that no
  customer data is lost; ``python -m app.scripts.encrypt_pii`` re-encrypts them.

Keys live only in environment variables, never in the database or the code.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from app.core.settings import decode_key, get_settings

logger = logging.getLogger(__name__)

PREFIX = "enc:v1:"
NONCE_BYTES = 12


class DecryptionError(Exception):
    pass


def _key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:8]


class FieldCipher:
    def __init__(self, primary_key: bytes, old_keys: list[bytes] | None = None) -> None:
        self._primary = AESGCM(primary_key)
        self._primary_id = _key_id(primary_key)
        self._keys = {self._primary_id: self._primary}
        for key in old_keys or []:
            self._keys.setdefault(_key_id(key), AESGCM(key))

    @staticmethod
    def is_encrypted(value: str | None) -> bool:
        return bool(value) and value.startswith(PREFIX)

    def encrypt(self, plaintext: str) -> str:
        nonce = os.urandom(NONCE_BYTES)
        # The key id is bound as associated data so a value cannot be moved
        # between key ids without detection.
        ciphertext = self._primary.encrypt(nonce, plaintext.encode("utf-8"), self._primary_id.encode())
        token = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{PREFIX}{self._primary_id}:{token}"

    def decrypt(self, stored: str) -> str:
        if not self.is_encrypted(stored):
            return stored  # legacy plaintext
        try:
            key_id, token = stored[len(PREFIX):].split(":", 1)
            aes = self._keys[key_id]
            raw = base64.urlsafe_b64decode(token.encode("ascii"))
            plaintext = aes.decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], key_id.encode())
        except (KeyError, ValueError, InvalidTag) as exc:
            raise DecryptionError("Unable to decrypt protected field") from exc
        return plaintext.decode("utf-8")

    def needs_reencryption(self, stored: str | None) -> bool:
        """True for legacy plaintext or values written with a retired key."""
        if not stored:
            return False
        if not self.is_encrypted(stored):
            return True
        return not stored.startswith(f"{PREFIX}{self._primary_id}:")


@lru_cache
def get_cipher() -> FieldCipher:
    settings = get_settings()
    return FieldCipher(
        decode_key(settings.pii_encryption_key),
        [decode_key(k) for k in settings.pii_encryption_old_keys],
    )


class EncryptedString(TypeDecorator):
    """A string column transparently encrypted at rest with AES-GCM."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        if value is None or value == "":
            return None
        if FieldCipher.is_encrypted(value):
            return value
        return get_cipher().encrypt(value)

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        try:
            return get_cipher().decrypt(value)
        except DecryptionError:
            # Never log the value itself.
            logger.warning("A protected field could not be decrypted (wrong or missing key).")
            return None


def mask_value(value: str | None, visible: int = 4) -> str | None:
    """Mask all but the last ``visible`` characters, e.g. ``******5678``."""
    if not value:
        return None
    value = str(value)
    if len(value) <= visible:
        return "*" * len(value)
    return "*" * (len(value) - visible) + value[-visible:]


def mask_date_of_birth(value: str | None) -> str | None:
    """Only the year of birth is shown: ``1990-**-**``."""
    if not value:
        return None
    year = str(value)[:4]
    return f"{year}-**-**" if year.isdigit() else "****-**-**"
