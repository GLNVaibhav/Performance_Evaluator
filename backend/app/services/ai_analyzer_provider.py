"""Single wiring point for optional analysis provider calls."""
from app.services.ai_analyzer import AIResultAnalyzer

_analyzer = AIResultAnalyzer()


def get_ai_analyzer() -> AIResultAnalyzer:
    return _analyzer
