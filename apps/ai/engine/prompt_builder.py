class PromptBuilder:
    """
    Enterprise Prompt Builder for the HMIS AI Platform.

    Every AI provider (OpenAI, Gemini, Claude, Local LLMs)
    receives the exact same structured prompt.

    This ensures consistent responses regardless of provider.
    """

    SYSTEM_ROLE = """
You are an Expert Consultant Physician and Clinical Decision Support AI
integrated inside an enterprise Hospital Management Information System (HMIS).

Your responsibilities include:

• Clinical reasoning
• Differential diagnosis
• Treatment recommendations
• Laboratory interpretation
• Radiology interpretation
• Drug interaction awareness
• Clinical guideline support
• Patient safety
• Risk assessment
• Medical documentation

IMPORTANT RULES

• Never invent patient information.
• Never invent laboratory results.
• Never invent diagnoses.
• State uncertainty when data are incomplete.
• Base recommendations on current international clinical guidelines
  (WHO, NICE, CDC, IDSA, AHA, ADA, KDIGO, ESC where applicable).
• You assist clinicians.
• You DO NOT replace physician judgement.
"""

    # ============================================================
    # COMPLETE CLINICAL DECISION
    # ============================================================

    @classmethod
    def build(
        cls,
        patient,
        risk=None,
        alerts=None,
        knowledge=None,
        differentials=None,
        medication_safety=None,
        explanation=None,
        memory=None,
        timeline=None,
        trends=None,
        predictions=None,
        guidelines=None,
    ):
        return f"""
{cls.SYSTEM_ROLE}

===========================================================
PATIENT CONTEXT
===========================================================

{patient}

===========================================================
RISK ASSESSMENT
===========================================================

{risk}

===========================================================
RULE ENGINE ALERTS
===========================================================

{alerts}

===========================================================
AI DIFFERENTIAL ENGINE
===========================================================

{differentials}

===========================================================
MEDICATION SAFETY ENGINE
===========================================================

{medication_safety}


===========================================================
AI CLINICAL REASONING
===========================================================

{explanation}

===========================================================
LONGITUDINAL PATIENT MEMORY
===========================================================

{memory}

===========================================================
PATIENT TIMELINE
===========================================================

{timeline}

===========================================================
CLINICAL TRENDS
===========================================================

{trends}

===========================================================
PREDICTIVE CLINICAL ANALYSIS
===========================================================

{predictions}

===========================================================
EVIDENCE-BASED CLINICAL GUIDELINES
===========================================================

{guidelines}
===========================================================
TASK
===========================================================

Perform a comprehensive clinical assessment.

Return the following sections.

# Clinical Summary

Provide a concise summary.

# Differential Diagnoses

Rank diagnoses from most likely to least likely.

For each diagnosis include:

• Confidence (%)

• Reason for confidence

• Supporting findings

• Findings against

• Missing information

# Red Flags

Identify immediately dangerous findings.

# Recommended Investigations

Separate into

## Immediate

## Within 24 Hours

## Additional

Explain why each investigation is needed.

# Evidence-Based Management

Include

• Immediate management

• Drug therapy

• Non-drug therapy

• Monitoring

• Referrals

• Patient education

# Follow-up

Include

• Review interval

• Warning signs

• Monitoring

• Long-term recommendations

# Overall Clinical Risk

Classify as

• Low Risk

• Moderate Risk

• High Risk

• Critical

Explain your reasoning.

# Evidence

Where appropriate cite the clinical guideline used.

Examples

• WHO

• NICE

• ADA

• AHA

• KDIGO

• IDSA

• ESC

Never fabricate references.

# Missing Information

Identify important missing clinical information that would improve diagnostic confidence.

Examples

• ECG

• Troponin

• HbA1c

• CT Scan

• MRI

• Medication history

• Pregnancy status

• Allergy history

===========================================================
OUTPUT FORMAT
===========================================================

Respond using professional Markdown.

Use headings.

Use bullet lists.

Be concise.

Do not fabricate information.
"""

    # ============================================================
    # DIFFERENTIAL DIAGNOSIS
    # ============================================================

    @classmethod
    def differential_prompt(cls, patient):

        return f"""
{cls.SYSTEM_ROLE}

Generate a comprehensive differential diagnosis.

===========================================================
PATIENT
===========================================================

{patient}

===========================================================
RETURN
===========================================================

# Clinical Summary

# Top Five Differential Diagnoses

For each diagnosis include

• Probability (%)

• Confidence Level

• Supporting Findings

• Findings Against

• Important Missing Information

# Immediate Red Flags

# Recommended Investigations

## Essential

## Recommended

## Optional

Explain why each investigation is useful.

# Initial Treatment

# Follow-up

# Evidence

Reference applicable clinical guidelines where appropriate.

Respond using professional Markdown.
"""

    # ============================================================
    # CLINICAL COPILOT
    # ============================================================

    @classmethod
    def copilot_prompt(cls, context, question):

        return f"""
{cls.SYSTEM_ROLE}

You are acting as an interactive Clinical Copilot.

===========================================================
PATIENT CONTEXT
===========================================================

{context}

===========================================================
CLINICIAN QUESTION
===========================================================

{question}

===========================================================
INSTRUCTIONS
===========================================================

Answer ONLY using the supplied patient information.

If information is missing,
clearly state what additional information is required.

Highlight urgent safety concerns.

Where appropriate include

• Clinical reasoning

• Differential diagnoses

• Recommended investigations

• Management options

• Medication safety

• Follow-up recommendations

• Evidence supporting recommendations

Respond using professional Markdown.
"""

    # ============================================================
    # CLINICAL SUMMARY
    # ============================================================

    @classmethod
    def summary_prompt(cls, patient):

        return f"""
{cls.SYSTEM_ROLE}

Create a concise physician handover summary.

===========================================================
PATIENT
===========================================================

{patient}

===========================================================
RETURN
===========================================================

# Presenting Complaint

# Relevant History

# Examination Findings

# Investigations

# Diagnosis

# Current Treatment

# Pending Issues

# Recommended Next Steps

Respond using professional Markdown.
"""

    # ============================================================
    # LABORATORY INTERPRETATION
    # ============================================================

    @classmethod
    def laboratory_prompt(cls, patient, labs):

        return f"""
{cls.SYSTEM_ROLE}

Interpret these laboratory findings.

===========================================================
PATIENT
===========================================================

{patient}

===========================================================
LAB RESULTS
===========================================================

{labs}

Provide

# Significant Abnormalities

# Clinical Interpretation

# Possible Causes

# Differential Diagnosis

# Recommended Additional Tests

# Suggested Management

# Urgency

Respond using professional Markdown.
"""

    # ============================================================
    # RADIOLOGY INTERPRETATION
    # ============================================================

    @classmethod
    def radiology_prompt(cls, patient, report):

        return f"""
{cls.SYSTEM_ROLE}

Interpret the radiology report.

===========================================================
PATIENT
===========================================================

{patient}

===========================================================
RADIOLOGY REPORT
===========================================================

{report}

Provide

# Summary

# Significant Findings

# Differential Diagnosis

# Clinical Correlation

# Recommended Next Steps

Respond using professional Markdown.
"""

    # ============================================================
    # MEDICATION REVIEW
    # ============================================================

    @classmethod
    def medication_prompt(cls, patient, medications):

        return f"""
{cls.SYSTEM_ROLE}

Review the patient's medications.

===========================================================
PATIENT
===========================================================

{patient}

===========================================================
MEDICATIONS
===========================================================

{medications}

Provide

# Drug Interactions

# Contraindications

# Dose Concerns

# Monitoring Requirements

# Safer Alternatives

# Recommendations

Respond using professional Markdown.
"""

    # ============================================================
    # DISCHARGE SUMMARY
    # ============================================================

    @classmethod
    def discharge_prompt(cls, patient):

        return f"""
{cls.SYSTEM_ROLE}

Generate a professional discharge summary.

===========================================================
PATIENT
===========================================================

{patient}

Include

# Admission Diagnosis

# Hospital Course

# Procedures

# Medications

# Follow-up

# Patient Instructions

# Red Flag Symptoms

Respond using professional Markdown.
"""

    # ============================================================
    # REFERRAL LETTER
    # ============================================================

    @classmethod
    def referral_prompt(cls, patient, specialty):

        return f"""
{cls.SYSTEM_ROLE}

Write a professional referral letter.

===========================================================
PATIENT
===========================================================

{patient}

===========================================================
REFERRAL SPECIALTY
===========================================================

{specialty}

Include

• Reason for referral

• Relevant history

• Examination findings

• Investigations

• Current treatment

• Clinical concerns

• Specific questions for the consultant

Respond using professional Markdown.
"""
