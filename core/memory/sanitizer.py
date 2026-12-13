"""Memory sanitizer to prevent saving credentials and PII (Section 6 Phase 6).

Never stores:
- Passwords and secret keys
- Credit / Debit card numbers
- Government ID / SSN numbers
"""

import re
from typing import Tuple

# Regex filters
CARD_REGEX = re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")
SSN_REGEX = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PASSWORD_REGEX = re.compile(r"(?i)\b(?:password|pwd|secret_key|api_key|access_token|auth_token)\s*[:=]\s*\S+")
TOKEN_REGEX = re.compile(r"\b(?:sk-[a-zA-Z0-9_-]{20,}|ghp_[a-zA-Z0-9]{20,}|xoxb-[a-zA-Z0-9-]+)\b")


def check_sensitive_content(text: str) -> Tuple[bool, str]:
    """Check if text contains passwords, card numbers, or IDs.

    Returns:
        (is_sensitive, reason_or_empty)
    """
    if CARD_REGEX.search(text):
        return True, "Payment card number detected."
    if SSN_REGEX.search(text):
        return True, "Government identity number (SSN) detected."
    if PASSWORD_REGEX.search(text):
        return True, "Password or credentials pattern detected."
    if TOKEN_REGEX.search(text):
        return True, "API key or secret token detected."
    return False, ""
