import time

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AIConversation
from .models import AIModel
from .models import AIRequest
from .serializers import AIModelSerializer
from .serializers import ChatSerializer
from .serializers import ClinicalDecisionSerializer
from .serializers import RecommendationSerializer
from .serializers import SummarizeSerializer
from .services.factory import AIServiceFactory

from apps.ai.engine.decision_engine import ClinicalDecisionEngine
from apps.ai.copilot.differential import DifferentialDiagnosisService


class AIModelList(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request):

        serializer = AIModelSerializer(
            AIModel.objects.filter(active=True),
            many=True,
        )

        return Response(serializer.data)

class ChatAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = ChatSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        message = serializer.validated_data["message"]

        ai = AIServiceFactory.get_provider()

        start = time.time()

        answer = ai.generate(message)

        duration = time.time() - start

        AIConversation.objects.create(
            user=request.user,
            session_id="default",
            message=message,
            is_user=True,
        )

        AIConversation.objects.create(
            user=request.user,
            session_id="default",
            message=answer,
            is_user=False,
        )

        AIRequest.objects.create(
            user=request.user,
            module="chat",
            prompt=message,
            response={"answer": answer},
            processing_time=duration,
            status="completed",
        )

        return Response(
            {
                "response": answer,
                "processing_time": duration,
            }
        )

class SummarizeAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = SummarizeSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        text = serializer.validated_data["text"]

        prompt = f"Summarize:\n\n{text}"

        ai = AIServiceFactory.get_provider()

        result = ai.generate(prompt)

        return Response(
            {
                "summary": result
            }
        )

class RecommendationAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = RecommendationSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        module = serializer.validated_data["module"]

        prompt = serializer.validated_data["prompt"]

        ai = AIServiceFactory.get_provider()

        recommendation = ai.generate(prompt)

        return Response(
            {
                "module": module,
                "recommendation": recommendation,
            }
        )

class ClinicalDecisionAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request):

        serializer = ClinicalDecisionSerializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        patient = serializer.validated_data[
            "patient_summary"
        ]

        prompt = (
            "Provide clinical decision support.\n\n"
            + patient
        )

        ai = AIServiceFactory.get_provider()

        decision = ai.generate(prompt)

        return Response(
            {
                "decision": decision
            }
        )

class PatientDecisionAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, patient_id):

        result = ClinicalDecisionEngine.analyze(
            patient_id
        )

        return Response(result)

class DifferentialDiagnosisAPIView(APIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, patient_id):

        result = DifferentialDiagnosisService.generate(
            patient_id
        )

        return Response(result)