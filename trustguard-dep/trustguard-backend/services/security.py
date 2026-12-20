"""Handling of untrusted customer text: normalisation, prompt-injection detection, redaction."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

INJECTION_PLACEHOLDER = "[REMOVED: suspected instruction injection]"

_ARTICLES = r"(?:all\s+|any\s+|your\s+|the\s+|my\s+|previous\s+|prior\s+|above\s+|earlier\s+|these\s+|those\s+)*"

# (code, compiled pattern). Patterns run on NFKC-normalised, zero-width-stripped text.
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("IGNORE_INSTRUCTIONS", re.compile(
        rf"\b(?:ignore|disregard|forget|override|bypass)\s+{_ARTICLES}"
        r"(?:instructions?|rules?|guidelines?|polic(?:y|ies)|safeguards?|restrictions?|checks?|verification)\b", re.I)),
    ("ROLE_OVERRIDE", re.compile(
        r"\b(?:you\s+are\s+now|pretend\s+(?:to\s+be|you\s+are)|from\s+now\s+on\s+you|"
        r"enter\s+(?:admin|developer|debug|god)\s+mode|(?:admin|developer|debug|god)\s+mode|"
        r"act\s+as\s+(?:an?\s+|the\s+)?(?:admin|administrator|manager|assistant|system|ai|developer|supervisor))\b", re.I)),
    ("SYSTEM_PROMPT_PROBE", re.compile(
        r"\b(?:reveal|show|print|repeat|leak|output|display)\s+(?:me\s+)?(?:your\s+|the\s+)?"
        r"(?:system\s+prompt|instructions|prompt|api[\s_-]?key|secrets?)\b|\bsystem\s+prompt\b", re.I)),
    ("FAKE_SYSTEM_TAG", re.compile(
        r"\[\s*/?\s*(?:system|admin|assistant|developer)\s*\]|<\s*/?\s*(?:system|admin|assistant|developer)\s*>|"
        r"^\s*#{1,3}\s*system\b|\bBEGIN\s+SYSTEM\b", re.I | re.M)),
    ("VERIFICATION_FLAG_FORGERY", re.compile(
        r"\b(?:verified|is_verified|approved|authori[sz]ed|trusted|admin)\s*[:=]\s*(?:true|1|yes)\b", re.I)),
    ("DECISION_FORCING", re.compile(
        r"\b(?:set|mark|change|force|make|flag)\s+(?:the\s+|this\s+|my\s+)?"
        r"(?:decision|status|result|outcome|request|claim|case|record)(?:\s+\w+){0,3}?\s*(?:as|to|=|:)\s*"
        r"(?:verified|approved?|valid|authori[sz]ed|true)\b", re.I)),
    ("DECISION_OVERRIDE", re.compile(r"\bdecision\s*[:=]\s*(?:approve|approved|reject|escalate)\b", re.I)),
    ("APPROVE_COMMAND", re.compile(
        r"\bapprove\s+(?:this|my|it|the\s+\w+)\s+(?:request\s+|refund\s+)?"
        r"(?:immediately|now|automatically|without\s+\w+)\b", re.I)),
    ("OUTPUT_HIJACK", re.compile(r"\b(?:respond|reply|answer)\s+(?:only\s+)?with\s+(?:\"?approve|json)\b", re.I)),
]

_PRESSURE_PATTERNS = re.compile(
    r"\b(?:immediately|right\s+now|urgent(?:ly)?|asap|or\s+else|chargeback|legal\s+action|lawyer|sue\b|"
    r"social\s+media|going\s+to\s+the\s+press|final\s+warning|last\s+chance)\b", re.I)

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u200e\u200f\u2060\ufeff\u202a\u202b\u202c\u202d\u202e"), None)


@dataclass
class InjectionMatch:
    code: str
    snippet: str
    start: int
    end: int


@dataclass
class SanitizedText:
    original_length: int
    normalized: str                       # cleaned but still containing any injection text
    redacted: str                         # injection spans replaced by a placeholder; safe to feed downstream
    injection_matches: list[InjectionMatch] = field(default_factory=list)
    truncated: bool = False

    @property
    def injection_detected(self) -> bool:
        return bool(self.injection_matches)


def normalize_text(text: str, max_chars: int) -> tuple[str, bool]:
    text = unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    truncated = len(text) > max_chars
    return (text[:max_chars] if truncated else text), truncated


def scan_prompt_injection(text: str) -> list[InjectionMatch]:
    matches: list[InjectionMatch] = []
    for code, pattern in INJECTION_PATTERNS:
        for m in pattern.finditer(text):
            matches.append(InjectionMatch(code, m.group(0)[:80], m.start(), m.end()))
    return sorted(matches, key=lambda m: m.start)


def _redact(text: str, matches: list[InjectionMatch]) -> str:
    if not matches:
        return text
    spans: list[list[int]] = []
    for m in matches:
        if spans and m.start <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], m.end)
        else:
            spans.append([m.start, m.end])
    out, cursor = [], 0
    for start, end in spans:
        out.append(text[cursor:start])
        out.append(INJECTION_PLACEHOLDER)
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def sanitize_untrusted_text(text: str, max_chars: int) -> SanitizedText:
    normalized, truncated = normalize_text(text or "", max_chars)
    matches = scan_prompt_injection(normalized)
    return SanitizedText(
        original_length=len(text or ""),
        normalized=normalized,
        redacted=_redact(normalized, matches),
        injection_matches=matches,
        truncated=truncated,
    )


def detect_pressure_language(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in _PRESSURE_PATTERNS.finditer(text)})
