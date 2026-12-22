import re


def redact(text: str) -> str:
    """Feed links are secrets, and weather URLs carry coordinates."""
    return re.sub(r"(https?|webcal)://[^\s'\"]+", "<url>", text)
