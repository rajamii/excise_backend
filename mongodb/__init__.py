"""
Centralized MongoDB & DMS package for SEMS Excise Backend.
Organized into:
  - config/      : MongoDB connection pool, GridFS buckets (fs & fs_temp), and indexes
  - crypto/      : AES-256-CBC encryption & HMAC-SHA256 signing
  - services/    : DMSService business logic (temp, permanent, promotion, query)
  - controllers/ : REST API view & URL entrypoints
"""

from mongodb.services.dms_service import DMSService, dms_client
from mongodb.crypto.dms_crypto import JavaCompatibleCrypto, CryptoConfigurationError
from mongodb.config.connection import MongoGridFSManager

__all__ = [
    "DMSService",
    "dms_client",
    "JavaCompatibleCrypto",
    "CryptoConfigurationError",
    "MongoGridFSManager",
]
