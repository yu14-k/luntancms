from app.models.forbidden_word import ForbiddenWord


def detect_forbidden_word(text: str, words: list[ForbiddenWord]) -> str | None:
    normalized = text.lower()
    for item in words:
        if item.word.lower() in normalized:
            return item.word
    return None
