"""
Backward-compatible re-export.
The canonical implementation now lives in mongodb/services/dms_service.py.
"""

from mongodb.services.dms_service import DMSService, dms_client

__all__ = ["DMSService", "dms_client"]
