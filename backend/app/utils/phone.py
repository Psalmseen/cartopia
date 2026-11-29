import re

_NG_MOBILE = re.compile(r"^(?:\+?234|0)([789][01]\d{8})$")


def normalize_ng_phone(value: str) -> str:
    """Accepts 08031234567, 2348031234567 or +2348031234567 and returns +2348031234567."""
    digits = re.sub(r"[\s\-()]", "", value)
    match = _NG_MOBILE.match(digits)
    if not match:
        raise ValueError("Enter a valid Nigerian mobile number, e.g. 0803 123 4567")
    return f"+234{match.group(1)}"
