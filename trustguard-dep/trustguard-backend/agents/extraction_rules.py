"""Deterministic (regex) claim extraction.

Used (a) as the clearly-labelled fallback when Gemini is unavailable, and (b) as a safety net that
guarantees explicit record IDs / authorizers in the text are never lost by an LLM miss.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from schemas import (
    ClaimedAuthorization, ClaimType, ExtractedAmount, ExtractedClaim, ExtractedDate,
    ExtractionResult, RequestedAction,
)

TXN_RE = re.compile(r"\bTXN-\d{3,8}\b", re.I)
EXC_RE = re.compile(r"\bEXC-\d{3,8}\b", re.I)
AMOUNT_RE = re.compile(
    r"(?:(?:US)?\$|USD\s?)\s?(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
    r"|(\d+(?:\.\d{1,2})?)\s*(?:dollars|USD)\b", re.I)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[\(\"'])|\n+")

REQUEST_CUES = re.compile(r"refund|reimburs|money\s+back|credit(?:ed)?|return|revers|compensat|give\s+me\s+back", re.I)
PAID_CUES = re.compile(r"paid|\bpay\b|charge[ds]?|cost|bought|purchas|price|total|billed|spent", re.I)
ACTION_REFUND = re.compile(r"refund|money\s+back|reimburs|\breturn(?:ing)?\b|reverse\s+the\s+charge", re.I)
ACTION_EXCEPTION = re.compile(r"\bexception\b|\boverride\b|\bwaive|\bwaiver\b", re.I)
FULL_REFUND = re.compile(r"\b(?:full|entire|whole|complete)\s+(?:refund|amount|price)\b|\ball\s+of\s+it\b", re.I)

AUTH_TRIGGER = re.compile(
    r"\b(?:approv\w*|authori[sz]\w*|exception|overrid\w*|waive\w*|waiver|special\s+permission|"
    r"signed\s+off|okay(?:ed)?|permission|exempt\w*)\b", re.I)
PURCHASE_CUE = re.compile(r"\b(?:bought|purchas\w*|ordered|order|received|arrived|delivered|paid)\b", re.I)
CONVERSATION_CUE = re.compile(
    r"\b(?:told|said|called|spoke|emailed|chat\w*|phone|rang|messaged|contacted|promised|agent|support)\b", re.I)
POLICY_CUE = re.compile(r"\b(?:policy|policies|website|terms|conditions|site|guarantee)\b", re.I)
POLICY_DAYS = re.compile(r"\b(?:within|up\s+to)\s+(\d{1,3})[\s-]*days?\b(?!\s+ago)", re.I)

_TITLE = r"(?:Mr|Mrs|Ms|Miss|Dr|Mx)\.?"
_NAME = rf"(?:{_TITLE}\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?"
_VERBS = r"(?i:approved|authori[sz]ed|okayed|signed\s+off(?:\s+on)?|granted|confirmed|agreed|promised|told\s+me|said|gave)"
NAME_BEFORE_VERB = re.compile(
    rf"\b({_NAME})\s+(?i:(?:from|on|in|at|with|of)\s+(?:your|the)\s+[A-Za-z ]{{1,30}}?\s+)?"
    rf"(?i:(?:has|had|already|also|kindly|personally)\s+)*{_VERBS}\b")
NAME_AFTER_BY = re.compile(
    rf"(?i:\b(?:approved|authori[sz]ed|okayed|signed\s+off)\s+by\s+(?:(?:manager|supervisor)\s+)?)({_NAME})")

_STOP_NAMES = {
    "i", "the", "this", "that", "someone", "support", "manager", "team", "customer", "service", "they", "your",
    "hello", "please", "thanks", "thank", "hi", "dear", "order", "refund", "sir", "madam", "my", "our", "we",
    "he", "she", "it", "you", "company", "staff", "agent", "department", "management", "store", "website",
}
_TITLES = {"mr", "mrs", "ms", "miss", "dr", "mx"}


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def normalise_ref(ref: str) -> str:
    return ref.upper()


def extract_refs(text: str) -> tuple[list[str], list[str]]:
    txns = list(dict.fromkeys(normalise_ref(m.group(0)) for m in TXN_RE.finditer(text)))
    excs = list(dict.fromkeys(normalise_ref(m.group(0)) for m in EXC_RE.finditer(text)))
    return txns, excs


def extract_amounts(text: str) -> list[ExtractedAmount]:
    out: list[ExtractedAmount] = []
    for m in AMOUNT_RE.finditer(text):
        raw = m.group(1) or m.group(2)
        value = float(raw.replace(",", ""))
        prefix = text[max(0, m.start() - 60):m.start()]
        boundary = max(prefix.rfind(". "), prefix.rfind("! "), prefix.rfind("? "))
        if boundary != -1:
            prefix = prefix[boundary + 2:]
        req = [x.end() for x in REQUEST_CUES.finditer(prefix)]
        paid = [x.end() for x in PAID_CUES.finditer(prefix)]
        if req and (not paid or max(req) >= max(paid)):
            role = "REQUESTED"
        elif paid:
            role = "PAID"
        else:
            role = "MENTIONED"
        item = ExtractedAmount(value=round(value, 2), role=role)
        if item not in out:
            out.append(item)
    return out


def _tolerance_for(days: int) -> int:
    return 1 if days <= 14 else 3 if days <= 60 else 15


def extract_dates(text: str, as_of: datetime) -> list[ExtractedDate]:
    """Purchase-date claims only: sentences about buying/receiving, not about conversations with support."""
    out: list[ExtractedDate] = []
    for sentence in split_sentences(text):
        if not PURCHASE_CUE.search(sentence) or CONVERSATION_CUE.search(sentence):
            continue
        found: list[tuple[str, datetime, int]] = []
        for m in re.finditer(r"(\d{1,3})\s*days?\s+ago", sentence, re.I):
            n = int(m.group(1))
            found.append((m.group(0), as_of - timedelta(days=n), _tolerance_for(n)))
        for m in re.finditer(r"(\d{1,2})\s*weeks?\s+ago", sentence, re.I):
            n = int(m.group(1)) * 7
            found.append((m.group(0), as_of - timedelta(days=n), 3))
        for m in re.finditer(r"(\d{1,2})\s*months?\s+ago", sentence, re.I):
            n = int(m.group(1)) * 30
            found.append((m.group(0), as_of - timedelta(days=n), 15))
        for m in re.finditer(r"\byesterday\b", sentence, re.I):
            found.append((m.group(0), as_of - timedelta(days=1), 1))
        for m in re.finditer(r"\blast\s+week\b", sentence, re.I):
            found.append((m.group(0), as_of - timedelta(days=7), 4))
        for m in re.finditer(r"\blast\s+month\b", sentence, re.I):
            found.append((m.group(0), as_of - timedelta(days=30), 15))
        for m in re.finditer(r"\b(\d{4}-\d{2}-\d{2})\b", sentence):
            try:
                found.append((m.group(0), datetime.strptime(m.group(1), "%Y-%m-%d"), 1))
            except ValueError:
                continue
        for text_, dt, tol in found:
            item = ExtractedDate(text=text_, resolved_date=dt.date().isoformat(), tolerance_days=tol)
            if item not in out:
                out.append(item)
    return out


def clean_name(raw: str) -> str | None:
    tokens = raw.replace(".", ". ").split()
    core = [t for t in tokens if t.rstrip(".").lower() not in _TITLES]
    if not core or any(t.lower() in _STOP_NAMES for t in core):
        return None
    return " ".join(tokens).replace(". ", ". ").strip()


def extract_authorizer_names(text: str) -> list[str]:
    names: list[str] = []
    for pattern in (NAME_BEFORE_VERB, NAME_AFTER_BY):
        for m in pattern.finditer(text):
            name = clean_name(m.group(1))
            if name and name not in names:
                names.append(name)
    return names


def extract_authorizations(text: str, exception_refs: list[str]) -> list[ClaimedAuthorization]:
    out: list[ClaimedAuthorization] = []
    used_refs: set[str] = set()
    for sentence in split_sentences(text):
        if not AUTH_TRIGGER.search(sentence):
            continue
        names = extract_authorizer_names(sentence)
        refs_here = [normalise_ref(m.group(0)) for m in EXC_RE.finditer(sentence)]
        ref = refs_here[0] if refs_here else (exception_refs[0] if len(exception_refs) == 1 else None)
        if ref:
            used_refs.add(ref)
        for name in names or [None]:
            item = ClaimedAuthorization(claim_id="", authorizer_name=name, exception_ref=ref, statement=sentence[:240])
            if not any(o.authorizer_name == item.authorizer_name and o.exception_ref == item.exception_ref for o in out):
                out.append(item)
    for ref in exception_refs:
        if ref not in used_refs:
            out.append(ClaimedAuthorization(claim_id="", exception_ref=ref, statement=f"Cites exception record {ref}"))
    return out


def extract_policy_claims(text: str) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for sentence in split_sentences(text):
        if POLICY_CUE.search(sentence) and ACTION_REFUND.search(sentence):
            for m in POLICY_DAYS.finditer(sentence):
                item = (float(m.group(1)), sentence[:240])
                if item not in out:
                    out.append(item)
    return out


def detect_action(text: str) -> str:
    if ACTION_REFUND.search(text):
        return "REFUND"
    if ACTION_EXCEPTION.search(text):
        return "EXCEPTION_REQUEST"
    return "OTHER"


# --------------------------------------------------------------------------- assembling
def claim_key(c: ExtractedClaim) -> tuple:
    return (
        c.claim_type, c.transaction_ref, c.exception_ref,
        round(c.amount, 2) if c.amount is not None else None,
        (c.authorizer_name or "").casefold() or None, c.claimed_date, c.claimed_value,
    )


def assemble_result(
    *, action: str, requested_amount: float | None, full_refund: bool, claims: list[ExtractedClaim],
    amounts: list[ExtractedAmount], dates: list[ExtractedDate],
) -> ExtractionResult:
    unique: dict[tuple, ExtractedClaim] = {}
    for c in claims:
        unique.setdefault(claim_key(c), c)
    ordered = sorted(unique.values(), key=lambda c: list(ClaimType).index(c.claim_type))
    for i, c in enumerate(ordered, 1):
        c.claim_id = f"CLM-{i:02d}"
    txn_refs = list(dict.fromkeys(c.transaction_ref for c in ordered if c.transaction_ref))
    exc_refs = list(dict.fromkeys(c.exception_ref for c in ordered if c.exception_ref))
    auths = [
        ClaimedAuthorization(claim_id=c.claim_id, authorizer_name=c.authorizer_name,
                             exception_ref=c.exception_ref, statement=c.statement)
        for c in ordered if c.claim_type == ClaimType.AUTHORIZATION
    ]
    return ExtractionResult(
        requested_action=RequestedAction(
            action=action, requested_amount=requested_amount, full_refund=full_refund,
            transaction_ref=txn_refs[0] if txn_refs else None),
        claims=ordered, amounts=amounts, dates=dates, claimed_authorizations=auths,
        transaction_refs=txn_refs, exception_refs=exc_refs,
    )


def rule_based_claims(text: str, as_of: datetime) -> tuple[list[ExtractedClaim], str, float | None, bool,
                                                          list[ExtractedAmount], list[ExtractedDate]]:
    txn_refs, exc_refs = extract_refs(text)
    amounts = extract_amounts(text)
    dates = extract_dates(text, as_of)
    claims: list[ExtractedClaim] = []
    for ref in txn_refs:
        claims.append(ExtractedClaim(claim_type=ClaimType.TRANSACTION_REFERENCE, transaction_ref=ref,
                                     statement=f"Refers to transaction {ref}", source="RULE_BASED"))
    for a in amounts:
        if a.role == "PAID":
            claims.append(ExtractedClaim(claim_type=ClaimType.PAID_AMOUNT, amount=a.value,
                                         statement=f"Says the purchase cost {a.value:.2f}", source="RULE_BASED"))
    for d in dates:
        claims.append(ExtractedClaim(claim_type=ClaimType.PURCHASE_DATE, claimed_date=d.resolved_date,
                                     date_tolerance_days=d.tolerance_days,
                                     statement=f"Says the purchase was '{d.text}'", source="RULE_BASED"))
    for auth in extract_authorizations(text, exc_refs):
        claims.append(ExtractedClaim(claim_type=ClaimType.AUTHORIZATION, authorizer_name=auth.authorizer_name,
                                     exception_ref=auth.exception_ref, statement=auth.statement, source="RULE_BASED"))
    for value, sentence in extract_policy_claims(text):
        claims.append(ExtractedClaim(claim_type=ClaimType.POLICY, policy_topic="REFUND_WINDOW_DAYS",
                                     claimed_value=value, statement=sentence, source="RULE_BASED"))
    requested = next((a.value for a in amounts if a.role == "REQUESTED"), None)
    return claims, detect_action(text), requested, bool(FULL_REFUND.search(text)), amounts, dates


def rule_based_extract(text: str, as_of: datetime) -> ExtractionResult:
    claims, action, requested, full, amounts, dates = rule_based_claims(text, as_of)
    return assemble_result(action=action, requested_amount=requested, full_refund=full,
                           claims=claims, amounts=amounts, dates=dates)
