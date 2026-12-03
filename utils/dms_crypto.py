"""
Backward-compatible re-export.
The canonical implementation now lives in mongodb/crypto/dms_crypto.py.
"""

from mongodb.crypto.dms_crypto import JavaCompatibleCrypto, CryptoConfigurationError

__all__ = ["JavaCompatibleCrypto", "CryptoConfigurationError"]
