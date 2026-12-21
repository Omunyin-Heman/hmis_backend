from django.conf import settings
from django.db import models


# ============================================================
# AI PROVIDERS
# ============================================================

class AIModel(models.Model):
    """
    Registered AI providers available in the HMIS.
    """

    PROVIDERS = [
        ("openai", "OpenAI"),
        ("gemini", "Google Gemini"),
        ("local", "Local LLM"),
    ]

    name = models.CharField(max_length=200)

    provider = models.CharField(
        max_length=30,
        choices=PROVIDERS,
    )

    version = models.CharField(max_length=50)

    active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.version})"


# ============================================================
# AI REQUESTS
# ============================================================

class AIRequest(models.Model):
    """
    Every interaction with an AI provider.
    """

    STATUS = [
        ("pending", "Pending"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]

    MODULES = [
        ("chat", "Chat"),
        ("clinical", "Clinical Decision"),
        ("copilot", "Clinical Copilot"),
        ("summary", "Summary"),
        ("differential", "Differential Diagnosis"),
        ("laboratory", "Laboratory"),
        ("radiology", "Radiology"),
        ("medication", "Medication Review"),
        ("documentation", "Documentation"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    patient = models.ForeignKey(
        "patients.Patient",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    model = models.ForeignKey(
        AIModel,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    module = models.CharField(
        max_length=100,
        choices=MODULES,
    )

    prompt = models.TextField()

    response = models.JSONField(
        default=dict,
        blank=True,
    )

    tokens_used = models.PositiveIntegerField(default=0)

    processing_time = models.FloatField(default=0)

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="pending",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.module} ({self.status})"


# ============================================================
# AI RECOMMENDATIONS
# ============================================================

class AIRecommendation(models.Model):

    request = models.ForeignKey(
        AIRequest,
        related_name="recommendations",
        on_delete=models.CASCADE,
    )

    title = models.CharField(max_length=255)

    recommendation = models.TextField()

    confidence = models.DecimalField(
        max_digits=5,
        decimal_places=2,
    )

    accepted = models.BooleanField(default=False)

    clinician_notes = models.TextField(
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-confidence"]

    def __str__(self):
        return self.title


# ============================================================
# AI CHAT HISTORY
# ============================================================

class AIConversation(models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    patient = models.ForeignKey(
        "patients.Patient",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    session_id = models.CharField(max_length=100)

    message = models.TextField()

    is_user = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


# ============================================================
# AI AUDIT LOG
# ============================================================

class AIAuditLog(models.Model):
    """
    Enterprise audit trail.
    """

    request = models.ForeignKey(
        AIRequest,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
    )

    patient = models.ForeignKey(
        "patients.Patient",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    action = models.CharField(max_length=100)

    provider = models.CharField(max_length=50)

    prompt = models.TextField()

    response = models.TextField()

    tokens = models.PositiveIntegerField(default=0)

    processing_time = models.FloatField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


# ============================================================
# AI CLINICAL NOTES
# ============================================================

class AIClinicalNote(models.Model):

    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.CASCADE,
    )

    request = models.ForeignKey(
        AIRequest,
        on_delete=models.CASCADE,
    )

    title = models.CharField(max_length=255)

    note = models.TextField()

    approved = models.BooleanField(default=False)

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    doctor_signed = models.BooleanField(default=False)

    signed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


# ============================================================
# AI FEEDBACK
# ============================================================

class AIFeedback(models.Model):

    request = models.ForeignKey(
        AIRequest,
        on_delete=models.CASCADE,
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )

    rating = models.PositiveSmallIntegerField()

    comments = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


# ============================================================
# AI KNOWLEDGE CACHE
# ============================================================

class AIKnowledgeCache(models.Model):

    question_hash = models.CharField(
        max_length=64,
        unique=True,
    )

    prompt = models.TextField()

    answer = models.TextField()

    provider = models.CharField(max_length=50)

    tokens_used = models.PositiveIntegerField(default=0)

    processing_time = models.FloatField(default=0)

    hits = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]