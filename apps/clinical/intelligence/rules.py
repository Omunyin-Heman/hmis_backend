def evaluate_risk(vitals):
    alerts = []

    if vitals.spo2 < 90:
        alerts.append({
            "type": "CRITICAL",
            "message": "Severe hypoxia detected",
            "severity": 3
        })

    if vitals.systolic_bp < 90:
        alerts.append({
            "type": "CRITICAL",
            "message": "Hypotension detected",
            "severity": 3
        })

    if vitals.pulse_rate > 130:
        alerts.append({
            "type": "WARNING",
            "message": "Tachycardia detected",
            "severity": 2
        })

    return alerts