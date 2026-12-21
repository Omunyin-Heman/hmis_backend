from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework import serializers
from .models import Facility, AuditLog, UserAccessGrant
from .access_catalogue import is_valid_access_permission

from django.contrib.auth import get_user_model

User = get_user_model()

class CustomTokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        token["role"] = user.role
        token["name"] = user.username

        return token

class FacilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Facility
        fields = "__all__"

class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "role",
            "facility",
            "is_active",
            "password",
        ]
        read_only_fields = ["id", "facility"]

    def create(self, validated_data):
        password = validated_data.pop("password", None)

        user = User.objects.create_user(
            password=password,
            **validated_data,
        )

        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if password:
            instance.set_password(password)

        instance.save()

        return instance

class AuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(
        source="user.email",
        read_only=True,
    )

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "facility",
            "user",
            "user_name",
            "action",
            "model",
            "object_id",
            "timestamp",
            "metadata",
        ]
        read_only_fields = fields

class UserAccessGrantCreateSerializer(serializers.Serializer):
    module = serializers.RegexField(
        regex=r"^[a-z][a-z0-9_]{0,99}$"
    )
    action = serializers.RegexField(
        regex=r"^[a-z][a-z0-9_]{0,99}$"
    )

    def validate(self, attrs):
        module = attrs["module"]
        action = attrs["action"]

        if not is_valid_access_permission(module, action):
            raise serializers.ValidationError({
                "action": (
                    f"'{action}' is not an available action "
                    f"for module '{module}'."
                )
            })

        return attrs


class UserAccessGrantSerializer(serializers.ModelSerializer):
    granted_by_email = serializers.EmailField(
        source="granted_by.email",
        read_only=True,
    )

    class Meta:
        model = UserAccessGrant
        fields = [
            "id",
            "module",
            "action",
            "granted_by",
            "granted_by_email",
            "created_at",
        ]
        read_only_fields = fields
