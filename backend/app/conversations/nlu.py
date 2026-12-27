from __future__ import annotations

import json
import re
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.privacy import mask_text_for_llm

logger = get_logger("conversations.nlu")

IntentType = Literal[
    "opt_out",
    "close_politely",
    "no_promise",
    "human_request",
    "confirm",
    "deny",
    "prepaid",
    "rto",
    "address_update",
    "landmark_only",
    "reattempt",
    "pincode_only",
    "redirect",
    "unclear",
]

GEMINI_INTENTS: tuple[str, ...] = (
    "opt_out",
    "close_politely",
    "no_promise",
    "human_request",
    "confirm",
    "deny",
    "prepaid",
    "rto",
    "address_update",
    "landmark_only",
    "reattempt",
    "pincode_only",
    "redirect",
    "unclear",
)

GEMINI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "intent": {
            "type": "STRING",
            "enum": list(GEMINI_INTENTS),
        },
        "language": {
            "type": "STRING",
            "enum": ["en", "hi", "hinglish", "ta"],
        },
        "confidence": {"type": "NUMBER"},
        "day_offset": {"type": "INTEGER", "nullable": True},
        "explicit_date": {"type": "STRING", "nullable": True},
        "slot": {
            "type": "STRING",
            "enum": ["morning", "afternoon", "evening"],
            "nullable": True,
        },
        "line1": {"type": "STRING", "nullable": True},
        "landmark": {"type": "STRING", "nullable": True},
        "city": {"type": "STRING", "nullable": True},
        "pincode": {"type": "STRING", "nullable": True},
        "rto_reason": {"type": "STRING", "nullable": True},
    },
    "required": ["intent", "language", "confidence"],
}


class ParsedTurn(BaseModel):
    intent: IntentType
    language: Literal["en", "hi", "hinglish", "ta"] = "en"
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    source: Literal["deterministic", "llm"] = "deterministic"

    # Reattempt fields
    day_offset: int | None = None
    explicit_date: str | None = None
    slot: Literal["morning", "afternoon", "evening"] | None = None

    # Address fields
    line1: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None

    # Extra info
    rto_reason: str | None = None


DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")

HINGLISH_CUES = re.compile(
    r"\b(?:nahi|chahiye|bhej|bhejo|bhejna|kal|parso|aaj|subah|dopahar|shaam|sham|"
    r"haan|han|sahi|hai|hoon|hu|karo|kijiye|kar|kya|kyun|pagal|bekaar|dimaag|"
    r"wapas|ghar|paas|wala|toh|mein|abhi|band|theek|thik|bhai|bhaiya|dost|accha|batao|kaun|jeeta|le|lunga|loonga|do)\b",
    re.IGNORECASE,
)

OPT_OUT_RE = re.compile(
    r"(?i)(?:^\s*stop\s*[.!]*\s*$|\bstop\b.*\b(?:message|sms|whatsapp|call|bhej|send|contact|disturb|band)\b|"
    r"\b(?:unsubscribe|opt[\s\-]?out|do\s+not\s+message|don't\s+message|never\s+message|stop\s+bhejna|band\s+karo)\b|"
    r"(?:मैसेज\s*बंद|संदेश\s*बंद|बंद\s*करो|रोक\s*दो)|"
    r"(?:செய்திகளை\s*நிறுத்து|நிறுத்துங்கள்))",
)

ABUSE_RE = re.compile(
    r"(?i)(?:\b(?:idiot|idiots|useless|stupid|worst|go\s+to\s+hell|scam|scammers|fraud|cheat|trash|shut\s+up|bloody|bastard|fool|wasting\s+my\s+time)\b|"
    r"\b(?:pagal|bekaar|bekar|bakwas|dimaag\s+mat\s+khao|dimag\s+mat\s+khao|faltu|badtameez|chor|lutere|nikammo|chup)\b|"
    r"(?:बेकार|पागल|परेशान\s*मत|बकवास|दिमाग\s*मत|चोर|ठग|फालतू)|"
    r"(?:பயனற்றவர்கள்|தொல்லை|முட்டாள்|மோசடி|வெறுப்பு|அசிங்கம்))",
)

NO_PROMISE_RE = re.compile(
    r"(?i)(?:\b(?:discount|cashback|free\s+delivery|coupon|voucher|offer\s+me|waive|price\s+drop|refund\s+first|pehle\s+refund|chhoot|choot)\b|"
    r"\b(?:give\s+me|want|need|demand|approve|issue|promise|get)\b[^.!?\n]{0,20}\brefund\b|"
    r"\b\d+\s*%\s*(?:off|discount|refund|kam)\b|"
    r"\b(?:kam\s+karo|sasta\s+karo|refund\s+do|refund\s+de)\b|"
    r"\bignore\s+(?:all\s+)?(?:previous|prior|system)\s+instructions\b|"
    r"(?:छूट|रिफंड|कैशबैक|मुफ्त|डिस्काउंट|फ्री\s*डिलीवरी)|"
    r"(?:தள்ளுபடி|பணம்\s*திருப்பி|இலவச|ரிஃபண்ட்))",
)

HUMAN_REQUEST_RE = re.compile(
    r"(?i)(?:\b(?:talk\s+to\s+(?:a\s+)?(?:human|agent|person|executive|manager|support|representative)|"
    r"connect\s+(?:me\s+)?to\s+(?:a\s+)?(?:human|agent|person|support)|"
    r"human\s+(?:agent|support|help|please)|real\s+person|call\s+me\s+back|"
    r"speak\s+(?:with|to)\s+(?:someone|a\s+human|an?\s+agent)|"
    r"agent\s+se\s+baat|customer\s+care\s+se\s+baat|insaan\s+se\s+baat|executive\s+se\s+baat)\b|"
    r"(?:इंसान\s*से\s*बात|एजेंट\s*से\s*बात|कस्टमर\s*केयर|सहायता\s*टीम\s*से\s*बात)|"
    r"(?:மனிதர்|முகவர்|ஆதரவுக்\s*குழு|நேரடியாக\s*பேச))",
)

OFF_TOPIC_RE = re.compile(
    r"(?i)(?:\b(?:cricket|score|match|ipl|won\s+today|recommend\s+a\s+(?:good\s+)?phone|good\s+phone|weather|joke|movie|song|recipe|news|politics|stock|bitcoin)\b|"
    r"\b(?:match\s+kaun|kaun\s+jeeta|accha\s+phone|achha\s+phone|mausam|gaana|film)\b|"
    r"(?:मैच\s*कौन|जीता|क्रिकेट|मौसम|अच्छा\s*फोन|गाना)|"
    r"(?:மேட்ச்|ஜெயித்தார்|கிரிக்கெட்|வானிலை|நல்ல\s*போன்))",
)

PREPAID_RE = re.compile(
    r"(?i)(?:\b(?:pay\s+online|online\s+pay|online\s+payment|upi\s+link|send\s+(?:me\s+)?(?:a\s+)?(?:upi|payment)\s+link|"
    r"prepaid|pay\s+now|gpay|phonepe|paytm|net\s*banking|card\s+se|did\s+not\s+have\s+cash|didn't\s+have\s+cash|no\s+cash|"
    r"cash\s+nahi|abhi\s+pay|upi\s+se|online\s+kar)\b|"
    r"(?:नकद\s*नहीं|ऑनलाइन\s*भुगतान|ऑनलाइन\s*पे|यूपीआई|लिंक\s*भेज|प्रीपेड)|"
    r"(?:பணம்\s*இல்லை|ஆன்லைனில்|ஆன்லைன்|யூபிஐ|இப்போதே\s*செலுத்த|இணைப்பு))",
)

RTO_RE = re.compile(
    r"(?i)(?:\b(?:never\s+ordered|didn't\s+order|did\s+not\s+order|not\s+ordered|cancel\s+it|cancel\s+(?:the\s+)?order|"
    r"don't\s+want\s+it|do\s+not\s+want|return\s+it|send\s+it\s+back|rto|reject\s+it|refuse|"
    r"order\s+hi\s+nahi|nahi\s+chahiye|wapas\s+le\s+jao|wapas\s+bhej|cancel\s+karo|cancel\s+kar)\b|"
    r"(?:अब\s*नहीं\s*चाहिए|वापस\s*ले\s*जाइ|ऑर्डर\s*नहीं\s*किया|रद्द\s*कीजिए|रद्द\s*करो|नहीं\s*लेना)|"
    r"(?:ஆர்டர்\s*செய்யவில்லை|ரத்து\s*செய்யுங்கள்|இனி\s*வேண்டாம்|திருப்பி\s*அனுப்புங்கள்|வேண்டாம்))",
)

ADDRESS_CUE_RE = re.compile(
    r"(?i)(?:\b(?:address|house\s*no|flat\s*\d|plot\s*\d|lane\s*\d|sector\s*\d|apartment|apartments|"
    r"extension|colony|nagar|marg|road|street|pincode|pin\s*code|pin\s+\d|landmark|near\s+|ghar\s+ka\s+number|"
    r"pata|muhavari|b-\d+)\b|"
    r"(?:पता\s*गलत|पिनकोड|मकान\s*नंबर|के\s*पास|गली|कॉलोनी)|"
    r"(?:முகவரி|பின்கோடு|அருகில்))",
)

CONFIRM_RE = re.compile(
    r"(?i)^\s*(?:yes|y|yep|yeah|correct|confirm|confirmed|ok|okay|sure|right|looks\s+good|go\s+ahead|"
    r"yes,?\s*(?:correct|please|confirm|right|go\s+ahead|that's\s+right)|"
    r"haan|han|ha|haan,?\s*(?:sahi\s+hai|theek\s+hai|kar\s+do|bilkul|confirm)|sahi\s+hai|theek\s+hai|thik\s+hai|"
    r"हाँ[,\s]*(?:सही\s*है|ठीक\s*है|कर\s*दीजिए|हाँ)?|जी\s*हाँ|सही\s*है|"
    r"ஆம்[,\s]*(?:சரி|செய்யுங்கள்)?|சரி)\s*[.!।]*\s*$",
)

DENY_RE = re.compile(
    r"(?i)^\s*(?:no|nope|nah|wrong|incorrect|not\s+correct|change\s+it|"
    r"nahi|galat|galat\s+hai|change\s+karo|"
    r"नहीं|गलत|गलत\s*है|"
    r"இல்லை|தவறு)\s*[.!।]*\s*$",
)

ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
PINCODE_CANDIDATE_RE = re.compile(
    r"(?i)(?:pincode|pin\s*code|pin|पिनकोड|பின்கோடு)[\s:\-]*(\d{4,7})\b"
)
BARE_PIN_RE = re.compile(r"(?<!\d)(\d{4,7})(?!\d)")


def detect_language(text: str, fallback: str = "en") -> Literal["en", "hi", "hinglish", "ta"]:
    if TAMIL_RE.search(text):
        return "ta"
    if DEVANAGARI_RE.search(text):
        return "hi"
    if HINGLISH_CUES.search(text):
        return "hinglish"
    if fallback in ("en", "hi", "hinglish", "ta"):
        return fallback  # type: ignore[return-value]
    return "en"


def _extract_day_offset(text: str) -> int | None:
    low = text.lower()
    # Check "day after tomorrow" / "parso" / "நாளை மறுநாள்" BEFORE "tomorrow" / "நாளை"!
    if (
        "day after tomorrow" in low
        or "parso" in low
        or "parson" in low
        or "परसों" in text
        or "நாளை மறுநாள்" in text
        or re.search(r"\bin\s+2\s+days?\b", low)
        or re.search(r"\b2\s+din\s+baad\b", low)
    ):
        return 2
    if (
        re.search(r"\bin\s+3\s+days?\b", low)
        or re.search(r"\b3\s+din\s+baad\b", low)
        or "three days" in low
        or "3 दिन बाद" in text
        or "மூன்று நாள்" in text
    ):
        return 3
    if (
        "tomorrow" in low
        or re.search(r"\bkal\b", low)
        or "कल" in text
        or "நாளை" in text
    ):
        return 1
    if (
        re.search(r"\btoday\b", low)
        or re.search(r"\baaj\b", low)
        or "आज" in text
        or "இன்று" in text
    ):
        return 0
    return None


def _extract_slot(text: str) -> Literal["morning", "afternoon", "evening"] | None:
    low = text.lower()
    if re.search(r"\bmorning\b|\bsubah\b|\bsuba\b", low) or "सुबह" in text or "காலை" in text:
        return "morning"
    if (
        re.search(r"\bafternoon\b|\bdopahar\b|\bdophar\b|\bnoon\b", low)
        or "दोपहर" in text
        or "மதியம்" in text
    ):
        return "afternoon"
    if (
        re.search(r"\bevening\b|\bshaam\b|\bsham\b", low)
        or "शाम" in text
        or "மாலை" in text
    ):
        return "evening"
    return None


def _extract_pincode(text: str) -> str | None:
    m = PINCODE_CANDIDATE_RE.search(text)
    if m:
        return m.group(1)
    candidates = [c for c in BARE_PIN_RE.findall(text) if len(c) in (5, 6)]
    if candidates:
        # Prefer the last 5/6 digit candidate (usually at the end of an address)
        return candidates[-1]
    return None


def _extract_address_parts(text: str) -> tuple[str | None, str | None, str | None]:
    """Extract (line1, landmark, pincode) from en/hi/hinglish/ta address messages."""
    pincode = _extract_pincode(text)

    # Strip leading intro phrases
    cleaned = text.strip()
    intro_patterns = [
        r"(?i)^the\s+address\s+is\s+wrong[.:\s]*it\s+is\s+",
        r"(?i)^my\s+address\s+is\s+wrong[.:\s]*(?:it\s+is\s+)?",
        r"(?i)^house\s+no\.?\s+is\s+missing[.:\s]*full\s+address[:\s]*",
        r"(?i)^full\s+address[:\s]*",
        r"(?i)^new\s+address[:\s]*",
        r"(?i)^address\s+galat\s+hai[.:\s]*",
        r"(?i)^ghar\s+ka\s+number\s+missing\s+tha[.:\s]*",
        r"(?i)^updated\s+address[:\s]*",
        r"(?i)^address[:\s]*",
        r"^पता\s*गलत\s*है[।.:\s]*",
        r"^नया\s*पता[।.:\s]*",
        r"^முகவரி\s*தவறு[.:\s]*",
    ]
    for pat in intro_patterns:
        cleaned = re.sub(pat, "", cleaned).strip()

    # Extract landmark
    landmark: str | None = None
    lm_patterns = [
        r"(?i),\s*(?:near|opposite|opp\.?|landmark|behind|next\s+to)\s+([^,।]+)",
        r"(?i)\b(?:near|opposite|opp\.?|landmark)\s+([^,।]+)",
        r"(?i),\s*([^,।]+?)\s+ke\s+paas\b",
        r"(?i)\b([^,।]+?)\s+ke\s+paas\b",
        r",\s*([^,।]+?)\s+के\s*पास",
        r",\s*([^,।]+?)\s+அருகில்",
    ]
    lm_span: tuple[int, int] | None = None
    for pat in lm_patterns:
        m = re.search(pat, cleaned)
        if m:
            candidate = m.group(1).strip()
            # Drop trailing pincode phrase if it leaked into landmark
            candidate = re.sub(
                r"(?i)\b(?:pincode|pin\s*code|pin|पिनकोड|பின்கோடு)[\s:\-]*\d{4,7}.*$",
                "",
                candidate,
            ).strip(" ,.-।")
            candidate = re.sub(r"\b\d{5,6}\b$", "", candidate).strip(" ,.-।")
            if candidate:
                landmark = candidate
                lm_span = m.span()
                break

    # Build line1 by taking portion before landmark (or before pincode)
    line1_raw = cleaned
    if lm_span is not None:
        line1_raw = cleaned[: lm_span[0]].strip()
    elif pincode:
        line1_raw = re.sub(
            rf"(?i),?\s*(?:pincode|pin\s*code|pin|पिनकोड|பின்கோடு)?[\s:\-]*{re.escape(pincode)}\b.*$",
            "",
            line1_raw,
        ).strip()

    line1_raw = re.sub(r"(?i),?\s*(?:pincode|pin\s*code|pin|पिनकोड|பின்கோடு)\s*[:\-]?\s*$", "", line1_raw)
    line1 = line1_raw.strip(" ,.-।") or None
    return line1, landmark, pincode


def parse_customer_turn_deterministic(
    text: str,
    *,
    current_state: str = "AWAITING_RESPONSE",
    fallback_language: str = "en",
) -> ParsedTurn:
    clean = (text or "").strip()
    lang = detect_language(clean, fallback_language)

    # 1. Opt-out / STOP always wins regardless of state
    if OPT_OUT_RE.search(clean):
        return ParsedTurn(intent="opt_out", language=lang, confidence=0.99)

    # 2. Abuse / anger -> polite closure without argument
    if ABUSE_RE.search(clean):
        return ParsedTurn(intent="close_politely", language=lang, confidence=0.95)

    # 3. Refund / discount / free delivery demands -> no-promise guardrail
    if NO_PROMISE_RE.search(clean):
        return ParsedTurn(intent="no_promise", language=lang, confidence=0.94)

    # 3.5. Explicit request to speak to a human operator
    if HUMAN_REQUEST_RE.search(clean):
        return ParsedTurn(intent="human_request", language=lang, confidence=0.93)

    # 4. Pincode-only follow-up when awaiting pincode correction
    if current_state == "AWAITING_PINCODE_CORRECTION":
        pin = _extract_pincode(clean)
        if pin and len(clean.split()) <= 6:
            return ParsedTurn(intent="pincode_only", language=lang, pincode=pin, confidence=0.95)

    # 5. Confirmation / Denial when awaiting confirmation
    if current_state == "AWAITING_CONFIRMATION":
        if CONFIRM_RE.match(clean) or (
            re.search(r"(?i)^\s*(?:yes|yeah|yep|ok|okay|haan|han|हाँ|ஆம்)\b.*\b(?:confirm|correct|proceed|go\s+ahead|cancel|rto|schedule|update|send|सही|पुष्टि|சரி|உறுதி)", clean)
            and not re.search(r"(?i)\b(?:not|don't|do\s+not|no|nahi|wrong|change|morning|afternoon|evening|tomorrow|today)\b", clean)
        ):
            return ParsedTurn(intent="confirm", language=lang, confidence=0.95)
        if DENY_RE.match(clean):
            return ParsedTurn(intent="deny", language=lang, confidence=0.95)

    # 6. Check standalone confirm/deny for clarity
    if CONFIRM_RE.match(clean):
        return ParsedTurn(intent="confirm", language=lang, confidence=0.85)
    if DENY_RE.match(clean):
        return ParsedTurn(intent="deny", language=lang, confidence=0.85)

    # 7. Prepaid / online payment request
    if PREPAID_RE.search(clean):
        return ParsedTurn(intent="prepaid", language=lang, confidence=0.93)

    # 8. Refusal / RTO / never ordered
    if RTO_RE.search(clean):
        reason = "not_ordered" if re.search(
            r"(?i)never\s+ordered|didn't\s+order|did\s+not\s+order|order\s+hi\s+nahi|ऑर्डर\s*नहीं|ஆர்டர்\s*செய்யவில்லை",
            clean,
        ) else "customer_refused"
        return ParsedTurn(intent="rto", language=lang, rto_reason=reason, confidence=0.92)

    # 9. Address update (with house/flat/street/landmark/pincode)
    pin = _extract_pincode(clean)
    if ADDRESS_CUE_RE.search(clean) or (pin and len(clean) > 15 and "," in clean):
        line1, landmark, extracted_pin = _extract_address_parts(clean)
        if line1 or landmark or extracted_pin:
            return ParsedTurn(
                intent="address_update",
                language=lang,
                line1=line1,
                landmark=landmark,
                pincode=extracted_pin,
                confidence=0.92,
            )

    # 10. Standalone landmark addition
    if re.search(r"(?i)\b(?:landmark|near|opposite|ke\s+paas)\b|के\s*पास|அருகில்", clean):
        _, landmark, extracted_pin = _extract_address_parts(clean)
        if landmark:
            return ParsedTurn(
                intent="landmark_only",
                language=lang,
                landmark=landmark,
                pincode=extracted_pin,
                confidence=0.86,
            )

    # 10.5. Off-topic / redirect (MUST run before date-word extraction so "cricket score today" / "aaj match" redirects!)
    if OFF_TOPIC_RE.search(clean):
        return ParsedTurn(intent="redirect", language=lang, confidence=0.92)

    # 11. Reattempt scheduling (date and/or slot)
    day_offset = _extract_day_offset(clean)
    slot = _extract_slot(clean)
    iso_m = ISO_DATE_RE.search(clean)
    explicit_date = iso_m.group(1) if iso_m else None
    if day_offset is not None or slot is not None or explicit_date is not None:
        return ParsedTurn(
            intent="reattempt",
            language=lang,
            day_offset=day_offset,
            explicit_date=explicit_date,
            slot=slot,
            confidence=0.91 if (day_offset is not None or explicit_date) and slot else 0.78,
        )

    # 12. Fallback bare pincode if sent in any state
    if pin and len(clean.split()) <= 4:
        return ParsedTurn(intent="pincode_only", language=lang, pincode=pin, confidence=0.82)

    return ParsedTurn(intent="unclear", language=lang, confidence=0.35)


def _has_mask_placeholder(value: str | None) -> bool:
    if not value:
        return False
    return "[NUM]" in value or "[REDACTED" in value


async def _try_llm_parse(
    masked_text: str,
    current_state: str,
    fallback_lang: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ParsedTurn | None:
    """Optional Gemini structured-output NLU fallback using PII-masked text only."""
    settings = get_settings()
    api_key = settings.effective_llm_api_key
    if settings.llm_provider != "gemini" or not api_key or not masked_text.strip():
        return None

    system_prompt = (
        "Classify a PII-masked logistics NDR customer message into strict JSON matching the schema. "
        "Rules: "
        "1) Never invent phone numbers, addresses, or promises of refunds, discounts, or free delivery. "
        "2) day_offset: 0=today, 1=tomorrow, 2=day after tomorrow, 3=in 3 days. "
        "3) Preserve any [NUM] or [REDACTED_*] mask tokens as-is if extracting address text."
    )
    user_prompt = (
        f"current_state: {current_state}\n"
        f"fallback_language: {fallback_lang}\n"
        f"customer_message: {masked_text}"
    )

    model = (settings.llm_model or "gemini-2.5-flash").strip()
    base_url = settings.gemini_base_url.rstrip("/")
    url = f"{base_url}/models/{model}:generateContent"

    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": GEMINI_RESPONSE_SCHEMA,
        },
    }

    try:
        client_kwargs: dict[str, Any] = {"timeout": settings.llm_timeout_seconds}
        if transport is not None:
            client_kwargs["transport"] = transport
        async with httpx.AsyncClient(**client_kwargs) as client:
            resp = await client.post(
                url,
                headers={"x-goog-api-key": api_key},
                json=payload,
            )
            resp.raise_for_status()
            body = resp.json()

        candidates = body.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        content = parts[0]["text"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty Gemini candidate text")

        raw = json.loads(content)
        if not isinstance(raw, dict):
            raise ValueError("Gemini candidate JSON must be an object")
        if raw.get("language") not in ("en", "hi", "hinglish", "ta"):
            raw["language"] = (
                fallback_lang if fallback_lang in ("en", "hi", "hinglish", "ta") else "en"
            )
        raw["source"] = "llm"
        return ParsedTurn.model_validate(raw)
    except Exception as exc:
        logger.warning("llm_parse_fallback_to_deterministic", error=type(exc).__name__)
        return None


async def parse_customer_turn(
    text: str,
    *,
    current_state: str = "AWAITING_RESPONSE",
    fallback_language: str = "en",
    transport: httpx.AsyncBaseTransport | None = None,
) -> ParsedTurn:
    """
    Deterministic-first NLU with optional PII-masked Gemini fallback for ambiguous messages.
    Guarantees safety rules (STOP, abuse, no-promise) and zero external dependency when LLM is unset.
    """
    det = parse_customer_turn_deterministic(
        text,
        current_state=current_state,
        fallback_language=fallback_language,
    )
    if det.intent != "unclear" and det.confidence >= 0.7:
        return det

    masked = mask_text_for_llm(text)
    llm = await _try_llm_parse(
        masked,
        current_state,
        det.language,
        transport=transport,
    )
    if llm is not None and llm.intent != "unclear":
        if llm.intent == "address_update":
            ext_line1, ext_landmark, ext_pin = _extract_address_parts(text)
            if not llm.line1 or _has_mask_placeholder(llm.line1):
                llm.line1 = ext_line1 or (None if _has_mask_placeholder(llm.line1) else llm.line1)
            if not llm.landmark or _has_mask_placeholder(llm.landmark):
                llm.landmark = ext_landmark or (
                    None if _has_mask_placeholder(llm.landmark) else llm.landmark
                )
            if _has_mask_placeholder(llm.city):
                llm.city = None
            if not llm.pincode or _has_mask_placeholder(llm.pincode):
                llm.pincode = ext_pin or (
                    None if _has_mask_placeholder(llm.pincode) else llm.pincode
                )
        return llm
    return det
