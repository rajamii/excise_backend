import logging
from rest_framework.exceptions import PermissionDenied
from auth.roles.permissions import MASTER_DATA_WRITE_ROLE_IDS

audit_logger = logging.getLogger("sems.audit.masters")

ROAD_TYPE_CHOICES = (
    ('NH', 'National Highway'),
    ('SH', 'State Highway'),
    ('LINK ROAD', 'Link Road'),
)

GENDER_CHOICES = (
    ('M', 'Male'),
    ('F', 'Female'),
    ('O', 'Other'),
)

MARITAL_STATUS_CHOICES = (
    ('SINGLE',   'Single'),
    ('MARRIED',  'Married'),
    ('DIVORCED', 'Divorced'),
    ('WIDOWED',  'Widowed'),
)

RESIDENTIAL_STATUS_CHOICES = (
    ('RESIDENT',     'Resident'),
    ('NON_RESIDENT', 'Non-Resident'),
    ('OCI',          'Overseas Citizen of India'),
)


def enforce_admin_access(request):
    """
    Deny-by-default check for master-data write operations.
    Allows only superusers and roles: Site Admin (1), Joint Commissioner (9), Commissioner (10).
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated or not getattr(user, 'is_active', False):
        raise PermissionDenied("Authentication required.")

    if getattr(user, 'is_superuser', False):
        return

    if getattr(user, 'role_id', None) not in MASTER_DATA_WRITE_ROLE_IDS:
        raise PermissionDenied("You do not have administrative privileges to modify master data.")


def log_master_data_change(request, resource: str, action: str, object_id=None):
    """Records an audit trail for master-data create/update/delete operations."""
    user = getattr(request, 'user', None)
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    ip = xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR', 'unknown')
    audit_logger.info(
        "MASTER_DATA_CHANGE resource=%s action=%s object_id=%s user_id=%s username=%s role_id=%s method=%s path=%s ip=%s",
        resource,
        action,
        object_id,
        getattr(user, 'id', None),
        getattr(user, 'username', 'anonymous'),
        getattr(user, 'role_id', None),
        request.method,
        request.path,
        ip,
    )