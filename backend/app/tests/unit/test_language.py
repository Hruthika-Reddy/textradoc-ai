"""Language labels for text in any language."""

from __future__ import annotations

import pytest

from app.services.language import detect_language


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The quarterly report shows strong growth across all regions.", "en"),
        ("यह रिपोर्ट सभी क्षेत्रों में मजबूत वृद्धि दिखाती है।", "hi"),
        ("ఈ నివేదిక అన్ని ప్రాంతాలలో బలమైన వృద్ధిని చూపిస్తుంది.", "te"),
        ("ಈ ವರದಿಯು ಎಲ್ಲಾ ಪ್ರದೇಶಗಳಲ್ಲಿ ಬಲವಾದ ಬೆಳವಣಿಗೆಯನ್ನು ತೋರಿಸುತ್ತದೆ.", "kn"),
        ("Combien de jours de congé sont prévus dans le contrat ?", "fr"),
        ("Combien de jours de congé annuel les employés reçoivent-ils ?", "fr"),
        ("Hoeveel dagen verlof krijgen de medewerkers van het bedrijf?", "nl"),
        ("Quantos dias de férias os funcionários recebem?", "pt"),
        ("¿Cuál es el límite para los hoteles en la política?", "es"),
        ("Wie viele Urlaubstage sind für die Mitarbeiter vorgesehen?", "de"),
        ("எத்தனை நாட்கள் விடுமுறை?", "ta"),
        ("年次有給休暇は何日ですか", "ja"),
        ("年假有多少天", "zh"),
        ("كم عدد أيام الإجازة؟", "ar"),
        ("hotel limit", "en"),
        ("12345 -- 678", "und"),
        ("", "und"),
    ],
)
def test_detect_language(text: str, expected: str) -> None:
    assert detect_language(text) == expected


def test_mixed_text_uses_dominant_script() -> None:
    text = "Revenue (राजस्व) " + "यह रिपोर्ट सभी क्षेत्रों में मजबूत वृद्धि दिखाती है। " * 5
    assert detect_language(text) == "hi"
