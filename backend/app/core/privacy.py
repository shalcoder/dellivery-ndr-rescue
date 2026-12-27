from __future__ import annotations

import hashlib
import re

PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?([6-9]\d{9})(?!\d)")
BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*")
TMS_KEY_RE = re.compile(r"\btms_[A-Za-z0-9]{12,}\b")
PROVIDER_KEY_RE = re.compile(
    r"(?:\bAIza[0-9A-Za-z\-_]{20,}\b|\bAQ\.[0-9A-Za-z\-_]{20,}\b|\bvcp_[0-9A-Za-z]{16,}\b|\brnd_[0-9A-Za-z]{16,}\b|\bghp_[0-9A-Za-z]{20,}\b)"
)
PAYMENT_URL_RE = re.compile(r"(?i)https?://[^\s\"'<>]*(?:pay|upi|checkout|razorpay|cashfree)[^\s\"'<>]*")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# House/flat/plot numbers followed by street text before pincode/landmark
ADDRESS_DETAIL_RE = re.compile(
    r"(?i)\b(?:flat|house|plot|door|apt|apartment|h\.?no\.?|no\.?)\s*(?:(?:no\.?|number)\s*)?[#:\-]?\s*[A-Za-z0-9/\-]+"
    r"(?:,\s*[^,\n]{2,40}){0,3}"
)

FORBIDDEN_PROMISE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:i|we)\s+(?:will|can|offer|give|guarantee|approve|provide)\b[^.!?\n]{0,35}\b(?:discount|refund|cashback|free\s+delivery|coupon|voucher|waiver|off)\b"),
    re.compile(r"(?i)\b(?:here(?:'s| is)\s+a|\d+%\s*(?:off|discount)|promised?\s+(?:refund|discount))\b"),
    re.compile(r"(?i)\b(?:refund|discount|cashback)\s+(?:mil\s+jayega|milega|de\s+denge|pakka|approved)\b"),
    re.compile(r"(?i)(?:छूट|रिफंड|वापसी राशि)\s*(?:देंगे|मिलेगा|दे सकते|पक्का)"),
    re.compile(r"(?i)(?:தள்ளுபடி|பணம் திருப்பி)\s*(?:தருகிறோம்|வழங்கப்படும்|கிடைக்கும்)"),
)

NEGATIVE_POLICY_CUES: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:cannot|can't|unable|not\s+able|never|no\s+discount|no\s+refund|cannot\s+offer|cannot\s+promise)\b"),
    re.compile(r"(?i)\b(?:nahi\s+de\s+sakte|nahi\s+mil\s+sakta|koi\s+discount\s+nahi)\b"),
    re.compile(r"(?:नहीं\s*दे\s*सकते|वादा\s*नहीं|संभव\s*नहीं)"),
    re.compile(r"(?:வழங்க\s*முடியாது|தர\s*முடியாது|இயலாது)"),
)


def hash_pii(value: str | None) -> str | None:
    if not value:
        return None
    normalized = re.sub(r"\D", "", value) or value.strip().lower()
    return hashlib.sha256(f"dlv-ndr-pii:{normalized}".encode("utf-8")).hexdigest()


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 4:
        return "****"
    return f"{'*' * max(len(digits) - 4, 4)}{digits[-4:]}"


def mask_address(line1: str | None, city: str | None = None, pincode: str | None = None) -> str:
    parts: list[str] = []
    if line1:
        parts.append("[REDACTED_ADDRESS]")
    if city:
        parts.append(city)
    if pincode:
        digits = re.sub(r"\D", "", pincode)
        if len(digits) == 6:
            parts.append(f"{digits[:3]}***")
        else:
            parts.append("***")
    return ", ".join(parts) if parts else "[REDACTED]"


def scrub_secrets_and_phones(text: str) -> str:
    scrubbed = BEARER_RE.sub(r"\1[REDACTED_TOKEN]", text)
    scrubbed = TMS_KEY_RE.sub("[REDACTED_TMS_KEY]", scrubbed)
    scrubbed = PROVIDER_KEY_RE.sub("[REDACTED_API_KEY]", scrubbed)
    scrubbed = PHONE_RE.sub(lambda m: f"******{m.group(1)[-4:]}", scrubbed)
    scrubbed = EMAIL_RE.sub("[REDACTED_EMAIL]", scrubbed)
    return scrubbed


def scrub_for_logs(text: str) -> str:
    """Scrub secrets, phones, emails, and payment links from logs and error payloads."""
    scrubbed = scrub_secrets_and_phones(text)
    scrubbed = PAYMENT_URL_RE.sub("[REDACTED_PAYMENT_URL]", scrubbed)
    return scrubbed


def mask_text_for_llm(text: str) -> str:
    """Mask phone numbers, tokens, emails and street/flat numbers before sending text to an LLM."""
    scrubbed = scrub_secrets_and_phones(text)
    # Keep structural cues (keywords, pincode digits, landmarks) while redacting street/house numbers
    scrubbed = re.sub(
        r"(?i)\b((?:flat|house|plot|door|h\.?no\.?)\s*(?:(?:no\.?|number)\s*)?[#:\-]?\s*)[A-Za-z0-9/\-]+",
        r"\1[NUM]",
        scrubbed,
    )
    return scrubbed


def redact_for_storage_log(text: str) -> str:
    """Produce a safe summary string suitable for structured logs."""
    scrubbed = scrub_for_logs(text)
    scrubbed = ADDRESS_DETAIL_RE.sub("[REDACTED_ADDRESS]", scrubbed)
    return scrubbed[:120]


def contains_forbidden_promise(text: str) -> bool:
    """Detect whether an outbound agent message promises refunds, discounts or free delivery."""
    if not text:
        return False
    for sentence in re.split(r"(?<=[.!?।])\s+", text):
        if any(cue.search(sentence) for cue in NEGATIVE_POLICY_CUES):
            continue
        if any(pat.search(sentence) for pat in FORBIDDEN_PROMISE_PATTERNS):
            return True
    return False
