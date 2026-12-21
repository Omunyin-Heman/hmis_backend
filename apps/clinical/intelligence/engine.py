from .scoring import calculate_news2
from .rules import evaluate_risk
from apps.clinical.services import emit_event
from ..services import emit_event

def suggest_possible_conditions(vitals):
    suggestions = []

    if vitals.spo2 < 90:
        suggestions.append("Respiratory failure / Pneumonia / COPD exacerbation")

    if getattr(vitals, "fever", False) and vitals.spo2 < 94:
        suggestions.append("Possible sepsis")

    return suggestions

    # 4. Emit alerts
    for alert in alerts:
        emit_event(
            encounter=vitals.encounter,
            event_type="ALERT",
            title=alert["message"],
            data=alert
        )

    return score, alerts

def run_clinical_intelligence(vitals):
    score = 0
    alerts = []

    if vitals.spo2 < 92:
        score += 3
        alerts.append("Low oxygen")

    if vitals.systolic_bp < 90:
        score += 3
        alerts.append("Hypotension")

    if vitals.pulse_rate > 120:
        score += 2
        alerts.append("Tachycardia")

    # 🚨 Emit alerts
    for alert in alerts:
        emit_event(
            encounter=vitals.encounter,
            event_type="ALERT",
            title=alert,
            data={"message": alert}
        )

    # 📊 Emit score
    emit_event(
        encounter=vitals.encounter,
        event_type="SCORE",
        title="NEWS2 Score Updated",
        data={"score": score}
    )

    return score, alerts