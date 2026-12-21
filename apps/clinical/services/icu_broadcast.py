from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def broadcast_vitals(vitals):
    """
    Sends real-time ICU vitals updates via WebSockets
    """

    channel_layer = get_channel_layer()

    group_name = f"icu_{vitals.encounter_id}"

    if channel_layer is None:
        return  # safety fallback

    async_to_sync(channel_layer.group_send)(
        group_name,
        {
            "type": "vitals.update",  # must match consumer method
            "data": {
                "encounter_id": vitals.encounter_id,
                "temperature": vitals.temperature,
                "pulse_rate": vitals.pulse_rate,
                "spo2": vitals.spo2,
                "bp": f"{vitals.systolic_bp}/{vitals.diastolic_bp}",
                "bp_flag": vitals.bp_flag,
                "spo2_flag": vitals.spo2_flag,
                "pulse_flag": vitals.pulse_flag,
                "recorded_at": str(vitals.recorded_at),
            }
        }
    )