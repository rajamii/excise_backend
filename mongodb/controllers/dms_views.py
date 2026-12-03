"""
MongoDB / DMS REST Controller re-exports.
All endpoint handlers live in models.transactional.dms_documents.views and are exposed here
so all MongoDB-related controllers can be found under mongodb/controllers/.
"""

from models.transactional.dms_documents.views import (
    download_universal_dms_document,
    upload_temporary_document,
    insert_temporary_document,
    update_temporary_document,
    list_temporary_documents,
    download_temporary_document,
    delete_temporary_document,
    insert_permanent_document,
    list_permanent_documents,
    final_submit_documents,
)

__all__ = [
    "download_universal_dms_document",
    "upload_temporary_document",
    "insert_temporary_document",
    "update_temporary_document",
    "list_temporary_documents",
    "download_temporary_document",
    "delete_temporary_document",
    "insert_permanent_document",
    "list_permanent_documents",
    "final_submit_documents",
]
