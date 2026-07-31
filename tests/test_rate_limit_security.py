from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.services import rate_limit_security  # noqa: E402


def test_token_bucket_exercise_checks_burst_capacity_and_refill(monkeypatch: Any) -> None:
    capacity = 5

    async def fake_send(
        _client: Any,
        _base_url: str,
        _endpoint: str,
        request_no: int,
        phase: str,
        _payload: dict[str, Any],
    ) -> dict[str, Any]:
        limited = phase == "burst" and request_no == capacity + 1
        return {
            "request_no": request_no,
            "phase": phase,
            "timestamp": "2026-07-24T00:00:00.000",
            "http_status": 429 if limited else 400,
            "business_code": "RATE_LIMIT_EXCEEDED" if limited else 10001,
            "limited": limited,
            "account_locked": False,
            "retry_after": "12" if limited else None,
            "rate_limit_limit": None,
            "rate_limit_remaining": None,
            "rate_limit_reset": None,
            "duration_ms": 1,
            "message": "Too many requests" if limited else "invalid request",
        }

    async def no_wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr(rate_limit_security, "_send_attempt", fake_send)
    monkeypatch.setattr(rate_limit_security.asyncio, "sleep", no_wait)

    result = asyncio.run(
        rate_limit_security._exercise_bucket(
            object(),
            "https://test.example.com",
            {"capacity": capacity, "refill_seconds": 12, "endpoint": "/api/auth/login"},
            lambda index: {"request": index},
        )
    )

    assert result["status"] == "PASS"
    assert result["burst_pass"] is True
    assert result["burst_allowed_count"] == capacity
    assert result["burst_limited_count"] == 1
    assert result["limited_request_numbers"] == [capacity + 1]
    assert result["refill_pass"] is True
    assert len(result["attempts"]) == capacity + 2


def test_scenarios_match_required_token_bucket_rules() -> None:
    assert rate_limit_security.SCENARIOS["login_ip"]["capacity"] == 30
    assert rate_limit_security.SCENARIOS["login_ip"]["refill_seconds"] == 2
    assert rate_limit_security.SCENARIOS["login_email"]["capacity"] == 5
    assert rate_limit_security.SCENARIOS["login_email"]["refill_seconds"] == 12
    assert rate_limit_security.SCENARIOS["mfa_ip"]["capacity"] == 30
    assert rate_limit_security.SCENARIOS["mfa_ticket"]["capacity"] == 5
