from __future__ import annotations

import asyncio
import secrets
from datetime import datetime
from time import perf_counter
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import settings


SCENARIOS: dict[str, dict[str, Any]] = {
    "login_ip": {
        "name": "登录接口 · IP Token Bucket",
        "endpoint": "/api/auth/login",
        "dimension": "IP",
        "capacity": 30,
        "refill_seconds": 2,
    },
    "login_email": {
        "name": "登录接口 · Email Token Bucket",
        "endpoint": "/api/auth/login",
        "dimension": "Email",
        "capacity": 5,
        "refill_seconds": 12,
    },
    "mfa_ip": {
        "name": "MFA 验证接口 · IP Token Bucket",
        "endpoint": "/api/auth/mfa/verify",
        "dimension": "IP",
        "capacity": 30,
        "refill_seconds": 2,
    },
    "mfa_ticket": {
        "name": "MFA 验证接口 · Ticket Token Bucket",
        "endpoint": "/api/auth/mfa/verify",
        "dimension": "MFA Ticket",
        "capacity": 5,
        "refill_seconds": 12,
    },
}
_RUN_LOCK = asyncio.Lock()


async def run_rate_limit_security_test(scenario: str) -> dict[str, Any]:
    if _RUN_LOCK.locked():
        raise ValueError("已有一个限流安全测试正在执行，请等待完成后再运行其他场景")
    async with _RUN_LOCK:
        return await _run_rate_limit_security_test_unlocked(scenario)


async def _run_rate_limit_security_test_unlocked(scenario: str) -> dict[str, Any]:
    if scenario not in SCENARIOS:
        raise ValueError(f"不支持的限流场景：{scenario}")
    if not settings.safurisk_test_base_url:
        raise ValueError("未配置 Safurisk test 地址")
    config = SCENARIOS[scenario]
    started_at = datetime.now().isoformat(timespec="seconds")
    started = perf_counter()
    run_id = datetime.now().strftime("rate_limit_%Y%m%d_%H%M%S_%f")
    base_url = str(settings.safurisk_test_base_url).rstrip("/")
    hostname = str(urlparse(base_url).hostname or "").lower()
    if "test" not in hostname:
        raise ValueError(f"安全保护：限流测试只允许测试环境域名，当前目标为 {hostname or 'unknown'}")

    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
        if scenario == "login_ip":
            result = await _run_login_ip(client, base_url, config, run_id)
        elif scenario == "login_email":
            result = await _run_login_email(client, base_url, config, run_id)
        elif scenario == "mfa_ip":
            result = await _run_mfa_ip(client, base_url, config, run_id)
        else:
            result = await _run_mfa_ticket(client, base_url, config, run_id)

    return {
        "module": "api-rate-limit-security",
        "run_id": run_id,
        "scenario": scenario,
        "scenario_name": config["name"],
        "endpoint": config["endpoint"],
        "dimension": config["dimension"],
        "capacity": config["capacity"],
        "refill_seconds": config["refill_seconds"],
        "started_at": started_at,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "duration_ms": round((perf_counter() - started) * 1000),
        **result,
    }


async def _run_login_ip(client: httpx.AsyncClient, base_url: str, config: dict[str, Any], run_id: str) -> dict[str, Any]:
    marker = secrets.token_hex(5)

    def payload(index: int) -> dict[str, str]:
        return {
            "email": f"rate-limit-{marker}-{index}@invalid.test",
            "password": f"invalid-{run_id}",
        }

    return await _exercise_bucket(client, base_url, config, payload)


async def _run_login_email(client: httpx.AsyncClient, base_url: str, config: dict[str, Any], run_id: str) -> dict[str, Any]:
    email = f"rate-limit-{secrets.token_hex(6)}@invalid.test"

    def payload(_index: int) -> dict[str, str]:
        return {"email": email, "password": f"invalid-{run_id}"}

    return await _exercise_bucket(client, base_url, config, payload)


async def _run_mfa_ip(client: httpx.AsyncClient, base_url: str, config: dict[str, Any], _run_id: str) -> dict[str, Any]:
    def payload(index: int) -> dict[str, str]:
        return {
            "mfaTicket": f"invalid-ticket-{secrets.token_hex(10)}-{index}",
            "method": "totp",
            "code": "000000",
        }

    return await _exercise_bucket(client, base_url, config, payload)


async def _run_mfa_ticket(client: httpx.AsyncClient, base_url: str, config: dict[str, Any], run_id: str) -> dict[str, Any]:
    # A real Ticket plus repeated wrong OTPs triggers the separate account-lock
    # policy before the 5-token Ticket bucket can be observed. Use one stable,
    # syntactically plausible invalid Ticket to isolate the limiter key without
    # consuming a real user's failed MFA attempts.
    ticket = f"invalid-rate-limit-ticket-{secrets.token_hex(18)}"
    invalid_code = "000000"

    def payload(_index: int) -> dict[str, str]:
        return {"mfaTicket": ticket, "method": "totp", "code": invalid_code}

    result = await _exercise_bucket(client, base_url, config, payload)
    result["setup"] = {
        "status": "SAFE_SYNTHETIC_TICKET",
        "business_code": None,
        "message": "使用同一个随机无效 Ticket，避免锁定真实测试账号",
        "ticket_fingerprint": f"***{ticket[-6:]}" if len(ticket) >= 6 else "***",
        "run_marker": run_id[-8:],
    }
    return result


async def _exercise_bucket(
    client: httpx.AsyncClient,
    base_url: str,
    config: dict[str, Any],
    payload_factory: Any,
) -> dict[str, Any]:
    capacity = int(config["capacity"])
    endpoint = str(config["endpoint"])
    # Send one more request than the initial bucket capacity concurrently. A
    # sequential loop can accidentally receive refill tokens while it is still
    # producing the "burst", which would test a different property.
    attempts = list(
        await asyncio.gather(
            *[
                _send_attempt(client, base_url, endpoint, index, "burst", payload_factory(index))
                for index in range(1, capacity + 2)
            ]
        )
    )

    limited_attempts = [item for item in attempts if item["limited"]]
    first_limited = min(limited_attempts, key=lambda item: int(item["request_no"]), default=None)
    allowed_count = sum(1 for item in attempts if not item["limited"])
    burst_pass = allowed_count == capacity and len(limited_attempts) == 1

    wait_seconds = int(config["refill_seconds"]) + 1
    await asyncio.sleep(wait_seconds)
    refill_attempt = await _send_attempt(
        client,
        base_url,
        endpoint,
        capacity + 2,
        "refill",
        payload_factory(capacity + 2),
    )
    attempts.append(refill_attempt)
    refill_pass = not refill_attempt["limited"]

    return {
        "status": "PASS" if burst_pass and refill_pass else "FAIL",
        "burst_pass": burst_pass,
        "refill_pass": refill_pass,
        "first_limited_request": first_limited["request_no"] if first_limited else None,
        "limited_request_numbers": [item["request_no"] for item in limited_attempts],
        "burst_allowed_count": allowed_count,
        "burst_limited_count": len(limited_attempts),
        "waited_refill_seconds": wait_seconds,
        "attempts": attempts,
        "summary": (
            f"{capacity + 1} 个瞬时并发请求中允许 {capacity} 个、限流 1 个；"
            f"等待 {wait_seconds} 秒后补充请求恢复"
            if burst_pass and refill_pass
            else "Token Bucket 行为与配置不一致，请检查首次 429 位置和补充请求结果"
        ),
    }


async def _send_attempt(
    client: httpx.AsyncClient,
    base_url: str,
    endpoint: str,
    request_no: int,
    phase: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    started = perf_counter()
    response = await client.post(f"{base_url}{endpoint}", json=payload, headers=_headers(base_url))
    data = _json_object(response)
    business_code = data.get("code")
    safe_message = _safe_message(data)
    limited = response.status_code == 429 or str(business_code).upper() in {
        "429",
        "30019",
        "RATE_LIMIT_EXCEEDED",
        "TOO_MANY_REQUESTS",
    } or "too many requests" in safe_message.lower() or "rate limit" in safe_message.lower()
    account_locked = str(business_code) == "10010" or "account is locked" in safe_message.lower()
    return {
        "request_no": request_no,
        "phase": phase,
        "timestamp": datetime.now().isoformat(timespec="milliseconds"),
        "http_status": response.status_code,
        "business_code": business_code,
        "limited": limited,
        "account_locked": account_locked,
        "retry_after": response.headers.get("retry-after"),
        "rate_limit_limit": response.headers.get("x-ratelimit-limit"),
        "rate_limit_remaining": response.headers.get("x-ratelimit-remaining"),
        "rate_limit_reset": response.headers.get("x-ratelimit-reset"),
        "duration_ms": round((perf_counter() - started) * 1000),
        "message": safe_message,
    }


def _headers(base_url: str) -> dict[str, str]:
    return {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json",
        "origin": base_url,
        "referer": f"{base_url}/login",
        "user-agent": "Risk-Data-Tests/RateLimit-Security",
    }


def _json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        value = response.json()
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _safe_message(data: dict[str, Any]) -> str:
    value = data.get("message") or data.get("error") or data.get("detail") or ""
    return str(value)[:240]
