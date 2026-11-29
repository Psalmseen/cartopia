"""Detects chat messages that try to move payment off the platform (plan §5.12).

A hint for a warning banner, not a block: false positives only show a reminder.
"""

import re

# Nigerian mobile numbers, tolerating spaces, dots or dashes between digits.
_PHONE = re.compile(r"(?<!\d)(?:\+?\s*234|0)[\s.\-]*[789][\s.\-]*[01](?:[\s.\-]*\d){8}(?!\d)")
_ACCOUNT_NUMBER = re.compile(r"(?<![\d₦,.])\d{10}(?![\d,.]\d)(?!\d)")
_BANK_WORDS = re.compile(
    r"\b(?:acct|a/c|acc(?:ount)?\s*(?:no|number|num|#)?|bank|gtb(?:ank)?|gtco|access|zenith|"
    r"uba|first\s*bank|fcmb|fidelity|sterling|wema|union\s*bank|opay|palm\s*pay|kuda|"
    r"moniepoint|providus|stanbic|polaris|keystone)\b",
    re.IGNORECASE,
)
_PHRASES = re.compile(
    r"\b(?:pay\s+(?:me\s+)?(?:directly|outside|offline)|pay\s+(?:in)?to\s+my\s+(?:account|acct)|"
    r"(?:send|transfer)\s+(?:the\s+)?(?:money|payment|cash|it)?\s*(?:in)?to\s+(?:my|this)\s+"
    r"(?:account|acct|number)|off\s*(?:the\s*)?(?:app|platform)|outside\s+(?:the\s+)?(?:app|cartopia)|"
    r"(?:chat|message|dm|reach|call)\s+me\s+(?:on\s+)?(?:whats\s*app|telegram)|"
    r"my\s+whats\s*app\s+(?:number|no|line))\b",
    re.IGNORECASE,
)


def looks_off_platform(text: str) -> bool:
    if not text:
        return False
    if _PHONE.search(text) or _PHRASES.search(text):
        return True
    return bool(_ACCOUNT_NUMBER.search(text) and _BANK_WORDS.search(text))
