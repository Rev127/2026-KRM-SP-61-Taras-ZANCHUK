from rest_framework import serializers

from apps.mediaProducts.models import Work


class WorkRecommendationSerializer(serializers.ModelSerializer):
    url = serializers.CharField(
        source="get_absolute_url",
        read_only=True
    )

    class Meta:
        model = Work
        fields = [
            "id",
            "title",
            "link",
            "url"
        ]


class RecommendationResultSerializer(serializers.Serializer):
    work = WorkRecommendationSerializer(read_only=True)
    predicted_rating = serializers.FloatField(
        allow_null=True,
        read_only=True
    )