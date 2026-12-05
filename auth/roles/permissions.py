from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied
from typing import Literal, NoReturn

PermissionAction = Literal['view', 'create', 'update', 'delete']

# Approved RBAC role IDs (deny-by-default)
MASTER_DATA_WRITE_ROLE_IDS = frozenset({1, 9, 10})  # Site Admin, Joint Commissioner, Commissioner
SINGLE_WINDOW_STAFF_ROLE_IDS = frozenset({1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12})
LICENSEE_ROLE_ID = 2


class IsMasterDataAdmin(permissions.BasePermission):
    """
    Deny-by-default permission for all master-data write operations
    (POST, PUT, PATCH, DELETE).
    Allows only superusers and roles: Site Admin (1), Joint Commissioner (9), Commissioner (10).
    """

    def has_permission(self, request, view) -> bool:
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated or not getattr(user, 'is_active', False):
            raise PermissionDenied("Authentication required.", code="not_authenticated")

        if getattr(user, 'is_superuser', False):
            return True

        if getattr(user, 'role_id', None) in MASTER_DATA_WRITE_ROLE_IDS:
            return True

        raise PermissionDenied(
            "You do not have administrative privileges to modify master data.",
            code="master_data_admin_required",
        )


class IsSingleWindowStaff(permissions.BasePermission):
    """
    Deny-by-default permission for internal staff accessing Single Window
    search/summary endpoints across records.
    """

    def has_permission(self, request, view) -> bool:
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated or not getattr(user, 'is_active', False):
            raise PermissionDenied("Authentication required.", code="not_authenticated")

        if getattr(user, 'is_superuser', False):
            return True

        if getattr(user, 'role_id', None) in SINGLE_WINDOW_STAFF_ROLE_IDS:
            return True

        raise PermissionDenied(
            "You do not have permission to access this administrative endpoint.",
            code="single_window_staff_required",
        )


class HasAppPermission(permissions.BasePermission):
    """
    Strictly typed permission checker that raises PermissionDenied.
    Usage:
        @api_view(['GET'])
        @permission_classes([HasAppPermission('masters', 'view')])
    """

    def __init__(self, app_label: str, action: PermissionAction):
        self.app_label = app_label
        self.action = action
        self._permission_fields = {
            'view': 'can_view',
            'create': 'can_add',
            'update': 'can_update',
            'delete': 'can_delete',
        }

    def __call__(self) -> 'HasAppPermission':
        return self

    def _raise_denied(self, detail: str, code: str) -> NoReturn:
        raise PermissionDenied(detail=detail, code=code)

    def _normalize_label(self, label: str) -> str:
        normalized = (
            str(label)
            .strip()
            .lower()
            .replace(' ', '_')
            .replace('-', '_')
            .replace('/', '_')
        )
        while '__' in normalized:
            normalized = normalized.replace('__', '_')
        return normalized.strip('_')

    def _label_aliases(self, label: str) -> set[str]:
        normalized = self._normalize_label(label)
        aliases = {normalized}

        if normalized.endswith('s'):
            aliases.add(normalized[:-1])
        else:
            aliases.add(f"{normalized}s")

        if normalized in {'role', 'roles'}:
            aliases.update({'role', 'roles'})
        if normalized in {'user', 'users'}:
            aliases.update({'user', 'users'})

        return aliases

    def has_permission(self, request, view) -> bool:  # type: ignore[override]
        if not request.user or not request.user.is_authenticated or not getattr(request.user, 'is_active', False):
            self._raise_denied("Authentication required", "not_authenticated")

        if getattr(request.user, 'is_superuser', False):
            return True

        role = getattr(request.user, 'role', None)
        if not role:
            self._raise_denied("No role assigned", "no_role")

        role_id = getattr(request.user, 'role_id', None)
        role_name = str(getattr(role, 'name', '')).strip().lower()

        if (role_id == LICENSEE_ROLE_ID or role_name == 'licensee') and self.action in ['create', 'update', 'delete']:
            allowed_licensee_mutations = {
                'new_license_application',
                'license_renewal_application',
                'company_registration',
                'salesman_barman',
                'licenseeprofile',
                'user',
            }
            if self._normalize_label(self.app_label) not in allowed_licensee_mutations:
                self._raise_denied(
                    f"Licensees are not authorized to {self.action} {self.app_label} records.",
                    "unauthorized_licensee_mutation",
                )

        permission_field = self._permission_fields.get(self.action)
        if not permission_field:
            self._raise_denied(f"Invalid action: {self.action}", "invalid_action")

        allowed_labels = getattr(role, permission_field, []) or []
        normalized_allowed = set()
        for label in allowed_labels:
            normalized_allowed.update(self._label_aliases(label))

        required_labels = self._label_aliases(self.app_label)

        if not (required_labels & normalized_allowed):
            self._raise_denied(f"Cannot {self.action} {self.app_label}", f"cannot_{self.action}")

        return True

    @staticmethod
    def make_permission(app_label: str, action: PermissionAction):
        class CustomPermission(HasAppPermission):
            def __init__(self):
                super().__init__(app_label, action)
        return CustomPermission