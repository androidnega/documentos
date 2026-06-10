# authentication/utils.py
"""
SMS helpers for the Arkesel V2 gateway.

What this module does:
    * `generate_otp()` — return a 6-digit numeric code.
    * `normalize_phone()` — coerce a Ghanaian phone number into E.164
      digits-only (e.g. 0244123456 -> 233244123456) so the gateway accepts it.
    * `send_otp()`     — build & deliver the OTP message. Returns a dict
      `{"status": "success" | "error", "message": "..."}`. Does NOT create
      OtpCode rows — the calling view owns OTP persistence so we don't end up
      with duplicate records.
    * `send_custom_sms()` — fire-and-forget transactional SMS sender used by
      the rest of the app (notifications, broadcasts, etc.).
"""
import random
import requests

from django.conf import settings


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
ARKESEL_ENDPOINT = "https://sms.arkesel.com/api/v2/sms/send"
OTP_TIMEOUT_SECONDS = 10
BROADCAST_TIMEOUT_SECONDS = 15
MAX_SMS_BODY = 160


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def generate_otp() -> str:
    """Return a 6-digit numeric OTP as a string."""
    return f"{random.randint(100000, 999999)}"


def normalize_phone(phone) -> str:
    """
    Convert any reasonable Ghanaian phone number representation into the
    digits-only E.164 form Arkesel expects (no '+' prefix).

    Accepted inputs              -> Result
        '0244123456'             -> '233244123456'
        '244123456'              -> '233244123456'
        '+233244123456'          -> '233244123456'
        '233244123456'           -> '233244123456'
        '00233244123456'         -> '233244123456'
        '  0244 123 456  '       -> '233244123456'

    Non-Ghanaian / unrecognized numbers are returned cleaned-up (digits only)
    without a country-code rewrite, so international numbers still work as long
    as they're entered with a country code.
    """
    if phone is None:
        return ""
    cleaned = "".join(ch for ch in str(phone) if ch.isdigit())
    if not cleaned:
        return ""
    # Trim international dialing prefix "00"
    if cleaned.startswith("00"):
        cleaned = cleaned[2:]
    # 0XXXXXXXXX (10 digits, local Ghana) -> 233XXXXXXXXX
    if cleaned.startswith("0") and len(cleaned) == 10:
        return "233" + cleaned[1:]
    # XXXXXXXXX (9 digits, no leading zero) -> 233XXXXXXXXX
    if len(cleaned) == 9 and not cleaned.startswith("233"):
        return "233" + cleaned
    return cleaned


def _post_sms(payload: dict, timeout: int) -> dict:
    """
    Low-level POST to Arkesel. Returns a normalized dict:
        {"status": "success"|"error", "message": "...", "raw": <response json or None>}
    """
    headers = {"api-key": settings.ARKESEL_API_KEY}
    try:
        response = requests.post(
            ARKESEL_ENDPOINT, json=payload, headers=headers, timeout=timeout
        )
    except requests.exceptions.Timeout:
        return {"status": "error", "message": "SMS gateway timeout", "raw": None}
    except requests.exceptions.ConnectionError:
        return {"status": "error", "message": "Cannot reach SMS gateway", "raw": None}
    except Exception as exc:  # noqa: BLE001 — we always want to fail-soft on SMS
        return {"status": "error", "message": f"SMS error: {exc}", "raw": None}

    # Try to decode JSON; fall back to text snippet.
    try:
        body = response.json()
    except ValueError:
        body = {"message": (response.text or "")[:200]}

    # Arkesel returns {"status": "success"|"error", "message": "...", "data": ...}
    api_status = (body.get("status") or "").lower() if isinstance(body, dict) else ""
    if response.status_code == 200 and api_status == "success":
        return {"status": "success", "message": body.get("message", "Sent"), "raw": body}

    return {
        "status": "error",
        "message": body.get("message") if isinstance(body, dict) else f"HTTP {response.status_code}",
        "raw": body,
    }


# ---------------------------------------------------------------------------
# Public senders
# ---------------------------------------------------------------------------
def send_otp(phone, otp) -> dict:
    """
    Send an OTP SMS via Arkesel. OTP persistence is the caller's responsibility.

    Returns:
        {"status": "success"|"error", "message": "..."}
    """
    target = normalize_phone(phone)
    if not target:
        return {"status": "error", "message": "Invalid phone number"}

    expiry_minutes = max(1, int(getattr(settings, "OTP_EXPIRY_SECONDS", 1800) // 60))
    message = (
        f"Your DocuMento verification code is {otp}. "
        f"It is valid for {expiry_minutes} minutes. Do not share this code."
    )
    payload = {
        "sender": settings.ARKESEL_SENDER_ID,
        "message": message[:MAX_SMS_BODY],
        "recipients": [target],
    }

    print(f"[OTP] -> {target} (orig: {phone})")
    result = _post_sms(payload, OTP_TIMEOUT_SECONDS)
    print(f"[OTP] result={result['status']} msg={result['message']}")
    return result


def send_custom_sms(phone, message) -> dict:
    """
    Generic transactional SMS sender. Used for notifications, broadcasts, etc.
    Silent on failure — callers should look at the returned dict.
    """
    if not phone or not message:
        return {"status": "error", "message": "Missing phone or message"}

    target = normalize_phone(phone)
    if not target:
        return {"status": "error", "message": "Invalid phone number"}

    payload = {
        "sender": settings.ARKESEL_SENDER_ID,
        "message": str(message)[:MAX_SMS_BODY],
        "recipients": [target],
    }

    print(f"[SMS] -> {target}: {str(message)[:60]}")
    result = _post_sms(payload, BROADCAST_TIMEOUT_SECONDS)
    print(f"[SMS] result={result['status']} msg={result['message']}")
    return result
