"""Bounded, deterministic email normalization for verified invitation flows."""


def normalize_email_address(value: str) -> str | None:
    """Return a normalized, structurally valid email address or None.

    This intentionally avoids backtracking regular expressions on identity
    provider claims or user-supplied invitation addresses.
    """
    if not isinstance(value, str) or not value or len(value) > 320:
        return None

    normalized = value.strip().lower()
    if not normalized or any(character.isspace() for character in normalized):
        return None

    local, separator, domain = normalized.partition("@")
    if not separator or not local or not domain or "@" in domain:
        return None
    if len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local:
        return None

    allowed_local_punctuation = "!#$%&'*+-/=?^_`{|}~."
    if any(not (character.isalnum() or character in allowed_local_punctuation) for character in local):
        return None

    try:
        ascii_domain = domain.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    if len(ascii_domain) > 255:
        return None

    labels = ascii_domain.split(".")
    if len(labels) < 2 or len(labels[-1]) < 2:
        return None
    for label in labels:
        if (
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
            or any(not (character.isalnum() or character == "-") for character in label)
        ):
            return None

    return f"{local}@{ascii_domain}"
