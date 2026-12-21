from rest_framework import serializers


class DashboardStatisticsSerializer(serializers.Serializer):

    total_patients = serializers.IntegerField()
    patients_today = serializers.IntegerField()
    active_admissions = serializers.IntegerField()
    encounters_today = serializers.IntegerField()

    pending_lab_orders = serializers.IntegerField()
    pending_radiology_orders = serializers.IntegerField()
    pending_prescriptions = serializers.IntegerField()

    today_revenue = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
    )

    pending_claims = serializers.IntegerField()
    ai_alerts = serializers.IntegerField()


class DashboardActivitySerializer(serializers.Serializer):

    time = serializers.CharField()
    module = serializers.CharField()
    activity = serializers.CharField()
    patient = serializers.CharField()
    visit_number = serializers.CharField()


class TrendPointSerializer(serializers.Serializer):

    label = serializers.CharField()
    value = serializers.IntegerField()


class DashboardChartsSerializer(serializers.Serializer):

    patient_trends = TrendPointSerializer(many=True)
    admission_trends = TrendPointSerializer(many=True)
    revenue_trends = TrendPointSerializer(many=True)
    laboratory_workload = TrendPointSerializer(many=True)
    radiology_workload = TrendPointSerializer(many=True)


class DashboardAlertSerializer(serializers.Serializer):

    title = serializers.CharField()
    message = serializers.CharField()
    level = serializers.CharField()


class DashboardNotificationSerializer(serializers.Serializer):

    title = serializers.CharField()
    message = serializers.CharField()


class DashboardResponseSerializer(serializers.Serializer):

    statistics = DashboardStatisticsSerializer()

    charts = DashboardChartsSerializer()

    activities = DashboardActivitySerializer(many=True)

    alerts = DashboardAlertSerializer(many=True)

    notifications = DashboardNotificationSerializer(many=True)