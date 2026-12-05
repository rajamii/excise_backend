import logging
from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.decorators import action, api_view, permission_classes
from excise_backend.excise_backend import settings
from .models import TransitPermitDistributorData
from .serializers import TransitPermitDistributorDataSerializer
from auth.roles.permissions import HasAppPermission, IsMasterDataAdmin
from rest_framework.permissions import IsAuthenticated

logger = logging.getLogger(__name__)

class TransitPermitDistributorDataViewSet(viewsets.ModelViewSet):
    """
    API endpoint that allows distributor data to be viewed or edited.
    Wrapped list() to return JSON and log exceptions in dev (prevents HTML error pages).
    """
    queryset = TransitPermitDistributorData.objects.all().order_by('id')
    serializer_class = TransitPermitDistributorDataSerializer

    def get_permissions(self):
        # View is allowed for authenticated users; non-staff are further restricted by license_id filtering.
        if self.action in {'list', 'retrieve', 'search'}:
            return [IsAuthenticated()]
        if self.action == 'create':
         return [IsMasterDataAdmin(), HasAppPermission('masters', 'create')]
        if self.action in {'update', 'partial_update'}:
            return [IsMasterDataAdmin(), HasAppPermission('masters', 'update')]
        if self.action == 'destroy':
            return [IsMasterDataAdmin(), HasAppPermission('masters', 'delete')]

    def get_queryset(self):
        """
        Optionally filter the distributor data by manufacturing unit or distributor name.
        Query params:
          - manufacturing_unit (partial match)
          - distributor_name (partial match)
        """
        queryset = super().get_queryset()

        # If not staff/superuser, only show rows assigned to the user's license(s).
        user = getattr(self.request, 'user', None)
        role_name = (getattr(getattr(user, 'role', None), 'name', '') or '').strip().lower()
        is_site_admin = role_name == 'site_admin'
        if (
            user
            and user.is_authenticated
            and not is_site_admin
            and not (getattr(user, 'is_staff', False) or getattr(user, 'is_superuser', False))
        ):
            license_ids = list(
                getattr(user, 'licenses', None)
                .filter(is_active=True)
                .values_list('license_id', flat=True)
            ) if hasattr(user, 'licenses') else []
            queryset = queryset.filter(license_id__in=license_ids)

        manufacturing_unit = self.request.query_params.get('manufacturing_unit', None)
        distributor_name = self.request.query_params.get('distributor_name', None)

        if manufacturing_unit:
            queryset = queryset.filter(manufacturing_unit__icontains=manufacturing_unit)
        if distributor_name:
            queryset = queryset.filter(distributor_name__icontains=distributor_name)

        return queryset

    def list(self, request, *args, **kwargs):
        try:
            return super().list(request, *args, **kwargs)
        except Exception as e:
            logger.exception("Exception in distributor-data list endpoint")
            return Response({'detail': 'Unable to retrieve distributor data.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['get'])
    def search(self, request):
        """
        Custom search endpoint for distributor data (alias of list with filter).
        """
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

@api_view(['GET'])
@permission_classes([IsMasterDataAdmin])
def distributor_data_sample(request):
    if not settings.DEBUG:
        return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
    sample = [
        {"id": 1, "distributorName": "Sample Distributor A", "depoAddress": "12 Depot Road, City", "manufacturingUnit": "Unit A"},
        {"id": 2, "distributorName": "Sample Distributor B", "depoAddress": "34 Depot Lane, City", "manufacturingUnit": "Unit B"},
    ]
    return Response(sample)

@api_view(['GET'])
@permission_classes([IsMasterDataAdmin])
def distributor_data_debug(request):
    return Response({"detail": "Debug endpoint disabled."}, status=status.HTTP_404_NOT_FOUND)