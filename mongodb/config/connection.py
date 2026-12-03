import os
import logging
from django.conf import settings

try:
    from pymongo import MongoClient
    from bson.objectid import ObjectId
    import gridfs
    HAS_PYMONGO = True
except ImportError:
    MongoClient = None
    ObjectId = None
    gridfs = None
    HAS_PYMONGO = False

logger = logging.getLogger(__name__)


class MongoGridFSManager:
    """
    Manages the thread-safe MongoDB connection pool and isolated GridFS buckets:
      - Permanent bucket: fs.files & fs.chunks
      - Temporary bucket: fs_temp.files & fs_temp.chunks
    """

    def __init__(self, mongo_uri: str = None, db_name: str = None):
        self.mongo_uri = (
            mongo_uri
            or getattr(settings, "MONGO_URI", os.getenv("MONGO_URI", "mongodb://localhost:27017/"))
        ).strip()
        self.mongo_db_name = (
            db_name
            or getattr(settings, "MONGO_DB_NAME", os.getenv("MONGO_DB_NAME", "excise_dms"))
        ).strip()
        self._client = None
        self._db = None
        self._perm_fs = None
        self._temp_fs = None

    def get_database(self):
        """Returns the connected MongoDB database instance with pooling enabled."""
        if not HAS_PYMONGO:
            logger.warning("pymongo is not installed in the active Python environment.")
            return None
        if self._db is not None:
            return self._db
        try:
            self._client = MongoClient(
                self.mongo_uri,
                serverSelectionTimeoutMS=1000,
                maxPoolSize=100,
                minPoolSize=5,
            )
            self._client.admin.command("ping")
            self._db = self._client[self.mongo_db_name]
            return self._db
        except Exception as exc:
            logger.warning("MongoDB connection failed or unavailable (%s)", exc)
            return None

    def get_permanent_gridfs(self):
        """Returns the permanent GridFS bucket (fs.files / fs.chunks) with indexes."""
        if self._perm_fs is not None:
            return self._perm_fs
        db = self.get_database()
        if db is None:
            return None
        try:
            self._perm_fs = gridfs.GridFS(db)
            try:
                db["fs.files"].create_index([("application_id", 1), ("document_field", 1)], background=True)
                db["fs.files"].create_index([("mrn", 1)], background=True)
            except Exception:
                pass
            return self._perm_fs
        except Exception as exc:
            logger.warning("Permanent GridFS (fs) initialization failed: %s", exc)
            return None

    def get_temp_gridfs(self):
        """Returns the temporary GridFS bucket (fs_temp.files / fs_temp.chunks) with indexes."""
        if self._temp_fs is not None:
            return self._temp_fs
        db = self.get_database()
        if db is None:
            return None
        try:
            self._temp_fs = gridfs.GridFS(db, collection="fs_temp")
            try:
                db["fs_temp.files"].create_index(
                    [("uploaded_by", 1), ("application_type", 1), ("document_field", 1)],
                    background=True,
                )
                db["fs_temp.files"].create_index([("mrn", 1)], background=True)
            except Exception:
                pass
            return self._temp_fs
        except Exception as exc:
            logger.warning("Temporary GridFS (fs_temp) initialization failed: %s", exc)
            return None
