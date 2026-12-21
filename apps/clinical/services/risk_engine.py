def calculate_risk(vital):
    score = 0

    # SPO2
    if vital.spo2:
        if vital.spo2 < 90:
            score += 3
        elif vital.spo2 < 94:
            score += 1

    # BP
    if vital.systolic_bp:
        if vital.systolic_bp > 180 or vital.systolic_bp < 90:
            score += 3

    # Pulse
    if vital.pulse_rate:
        if vital.pulse_rate > 130 or vital.pulse_rate < 50:
            score += 2

    # Temperature
    if vital.temperature:
        if vital.temperature > 39:
            score += 2

    if score >= 6:
        return "CRITICAL"
    elif score >= 3:
        return "HIGH"
    elif score >= 1:
        return "MEDIUM"
    return "LOW"