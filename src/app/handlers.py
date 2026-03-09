from __future__ import annotations

from typing import Any


async def email_report(payload: dict[str, Any], attempt: int) -> dict[str, Any]:
    recipient = str(payload.get("recipient", "")).strip()
    report_name = str(payload.get("report_name", "")).strip()
    if not recipient or not report_name:
        raise ValueError("email_report requires recipient and report_name")
    return {
        "delivery": "queued",
        "recipient": recipient,
        "report_name": report_name,
        "attempt": attempt,
    }


async def webhook_fanout(payload: dict[str, Any], attempt: int) -> dict[str, Any]:
    target = str(payload.get("target_url", "")).strip()
    fail_until_attempt = int(payload.get("fail_until_attempt", 0))
    if not target:
        raise ValueError("webhook_fanout requires target_url")
    if attempt <= fail_until_attempt:
        raise RuntimeError(f"simulated webhook failure on attempt {attempt}")
    return {
        "delivery": "sent",
        "target_url": target,
        "attempt": attempt,
    }


HANDLERS = {
    "email_report": email_report,
    "webhook_fanout": webhook_fanout,
}
