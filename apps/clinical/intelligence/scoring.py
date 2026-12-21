def calculate_news2(vitals):
    score = 0

    # SpO2
    if vitals.spo2 <= 91:
        score += 3
    elif vitals.spo2 <= 93:
        score += 2
    elif vitals.spo2 <= 95:
        score += 1

    # Pulse
    if vitals.pulse_rate >= 131 or vitals.pulse_rate <= 40:
        score += 3
    elif vitals.pulse_rate >= 111:
        score += 2
    elif vitals.pulse_rate >= 91:
        score += 1

    # BP (simplified systolic)
    if vitals.systolic_bp <= 90:
        score += 3
    elif vitals.systolic_bp <= 100:
        score += 2

    return score