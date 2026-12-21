from django.contrib import admin
from django.utils.html import format_html

from .models import (
    AIModel,
    AIRequest,
    AIRecommendation,
    AIConversation,
    AIAuditLog,
    AIClinicalNote,
    AIFeedback,
    AIKnowledgeCache,
)


# ==========================================================
# AI Models
# ==========================================================

@admin.register(AIModel)
class AIModelAdmin(admin.ModelAdmin):

    list_display = (
        "name",
        "provider",
        "version",
        "active_badge",
        "created_at",
    )

    list_filter = (
        "provider",
        "active",
    )

    search_fields = (
        "name",
        "version",
    )

    ordering = ("name",)

    def active_badge(self, obj):
        color = "green" if obj.active else "red"
        text = "ACTIVE" if obj.active else "DISABLED"

        return format_html(
            '<b style="color:{};">{}</b>',
            color,
            text,
        )

    active_badge.short_description = "Status"


# ==========================================================
# AI Requests
# ==========================================================

@admin.register(AIRequest)
class AIRequestAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "user",
        "module",
        "status_badge",
        "tokens_used",
        "processing_time",
        "created_at",
    )

    list_filter = (
        "status",
        "module",
        "created_at",
    )

    search_fields = (
        "prompt",
        "module",
    )

    readonly_fields = (
        "created_at",
    )

    ordering = ("-created_at",)

    def status_badge(self, obj):

        colors = {
            "completed": "green",
            "failed": "red",
            "pending": "orange",
        }

        return format_html(
            '<b style="color:{};">{}</b>',
            colors.get(obj.status, "black"),
            obj.status.upper(),
        )

    status_badge.short_description = "Status"


# ==========================================================
# AI Recommendations
# ==========================================================

@admin.register(AIRecommendation)
class AIRecommendationAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "confidence",
        "accepted",
        "created_at",
    )

    list_filter = (
        "accepted",
    )

    search_fields = (
        "title",
        "recommendation",
    )

    ordering = ("-created_at",)

    actions = ["approve_selected"]

    def approve_selected(self, request, queryset):
        queryset.update(accepted=True)

    approve_selected.short_description = "Approve selected recommendations"


# ==========================================================
# Conversations
# ==========================================================

@admin.register(AIConversation)
class AIConversationAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "session_id",
        "is_user",
        "created_at",
    )

    list_filter = (
        "is_user",
    )

    search_fields = (
        "message",
        "session_id",
    )

    ordering = ("-created_at",)


# ==========================================================
# Audit Logs
# ==========================================================

@admin.register(AIAuditLog)
class AIAuditLogAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "patient",
        "action",
        "provider",
        "tokens",
        "processing_time",
        "created_at",
    )

    list_filter = (
        "provider",
        "action",
        "created_at",
    )

    search_fields = (
        "prompt",
        "response",
    )

    ordering = ("-created_at",)

    readonly_fields = (
        "user",
        "patient",
        "action",
        "provider",
        "prompt",
        "response",
        "tokens",
        "processing_time",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================================
# Clinical Notes
# ==========================================================

@admin.register(AIClinicalNote)
class AIClinicalNoteAdmin(admin.ModelAdmin):

    list_display = (
        "patient",
        "title",
        "approved",
        "approved_by",
        "created_at",
    )

    list_filter = (
        "approved",
    )

    search_fields = (
        "title",
        "note",
    )

    actions = [
        "approve_notes",
    ]

    def approve_notes(self, request, queryset):

        queryset.update(
            approved=True,
            approved_by=request.user,
        )

    approve_notes.short_description = "Approve selected notes"


# ==========================================================
# Feedback
# ==========================================================

@admin.register(AIFeedback)
class AIFeedbackAdmin(admin.ModelAdmin):

    list_display = (
        "user",
        "request",
        "rating",
        "created_at",
    )

    list_filter = (
        "rating",
    )

    search_fields = (
        "comments",
    )

    ordering = ("-created_at",)


# ==========================================================
# Knowledge Cache
# ==========================================================

@admin.register(AIKnowledgeCache)
class AIKnowledgeCacheAdmin(admin.ModelAdmin):

    list_display = (
        "provider",
        "question_hash",
        "created_at",
        "expires_at",
    )

    list_filter = (
        "provider",
    )

    search_fields = (
        "prompt",
        "answer",
    )

    readonly_fields = (
        "question_hash",
        "created_at",
    )

    ordering = ("-created_at",)