
from django.core.exceptions import ImproperlyConfigured

from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.recommendationSystem.serializers import (
    RecommendationResultSerializer
)


class RecommendationsAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    renderer_classes = [JSONRenderer]

    service_provider = None

    default_limit = 10
    max_limit = 50

    def get(self, request):
        raw_limit = request.query_params.get("limit")

        try:
            limit = (
                int(raw_limit)
                if raw_limit is not None
                else self.default_limit
            )
        except (ValueError, TypeError):
            limit = self.default_limit

        limit = max(1, min(limit, self.max_limit))

        if self.service_provider is None:
            raise ImproperlyConfigured(
                "Не налаштовано провайдер RecommendationService"
            )

        service = self.service_provider()
        results = service.get_recommendations(
            user=request.user,
            limit=limit
        )
        recommendations = [
            {
                "work": work,
                "predicted_rating": rating
            }
            for work, rating in results
        ]
        serializer = RecommendationResultSerializer(
            recommendations,
            many=True
        )
        return Response({
            "recommendations": serializer.data,
            "limit": limit,
            "count": len(recommendations)
        })
