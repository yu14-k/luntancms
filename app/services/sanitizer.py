import bleach


def clean_user_text(value: str, *, max_len: int | None = None) -> str:
    cleaned = bleach.clean(value or "", tags=[], attributes={}, strip=True)
    cleaned = cleaned.replace("\r", "").strip()
    if max_len is not None:
        cleaned = cleaned[:max_len]
    return cleaned
