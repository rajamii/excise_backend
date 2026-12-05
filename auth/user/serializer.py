from rest_framework import serializers
from django.utils import timezone
from django.db.utils import DatabaseError, ProgrammingError
from auth.user.models import CustomUser, LicenseeProfile, OICOfficerAssignment
from auth.roles.models import Role
from auth.user.captcha_services import verify_redis_captcha
from models.masters.core.models import District, Subdivision
from rest_framework_simplejwt.tokens import RefreshToken
import math
from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.db import transaction

User = get_user_model()

IMMUTABLE_PROFILE_FIELDS = ('pan_number',)


# ─────────────────────────────────────────────────────────────────────────────
# User serializers
# ─────────────────────────────────────────────────────────────────────────────

class UserSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    district = serializers.SerializerMethodField()
    subdivision = serializers.SerializerMethodField()
    firstName = serializers.CharField(source='first_name', read_only=True)
    middleName = serializers.CharField(source='middle_name', read_only=True)
    lastName = serializers.CharField(source='last_name', read_only=True)
    phoneNumber = serializers.CharField(source='phone_number', read_only=True)
    panNumber = serializers.SerializerMethodField()
    hasActiveLicense = serializers.SerializerMethodField()
    isActive = serializers.BooleanField(source='is_active', read_only=True)
    
    class Meta:
        model = CustomUser
        fields = ['id', 'email', 'username', 'firstName', 'middleName', 'lastName',
                 'phoneNumber', 'panNumber', 'district', 'subdivision', 'address', 'role',
                 'created_by', 'hasActiveLicense', 'isActive'
        ]
        extra_kwargs = {
            'password': {'write_only': True},
            'username': {'read_only': True}
        }

    def get_role(self, obj):
        role = obj.role
        if not role:
            return None
        return {'id': role.id, 'name': role.name}

    def get_created_by(self, obj):
        return obj.created_by.role.id if obj.created_by and obj.created_by.role else None

    def get_district(self, obj):
        district = obj.district
        return {'name': district.district, 'code': district.district_code} if district else None

    def get_subdivision(self, obj):
        subdivision = obj.subdivision
        return {'name': subdivision.subdivision, 'code': subdivision.subdivision_code} if subdivision else None

    def get_hasActiveLicense(self, obj):
        annotated = getattr(obj, 'has_active_license_annotated', None)
        if annotated is not None:
            return annotated

        def has_approved(reverse_manager):
            if not reverse_manager:
                return False
            try:
                return reverse_manager.filter(current_stage__name='approved').exists()
            except Exception:
                return False

        candidates = (
            getattr(obj, 'license_applications', None),
            getattr(obj, 'new_license_applications', None),
        )
        return any(has_approved(mgr) for mgr in candidates)

    def get_panNumber(self, obj):
        try:
            with transaction.atomic():
                profile = getattr(obj, 'licensee_profile', None)
                return getattr(profile, 'pan_number', None)
        except (DatabaseError, ProgrammingError):
            return None

class UserCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomUser
        fields = [
            'email', 'first_name', 'middle_name', 'last_name', 'phone_number',
            'district', 'subdivision', 'address', 'role', 'password', 'is_active'
        ]
        extra_kwargs = {'password': {'write_only': True}}

    def create(self, validated_data):
        request = self.context.get('request')
        validated_data.pop('is_superuser', None)
        validated_data.pop('is_staff', None)
        if request and request.user and request.user.is_authenticated:
            validated_data['created_by'] = request.user
        return CustomUser.objects.create_user(**validated_data)


class UserUpdateSerializer(serializers.ModelSerializer):
    firstName = serializers.CharField(source='first_name', required=False)
    middleName = serializers.CharField(source='middle_name', required=False, allow_blank=True)
    lastName = serializers.CharField(source='last_name', required=False)
    phoneNumber = serializers.CharField(source='phone_number', required=False)
    role = serializers.PrimaryKeyRelatedField(
        queryset=Role.objects.all(),
        required=False,
        allow_null=True
    )
    district = serializers.SlugRelatedField(
        slug_field='district_code',
        queryset=District.objects.all(),
        required=False
    )
    subdivision = serializers.SlugRelatedField(
        slug_field='subdivision_code',
        queryset=Subdivision.objects.all(),
        required=False
    )
    isActive = serializers.BooleanField(source='is_active', required=False)

    class Meta:
        model = CustomUser
        fields = [
            'email', 'firstName', 'middleName', 'lastName',
            'phoneNumber', 'district', 'subdivision', 'address', 'role', 'isActive'
        ]
        read_only_fields = ['is_superuser', 'is_staff']

    def to_internal_value(self, data):
        
        allowed_keys = set(self.fields.keys())
        incoming = dict(data.items()) if hasattr(data, 'items') else dict(data)

        aliases = {
            'first_name': 'firstName',
            'middle_name': 'middleName',
            'last_name': 'lastName',
            'phone_number': 'phoneNumber',
            'role_id': 'role',
            'is_active': 'isActive',
        }
        for source_key, target_key in aliases.items():
            if source_key in incoming and target_key not in incoming:
                incoming[target_key] = incoming.get(source_key)

        role_value = incoming.get('role')
        if isinstance(role_value, dict):
            incoming['role'] = role_value.get('id') if role_value.get('id') is not None else role_value.get('roleId')

        district_value = incoming.get('district')
        if isinstance(district_value, dict):
            incoming['district'] = (
                district_value.get('code')
                if district_value.get('code') is not None
                else (
                    district_value.get('districtCode')
                    if district_value.get('districtCode') is not None
                    else district_value.get('district_code')
                )
            )

        subdivision_value = incoming.get('subdivision')
        if isinstance(subdivision_value, dict):
            incoming['subdivision'] = (
                subdivision_value.get('code')
                if subdivision_value.get('code') is not None
                else (
                    subdivision_value.get('subdivisionCode')
                    if subdivision_value.get('subdivisionCode') is not None
                    else subdivision_value.get('subdivision_code')
                )
            )

        if incoming.get('district') is None:
            if incoming.get('districtCode') is not None:
                incoming['district'] = incoming.get('districtCode')
            elif incoming.get('district_code') is not None:
                incoming['district'] = incoming.get('district_code')

        if incoming.get('subdivision') is None:
            if incoming.get('subdivisionCode') is not None:
                incoming['subdivision'] = incoming.get('subdivisionCode')
            elif incoming.get('subdivision_code') is not None:
                incoming['subdivision'] = incoming.get('subdivision_code')

        filtered = {k: v for k, v in incoming.items() if k in allowed_keys}
        return super().to_internal_value(filtered)


# ─────────────────────────────────────────────────────────────────────────────
# Auth serializers
# ─────────────────────────────────────────────────────────────────────────────

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=255, required=True)
    password = serializers.CharField(write_only=True, required=True)
    phoneNumber = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    phone_number = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    otp = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    hashkey = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    response = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def to_internal_value(self, data):
        allowed_fields = {
            'username', 'password', 'phoneNumber', 'phone_number', 
            'otp', 'hashkey', 'hash_key', 'response'
        }
        
        blocked_injection_keys = {
            'isadmin', 'is_admin', 'issso', 'is_sso', 'role', 'is_superuser', 'is_staff', 'groups', 'permissions'
        }
        
        incoming_keys = {str(k).lower() for k in data.keys()} if hasattr(data, 'keys') else set()
        
        if incoming_keys & blocked_injection_keys:
            raise serializers.ValidationError("Unexpected fields provided. Mass assignment blocked.")

        sanitized_data = {
            k: v for k, v in data.items() 
            if k in allowed_fields
        } if hasattr(data, 'items') else data
        
        return super().to_internal_value(sanitized_data)

    def validate(self, data):
        username = data.get('username')
        password = data.get('password')

        if not username or not password:
            raise serializers.ValidationError("Invalid login credentials.")

        if not isinstance(username, str) or '\x00' in username:
            raise serializers.ValidationError("Invalid login credentials.")

        existing_user = CustomUser.objects.filter(username=username).first()

        if existing_user:
            if not existing_user.is_active:
                raise serializers.ValidationError("Invalid login credentials.")
            if existing_user.is_locked_out():
                raise serializers.ValidationError(
                    "Account temporarily locked due to multiple failed attempts. Please try again later."
                )
            if existing_user.lockout_until and timezone.now() >= existing_user.lockout_until:
                existing_user.reset_failed_login()

        user = authenticate(username=username, password=password)

        if not user:
            if existing_user and hasattr(existing_user, 'record_failed_login'):
                existing_user.record_failed_login(max_attempts=5, lockout_minutes=15)
            raise serializers.ValidationError("Invalid login credentials.")

        if existing_user and hasattr(existing_user, 'reset_failed_login'):
            existing_user.reset_failed_login()

        return {
            'user': user,
            'username': user.username,
        }


class LMSDBLOGINSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=255, required=True)
    password = serializers.CharField(write_only=True, required=True)

    def to_internal_value(self, data):
        allowed_fields = {'username', 'password', 'hashkey', 'hash_key', 'response'}
        incoming_keys = set(data.keys()) if hasattr(data, 'keys') else set()
        extra_keys = incoming_keys - allowed_fields
        if extra_keys:
            raise serializers.ValidationError("Unexpected fields provided. Mass assignment blocked.")

        sanitized_data = {
            k: v for k, v in data.items() 
            if k in allowed_fields
        } if hasattr(data, 'items') else data
        
        return super().to_internal_value(sanitized_data)

    def validate(self, data):
        username = data.get('username')
        password = data.get('password')

        if not username or not password:
            raise serializers.ValidationError("Invalid login credentials.")

        if not isinstance(username, str) or '\x00' in username:
            raise serializers.ValidationError("Invalid login credentials.")

        existing_user = CustomUser.objects.filter(username=username).first()

        if existing_user:
            if not existing_user.is_active:
                raise serializers.ValidationError("Invalid login credentials.")
            if existing_user.is_locked_out():
                raise serializers.ValidationError(
                    "Account temporarily locked due to multiple failed attempts. Please try again later."
                )
            if existing_user.lockout_until and timezone.now() >= existing_user.lockout_until:
                existing_user.reset_failed_login()

        user = authenticate(username=username, password=password)

        if not user:
            if existing_user and hasattr(existing_user, 'record_failed_login'):
                existing_user.record_failed_login(max_attempts=5, lockout_minutes=15)
            raise serializers.ValidationError("Invalid login credentials.")

        if existing_user and hasattr(existing_user, 'reset_failed_login'):
            existing_user.reset_failed_login()

        return {
            'user': user,
            'username': user.username,
        }


# ─────────────────────────────────────────────────────────────────────────────
# LicenseeProfile serializers
# ─────────────────────────────────────────────────────────────────────────────

class LicenseeProfileSerializer(serializers.ModelSerializer):
    """
    Read / partial-update serializer for an existing LicenseeProfile.
    Immutable fields (pan_number, father_name, dob, gender, nationality) are
    locked after creation and cannot be changed via PATCH or PUT.
    """

    # ── Display fields ────────────────────────────────────────────
    gender_display = serializers.CharField(
        source='get_gender_display', read_only=True
    )
    marital_status_display = serializers.CharField(
        source='get_marital_status_display', read_only=True
    )
    residential_status_display = serializers.CharField(
        source='get_residential_status_display', read_only=True
    )
    created_by_username = serializers.CharField(
        source='created_by.username', read_only=True
    )

    class Meta:
        model = LicenseeProfile
        fields = [
            'id',
            'user',
            'pan_number',
            'father_name',
            'dob',
            'gender',
            'gender_display',
            'nationality',
            'marital_status',
            'marital_status_display',
            'residential_status',
            'residential_status_display',
            'created_by',
            'created_by_username',
            'operation_date',
        ]
        read_only_fields = ['id', 'user', 'operation_date', 'created_by']

    # ── Field-level validation ────────────────────────────────────

    def validate_dob(self, value):
        
        if value is not None and value >= timezone.now().date():
            raise serializers.ValidationError("Date of birth must be a past date.")
        return value

    def validate_father_name(self, value):
        if value is not None:
            return ' '.join(value.strip().split())
        return value

    # ── Object-level validation ───────────────────────────────────

    def validate(self, data):
        """Block changes to immutable fields on update (PUT or PATCH)."""
        if self.instance is not None:
            attempted_changes = [
                field for field in IMMUTABLE_PROFILE_FIELDS
                if field in data and str(getattr(self.instance, field)) != str(data[field])
            ]
            if attempted_changes:
                raise serializers.ValidationError({
                    field: f"'{field}' cannot be changed after the profile is created."
                    for field in attempted_changes
                })
        return data

    # ── Custom save logic ─────────────────────────────────────────

    def update(self, instance, validated_data):
        # Safety net: strip immutable fields even if validation somehow passed
        for field in IMMUTABLE_PROFILE_FIELDS:
            validated_data.pop(field, None)
        return super().update(instance, validated_data)


class LicenseeSignupSerializer(serializers.ModelSerializer):
    """
    Used for self-registration of a licensee user.
    Creates both the CustomUser and the links LicenseeProfile automatically.
    """
    password = serializers.CharField(write_only=True, min_length=8)

    # LicenseeProfile fields — collected at signup
    pan_number = serializers.CharField(max_length=10, required=True, allow_blank=False)
    
    # LicenseeProfile fields — collected after signup
    father_name = serializers.CharField(max_length=100, required=False, allow_null=True, allow_blank=True)
    dob = serializers.DateField(required=False, allow_null=True)
    gender = serializers.ChoiceField(choices=['M', 'F', 'O'], required=False, allow_null=True, allow_blank=True)
    nationality = serializers.CharField(max_length=50, required=False, allow_null=True, allow_blank=True)
    marital_status = serializers.ChoiceField(
        choices=['SINGLE', 'MARRIED', 'DIVORCED', 'WIDOWED'],
        required=False,
        allow_blank=True
    )
    residential_status = serializers.ChoiceField(
        choices=['RESIDENT', 'NON_RESIDENT', 'OCI'],
        required=False,
        allow_blank=True
    )

    class Meta:
        model = CustomUser
        fields = [
            # User fields
            'email', 'first_name', 'middle_name', 'last_name',
            'phone_number', 'district', 'subdivision', 'address', 'password',
            # Profile fields
            'pan_number', 'father_name', 'dob', 'gender', 'nationality',
            'marital_status', 'residential_status',
        ]

    # ── Field-level validation ────────────────────────────────────

    def validate_phone_number(self, value):
        if CustomUser.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("This phone number is already registered.")
        return value

    def validate_email(self, value):
        if CustomUser.objects.filter(email=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value

    def validate_dob(self, value):
        if value is not None and value >= timezone.now().date():
            raise serializers.ValidationError("Date of birth must be a past date.")
        return value

    def validate_father_name(self, value):

        if value is not None:
            return ' '.join(value.strip().split())
        return value
    
    # ── Create ────────────────────────────────────────────────────

    def create(self, validated_data):
        # Extract profile-only fields before creating the user
        profile_fields = {
            'pan_number':         validated_data.pop('pan_number'),
            'father_name':        validated_data.pop('father_name', None),
            'dob':                validated_data.pop('dob', None),
            'gender':             validated_data.pop('gender', None),
            'nationality':        validated_data.pop('nationality', None),
            'marital_status':     validated_data.pop('marital_status', None),
            'residential_status': validated_data.pop('residential_status', None),
        }

        # Resolve the Licensee role
        try:
            from auth.roles.models import Role
            licensee_role = Role.objects.get(name__iexact="licensee")
        except Role.DoesNotExist:
            raise serializers.ValidationError(
                "Licensee role not configured. Contact support."
            )

        # Create the user
        user = CustomUser.objects.create_user(
            **validated_data,
            role=licensee_role,
            created_by=None  # Self-registered
        )

        # Create the linked profile
        LicenseeProfile.objects.create(
            user=user,
            created_by=None,
            **profile_fields
        )

        return user


class OICApprovedEstablishmentSerializer(serializers.Serializer):
    applicationId = serializers.CharField()
    establishmentName = serializers.CharField()
    licenseId = serializers.CharField()
    licenseeId = serializers.CharField()
    districtCode = serializers.CharField(allow_blank=True)
    subdivisionCode = serializers.CharField(allow_blank=True)


class OICOfficerCreateSerializer(serializers.Serializer):
    # Incoming JSON is camelCase from frontend, but CamelCaseJSONParser
    # converts request keys to snake_case before serializer validation.
    approved_application_id = serializers.CharField()
    name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone_number = serializers.CharField(max_length=10)

    def validate_email(self, value):
        if CustomUser.objects.filter(email=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value

    def validate_phone_number(self, value):
        if CustomUser.objects.filter(phone_number=value).exists():
            raise serializers.ValidationError("This phone number is already registered.")
        return value


class OICOfficerUpdateSerializer(serializers.Serializer):
    approved_application_id = serializers.CharField()
    name = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    phone_number = serializers.CharField(max_length=10)

    def validate(self, attrs):
        officer = self.context.get('officer')
        if officer is None:
            raise serializers.ValidationError("Officer context is required.")

        email = attrs.get('email')
        phone_number = attrs.get('phone_number')

        if CustomUser.objects.exclude(pk=officer.pk).filter(email=email).exists():
            raise serializers.ValidationError({'email': ["This email is already registered."]})

        if CustomUser.objects.exclude(pk=officer.pk).filter(phone_number=phone_number).exists():
            raise serializers.ValidationError({'phone_number': ["This phone number is already registered."]})

        return attrs


class OICOfficerAssignmentSerializer(serializers.ModelSerializer):
    officerId = serializers.IntegerField(source='officer.id', read_only=True)
    username = serializers.CharField(source='officer.username', read_only=True)
    name = serializers.SerializerMethodField()
    email = serializers.CharField(source='officer.email', read_only=True)
    phoneNumber = serializers.CharField(source='officer.phone_number', read_only=True)
    applicationId = serializers.CharField(source='approved_application.application_id', read_only=True)
    licenseId = serializers.CharField(source='license.license_id', read_only=True)
    officer_created_at = serializers.DateTimeField(source='officer.date_joined', read_only=True)
    isActive = serializers.BooleanField(source='officer.is_active', read_only=True)

    class Meta:
        model = OICOfficerAssignment
        fields = [
            'id',
            'officerId',
            'username',
            'name',
            'email',
            'phoneNumber',
            'applicationId',
            'licenseId',
            'licensee_id',
            'establishment_name',
            'created_at',
            'officer_created_at',
            'isActive',
        ]

    def get_name(self, obj):
        first_name = str(getattr(obj.officer, 'first_name', '') or '').strip()
        last_name = str(getattr(obj.officer, 'last_name', '') or '').strip()
        return f"{first_name} {last_name}".strip()
    
class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()
    
class PasswordResetConfirmSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, min_length=8)
    uidb64 = serializers.CharField(write_only=True)
    token = serializers.CharField(write_only=True)

    def to_internal_value(self, data):
        # Convert QueryDict or dict-like object to a standard mutable dict
        incoming = dict(data.items()) if hasattr(data, 'items') else dict(data)
        
        # The djangorestframework-camel-case parser converts 'uidb64' to 'uidb_64'.
        # We map it back so the serializer recognizes it.
        if 'uidb_64' in incoming and 'uidb64' not in incoming:
            incoming['uidb64'] = incoming.pop('uidb_64')
            
        # Optional safeguard: If frontend ever sends camelCase 'newPassword' instead of 'new_password'
        if 'newPassword' in incoming and 'new_password' not in incoming:
            incoming['new_password'] = incoming.pop('newPassword')

        return super().to_internal_value(incoming)
