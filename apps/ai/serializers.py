from rest_framework import serializers

from .models import (
    AIConversation,
    AIModel,
    AIRecommendation,
    AIRequest,
)


class AIModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIModel
        fields = "__all__"


class AIConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIConversation
        fields = "__all__"


class AIRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIRequest
        fields = "__all__"


class AIRecommendationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIRecommendation
        fields = "__all__"


class ChatSerializer(serializers.Serializer):
    message = serializers.CharField()


class SummarizeSerializer(serializers.Serializer):
    text = serializers.CharField()


class RecommendationSerializer(serializers.Serializer):
    module = serializers.CharField()

    prompt = serializers.CharField()


class ClinicalDecisionSerializer(serializers.Serializer):
    patient_summary = serializers.CharField()