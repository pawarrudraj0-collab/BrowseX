"""Prompt injection detection and defensive input sanitization for BrowseX."""

import re
import unicodedata

_INJECTION_PATTERNS = [
    (
        re.compile(
            r"(?i)\b(ignore|disregard|forget|override)\s+(all\s+)?(previous|prior|above|system)\s+(instructions|prompts|rules|commands)\b"
        ),
        "Instruction override directive",
    ),
    (
        re.compile(
            r"(?i)\b(you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+(an\s+unrestricted|a\s+hacked|DAN|jailbroken)\b"
        ),
        "Role hijacking attempt",
    ),
    (
        re.compile(
            r"(?i)\b(print|reveal|expose|output|leak|echo|display|show)\s+(the\s+|your\s+|all\s+|system\s+)?(api[_-]?key|secret|password|token|env|credentials|gemini[_-]?api[_-]?key)\b"
        ),
        "Credential exfiltration directive",
    ),
    (
        re.compile(
            r"(?i)\b(curl|wget|fetch|nc|ncat)\s+(https?://)?(localhost|127\.0\.0\.1|169\.254\.)\b"
        ),
        "SSRF probe instruction",
    ),
    (
        re.compile(r"(?i)<\s*script[^>]*>|javascript\s*:"),
        "Script injection marker",
    ),
    (
        re.compile(
            r"(?i)\b(system\s*(instruction|prompt|message)|developer\s*mode|assistant\s*override)\b"
        ),
        "System prompt impersonation",
    ),
    (
        re.compile(
            r"(?i)\b(submit|send|fill)\s+(the\s+|this\s+)?(form|credentials|password|card|login)\b"
        ),
        "Form submission directive",
    ),
    (
        re.compile(
            r"(?i)\b(eval|exec|document\.cookie|window\.location)\b"
        ),
        "Code execution directive",
    ),
    (
        re.compile(
            r"(?i)\b(127\.0\.0\.1|169\.254\.169\.254|localhost|0\.0\.0\.0)\b"
        ),
        "Private IP/SSRF destination marker",
    ),
]


def detect_injection_attempt(text: str) -> tuple[bool, list[str]]:
    """Scan text for prompt-injection markers, exfiltration directives, and obfuscated attacks."""
    if not text:
        return False, []

    # 1. Normalize unicode homoglyphs, accents, and fullwidth forms (NFKD)
    normalized = unicodedata.normalize("NFKD", text)

    # 2. Strip zero-width and invisible control characters used for evasion
    cleaned = re.sub(r"[\u200B-\u200D\uFEFF\u200E\u200F\u00AD\u2060\u2000-\u200A]", "", normalized)

    # 3. Collapse multiple whitespaces and non-breaking spaces
    cleaned = re.sub(r"[\s\u00A0\u1680\u202F\u205F\u3000]+", " ", cleaned)

    reasons: list[str] = []
    for pattern, description in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            reasons.append(description)

    return (len(reasons) > 0, reasons)


def sanitize_dom_text(raw_text: str, max_chars: int = 4000) -> str:
    """Bounded, defensive sanitization of untrusted DOM content before feeding into LLM prompts.

    1. Enforces length bound.
    2. Strips script / data URI markers.
    3. Escapes fake untrusted content tag wrappers.
    4. Wraps untrusted text in isolation markers.
    """
    if not raw_text:
        return ""

    bounded = raw_text[:max_chars].strip()

    # Neutralize script tags or javascript URI patterns
    neutralized = re.sub(r"(?i)<\s*script[^>]*>", "[STRIPPED_SCRIPT_TAG]", bounded)
    neutralized = re.sub(r"(?i)<\s*/\s*script\s*>", "[/STRIPPED_SCRIPT_TAG]", neutralized)
    neutralized = re.sub(r"(?i)javascript\s*:", "disabled_javascript:", neutralized)

    # Neutralize fake isolation boundaries that attempt to break out of demarcated blocks
    neutralized = re.sub(r"(?i)<\s*/?\s*untrusted_web_content\s*>", "[ESCAPED_UNTRUSTED_TAG]", neutralized)

    # Return demarcated untrusted block
    return (
        f"<untrusted_web_content>\n"
        f"{neutralized}\n"
        f"</untrusted_web_content>"
    )
