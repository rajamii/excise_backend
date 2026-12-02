from django.urls import path, register_converter
from . import views


class EverythingConverter:
    regex = '.+'

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value

try:
    register_converter(EverythingConverter, 'everything_dms')
except Exception:
    pass

app_name = 'dms_documents'

urlpatterns = [
    # Temporary Document Upload, Update, Query & Delete endpoints (isolated to MongoDB fs_temp + dms_temperary_uploads):
    path('temporary-upload/', views.upload_temporary_document, name='temporary_upload'),
    path('temporary-insert/', views.insert_temporary_document, name='temporary_insert'),
    path('temporary-update/', views.update_temporary_document, name='temporary_update_body'),
    path('temporary-update/<str:application_type>/<str:document_field>/', views.update_temporary_document, name='temporary_update'),
    path('temporary-documents/', views.list_temporary_documents, name='temporary_documents'),
    path('temporary-download/<str:application_type>/<str:document_field>/', views.download_temporary_document, name='temporary_download'),
    path('temporary-delete/<str:application_type>/<str:document_field>/', views.delete_temporary_document, name='temporary_delete'),
    path('temporary-delete/', views.delete_temporary_document, name='temporary_delete_body'),

    # Permanent Document Upload, Query & Final Submission endpoints (isolated to MongoDB fs + permanent PG tables):
    path('permanent-insert/', views.insert_permanent_document, name='permanent_insert'),
    path('permanent-upload/', views.insert_permanent_document, name='permanent_upload'),
    path('permanent-documents/', views.list_permanent_documents, name='permanent_documents'),
    path('final-submit/', views.final_submit_documents, name='final_submit'),
    path('final-upload/', views.final_submit_documents, name='final_upload'),

    # Universal permanent file stream/download URLs: /transactional/dms/document/<application_id>/<document_field>/
    path('document/<everything_dms:application_id>/<str:document_field>/', views.download_universal_dms_document, name='download_universal_dms_document'),
    path('<everything_dms:application_id>/document/<str:document_field>/', views.download_universal_dms_document, name='download_universal_dms_document_alt'),
]
