from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.services import monitor_runner  # noqa: E402
from app.services.target_resolver import (  # noqa: E402
    NO_TRADE_SYMBOL_PLACEHOLDER,
    NO_TRADE_SYMBOL_SKIP_REASON,
    _first_string_value,
    _normalize_target,
)


def test_overview_no_symbol_target_keeps_skip_placeholder() -> None:
    target = _normalize_target(
        {
            "target_id": f"time_decay_7700248_53_4_{NO_TRADE_SYMBOL_PLACEHOLDER}",
            "login": "7700248",
            "safurisk_mt": 53,
            "riskhub_server_id": 4,
            "symbol": NO_TRADE_SYMBOL_PLACEHOLDER,
            "skip_time_decay": True,
            "skip_reason": NO_TRADE_SYMBOL_SKIP_REASON,
            "dimensions": {"skip_reason": NO_TRADE_SYMBOL_SKIP_REASON},
        },
        defaults={"symbol": "GBPUSD"},
        source_id="safurisk_overview_net_lots_top_20",
        source_type="safurisk_overview_api",
        target_key=["login", "safurisk_mt", "riskhub_server_id", "symbol"],
    )

    assert target is not None
    assert target["symbol"] == NO_TRADE_SYMBOL_PLACEHOLDER
    assert target["skip_time_decay"] is True
    assert target["dimensions"]["skip_reason"] == NO_TRADE_SYMBOL_SKIP_REASON
    assert target["position"] == "close"


def test_text_null_symbol_falls_through_to_core_symbol() -> None:
    row = {"symbol": "null", "coreSym": "XAUUSD"}

    assert _first_string_value(row, ["symbol", "coreSym"]) == "XAUUSD"


def test_time_decay_skip_no_symbol_does_not_call_remote_apis(monkeypatch) -> None:
    async def fail_fetch(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise AssertionError("time decay API should not be called for no-symbol targets")

    artifacts: list[tuple[str, object]] = []

    def fake_write_json_artifact(
        run_id: str,
        target_id: str,
        name: str,
        payload: object,
    ) -> str:
        artifacts.append((name, payload))
        return f"/tmp/{run_id}/{target_id}/{name}"

    monkeypatch.setattr(monitor_runner, "fetch_safurisk", fail_fetch)
    monkeypatch.setattr(monitor_runner, "fetch_riskhub", fail_fetch)
    monkeypatch.setattr(monitor_runner, "write_json_artifact", fake_write_json_artifact)

    monitor = SimpleNamespace(compare_rule={"window": {"min_time_inclusive": -30, "max_time_inclusive": 480}})
    run = SimpleNamespace(id="run_skip_no_symbol")
    target = {
        "target_id": f"time_decay_7700248_53_4_{NO_TRADE_SYMBOL_PLACEHOLDER}",
        "login": "7700248",
        "symbol": NO_TRADE_SYMBOL_PLACEHOLDER,
        "safurisk_mt": 53,
        "riskhub_server_id": 4,
        "position": "close",
        "start_date": "2026-06-23",
        "end_date": "2026-06-29",
        "skip_time_decay": True,
        "skip_reason": NO_TRADE_SYMBOL_SKIP_REASON,
        "dimensions": {"skip_reason": NO_TRADE_SYMBOL_SKIP_REASON},
    }

    summary, details = asyncio.run(
        monitor_runner.run_time_series_target(monitor=monitor, run=run, target=target)
    )

    assert details == []
    assert summary["status"] == "PASS"
    assert summary["skip_time_decay"] is True
    assert summary["skip_reason"] == NO_TRADE_SYMBOL_SKIP_REASON
    assert summary["search_conditions"]["symbol"] is None
    assert summary["symbol"] is None
    assert {name for name, _payload in artifacts} == {"summary.json", "details.json"}


def test_time_decay_unavailable_symbol_is_pass_with_notice(monkeypatch) -> None:
    async def unavailable_fetch(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise monitor_runner.SafuriskSymbolUnavailableError(
            symbol="USDJPYECN",
            login="6002456",
            start_date="2026-06-23",
            end_date="2026-06-29",
        )

    async def fail_riskhub_fetch(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise AssertionError("RiskHub API should not be called when Safurisk symbol is unavailable")

    monkeypatch.setattr(monitor_runner, "fetch_safurisk", unavailable_fetch)
    monkeypatch.setattr(monitor_runner, "fetch_riskhub", fail_riskhub_fetch)
    monkeypatch.setattr(monitor_runner, "write_json_artifact", lambda *_args, **_kwargs: "/tmp/artifact.json")

    monitor = SimpleNamespace(compare_rule={"window": {"min_time_inclusive": -30, "max_time_inclusive": 480}})
    run = SimpleNamespace(id="run_unavailable_symbol")
    target = {
        "target_id": "time_decay_6002456_41_1_USDJPYECN",
        "login": "6002456",
        "symbol": "USDJPYECN",
        "safurisk_mt": 41,
        "riskhub_server_id": 1,
        "position": "close",
        "start_date": "2026-06-23",
        "end_date": "2026-06-29",
        "dimensions": {},
    }

    summary, details = asyncio.run(
        monitor_runner.run_time_series_target(monitor=monitor, run=run, target=target)
    )

    assert details == []
    assert summary["status"] == "PASS"
    assert summary["symbol"] == "USDJPYECN"
    assert summary["notice"] == "USDJPYECN is not available"
    assert summary["symbol_unavailable"] is True
    assert summary["search_conditions"]["symbol"] == "USDJPYECN"
