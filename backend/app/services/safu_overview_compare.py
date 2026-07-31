from __future__ import annotations

import asyncio
import base64
import gzip
import json
import re
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import uuid4

import pymysql
import psycopg
import httpx
from pymysql.cursors import DictCursor
from psycopg.rows import dict_row

from app.core.config import settings
from app.db.pg_retry import pg_query_with_retry
from app.services.auth_state import BrowserStorageState
from app.services.safu_trade_records_compare import mt5_db_host, mt5_db_name, mt5_db_password, mt5_db_port, mt5_db_user, mysql_query_with_retry
from app.services.target_resolver import _SafuriskSyncClient, _extract_rows, _raise_for_safurisk_business_error


COMPARE_FIELDS = ["net_lots", "long_lots", "short_lots", "net_volume", "market_volume_usd", "last_quote", "close_lots", "long_vwap", "short_vwap", "profit_per_million", "unrealised_eod", "realised_eod", "unrealised_mt", "realised_mt", "swap_eod", "volume_traded_usd", "commission", "company_pnl"]
INVERSE_SIGN_COMPARE_FIELDS = {"market_volume_usd", "long_vwap", "short_vwap", "profit_per_million", "unrealised_eod", "realised_eod", "unrealised_mt", "realised_mt", "swap_eod", "volume_traded_usd", "commission", "company_pnl"}
ABSOLUTE_VALUE_COMPARE_FIELDS = {"net_lots", "net_volume"}
FIELD_LABELS = {
    "net_lots": "NET LOTS",
    "long_lots": "LONG LOTS",
    "short_lots": "SHORT LOTS",
    "net_volume": "NET VOLUME",
    "market_volume_usd": "MARKET VOLUME USD",
    "last_quote": "LAST QUOTE",
    "close_lots": "CLOSE LOTS",
    "long_vwap": "LONG VWAP",
    "short_vwap": "SHORT VWAP",
    "profit_per_million": "PROFIT PER MILLION",
    "unrealised_eod": "UNREALISED EOD",
    "realised_eod": "REALISED EOD",
    "unrealised_mt": "UNREALISED MT",
    "realised_mt": "REALISED MT",
    "swap_eod": "SWAP EOD",
    "volume_traded_usd": "VOLUME TRADED USD",
    "commission": "COMMISSION",
    "company_pnl": "COMPANY P&L",
}
FIELD_TOLERANCES = {
    "net_lots": 0.0001,
    "long_lots": 0.0001,
    "short_lots": 0.0001,
    "net_volume": 0.01,
    "market_volume_usd": 0.01,
    "last_quote": 0.01,
    "close_lots": 0.0001,
    "long_vwap": 0.01,
    "short_vwap": 0.01,
    "profit_per_million": 0.01,
    "unrealised_eod": 0.01,
    "realised_eod": 0.01,
    "unrealised_mt": 0.01,
    "realised_mt": 0.01,
    "swap_eod": 0.01,
    "volume_traded_usd": 0.01,
    "commission": 0.01,
    "company_pnl": 0.01,
}
FIELD_RELATIVE_TOLERANCES = {
    # Financial aggregates are sampled from Safu and DB at different instants.
    # Compare them in Safu company perspective and allow a 5% relative drift.
    "market_volume_usd": 0.05,
    "profit_per_million": 0.05,
    "swap_eod": 0.05,
    "volume_traded_usd": 0.05,
    # WebSocket and DB ticks are sampled at slightly different instants.
    # Five basis points keeps the threshold proportional across asset classes.
    "last_quote": 0.0005,
}
SYMBOL_KEYS = [
    "symbol",
    "Symbol",
    "SYMBOL",
    "coreSym",
    "core_sym",
    "coreSymbol",
    "core_symbol",
    "product",
    "productName",
    "instrument",
]
FIELD_ALIASES = {
    "net_lots": ["netLots", "net_lots", "NET LOTS", "Net Lots", "net lots", "net_lot", "netLot"],
    "long_lots": ["longLots", "long_lots", "LONG LOTS", "Long Lots", "long lots", "buyLots", "buy_lots"],
    "short_lots": ["shortLots", "short_lots", "SHORT LOTS", "Short Lots", "short lots", "sellLots", "sell_lots"],
    "net_volume": ["netVolume", "net_volume", "NET VOLUME", "Net Volume", "net volume", "netVolumeUsd", "net_volume_usd"],
    "market_volume_usd": ["marketVolumeUsd", "marketVolumeUSD", "market_volume_usd", "MARKET VOLUME USD", "Market Volume USD"],
    "last_quote": ["lastQuote", "last_quote", "LAST QUOTE", "Last Quote"],
    "close_lots": ["closeLots", "close_lots", "CLOSE LOTS", "Close Lots"],
    "long_vwap": ["longVwap", "longVWAP", "long_vwap", "LONG VWAP", "Long VWAP"],
    "short_vwap": ["shortVwap", "shortVWAP", "short_vwap", "SHORT VWAP", "Short VWAP"],
    "profit_per_million": ["profitPerMillion", "profit_per_million", "PROFIT PER MILLION", "Profit per Million"],
    "unrealised_eod": ["unrealisedEod", "unrealizedEod", "unrealised_eod", "unrealized_eod", "UNREALISED EOD", "UNREALIZED EOD"],
    "realised_eod": ["realisedEod", "realizedEod", "realised_eod", "realized_eod", "REALISED EOD", "REALIZED EOD"],
    "unrealised_mt": ["unrealisedMt", "unrealizedMt", "unrealised_mt", "unrealized_mt", "UNREALISED MT", "UNREALIZED MT"],
    "realised_mt": ["realisedMt", "realizedMt", "realised_mt", "realized_mt", "REALISED MT", "REALIZED MT"],
    "swap_eod": ["swapEod", "swap_eod", "SWAP EOD", "Swap EOD"],
    "volume_traded_usd": ["volumeTradedUsd", "volumeTradedUSD", "volume_traded_usd", "VOLUME TRADED USD", "Volume Traded USD"],
    "commission": ["commission", "Commission", "COMMISSION"],
    "company_pnl": [
        "companyPnl",
        "companyPNL",
        "company_pnl",
        "company_p&l",
        "COMPANY P&L",
        "Company P&L",
        "COMPANY_PNL",
        "COMPANY_PL",
        "companyPL",
        "companyPandL",
        "companyPAndL",
        "companyProfit",
        "company_profit",
        "profit",
        "pnl",
    ],
}
_PLAYWRIGHT_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="safu-overview-ws")
SOURCE_ALL = "ALL"
SOURCE_MT4 = "MT4Live"
SOURCE_MT5 = "MT5Live"
SAFURISK_OVERVIEW_GROUP_BY = ["symbol", "source"]
OVERVIEW_DIMENSION_OPTIONS = {
    "symbol": "Symbol",
    "coreSym": "Coresym",
    "source": "Source",
}
SAFURISK_SOURCE_REQUEST_VALUES = {
    SOURCE_MT4: 41,
    SOURCE_MT5: 51,
}
AUTH_TOKEN_KEY = "AUTH_AhF5PuH9Z"
AUTH_USER_KEY = "USER_N6W6EDBZ"
REFRESH_TOKEN_KEY = "refresh_token"
FINGERPRINT_KEY = "YnJvd3Nlcl9maW5nZXJwcmludA=="
_SAFU_TOKEN_REFRESH_LOCK = asyncio.Lock()


async def refresh_safu_overview_token() -> bool:
    async with _SAFU_TOKEN_REFRESH_LOCK:
        storage = BrowserStorageState(safu_overview_storage_state_path())
        base_url = safu_overview_base_url()
        local_storage = storage.local_storage_for_origin(base_url)
        refresh_token = local_storage.get(REFRESH_TOKEN_KEY)
        if not refresh_token:
            return False

        headers = {
            "accept": "application/json, text/plain, */*",
            "content-type": "application/json",
            "origin": base_url,
            "referer": f"{base_url}/",
            "user-agent": "RiskDataMonitor/SafuOverview",
        }
        fingerprint = local_storage.get(FINGERPRINT_KEY)
        if fingerprint:
            headers["x-device-fingerprint"] = fingerprint

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    f"{base_url}/api/auth/refresh",
                    json={"refreshToken": refresh_token},
                    headers=headers,
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            return False

        if not isinstance(payload, dict) or payload.get("code") not in {200, "200"}:
            return False
        auth_data = payload.get("data")
        if not isinstance(auth_data, dict):
            return False

        updates: dict[str, str] = {}
        if auth_data.get("token"):
            updates[AUTH_TOKEN_KEY] = str(auth_data["token"])
        if auth_data.get("refreshToken"):
            updates[REFRESH_TOKEN_KEY] = str(auth_data["refreshToken"])
        if auth_data.get("user") is not None:
            updates[AUTH_USER_KEY] = json.dumps(auth_data["user"], ensure_ascii=False)
        if AUTH_TOKEN_KEY not in updates:
            return False

        storage.update_local_storage_for_origin(base_url, updates)
        storage.save()
        return True


def safu_overview_auth_failure(error: Exception) -> bool:
    message = str(error).lower()
    return any(
        marker in message
        for marker in ("invalid token", "auth error", "10003", "登录态无效", "access token")
    )


async def run_safu_overview_compare(
    timeout_seconds: int = 25,
    source_filter: str | None = None,
    group_by: list[str] | None = None,
) -> dict[str, Any]:
    source = canonical_source_filter(source_filter)
    dimensions = canonical_overview_group_by(group_by)
    include_source_dimension = "source" in dimensions
    _validate_db_config_for_source(source)
    timeout_seconds = max(8, min(int(timeout_seconds or 25), 90))

    started = datetime.utcnow()
    started_clock = perf_counter()
    run_id = f"safu_overview_{uuid4().hex[:16]}"
    auth_refreshed = await refresh_safu_overview_token()
    try:
        capture = await capture_safu_overview_websocket(
            run_id=run_id,
            timeout_seconds=timeout_seconds,
            source_filter=source,
            group_by=dimensions,
        )
    except RuntimeError as exc:
        if not safu_overview_auth_failure(exc):
            raise
        retry_refreshed = await refresh_safu_overview_token()
        if not retry_refreshed:
            raise RuntimeError(
                "Safurisk access token 已失效，且 refresh token 无法刷新；请重新登录 Safu 并更新 .auth/storage.json"
            ) from exc
        auth_refreshed = True
        capture = await capture_safu_overview_websocket(
            run_id=run_id,
            timeout_seconds=timeout_seconds,
            source_filter=source,
            group_by=dimensions,
        )
    if capture.get("auth_error"):
        raise RuntimeError(str(capture["auth_error"]))
    safu_source_rows = list(capture.get("rows") or [])
    safu_rows = aggregate_safu_rows(normalize_safu_overview_rows(safu_source_rows, source), include_source_dimension=include_source_dimension)
    db_rows = fetch_db_symbol_summary(source, include_source_dimension=include_source_dimension) if safu_rows else {}
    comparable_safu_rows, comparable_db_rows, skipped_safu_missing_rows = skip_rows_missing_from_safu(
        safu_rows,
        db_rows,
    )
    comparable_safu_rows, comparable_db_rows, skipped_mt5_rows = skip_mt5_rows_without_current_trade(
        comparable_safu_rows,
        comparable_db_rows,
        source_filter=source,
        include_source_dimension=include_source_dimension,
    )
    rows = build_compare_rows(comparable_safu_rows, comparable_db_rows)
    failed_rows = [row for row in rows if row["result"] != "PASS"]
    finished = datetime.utcnow()
    status = "PASS" if not failed_rows else "FAIL"
    if not safu_rows:
        status = "ERROR"

    return {
        "run_id": run_id,
        "module": "Safu Overview",
        "status": status,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_ms": int((perf_counter() - started_clock) * 1000),
        "auth_refreshed": auth_refreshed,
        "page_url": safu_overview_page_url(),
        "data_source": f"Safu Overview WebSocket source={safurisk_source_request_label(source)} / {db_source_label(source)}",
        "source_filter": source,
        "group_by": dimensions,
        "group_by_labels": [OVERVIEW_DIMENSION_OPTIONS.get(dimension, dimension) for dimension in dimensions],
        "include_source_dimension": include_source_dimension,
        "db_source": db_source_label(source),
        "compare_fields": [FIELD_LABELS[field] for field in COMPARE_FIELDS],
        "inverse_sign_compare_fields": [FIELD_LABELS[field] for field in COMPARE_FIELDS if field in INVERSE_SIGN_COMPARE_FIELDS],
        "absolute_value_compare_fields": [FIELD_LABELS[field] for field in COMPARE_FIELDS if field in ABSOLUTE_VALUE_COMPARE_FIELDS],
        "websocket_frame_count": capture["frame_count"],
        "parsed_frame_index": capture.get("parsed_frame_index"),
        "parsed_row_count": len(safu_source_rows),
        "websocket_parsed_row_count": capture["parsed_row_count"],
        "safu_symbol_count": len(safu_rows),
        "db_symbol_count": len(db_rows),
        "total_rows": len(rows),
        "pass_rows": len(rows) - len(failed_rows),
        "fail_rows": len(failed_rows),
        "skipped_safu_missing_count": len(skipped_safu_missing_rows),
        "skipped_safu_missing_rows": skipped_safu_missing_rows,
        "skipped_mt5_no_trade_count": len(skipped_mt5_rows),
        "skipped_mt5_no_trade_rows": skipped_mt5_rows,
        "rows": rows,
        "failures": failed_rows[:200],
        "frame_samples": capture["frame_samples"],
        "artifact": capture.get("artifact"),
        "message": "通过" if status == "PASS" else ("未解析到 Safu Overview WebSocket 指标数据" if status == "ERROR" else f"{len(failed_rows)} 个 symbol 存在差异"),
    }


async def capture_safu_overview_websocket(
    run_id: str,
    timeout_seconds: int,
    source_filter: str = SOURCE_ALL,
    group_by: list[str] | None = None,
) -> dict[str, Any]:
    dimensions = canonical_overview_group_by(group_by)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _capture_safu_overview_websocket_sync(run_id, timeout_seconds, source_filter, dimensions)
    return await asyncio.get_running_loop().run_in_executor(
        _PLAYWRIGHT_POOL,
        _capture_safu_overview_websocket_sync,
        run_id,
        timeout_seconds,
        source_filter,
        dimensions,
    )


def _capture_safu_overview_websocket_sync(
    run_id: str,
    timeout_seconds: int,
    source_filter: str = SOURCE_ALL,
    group_by: list[str] | None = None,
) -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("backend missing playwright dependency; rebuild backend image first") from exc

    frames: list[dict[str, Any]] = []
    page_url = safu_overview_page_url()

    def record_frame(payload: Any) -> None:
        frame = normalize_websocket_frame(payload, len(frames))
        frames.append(
            {
                **frame,
                "received_at": datetime.utcnow().isoformat(),
            }
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        context_kwargs: dict[str, Any] = {"viewport": {"width": 1440, "height": 900}}
        storage_path = safu_overview_storage_state_path()
        if storage_path.exists():
            context_kwargs["storage_state"] = str(storage_path)
        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        page.add_init_script(
            """
            (() => {
              const NativeWebSocket = window.WebSocket;
              window.__safuOverviewSockets = [];
              class CapturedWebSocket extends NativeWebSocket {
                constructor(...args) {
                  super(...args);
                  this.__safuSocketIoReady = false;
                  this.addEventListener('message', event => {
                    if (typeof event.data === 'string' && event.data.startsWith('40')) {
                      this.__safuSocketIoReady = true;
                    }
                  });
                  window.__safuOverviewSockets.push(this);
                }
              }
              window.WebSocket = CapturedWebSocket;
            })();
            """
        )
        page.set_default_timeout(30_000)
        page.on("websocket", lambda ws: ws.on("framereceived", record_frame))
        expected_event_name = ""
        try:
            page.goto(page_url, wait_until="domcontentloaded", timeout=60_000)
            # The Overview socket can close immediately after its initial
            # push. Send the custom grouped request as soon as it opens.
            page.wait_for_timeout(300)
            if "/login" in page.url:
                raise RuntimeError("Safurisk 登录态无效或已过期，请重新登录 Safu 并刷新 .auth/")
            expected_event_name = request_overview_websocket(
                page,
                group_by=canonical_overview_group_by(group_by),
                source_filter=source_filter,
                frames=frames,
            )
            end_at = perf_counter() + timeout_seconds
            best_rows: list[dict[str, Any]] = []
            best_frame_index: int | None = None
            while perf_counter() < end_at:
                page.wait_for_timeout(1000)
                parsed_rows, frame_index = extract_best_overview_rows(frames, expected_event_name=expected_event_name)
                if len(parsed_rows) > len(best_rows):
                    best_rows = parsed_rows
                    best_frame_index = frame_index
                if len(best_rows) >= 5 and (perf_counter() + 4) < end_at:
                    page.wait_for_timeout(3000)
                    parsed_rows, frame_index = extract_best_overview_rows(frames, expected_event_name=expected_event_name)
                    if len(parsed_rows) > len(best_rows):
                        best_rows = parsed_rows
                        best_frame_index = frame_index
                    break
        finally:
            context.close()
            browser.close()

    parsed_rows, parsed_frame_index = extract_best_overview_rows(frames, expected_event_name=expected_event_name)
    artifact = write_websocket_artifact(run_id, frames, parsed_rows)
    auth_error = websocket_auth_error(frames)
    return {
        "rows": parsed_rows,
        "frame_count": len(frames),
        "parsed_frame_index": parsed_frame_index,
        "parsed_row_count": len(parsed_rows),
        "frame_samples": frame_samples(frames),
        "artifact": artifact,
        "auth_error": auth_error,
    }


def extract_best_overview_rows(
    frames: list[dict[str, Any]],
    *,
    expected_event_name: str = "",
) -> tuple[list[dict[str, Any]], int | None]:
    best_rows: list[dict[str, Any]] = []
    best_index: int | None = None
    for frame, obj, event_name in decoded_frame_objects(frames):
        if expected_event_name:
            if event_name != expected_event_name:
                continue
        elif not overview_event_name(event_name):
            continue
        if obj is None:
            continue
        candidates = find_row_candidates(obj)
        for candidate in candidates:
            normalized = [normalize_safu_overview_row(row) for row in candidate if isinstance(row, dict)]
            usable = [row for row in normalized if row.get("symbol") and any(row.get(field) is not None for field in COMPARE_FIELDS)]
            event_bonus = 100 if overview_event_name(event_name) else 0
            score = event_bonus + len(usable) * 10 + sum(1 for row in usable for field in COMPARE_FIELDS if row.get(field) is not None)
            best_score = len(best_rows) * 10 + sum(1 for row in best_rows for field in COMPARE_FIELDS if row.get(field) is not None)
            if score > best_score:
                best_rows = usable
                best_index = int(frame.get("index") or 0)
    return best_rows, best_index


def decoded_frame_objects(frames: list[dict[str, Any]]) -> list[tuple[dict[str, Any], Any, str]]:
    decoded: list[tuple[dict[str, Any], Any, str]] = []
    pending_event: dict[str, Any] | None = None
    for frame in frames:
        if frame.get("frame_type") == "text":
            payload = text_or_empty(frame.get("payload"))
            obj = json_loads_loose(payload)
            event_name = socketio_event_name(obj)
            decoded.append((frame, obj, event_name))
            attachment_count = socketio_attachment_count(payload)
            if attachment_count and event_name:
                pending_event = {
                    "event_name": event_name,
                    "attachments_left": attachment_count,
                    "packet": obj,
                }
            continue

        binary = frame_binary(frame)
        if binary is None:
            continue
        event_name = text_or_empty((pending_event or {}).get("event_name"))
        objects = decode_binary_payload(binary, event_name=event_name)
        for obj in objects:
            decoded.append((frame, obj, event_name))
        if objects:
            frame["decoded_event"] = event_name
            frame["decoded_preview"] = compact_json(objects[0], limit=1200)
        if pending_event:
            pending_event["attachments_left"] = int(pending_event.get("attachments_left") or 1) - 1
            if pending_event["attachments_left"] <= 0:
                pending_event = None
    return decoded


def normalize_websocket_frame(payload: Any, index: int) -> dict[str, Any]:
    if isinstance(payload, bytes):
        text_payload = payload.decode("utf-8", errors="replace")
        utf8_clean = payload.decode("utf-8", errors="ignore")
        looks_binary = "\ufffd" in text_payload or not is_mostly_printable(utf8_clean)
        if looks_binary:
            return {
                "index": index,
                "frame_type": "binary",
                "size": len(payload),
                "payload": "",
                "binary_base64": base64.b64encode(payload).decode("ascii"),
                "hex_prefix": payload[:80].hex(" "),
                "sample": f"Binary attachment, {len(payload)} bytes, hex: {payload[:40].hex(' ')}",
            }
        return {
            "index": index,
            "frame_type": "text",
            "size": len(utf8_clean),
            "payload": utf8_clean,
            "sample": utf8_clean[:800],
        }
    text_payload = str(payload)
    return {
        "index": index,
        "frame_type": "text",
        "size": len(text_payload),
        "payload": text_payload,
        "sample": text_payload[:800],
    }


def frame_binary(frame: dict[str, Any]) -> bytes | None:
    encoded = frame.get("binary_base64")
    if not encoded:
        return None
    try:
        return base64.b64decode(str(encoded), validate=True)
    except Exception:
        return None


def decode_binary_payload(payload: bytes, event_name: str = "") -> list[Any]:
    candidates = [payload]
    for decompress in (gzip.decompress, zlib.decompress):
        try:
            candidates.append(decompress(payload))
        except Exception:
            pass

    decoded: list[Any] = []
    for candidate in candidates:
        if "home/overview" in event_name:
            rows = decode_overview_protobuf_rows(candidate)
            if rows:
                decoded.append({"data": rows, "format": "protobuf", "event": event_name})
        try:
            import msgpack

            decoded.append(msgpack.unpackb(candidate, raw=False, strict_map_key=False))
        except Exception:
            pass
        try:
            decoded.append(json.loads(candidate.decode("utf-8")))
        except Exception:
            pass
    return decoded


def decode_overview_protobuf_rows(payload: bytes) -> list[dict[str, Any]]:
    records = protobuf_repeated_length_delimited(payload, expected_field=1)
    rows: list[dict[str, Any]] = []
    for record in records:
        try:
            fields = protobuf_fields(record)
        except (IndexError, ValueError):
            # A partial websocket attachment must not invalidate all complete
            # Overview rows in the same protobuf payload.
            continue
        # The Overview page's Symbol dimension is protobuf field 2. Field 8
        # is Coresym and must not be substituted when comparing an exact
        # Symbol filter such as AUDCAD.
        symbol = text_or_empty(fields.get(2)).strip() or text_or_empty(fields.get(8)).strip()
        if not symbol:
            key_text = text_or_empty(fields.get(1))
            for part in key_text.split("|"):
                if part.startswith("coreSym:"):
                    symbol = part.split(":", 1)[1].strip()
                    break
        if not symbol:
            continue
        # Safurisk OverviewItemDto: longVwapSum/Volume are fields 31/32.
        long_vwap_amount = number_or_none(fields.get(31))
        long_vwap_volume = number_or_none(fields.get(32))
        long_vwap = (
            long_vwap_amount / long_vwap_volume
            if long_vwap_amount is not None and long_vwap_volume not in {None, 0}
            else 0.0
        )
        # Safurisk OverviewItemDto: shortVwapSum/Volume are fields 33/34.
        short_vwap_amount = number_or_none(fields.get(33))
        short_vwap_volume = number_or_none(fields.get(34))
        short_vwap = (
            short_vwap_amount / short_vwap_volume
            if short_vwap_amount is not None and short_vwap_volume not in {None, 0}
            else 0.0
        )
        day_pnl = number_or_none(fields.get(29))
        per_million_sum = number_or_none(fields.get(40))
        profit_per_million = (
            day_pnl / per_million_sum * 1_000_000
            if day_pnl is not None and per_million_sum not in {None, 0}
            else 0.0
        )
        rows.append(
            {
                "key": text_or_empty(fields.get(1)),
                "symbol": symbol,
                "source": text_or_empty(fields.get(12)),
                "book": text_or_empty(fields.get(15)),
                "commission": number_or_none(fields.get(6)),
                # Preserve the exact value rendered by Safurisk. Company-angle
                # sign handling belongs to DB comparison, not Safu parsing.
                "net_lots": number_or_none(fields.get(17)),
                "long_lots": number_or_none(fields.get(18)),
                "short_lots": number_or_none(fields.get(19)),
                "net_volume": number_or_none(fields.get(20)),
                "market_volume_usd": number_or_none(fields.get(26)),
                "last_quote": number_or_none(fields.get(27)),
                "close_lots": number_or_none(fields.get(28)),
                "long_vwap": long_vwap,
                "_long_vwap_amount": long_vwap_amount,
                "_long_vwap_volume": long_vwap_volume,
                "short_vwap": short_vwap,
                "_short_vwap_amount": short_vwap_amount,
                "_short_vwap_volume": short_vwap_volume,
                "profit_per_million": profit_per_million,
                "_day_pnl": day_pnl,
                "_per_million_sum": per_million_sum,
                "unrealised_eod": number_or_none(fields.get(21)),
                "realised_eod": number_or_none(fields.get(22)),
                "unrealised_mt": number_or_none(fields.get(23)),
                "realised_mt": number_or_none(fields.get(24)),
                "swap_eod": number_or_none(fields.get(38)),
                "volume_traded_usd": number_or_none(fields.get(25)),
                "company_pnl": number_or_none(fields.get(29)),
            }
        )
    return rows


def protobuf_repeated_length_delimited(payload: bytes, expected_field: int) -> list[bytes]:
    records: list[bytes] = []
    index = 0
    while index < len(payload):
        start = index
        try:
            tag, index = read_protobuf_varint(payload, index)
            field = tag >> 3
            wire_type = tag & 7
            if field != expected_field or wire_type != 2:
                index = start + 1
                continue
            length, index = read_protobuf_varint(payload, index)
            if length <= 0 or index + length > len(payload):
                index = start + 1
                continue
            records.append(payload[index : index + length])
            index += length
        except (IndexError, ValueError):
            break
    return records


def protobuf_fields(payload: bytes) -> dict[int, Any]:
    fields: dict[int, Any] = {}
    index = 0
    while index < len(payload):
        tag, index = read_protobuf_varint(payload, index)
        field = tag >> 3
        wire_type = tag & 7
        if wire_type == 0:
            value, index = read_protobuf_varint(payload, index)
        elif wire_type == 1:
            if index + 8 > len(payload):
                break
            import struct

            value = struct.unpack("<d", payload[index : index + 8])[0]
            index += 8
        elif wire_type == 2:
            length, index = read_protobuf_varint(payload, index)
            raw = payload[index : index + length]
            index += length
            try:
                value = raw.decode("utf-8")
            except UnicodeDecodeError:
                value = raw
        elif wire_type == 5:
            if index + 4 > len(payload):
                break
            import struct

            value = struct.unpack("<f", payload[index : index + 4])[0]
            index += 4
        else:
            break
        fields[field] = value
    return fields


def read_protobuf_varint(payload: bytes, index: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while index < len(payload):
        byte = payload[index]
        index += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, index
        shift += 7
        if shift > 63:
            raise ValueError("protobuf varint is too long")
    raise IndexError("protobuf varint ended unexpectedly")


def socketio_attachment_count(payload: str) -> int:
    raw = payload.strip()
    match = re.match(r"^45(\d+)-", raw)
    if not match:
        return 0
    return int(match.group(1) or "0")


def socketio_event_name(obj: Any) -> str:
    if isinstance(obj, list) and obj and isinstance(obj[0], str):
        return obj[0]
    return ""


def overview_event_name(value: str) -> bool:
    raw = value.lower()
    return "overview" in raw or "risk-and-pnl" in raw or "summary" in raw


def compact_json(value: Any, limit: int = 1000) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except TypeError:
        text = str(value)
    return text[:limit]


def is_mostly_printable(value: str) -> bool:
    if not value:
        return True
    printable = sum(1 for char in value if char.isprintable() or char in "\r\n\t")
    return printable / max(len(value), 1) > 0.9


def request_overview_websocket(
    page: Any,
    *,
    group_by: list[str],
    source_filter: str,
    frames: list[dict[str, Any]] | None = None,
) -> str:
    payload: dict[str, Any] = {"groupBy": list(group_by)}
    packet = "42" + json.dumps(
        [
            "request",
            {
                "event": "home/overview",
                "payload": payload,
            },
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    last_result: dict[str, Any] = {}
    for attempt in range(1, 5):
        if attempt > 1:
            try:
                page.reload(wait_until="domcontentloaded", timeout=60_000)
                if "/login" in page.url:
                    raise RuntimeError("Safurisk 登录态无效或已过期，请重新登录 Safu 并刷新 .auth/")
            except RuntimeError:
                raise
            except Exception as exc:
                last_result = {
                    "sent": False,
                    "reason": "page_reload_failed",
                    "attempt": attempt,
                    "final_url": page.url,
                    "error": str(exc)[:240],
                }
                continue
        try:
            page.wait_for_function(
                "() => (window.__safuOverviewSockets || []).some(socket => socket.readyState === 1 && socket.__safuSocketIoReady)",
                timeout=10_000,
            )
        except Exception as exc:
            try:
                socket_diagnostics = page.evaluate(
                    """
                    () => {
                      const sockets = window.__safuOverviewSockets || [];
                      const states = sockets.map(item => ({
                        url: String(item.url || ''),
                        readyState: item.readyState,
                        socketIoReady: Boolean(item.__safuSocketIoReady),
                      }));
                      let reason = 'no_socket_created';
                      if (states.some(item => item.readyState === 1)) reason = 'socket_open_but_socketio_not_ready';
                      else if (states.length) reason = 'socket_closed_before_ready';
                      return { reason, socketCount: states.length, states };
                    }
                    """
                )
            except Exception:
                socket_diagnostics = {"reason": "page_context_unavailable", "socketCount": 0, "states": []}
            auth_error = websocket_auth_error(frames or [])
            last_result = {
                "sent": False,
                "reason": "websocket_auth_failed" if auth_error else socket_diagnostics.get("reason"),
                "attempt": attempt,
                "final_url": page.url,
                "socket_count": socket_diagnostics.get("socketCount", 0),
                "states": socket_diagnostics.get("states", []),
                "frame_count": len(frames or []),
                "auth_error": auth_error,
                "wait_error": str(exc)[:160],
            }
            if auth_error:
                raise RuntimeError(auth_error)
            continue

        try:
            last_result = page.evaluate(
                """
                packet => {
                  const sockets = window.__safuOverviewSockets || [];
                  const socket = [...sockets].reverse().find(item => item.readyState === 1 && item.__safuSocketIoReady);
                  const states = sockets.map(item => ({ readyState: item.readyState, socketIoReady: Boolean(item.__safuSocketIoReady) }));
                  if (!socket) return { sent: false, reason: 'open_socket_disappeared', states };
                  try {
                    socket.send(packet);
                    return { sent: true, states };
                  } catch (error) {
                    return { sent: false, reason: String(error?.message || error), states };
                  }
                }
                """,
                packet,
            )
        except Exception as exc:
            last_result = {
                "sent": False,
                "reason": "page_context_changed",
                "error": str(exc)[:240],
                "attempt": attempt,
            }
        if last_result.get("sent"):
            return "home/overview:response"
        if attempt < 4:
            page.wait_for_timeout(500)

    raise RuntimeError(
        "Safurisk Overview 未找到可发送请求的 WebSocket；"
        f"重试 4 次，最后状态：{compact_json(last_result, limit=500)}"
    )


def apply_overview_source_filter(page: Any, source_filter: str) -> None:
    label = "MT4Live" if source_filter == SOURCE_MT4 else "MT5Live"
    try:
        open_overview_filters(page)
        candidates = [
            page.locator('.McFilter-content .ant-select:has-text("Source")').first,
            page.locator('.ant-select:has-text("Source")').first,
            page.get_by_text("Source", exact=True).locator("..").locator(".ant-select").first,
        ]
        source_select = first_visible_locator(candidates)
        if source_select is None:
            return
        source_select.click()
        page.wait_for_timeout(300)
        option = first_visible_locator(
            [
                page.get_by_text(label, exact=True).last,
                page.get_by_text(label.replace("Live", " LIVE"), exact=True).last,
                page.locator(f'.ant-select-item-option:has-text("{label}")').last,
            ]
        )
        if option is None:
            return
        option.click()
        page.keyboard.press("Escape")
        submit_overview_filters(page)
        page.wait_for_timeout(2500)
    except Exception:
        return


def open_overview_filters(page: Any) -> None:
    if page.locator(".McFilter-content:visible").count() > 0:
        return
    candidates = [
        page.locator(".mc-filter-visible-hover").first,
        page.locator(".mc-filter-visible-btn").first,
        page.locator('[class*="filter" i]').first,
        page.get_by_role("button", name=re.compile(r"filter|filters|筛选|过滤", re.I)).first,
    ]
    trigger = first_visible_locator(candidates)
    if trigger is None:
        return
    trigger.click()
    page.wait_for_timeout(500)


def submit_overview_filters(page: Any) -> None:
    submit = first_visible_locator(
        [
            page.get_by_role("button", name=re.compile(r"search|query|apply|submit|查询|搜索", re.I)),
            page.locator('button:has-text("Search")').first,
            page.locator('button:has-text("Query")').first,
            page.locator('button:has-text("查询")').first,
            page.locator('button:has-text("搜索")').first,
        ]
    )
    if submit is None:
        return
    submit.click()
    try:
        page.wait_for_load_state("networkidle", timeout=30_000)
    except Exception:
        pass


def first_visible_locator(candidates: list[Any]) -> Any | None:
    for candidate in candidates:
        try:
            count = candidate.count()
        except Exception:
            continue
        for index in range(count):
            item = candidate.nth(index)
            try:
                if item.is_visible(timeout=800):
                    return item
            except Exception:
                continue
    return None


def json_loads_loose(payload: str) -> Any:
    raw = payload.strip()
    if not raw:
        return None
    candidates = [raw]
    if raw.startswith("42") and len(raw) > 2:
        candidates.append(raw[2:])
    if raw.startswith("45"):
        json_start = raw.find("[")
        if json_start >= 0:
            candidates.append(raw[json_start:])
    if raw.startswith("40") and len(raw) > 2:
        candidates.append(raw[2:])
    if raw.startswith("0") and raw[1:].startswith("{"):
        candidates.append(raw[1:])
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    return None


def find_row_candidates(obj: Any) -> list[list[dict[str, Any]]]:
    candidates: list[list[dict[str, Any]]] = []
    if isinstance(obj, list):
        dict_items = [item for item in obj if isinstance(item, dict)]
        if len(dict_items) >= 1 and looks_like_overview_rows(dict_items):
            candidates.append(dict_items)
        candidates.extend(tabular_candidates_from_list(obj))
        for item in obj:
            candidates.extend(find_row_candidates(item))
    elif isinstance(obj, dict):
        candidates.extend(tabular_candidates_from_dict(obj))
        for key in ("data", "list", "rows", "items", "records", "result", "payload", "children", "tree", "values"):
            if key in obj:
                candidates.extend(find_row_candidates(obj[key]))
        for value in obj.values():
            if isinstance(value, (dict, list)):
                candidates.extend(find_row_candidates(value))
    return candidates


def looks_like_overview_rows(rows: list[dict[str, Any]]) -> bool:
    sample = rows[:10]
    symbol_hits = sum(1 for row in sample if first_present(row, SYMBOL_KEYS) not in {None, ""})
    metric_hits = sum(1 for row in sample for aliases in FIELD_ALIASES.values() if first_present(row, aliases) not in {None, ""})
    return symbol_hits >= 1 and metric_hits >= 1


def normalize_safu_overview_row(row: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {"symbol": text_or_empty(first_non_empty_present(row, SYMBOL_KEYS)).strip()}
    source = text_or_empty(first_non_empty_present(row, ["source", "mtSource", "mt_source"])).strip()
    if source:
        result["source"] = source
    for field, aliases in FIELD_ALIASES.items():
        result[field] = number_or_none(first_non_empty_present(row, aliases))
    if result.get("profit_per_million") is None:
        pnl = number_or_none(first_non_empty_present(row, ["pnl", "dayPnl", "day_pnl"]))
        denominator = number_or_none(first_non_empty_present(row, ["perMillionSum", "per_million_sum"]))
        result["profit_per_million"] = pnl / denominator * 1_000_000 if pnl is not None and denominator not in {None, 0} else 0.0
    result["_long_vwap_amount"] = number_or_none(row.get("_long_vwap_amount"))
    result["_long_vwap_volume"] = number_or_none(row.get("_long_vwap_volume"))
    result["_short_vwap_amount"] = number_or_none(row.get("_short_vwap_amount"))
    result["_short_vwap_volume"] = number_or_none(row.get("_short_vwap_volume"))
    result["_day_pnl"] = number_or_none(row.get("_day_pnl") if "_day_pnl" in row else first_non_empty_present(row, ["pnl", "dayPnl", "day_pnl"]))
    result["_per_million_sum"] = number_or_none(row.get("_per_million_sum") if "_per_million_sum" in row else first_non_empty_present(row, ["perMillionSum", "per_million_sum"]))
    return result


def tabular_candidates_from_dict(obj: dict[str, Any]) -> list[list[dict[str, Any]]]:
    columns = first_present(obj, ["columns", "cols", "fields", "headers", "schema"])
    rows = first_present(obj, ["rows", "data", "values", "items", "records"])
    return table_to_dict_rows(columns, rows)


def tabular_candidates_from_list(obj: list[Any]) -> list[list[dict[str, Any]]]:
    if len(obj) < 2:
        return []
    first = obj[0]
    if not isinstance(first, list) or not all(isinstance(item, (str, dict)) for item in first):
        return []
    rest = obj[1:]
    if not all(isinstance(item, list) for item in rest[:5]):
        return []
    return table_to_dict_rows(first, rest)


def table_to_dict_rows(columns: Any, rows: Any) -> list[list[dict[str, Any]]]:
    if not isinstance(columns, list) or not isinstance(rows, list):
        return []
    column_names = [column_name(column) for column in columns]
    if not column_names or not any(name for name in column_names):
        return []
    dict_rows: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, dict):
            dict_rows.append(row)
        elif isinstance(row, list):
            dict_rows.append({column_names[index]: row[index] for index in range(min(len(column_names), len(row)))})
    return [dict_rows] if dict_rows and looks_like_overview_rows(dict_rows) else []


def column_name(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        result = first_present(value, ["field", "key", "dataIndex", "name", "title", "label", "headerName"])
        return text_or_empty(result)
    return ""


def fetch_safu_overview_source_rows(source: str, group_by: list[str]) -> list[dict[str, Any]]:
    client = _SafuriskSyncClient(
        base_url=safu_overview_base_url(),
        storage_state=BrowserStorageState(safu_overview_storage_state_path()),
    )
    params: dict[str, Any] = {"groupBy": list(group_by)}
    request_source = SAFURISK_SOURCE_REQUEST_VALUES.get(source)
    if request_source is not None:
        params["source"] = request_source
    payload = client.get_json("/api/home/overview", params=params)
    _raise_for_safurisk_business_error(payload, "Safurisk Overview API")
    rows = _extract_rows(payload)
    if not rows:
        raise ValueError(f"Safurisk Overview API returned no rows for source={safurisk_source_request_label(source)}")
    return rows


def normalize_safu_overview_rows(rows: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        item = normalize_safu_overview_row(row)
        if not item.get("symbol"):
            continue
        raw_source = text_or_empty(first_non_empty_present(row, ["source", "mtSource", "mt_source"])).strip()
        item["source"] = source_display_label(raw_source or source)
        item["source_key"] = overview_source_key(raw_source or source)
        if source in {SOURCE_MT4, SOURCE_MT5} and item["source_key"] != source:
            continue
        normalized.append(item)
    return normalized


def aggregate_safu_rows(rows: list[dict[str, Any]], *, include_source_dimension: bool) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        source_key = overview_source_key(row.get("source_key") or row.get("source"))
        key = overview_compare_key(symbol, source_key if include_source_dimension else None)
        target = grouped.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(row.get("source") or source_key) if include_source_dimension else source_display_label(row.get("source") or SOURCE_ALL),
                "source_key": source_key,
                "row_count": 0,
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "market_volume_usd": 0.0,
                "last_quote": 0.0,
                "close_lots": 0.0,
                "long_vwap": 0.0,
                "_long_vwap_amount": 0.0,
                "_long_vwap_volume": 0.0,
                "short_vwap": 0.0,
                "_short_vwap_amount": 0.0,
                "_short_vwap_volume": 0.0,
                "profit_per_million": 0.0,
                "_day_pnl": 0.0,
                "_per_million_sum": 0.0,
                "unrealised_eod": 0.0,
                "realised_eod": 0.0,
                "unrealised_mt": 0.0,
                "realised_mt": 0.0,
                "swap_eod": 0.0,
                "volume_traded_usd": 0.0,
                "commission": 0.0,
                "company_pnl": 0.0,
            },
        )
        target["row_count"] += 1
        for field in COMPARE_FIELDS:
            if field in {"long_vwap", "short_vwap", "profit_per_million"}:
                continue
            value = number_or_none(row.get(field))
            if value is not None:
                target[field] += value
        amount = number_or_none(row.get("_long_vwap_amount"))
        volume = number_or_none(row.get("_long_vwap_volume"))
        if amount is not None and volume is not None:
            target["_long_vwap_amount"] += amount
            target["_long_vwap_volume"] += volume
        else:
            target["long_vwap"] += number_or_none(row.get("long_vwap")) or 0.0
        short_amount = number_or_none(row.get("_short_vwap_amount"))
        short_volume = number_or_none(row.get("_short_vwap_volume"))
        if short_amount is not None and short_volume is not None:
            target["_short_vwap_amount"] += short_amount
            target["_short_vwap_volume"] += short_volume
        else:
            target["short_vwap"] += number_or_none(row.get("short_vwap")) or 0.0
        target["_day_pnl"] += number_or_none(row.get("_day_pnl")) or 0.0
        target["_per_million_sum"] += number_or_none(row.get("_per_million_sum")) or 0.0
    for target in grouped.values():
        volume = number_or_none(target.get("_long_vwap_volume")) or 0.0
        if volume:
            target["long_vwap"] = (number_or_none(target.get("_long_vwap_amount")) or 0.0) / volume
        short_volume = number_or_none(target.get("_short_vwap_volume")) or 0.0
        if short_volume:
            target["short_vwap"] = (number_or_none(target.get("_short_vwap_amount")) or 0.0) / short_volume
        denominator = number_or_none(target.get("_per_million_sum")) or 0.0
        target["profit_per_million"] = (number_or_none(target.get("_day_pnl")) or 0.0) / denominator * 1_000_000 if denominator else 0.0
    return grouped


def fetch_db_symbol_summary(source: str, *, include_source_dimension: bool) -> dict[str, dict[str, Any]]:
    if source == SOURCE_MT4:
        return fetch_mt4_symbol_summary(include_source_dimension=include_source_dimension)
    if source == SOURCE_MT5:
        return fetch_mt5_symbol_summary(include_source_dimension=include_source_dimension)
    mt4 = fetch_mt4_symbol_summary(include_source_dimension=include_source_dimension)
    mt5 = fetch_mt5_symbol_summary(include_source_dimension=include_source_dimension)
    if include_source_dimension:
        return {**mt4, **mt5}
    return merge_symbol_summaries(mt4, mt5)


def fetch_mt4_symbol_summary(*, include_source_dimension: bool) -> dict[str, dict[str, Any]]:
    query = mt4_symbol_summary_sql()
    rows = mysql_query_with_retry(
        query=query,
        host=settings.mt_db_host,
        port=settings.mt_db_port,
        user=settings.mt_db_user,
        password=settings.mt_db_password,
        database=settings.mt4_db_name,
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=20,
        read_timeout=90,
    )
    summary = {
        overview_compare_key(str(row["symbol"]), SOURCE_MT4 if include_source_dimension else None): normalize_db_row(row, SOURCE_MT4)
        for row in rows
        if row.get("symbol")
    }
    summary = attach_market_snapshot(
        summary,
        fetch_postgres_market_snapshot(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
    )
    summary = attach_unrealised_eod(
        summary,
        fetch_postgres_unrealised_eod_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_open_lots(
        summary,
        fetch_postgres_open_lots_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_swap_eod(
        summary,
        fetch_postgres_swap_eod_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_realised_eod(
        summary,
        fetch_postgres_realised_eod_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_realised_mt(
        summary,
        fetch_postgres_realised_mt_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_long_vwap(
        summary,
        fetch_postgres_long_vwap_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_short_vwap(
        summary,
        fetch_postgres_short_vwap_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_volume_traded_usd(
        summary,
        fetch_postgres_volume_traded_usd_summary(
            mt_server=41,
            source=SOURCE_MT4,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT4,
    )
    summary = attach_company_pnl(summary)
    return attach_profit_per_million(summary, fetch_postgres_per_million_summary(mt_server=41, source=SOURCE_MT4, include_source_dimension=include_source_dimension))


def fetch_mt5_symbol_summary(*, include_source_dimension: bool) -> dict[str, dict[str, Any]]:
    symbol_table = detect_mt5_symbol_table()
    query = mt5_symbol_summary_sql(symbol_table)
    rows = mysql_query_with_retry(
        query=query,
        host=mt5_db_host(),
        port=mt5_db_port(),
        user=mt5_db_user(),
        password=mt5_db_password(),
        database=mt5_db_name(),
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=20,
        read_timeout=90,
    )
    summary = {
        overview_compare_key(str(row["symbol"]), SOURCE_MT5 if include_source_dimension else None): normalize_db_row(row, SOURCE_MT5)
        for row in rows
        if row.get("symbol")
    }
    summary = attach_market_snapshot(
        summary,
        fetch_postgres_market_snapshot(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
    )
    summary = attach_unrealised_eod(
        summary,
        fetch_postgres_unrealised_eod_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_net_volume(
        summary,
        fetch_postgres_net_volume_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_open_lots(
        summary,
        fetch_postgres_open_lots_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_unrealised_mt(
        summary,
        fetch_postgres_unrealised_mt_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_swap_eod(
        summary,
        fetch_postgres_swap_eod_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_realised_eod(
        summary,
        fetch_postgres_realised_eod_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_realised_mt(
        summary,
        fetch_postgres_realised_mt_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_long_vwap(
        summary,
        fetch_postgres_long_vwap_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_short_vwap(
        summary,
        fetch_postgres_short_vwap_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_volume_traded_usd(
        summary,
        fetch_postgres_volume_traded_usd_summary(
            mt_server=51,
            source=SOURCE_MT5,
            include_source_dimension=include_source_dimension,
        ),
        source=SOURCE_MT5,
    )
    summary = attach_company_pnl(summary)
    return attach_profit_per_million(summary, fetch_postgres_per_million_summary(mt_server=51, source=SOURCE_MT5, include_source_dimension=include_source_dimension))


def merge_symbol_summaries(*summaries: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for summary in summaries:
        for key, row in summary.items():
            target = merged.setdefault(
                key,
                {
                    "symbol": row.get("symbol") or key,
                    "source": SOURCE_ALL,
                    "net_lots": 0.0,
                    "long_lots": 0.0,
                    "short_lots": 0.0,
                    "net_volume": 0.0,
                    "market_volume_usd": 0.0,
                    "last_quote": 0.0,
                    "close_lots": 0.0,
                    "long_vwap": 0.0,
                    "_long_vwap_amount": 0.0,
                    "_long_vwap_volume": 0.0,
                    "short_vwap": 0.0,
                    "_short_vwap_amount": 0.0,
                    "_short_vwap_volume": 0.0,
                    "profit_per_million": 0.0,
                    "_day_pnl": 0.0,
                    "_per_million_sum": 0.0,
                    "unrealised_eod": 0.0,
                    "realised_eod": 0.0,
                    "unrealised_mt": 0.0,
                    "realised_mt": 0.0,
                    "swap_eod": 0.0,
                    "volume_traded_usd": 0.0,
                    "commission": 0.0,
                    "company_pnl": 0.0,
                },
            )
            for field in COMPARE_FIELDS:
                if field in {"long_vwap", "short_vwap", "profit_per_million"}:
                    continue
                target[field] = round(float(target.get(field) or 0) + float(row.get(field) or 0), 6)
            target["_long_vwap_amount"] += float(row.get("_long_vwap_amount") or 0)
            target["_long_vwap_volume"] += float(row.get("_long_vwap_volume") or 0)
            target["_short_vwap_amount"] += float(row.get("_short_vwap_amount") or 0)
            target["_short_vwap_volume"] += float(row.get("_short_vwap_volume") or 0)
            target["_day_pnl"] += float(row.get("_day_pnl") or 0)
            target["_per_million_sum"] += float(row.get("_per_million_sum") or 0)
    for target in merged.values():
        volume = float(target.get("_long_vwap_volume") or 0)
        target["long_vwap"] = round(float(target.get("_long_vwap_amount") or 0) / volume, 6) if volume else 0.0
        short_volume = float(target.get("_short_vwap_volume") or 0)
        target["short_vwap"] = round(float(target.get("_short_vwap_amount") or 0) / short_volume, 6) if short_volume else 0.0
        denominator = float(target.get("_per_million_sum") or 0)
        target["profit_per_million"] = round(float(target.get("_day_pnl") or 0) / denominator * 1_000_000, 6) if denominator else 0.0
    return merged


def detect_mt5_symbol_table() -> str | None:
    row = mysql_query_with_retry(
        query="""
            select table_name
            from information_schema.columns
            where table_schema = database()
              and column_name in ('Symbol', 'ContractSize')
              and table_name not in ('mt5_positions')
            group by table_name
            having count(distinct column_name) = 2
            order by case when table_name = 'mt5_symbols' then 0 else 1 end, table_name
            limit 1
            """,
        fetch="one",
        host=mt5_db_host(),
        port=mt5_db_port(),
        user=mt5_db_user(),
        password=mt5_db_password(),
        database=mt5_db_name(),
        charset="utf8mb4",
        cursorclass=DictCursor,
        connect_timeout=20,
        read_timeout=30,
    )
    return str(row["table_name"]) if row and row.get("table_name") else None


def mt5_symbol_summary_sql(symbol_table: str | None) -> str:
    if symbol_table:
        join = f"left join `{symbol_table}` s on upper(s.Symbol) = upper(p.Symbol)"
        contract_size_expr = "coalesce(s.ContractSize, p.ContractSize)"
    else:
        join = ""
        contract_size_expr = "p.ContractSize"
    lots_expr = "p.Volume / 10000.0"
    safu_signed_lots_expr = f"""
        case
            when p.Action = 0 then -1 * ({lots_expr})
            when p.Action = 1 then ({lots_expr})
            else 0
        end
    """
    return f"""
        select
            p.Symbol as symbol,
            sum(case when p.Action = 0 then ({lots_expr}) else 0 end) as long_lots,
            sum(case when p.Action = 1 then ({lots_expr}) else 0 end) as short_lots,
            sum({safu_signed_lots_expr}) as net_lots,
            sum(({safu_signed_lots_expr}) * {contract_size_expr}) as net_volume,
            sum(coalesce(p.Profit, 0)) as company_pnl
        from mt5_positions p
        {join}
        where p.Volume > 0
          and p.Action in (0, 1)
        group by p.Symbol
        order by abs(sum({safu_signed_lots_expr})) desc
    """


def mt4_symbol_summary_sql() -> str:
    lots_expr = "t.VOLUME / 100.0"
    safu_signed_lots_expr = f"""
        case
            when t.CMD = 1 then -1 * abs({lots_expr})
            when t.CMD = 0 then abs({lots_expr})
            else 0
        end
    """
    return f"""
        select
            t.SYMBOL as symbol,
            abs(sum(case when t.CMD = 1 then ({lots_expr}) else 0 end)) as long_lots,
            abs(sum(case when t.CMD = 0 then ({lots_expr}) else 0 end)) as short_lots,
            sum({safu_signed_lots_expr}) as net_lots,
            sum(({safu_signed_lots_expr}) * coalesce(s.ContractSize, 0)) as net_volume,
            sum(coalesce(t.PROFIT, 0)) as company_pnl
        from mt4_report.MT4_TRADES t
        left join mt5_report.mt5_symbols s
          on upper(s.Symbol) = upper(t.SYMBOL)
        where t.CMD in (0, 1)
          and t.CLOSE_TIME = '1970-01-01 00:00:00'
        group by t.SYMBOL
        order by abs(sum({safu_signed_lots_expr})) desc
    """


def normalize_db_row(row: dict[str, Any], source: str) -> dict[str, Any]:
    net_volume = number_or_none(row.get("net_volume"))
    return {
        "symbol": text_or_empty(row.get("symbol")),
        "source": source_display_label(source),
        "source_key": canonical_source_filter(source),
        "net_lots": round(number_or_none(row.get("net_lots")) or 0.0, 6),
        "long_lots": round(number_or_none(row.get("long_lots")) or 0.0, 6),
        "short_lots": round(number_or_none(row.get("short_lots")) or 0.0, 6),
        "net_volume": round(net_volume, 4) if net_volume is not None else None,
        "market_volume_usd": None,
        "last_quote": None,
        "close_lots": None,
        "long_vwap": 0.0,
        "_long_vwap_amount": 0.0,
        "_long_vwap_volume": 0.0,
        "short_vwap": 0.0,
        "_short_vwap_amount": 0.0,
        "_short_vwap_volume": 0.0,
        "profit_per_million": 0.0,
        "_day_pnl": 0.0,
        "_per_million_sum": 0.0,
        "unrealised_eod": None,
        "realised_eod": None,
        "unrealised_mt": 0.0,
        "realised_mt": 0.0,
        "swap_eod": 0.0,
        "volume_traded_usd": 0.0,
        "commission": None,
        "company_pnl": round(number_or_none(row.get("company_pnl")) or 0.0, 4),
    }


def attach_open_lots(
    summary: dict[str, dict[str, Any]],
    open_lots_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for key, lots in open_lots_rows.items():
        symbol = text_or_empty(lots.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
            },
        )
        target["long_lots"] = lots.get("long_lots")
        target["short_lots"] = lots.get("short_lots")
        target["net_lots"] = lots.get("net_lots")
        target["unrealised_mt"] = lots.get("unrealised_mt")
        target["swap_eod"] = lots.get("swap_eod")
    return summary


def attach_swap_eod(
    summary: dict[str, dict[str, Any]],
    swap_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    """Attach the latest morning rollover amount, not cumulative MT storage."""
    for key, swap in swap_rows.items():
        symbol = text_or_empty(swap.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
            },
        )
        target["swap_eod"] = swap.get("swap_eod")
    return summary


def attach_unrealised_mt(
    summary: dict[str, dict[str, Any]],
    unrealised_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for key, unrealised in unrealised_rows.items():
        symbol = text_or_empty(unrealised.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
            },
        )
        target["unrealised_mt"] = unrealised.get("unrealised_mt")
    return summary


def attach_net_volume(
    summary: dict[str, dict[str, Any]],
    net_volume_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for row in summary.values():
        row["net_volume"] = 0.0
    for key, calculated in net_volume_rows.items():
        symbol = text_or_empty(calculated.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
            },
        )
        target["net_volume"] = calculated.get("net_volume")
    return summary


def fetch_postgres_net_volume_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_table = {41: "base_symbol_41", 51: "base_symbol_51"}.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported Net Volume server: {mt_server}")
    rows = pg_query_with_retry(
        query=postgres_net_volume_sql(mt_server=mt_server, symbol_table=symbol_table),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "net_volume": rounded_or_none(row.get("net_volume"), 6),
        }
    return result


def postgres_net_volume_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        select
            o.symbol,
            sum(
                case
                    when o.cmd = 1 then case when o.cent = 1 then o.volume / 100.0 else o.volume end
                    when o.cmd = 0 then -1 * (case when o.cent = 1 then o.volume / 100.0 else o.volume end)
                    else 0
                end
                * s.contract_size
            ) as net_volume
        from public.base_open o
        join public.{symbol_table} s on s.symbol = o.symbol
        where o.mt_server = {mt_server}
          and o.cmd in (0, 1)
          and coalesce(o.exclude, 0) = 0
        group by o.symbol
        order by o.symbol
    """


def fetch_postgres_unrealised_mt_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_table = {41: "base_symbol_41", 51: "base_symbol_51"}.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported Unrealised MT server: {mt_server}")
    rows = pg_query_with_retry(
        query=postgres_unrealised_mt_sql(mt_server=mt_server, symbol_table=symbol_table),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "unrealised_mt": rounded_or_none(row.get("unrealised_mt"), 6),
        }
    return result


def postgres_unrealised_mt_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        select
            o.symbol,
            sum(
                case
                    when o.cmd = 0 then (ticks.bid - o.open_price)
                    when o.cmd = 1 then (o.open_price - ticks.ask)
                    else 0
                end
                * o.volume
                * s.contract_size
                * ticks.rate
            ) as unrealised_mt
        from public.base_open o
        join public.{symbol_table} s on s.symbol = o.symbol
        join public.t_tick_last ticks on ticks.symbol = o.symbol
        where o.mt_server = {mt_server}
          and o.cmd in (0, 1)
          and coalesce(o.exclude, 0) = 0
        group by o.symbol
        order by o.symbol
    """


def fetch_postgres_swap_eod_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_table = {41: "base_symbol_41", 51: "base_symbol_51"}.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported SWAP EOD MT server: {mt_server}")
    rows = pg_query_with_retry(
        query=postgres_swap_eod_sql(mt_server=mt_server, symbol_table=symbol_table),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "swap_eod": round(number_or_none(row.get("swap_eod")) or 0.0, 6),
        }
    return result


def postgres_swap_eod_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        with params as (
            select
                todaytz()::date as business_date,
                case extract(dow from todaytz()::date)::int
                    when 1 then todaytz()::date - 3
                    when 0 then todaytz()::date - 2
                    else todaytz()::date - 1
                end as settlement_date
        )
        select
            o.symbol,
            sum(
                o.volume
                * s.contract_size
                * power(10::numeric, -s.digits)
                * case
                    when o.cmd = 0 then s.swap_long
                    when o.cmd = 1 then s.swap_short
                    else 0
                  end
                * coalesce(ticks.rate, 1.0)
                * case
                    when s.triple_swap_day = extract(dow from p.settlement_date)::int then 3
                    else 1
                  end
            ) as swap_eod
        from public.base_open o
        cross join params p
        join public.{symbol_table} s on s.symbol = o.symbol
        left join public.t_tick_last ticks on ticks.symbol = o.symbol
        where o.mt_server = {mt_server}
          and o.cmd in (0, 1)
          and coalesce(o.exclude, 0) = 0
          and o.open_time < p.business_date
        group by o.symbol
        order by o.symbol
    """


def fetch_postgres_open_lots_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    rows = pg_query_with_retry(
        query=postgres_open_lots_sql(mt_server=mt_server),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        long_lots = number_or_none(row.get("long_lots")) or 0.0
        short_lots = number_or_none(row.get("short_lots")) or 0.0
        unrealised_mt = number_or_none(row.get("unrealised_mt")) or 0.0
        swap_eod = number_or_none(row.get("swap_eod")) or 0.0
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "long_lots": round(long_lots, 6),
            "short_lots": round(short_lots, 6),
            "net_lots": round(long_lots - short_lots, 6),
            "unrealised_mt": round(unrealised_mt, 6),
            "swap_eod": round(swap_eod, 6),
        }
    return result


def postgres_open_lots_sql(*, mt_server: int) -> str:
    return f"""
        select
            coalesce(nullif(o.core_sym, ''), o.symbol) as symbol,
            sum(
                case when o.cmd = 1
                     then case when o.cent = 1 then o.volume / 100.0 else o.volume end
                     else 0 end
            ) as long_lots,
            sum(
                case when o.cmd = 0
                     then case when o.cent = 1 then o.volume / 100.0 else o.volume end
                     else 0 end
            ) as short_lots,
            sum(case when o.cent = 1 then o.profit / 100.0 else o.profit end) as unrealised_mt,
            sum(case when o.cent = 1 then o.storage / 100.0 else o.storage end) as swap_eod
        from public.base_open o
        where o.mt_server = {mt_server}
          and o.cmd in (0, 1)
          and coalesce(o.exclude, 0) = 0
        group by coalesce(nullif(o.core_sym, ''), o.symbol)
        order by coalesce(nullif(o.core_sym, ''), o.symbol)
    """


def attach_market_snapshot(
    summary: dict[str, dict[str, Any]],
    snapshot_rows: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    for key, row in summary.items():
        snapshot = snapshot_rows.get(key)
        if snapshot is None:
            row["market_volume_usd"] = None
            row["last_quote"] = None
            row["close_lots"] = None
            row["commission"] = None
            continue
        row["market_volume_usd"] = snapshot.get("market_volume_usd")
        row["last_quote"] = snapshot.get("last_quote")
        row["close_lots"] = snapshot.get("close_lots")
        row["commission"] = snapshot.get("commission")
    return summary


def fetch_postgres_market_snapshot(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_tables = {41: "base_symbol_41", 51: "base_symbol_51"}
    symbol_table = symbol_tables.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported market snapshot MT server: {mt_server}")

    rows = pg_query_with_retry(
        query=postgres_market_snapshot_sql(mt_server=mt_server, symbol_table=symbol_table),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "market_volume_usd": rounded_or_none(row.get("market_volume_usd"), 6),
            "last_quote": rounded_or_none(row.get("last_quote"), 6),
            "close_lots": rounded_or_none(row.get("close_lots"), 6),
            "commission": rounded_or_none(row.get("commission"), 6),
        }
    return result


def postgres_market_snapshot_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        with open_summary as (
            select
                o.symbol,
                sum(
                    case
                        when o.cmd = 0 then case when o.cent = 1 then o.volume / 100.0 else o.volume end
                        when o.cmd = 1 then -1 * (case when o.cent = 1 then o.volume / 100.0 else o.volume end)
                        else 0
                    end
                ) as net_open_lots
            from public.base_open o
            where o.mt_server = {mt_server}
              and o.cmd in (0, 1)
            group by o.symbol
        ),
        close_summary as (
            select
                c.symbol,
                sum(case when c.cent = 1 then c.volume / 100.0 else c.volume end) as close_lots,
                sum(case when c.cent = 1 then c.commission / 100.0 else c.commission end) as commission
            from public.base_close_today c
            where c.mt_server = {mt_server}
              and c.cmd in (0, 1)
            group by c.symbol
        ),
        symbols as (
            select symbol from open_summary
            union
            select symbol from close_summary
        )
        select
            keys.symbol,
            case
                when ticks.bid is null or ticks.ask is null then null
                else (ticks.ask + ticks.bid) / 2.0
            end as last_quote,
            case
                when opened.net_open_lots is null
                  or contract.contract_size is null
                  or ticks.bid is null
                  or ticks.ask is null
                  or ticks.rate is null
                then null
                else opened.net_open_lots
                     * contract.contract_size
                     * ((ticks.ask + ticks.bid) / 2.0)
                     * ticks.rate
            end as market_volume_usd,
            coalesce(closed.close_lots, 0) as close_lots,
            coalesce(closed.commission, 0) as commission
        from symbols keys
        left join open_summary opened on opened.symbol = keys.symbol
        left join close_summary closed on closed.symbol = keys.symbol
        left join public.{symbol_table} contract on contract.symbol = keys.symbol
        left join public.t_tick_last ticks on ticks.symbol = keys.symbol
    """


def rounded_or_none(value: Any, digits: int) -> float | None:
    number = number_or_none(value)
    return round(number, digits) if number is not None else None


def attach_unrealised_eod(
    summary: dict[str, dict[str, Any]],
    unrealised_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for key, unrealised in unrealised_rows.items():
        symbol = text_or_empty(unrealised.get("symbol")).strip()
        if not symbol:
            continue
        summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "company_pnl": 0.0,
            },
        )
    for key, row in summary.items():
        unrealised = unrealised_rows.get(key)
        if unrealised is None:
            row["unrealised_eod"] = 0.0
            row["unrealised_eod_invalid_order_count"] = 0
            continue
        row["unrealised_eod"] = unrealised.get("unrealised_eod")
        row["unrealised_eod_invalid_order_count"] = unrealised.get("invalid_order_count")
        row["unrealised_eod_calculated_at"] = unrealised.get("calculated_at")
    return summary


def attach_realised_eod(
    summary: dict[str, dict[str, Any]],
    realised_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for key, realised in realised_rows.items():
        symbol = text_or_empty(realised.get("symbol")).strip()
        if not symbol:
            continue
        summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "company_pnl": 0.0,
            },
        )
    for key, row in summary.items():
        realised = realised_rows.get(key)
        if realised is None:
            row["realised_eod"] = 0.0
            row["realised_eod_invalid_order_count"] = 0
            continue
        row["realised_eod"] = realised.get("realised_eod")
        row["realised_eod_invalid_order_count"] = realised.get("invalid_order_count")
        row["realised_eod_calculated_at"] = realised.get("calculated_at")
    return summary


def fetch_postgres_realised_eod_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_tables = {41: "base_symbol_41", 51: "base_symbol_51"}
    symbol_table = symbol_tables.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported Realised EOD MT server: {mt_server}")

    rows = pg_query_with_retry(
        query=postgres_realised_eod_sql(mt_server=mt_server, symbol_table=symbol_table),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "realised_eod": rounded_or_none(row.get("realised_eod"), 6),
            "invalid_order_count": int(row.get("invalid_order_count") or 0),
            "calculated_at": text_or_empty(row.get("calculated_at")),
        }
    return result


def postgres_realised_eod_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        with params as (
            select todaytz()::date as business_date,
                   clock_timestamp() as calculated_at
        ),
        orders as (
            select
                c.symbol,
                c.cmd,
                case when c.cent = 1 then c.profit / 100.0 else c.profit end as profit,
                c.open_time,
                c.open_price,
                c.close_price,
                case when c.cent = 1 then c.volume / 100.0 else c.volume end as volume_lots,
                s.contract_size,
                tl.rate as exchange_usd,
                daily_quote.bid as last_bid,
                daily_quote.ask as last_ask,
                p.business_date,
                p.calculated_at,
                c.open_time < p.business_date as is_cross_day
            from public.base_close_today c
            cross join params p
            left join public.{symbol_table} s
              on s.symbol = c.symbol
            left join public.mv_symbol_configs sc
              on sc.mt_server = c.mt_server
             and sc.symbol = c.symbol
            left join public.t_tick_last tl
              on tl.symbol = c.symbol
            left join lateral (
                select q.bid, q.ask
                from public.t_tick_daily_quote q
                where q.symbol = c.symbol
                  and q.quote_date < p.business_date
                order by q.quote_date desc
                limit 1
            ) daily_quote on true
            where c.mt_server = {mt_server}
              and c.cmd in (0, 1)
              and coalesce(c.exclude, 0) = 0
              and c.close_time >= p.business_date
              and c.close_time < p.business_date + 1
        ),
        detail as (
            select
                *,
                case
                    when profit = 0 and close_price <> open_price then null
                    when not is_cross_day then null
                    when close_price is null then 'missing_close_price'
                    when volume_lots is null then 'missing_volume'
                    when contract_size is null then 'missing_contract_size'
                    when exchange_usd is null then 'missing_exchange_rate'
                    when last_bid is null or last_ask is null then 'missing_last_daily_quote'
                    else null
                end as data_issue,
                case
                    when profit = 0 and close_price <> open_price then 0
                    when not is_cross_day then profit
                    when cmd = 0 then (close_price - last_bid) * volume_lots * contract_size * exchange_usd
                    when cmd = 1 then (last_ask - close_price) * volume_lots * contract_size * exchange_usd
                end as realised_eod
            from orders
        )
        select
            symbol,
            min(calculated_at) as calculated_at,
            count(*) filter (where data_issue is not null) as invalid_order_count,
            case
                when count(*) filter (where data_issue is not null) > 0 then null
                else sum(realised_eod)
            end as realised_eod
        from detail
        group by symbol
        order by symbol
    """


def attach_realised_mt(
    summary: dict[str, dict[str, Any]],
    realised_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for row in summary.values():
        row["realised_mt"] = 0.0

    for key, realised in realised_rows.items():
        symbol = text_or_empty(realised.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "unrealised_eod": 0.0,
                "realised_mt": 0.0,
                "volume_traded_usd": 0.0,
                "company_pnl": 0.0,
            },
        )
        target["realised_mt"] = realised.get("realised_mt")
        target["realised_mt_invalid_account_count"] = realised.get("invalid_account_count")
        target["realised_mt_daily"] = realised.get("daily")
    return summary


def fetch_postgres_realised_mt_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    user_tables = {41: "base_users_41", 51: "base_users_51"}
    user_table = user_tables.get(mt_server)
    if user_table is None:
        raise ValueError(f"Unsupported Realised MT server: {mt_server}")

    query = postgres_realised_mt_sql(mt_server=mt_server, user_table=user_table)
    rows = pg_query_with_retry(
        query=query,
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        value = number_or_none(row.get("realised_mt"))
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "realised_mt": round(value, 6) if value is not None else None,
            "invalid_account_count": int(row.get("invalid_account_count") or 0),
        }
    return result


def postgres_realised_mt_sql(*, mt_server: int, user_table: str) -> str:
    return f"""
        with detail as (
            select
                coalesce(nullif(c.core_sym, ''), sc.core_sym, c.symbol) as core_sym,
                case when c.cent = 1 then c.profit / 100.0 else c.profit end as adjusted_profit
            from public.base_close_today c
            left join public.mv_symbol_configs sc
              on sc.mt_server = c.mt_server
             and sc.symbol = c.symbol
            where c.mt_server = {mt_server}
              and c.cmd in (0, 1)
              and coalesce(c.exclude, 0) = 0
        )
        select
            core_sym as symbol,
            0 as invalid_account_count,
            sum(adjusted_profit) as realised_mt
        from detail
        group by core_sym
        order by core_sym
    """


def attach_long_vwap(
    summary: dict[str, dict[str, Any]],
    vwap_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for row in summary.values():
        row["long_vwap"] = 0.0
        row["_long_vwap_amount"] = 0.0
        row["_long_vwap_volume"] = 0.0

    for key, vwap in vwap_rows.items():
        symbol = text_or_empty(vwap.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "market_volume_usd": None,
                "last_quote": None,
                "close_lots": 0.0,
                "unrealised_eod": None,
                "realised_eod": None,
                "realised_mt": 0.0,
                "volume_traded_usd": 0.0,
                "commission": 0.0,
                "company_pnl": 0.0,
            },
        )
        target["long_vwap"] = vwap.get("long_vwap")
        target["_long_vwap_amount"] = vwap.get("long_vwap_amount")
        target["_long_vwap_volume"] = vwap.get("long_vwap_volume")
    return summary


def fetch_postgres_long_vwap_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    rows = pg_query_with_retry(
        query=postgres_long_vwap_sql(mt_server=mt_server),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        amount = number_or_none(row.get("long_vwap_amount")) or 0.0
        volume = number_or_none(row.get("long_vwap_volume")) or 0.0
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "long_vwap": round(amount / volume, 6) if volume else 0.0,
            "long_vwap_amount": amount,
            "long_vwap_volume": volume,
        }
    return result


def postgres_long_vwap_sql(*, mt_server: int) -> str:
    return f"""
        select
            coalesce(nullif(c.core_sym, ''), c.symbol) as symbol,
            sum(
                c.open_price
                * case when c.cent = 1 then c.volume / 100.0 else c.volume end
            ) as long_vwap_amount,
            sum(case when c.cent = 1 then c.volume / 100.0 else c.volume end) as long_vwap_volume
        from public.base_close_today c
        where c.mt_server = {mt_server}
          and c.cmd = 0
          and coalesce(c.exclude, 0) = 0
        group by coalesce(nullif(c.core_sym, ''), c.symbol)
        order by coalesce(nullif(c.core_sym, ''), c.symbol)
    """


def attach_short_vwap(
    summary: dict[str, dict[str, Any]],
    vwap_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for row in summary.values():
        row["short_vwap"] = 0.0
        row["_short_vwap_amount"] = 0.0
        row["_short_vwap_volume"] = 0.0

    for key, vwap in vwap_rows.items():
        symbol = text_or_empty(vwap.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "market_volume_usd": None,
                "last_quote": None,
                "close_lots": 0.0,
                "long_vwap": 0.0,
                "_long_vwap_amount": 0.0,
                "_long_vwap_volume": 0.0,
                "unrealised_eod": None,
                "realised_eod": None,
                "realised_mt": 0.0,
                "volume_traded_usd": 0.0,
                "commission": 0.0,
                "company_pnl": 0.0,
            },
        )
        target["short_vwap"] = vwap.get("short_vwap")
        target["_short_vwap_amount"] = vwap.get("short_vwap_amount")
        target["_short_vwap_volume"] = vwap.get("short_vwap_volume")
    return summary


def fetch_postgres_short_vwap_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    rows = pg_query_with_retry(
        query=postgres_short_vwap_sql(mt_server=mt_server),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        amount = number_or_none(row.get("short_vwap_amount")) or 0.0
        volume = number_or_none(row.get("short_vwap_volume")) or 0.0
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "short_vwap": round(amount / volume, 6) if volume else 0.0,
            "short_vwap_amount": amount,
            "short_vwap_volume": volume,
        }
    return result


def postgres_short_vwap_sql(*, mt_server: int) -> str:
    return f"""
        select
            coalesce(nullif(c.core_sym, ''), c.symbol) as symbol,
            sum(
                c.open_price
                * case when c.cent = 1 then c.volume / 100.0 else c.volume end
            ) as short_vwap_amount,
            sum(case when c.cent = 1 then c.volume / 100.0 else c.volume end) as short_vwap_volume
        from public.base_close_today c
        where c.mt_server = {mt_server}
          and c.cmd = 1
          and coalesce(c.exclude, 0) = 0
        group by coalesce(nullif(c.core_sym, ''), c.symbol)
        order by coalesce(nullif(c.core_sym, ''), c.symbol)
    """


def attach_volume_traded_usd(
    summary: dict[str, dict[str, Any]],
    volume_rows: dict[str, dict[str, Any]],
    *,
    source: str,
) -> dict[str, dict[str, Any]]:
    for row in summary.values():
        row["volume_traded_usd"] = 0.0

    for key, volume_row in volume_rows.items():
        symbol = text_or_empty(volume_row.get("symbol")).strip()
        if not symbol:
            continue
        target = summary.setdefault(
            key,
            {
                "symbol": symbol,
                "source": source_display_label(source),
                "source_key": canonical_source_filter(source),
                "net_lots": 0.0,
                "long_lots": 0.0,
                "short_lots": 0.0,
                "net_volume": 0.0,
                "unrealised_eod": 0.0,
                "realised_mt": 0.0,
                "volume_traded_usd": 0.0,
                "company_pnl": 0.0,
            },
        )
        target["volume_traded_usd"] = volume_row.get("volume_traded_usd")
        target["volume_traded_usd_invalid_leg_count"] = volume_row.get("invalid_leg_count")
        target["volume_traded_usd_leg_count"] = volume_row.get("leg_count")
        target["volume_traded_usd_calculated_at"] = volume_row.get("calculated_at")
    return summary


def fetch_postgres_volume_traded_usd_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_tables = {41: "base_symbol_41", 51: "base_symbol_51"}
    user_tables = {41: "base_users_41", 51: "base_users_51"}
    symbol_table = symbol_tables.get(mt_server)
    user_table = user_tables.get(mt_server)
    if symbol_table is None or user_table is None:
        raise ValueError(f"Unsupported Volume Traded USD server: {mt_server}")

    query = postgres_volume_traded_usd_sql(
        mt_server=mt_server,
        symbol_table=symbol_table,
        user_table=user_table,
    )
    rows = pg_query_with_retry(
        query=query,
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        value = number_or_none(row.get("volume_traded_usd"))
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "volume_traded_usd": round(value, 6) if value is not None else None,
            "invalid_leg_count": int(row.get("invalid_leg_count") or 0),
            "leg_count": int(row.get("leg_count") or 0),
            "calculated_at": text_or_empty(row.get("calculated_at")),
        }
    return result


def postgres_volume_traded_usd_sql(*, mt_server: int, symbol_table: str, user_table: str) -> str:
    return f"""
        with params as (
            select todaytz()::date as business_date,
                   clock_timestamp() as calculated_at
        ),
        closed_orders as (
            select
                c.symbol,
                coalesce(c.core_sym, sc.core_sym, c.symbol) as core_sym,
                coalesce(c.cent, u.cent) as cent,
                c.volume,
                c.open_time,
                c.open_price,
                c.close_time,
                c.close_price,
                s.contract_size,
                tl.rate as exchange_usd,
                p.business_date,
                p.calculated_at
            from public.base_close_today c
            cross join params p
            left join public.{user_table} u
              on u.login = c.login
            left join public.{symbol_table} s
              on s.symbol = c.symbol
            left join public.mv_symbol_configs sc
              on sc.mt_server = c.mt_server
             and sc.symbol = c.symbol
            left join public.t_tick_last tl
              on tl.symbol = c.symbol
            where c.mt_server = {mt_server}
              and c.cmd in (0, 1)
              and coalesce(c.exclude, u.exclude, 0) = 0
              and c.close_time >= p.business_date
              and c.close_time < p.business_date + 1
        ),
        trade_legs as (
            select
                coalesce(o.core_sym, sc.core_sym, o.symbol) as core_sym,
                coalesce(o.cent, u.cent) as cent,
                o.volume,
                o.open_price as trade_price,
                s.contract_size,
                tl.rate as exchange_usd,
                p.calculated_at
            from public.base_open o
            cross join params p
            left join public.{user_table} u
              on u.login = o.login
            left join public.{symbol_table} s
              on s.symbol = o.symbol
            left join public.mv_symbol_configs sc
              on sc.mt_server = o.mt_server
             and sc.symbol = o.symbol
            left join public.t_tick_last tl
              on tl.symbol = o.symbol
            where o.mt_server = {mt_server}
              and o.cmd in (0, 1)
              and coalesce(o.exclude, u.exclude, 0) = 0
              and o.open_time >= p.business_date
              and o.open_time < p.business_date + 1

            union all

            select
                core_sym,
                cent,
                volume,
                open_price as trade_price,
                contract_size,
                exchange_usd,
                calculated_at
            from closed_orders
            where open_time >= business_date
              and open_time < business_date + 1

            union all

            select
                core_sym,
                cent,
                volume,
                close_price as trade_price,
                contract_size,
                exchange_usd,
                calculated_at
            from closed_orders
        ),
        detail as (
            select
                *,
                case
                    when volume is null then 'missing_volume'
                    when trade_price is null then 'missing_trade_price'
                    when contract_size is null then 'missing_contract_size'
                    when exchange_usd is null then 'missing_exchange_rate'
                    else null
                end as data_issue,
                case
                    when volume is not null
                     and trade_price is not null
                     and contract_size is not null
                     and exchange_usd is not null
                        then (case when cent = 1 then volume / 100.0 else volume end)
                           * contract_size
                           * trade_price
                           * exchange_usd
                end as volume_traded_usd
            from trade_legs
        )
        select
            core_sym as symbol,
            min(calculated_at) as calculated_at,
            count(*) as leg_count,
            count(*) filter (where data_issue is not null) as invalid_leg_count,
            case
                when count(*) filter (where data_issue is not null) > 0 then null
                else sum(volume_traded_usd)
            end as volume_traded_usd
        from detail
        group by core_sym
        order by core_sym
    """


def attach_company_pnl(summary: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    for row in summary.values():
        unrealised_invalid = int(row.get("unrealised_eod_invalid_order_count") or 0)
        realised_invalid = int(row.get("realised_eod_invalid_order_count") or 0)
        if unrealised_invalid or realised_invalid:
            row["company_pnl"] = None
            continue
        row["company_pnl"] = round(
            (number_or_none(row.get("unrealised_eod")) or 0.0)
            + (number_or_none(row.get("realised_eod")) or 0.0),
            6,
        )
    return summary


def attach_profit_per_million(summary: dict[str, dict[str, Any]], denominator_rows: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    for key, row in summary.items():
        calculated = denominator_rows.get(key) or {}
        denominator = number_or_none(calculated.get("per_million_sum")) or 0.0
        day_pnl = number_or_none(row.get("company_pnl")) or 0.0
        row["_day_pnl"] = day_pnl
        row["_per_million_sum"] = denominator
        row["profit_per_million"] = day_pnl / denominator * 1_000_000 if denominator else 0.0
    return summary


def fetch_postgres_per_million_summary(*, mt_server: int, source: str, include_source_dimension: bool) -> dict[str, dict[str, Any]]:
    symbol_table = {41: "base_symbol_41", 51: "base_symbol_51"}.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported Profit per Million server: {mt_server}")
    rows = pg_query_with_retry(
        query=postgres_per_million_sql(mt_server=mt_server, symbol_table=symbol_table),
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )
    return {
        overview_compare_key(row["symbol"], source if include_source_dimension else None): {
            "symbol": row["symbol"],
            "per_million_sum": number_or_none(row.get("per_million_sum")) or 0.0,
        }
        for row in rows if text_or_empty(row.get("symbol")).strip()
    }


def postgres_per_million_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        with params as (
            select todaytz()::date as business_date
        ),
        legs as (
            select
                o.symbol,
                o.volume as volume_lots,
                o.open_price as price,
                s.contract_size,
                coalesce(ticks.rate, 1.0) as exchange_usd
            from public.base_open o
            cross join params p
            left join public.{symbol_table} s on s.symbol = o.symbol
            left join public.t_tick_last ticks on ticks.symbol = o.symbol
            where o.mt_server = {mt_server}
              and o.cmd in (0, 1)
              and coalesce(o.exclude, 0) = 0
              and o.open_time < p.business_date + 1

            union all

            select
                c.symbol,
                c.volume,
                c.open_price,
                s.contract_size,
                coalesce(ticks.rate, 1.0)
            from public.base_close_today c
            cross join params p
            left join public.{symbol_table} s on s.symbol = c.symbol
            left join public.t_tick_last ticks on ticks.symbol = c.symbol
            where c.mt_server = {mt_server}
              and c.cmd in (0, 1)
              and coalesce(c.exclude, 0) = 0
              and c.open_time >= p.business_date
              and c.open_time < p.business_date + 1
              and c.close_time >= p.business_date
              and c.close_time < p.business_date + 1

            union all

            select
                c.symbol,
                c.volume,
                c.close_price,
                s.contract_size,
                coalesce(ticks.rate, 1.0)
            from public.base_close_today c
            cross join params p
            left join public.{symbol_table} s on s.symbol = c.symbol
            left join public.t_tick_last ticks on ticks.symbol = c.symbol
            where c.mt_server = {mt_server}
              and c.cmd in (0, 1)
              and coalesce(c.exclude, 0) = 0
              and c.close_time >= p.business_date
              and c.close_time < p.business_date + 1
        )
        select
            symbol,
            sum(volume_lots * contract_size * price * exchange_usd) as per_million_sum
        from legs
        where volume_lots is not null
          and contract_size is not null
          and price is not null
        group by symbol
        order by symbol
    """


def fetch_postgres_unrealised_eod_summary(
    *,
    mt_server: int,
    source: str,
    include_source_dimension: bool,
) -> dict[str, dict[str, Any]]:
    symbol_tables = {41: "base_symbol_41", 51: "base_symbol_51"}
    symbol_table = symbol_tables.get(mt_server)
    if symbol_table is None:
        raise ValueError(f"Unsupported Unrealised EOD MT server: {mt_server}")

    query = postgres_unrealised_eod_sql(mt_server=mt_server, symbol_table=symbol_table)
    rows = pg_query_with_retry(
        query=query,
        host=settings.safu_test_db_host,
        port=settings.safu_test_db_port,
        dbname=settings.safu_test_db_name,
        user=settings.safu_test_db_user,
        password=settings.safu_test_db_password,
    )

    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        symbol = text_or_empty(row.get("symbol")).strip()
        if not symbol:
            continue
        value = number_or_none(row.get("unrealised_eod"))
        key = overview_compare_key(symbol, source if include_source_dimension else None)
        result[key] = {
            "symbol": symbol,
            "unrealised_eod": round(value, 6) if value is not None else None,
            "invalid_order_count": int(row.get("invalid_order_count") or 0),
            "calculated_at": text_or_empty(row.get("calculated_at")),
        }
    return result


def postgres_unrealised_eod_sql(*, mt_server: int, symbol_table: str) -> str:
    return f"""
        with params as (
            select todaytz()::date as business_date,
                   clock_timestamp() as calculated_at
        ),
        orders as (
            select
                o.pos,
                o.cmd,
                o.symbol,
                o.open_time,
                o.open_price,
                o.volume as volume_lots,
                s.contract_size,
                tl.bid as current_bid,
                tl.ask as current_ask,
                tl.rate as exchange_usd,
                daily_quote.bid as last_bid,
                daily_quote.ask as last_ask,
                p.business_date,
                p.calculated_at,
                o.open_time < p.business_date as is_cross_day
            from public.base_open o
            cross join params p
            left join public.{symbol_table} s
              on s.symbol = o.symbol
            left join public.t_tick_last tl
              on tl.symbol = o.symbol
            left join lateral (
                select q.bid, q.ask
                from public.t_tick_daily_quote q
                where q.symbol = o.symbol
                  and q.quote_date < p.business_date
                order by q.quote_date desc
                limit 1
            ) daily_quote on true
            where o.exclude = 0
              and o.mt_server = {mt_server}
              and o.cmd in (0, 1)
        ),
        calculated as (
            select
                *,
                case
                    when current_bid is null or current_ask is null then 'missing_current_quote'
                    when contract_size is null then 'missing_contract_size'
                    when exchange_usd is null then 'missing_exchange_rate'
                    when is_cross_day and (last_bid is null or last_ask is null) then 'missing_last_daily_quote'
                    else null
                end as data_issue,
                case
                    when cmd = 0 and not is_cross_day then current_bid - open_price
                    when cmd = 1 and not is_cross_day then open_price - current_ask
                    when cmd = 0 and is_cross_day then current_bid - last_bid
                    when cmd = 1 and is_cross_day then last_ask - current_ask
                end as price_diff
            from orders
        ),
        detail as (
            select
                *,
                case
                    when data_issue is null
                        then price_diff * volume_lots * contract_size * exchange_usd
                end as unrealised_eod
            from calculated
        )
        select
            symbol,
            min(calculated_at) as calculated_at,
            count(*) filter (where data_issue is not null) as invalid_order_count,
            case
                when count(*) filter (where data_issue is not null) > 0 then null
                else sum(unrealised_eod)
            end as unrealised_eod
        from detail
        group by symbol
        order by symbol
    """


def build_compare_rows(safu_rows: dict[str, dict[str, Any]], db_rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol_key in sorted(set(safu_rows) | set(db_rows)):
        safu = safu_rows.get(symbol_key)
        db = db_rows.get(symbol_key)
        diffs = compare_symbol_rows(safu, db)
        result = "PASS" if not diffs else "FAIL"
        rows.append(
            {
                "key": symbol_key,
                "symbol": (safu or db or {}).get("symbol") or symbol_key,
                "source": source_display_label((safu or db or {}).get("source") or (safu or db or {}).get("source_key") or ""),
                "result": result,
                "safu": safu,
                "db": db,
                "diffs": diffs,
                "message": "通过" if result == "PASS" else f"{len(diffs)} 个字段不一致",
            }
        )
    rows.sort(key=lambda row: (0 if row["result"] == "FAIL" else 1, str(row.get("symbol") or ""), str(row.get("source") or "")))
    return rows


def skip_rows_missing_from_safu(
    safu_rows: dict[str, dict[str, Any]],
    db_rows: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    comparable_safu_rows = dict(safu_rows)
    comparable_db_rows = dict(db_rows)
    skipped_rows: list[dict[str, Any]] = []

    for symbol_key in sorted(set(db_rows) - set(safu_rows)):
        db = db_rows[symbol_key]
        skipped_rows.append(
            {
                "key": symbol_key,
                "symbol": db.get("symbol") or symbol_key,
                "source": source_display_label(db.get("source") or db.get("source_key") or ""),
                "reason": "safu_symbol_missing",
                "message": "Safu Overview WebSocket 未返回该 Symbol + Source，跳过 DB 对比",
                "safu": None,
                "db": db,
            }
        )
        comparable_db_rows.pop(symbol_key, None)

    return comparable_safu_rows, comparable_db_rows, skipped_rows


def skip_mt5_rows_without_current_trade(
    safu_rows: dict[str, dict[str, Any]],
    db_rows: dict[str, dict[str, Any]],
    *,
    source_filter: str,
    include_source_dimension: bool,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    comparable_safu_rows = dict(safu_rows)
    comparable_db_rows = dict(db_rows)
    skipped_rows: list[dict[str, Any]] = []

    # With ALL sources merged into one symbol row, an absent MT5 component
    # cannot be distinguished safely from an existing MT4 component.
    if source_filter != SOURCE_MT5 and not include_source_dimension:
        return comparable_safu_rows, comparable_db_rows, skipped_rows

    for symbol_key in sorted(set(safu_rows) | set(db_rows)):
        safu = safu_rows.get(symbol_key)
        db = db_rows.get(symbol_key)
        row = safu or db or {}
        row_source = overview_source_key(row.get("source_key") or row.get("source") or source_filter)
        if row_source != SOURCE_MT5 or (safu is not None and db is not None):
            continue

        reason = "safu_no_current_trade" if safu is None else "db_no_current_trade"
        skipped_rows.append(
            {
                "key": symbol_key,
                "symbol": row.get("symbol") or symbol_key,
                "source": source_display_label(row.get("source") or row_source),
                "reason": reason,
                "message": (
                    "Safu MT5 无该品种当前交易，跳过对比"
                    if safu is None
                    else "MT5 数据库无该品种当前持仓，跳过对比"
                ),
                "safu": safu,
                "db": db,
            }
        )
        comparable_safu_rows.pop(symbol_key, None)
        comparable_db_rows.pop(symbol_key, None)

    return comparable_safu_rows, comparable_db_rows, skipped_rows


def compare_symbol_rows(safu: dict[str, Any] | None, db: dict[str, Any] | None) -> list[dict[str, Any]]:
    if safu is None:
        return [{"field": "symbol", "safu": "missing", "db": db.get("symbol") if db else "", "diff": None, "tolerance": None, "message": "Safu Overview 未返回该 symbol"}]
    if db is None:
        return [{"field": "symbol", "safu": safu.get("symbol"), "db": "missing", "diff": None, "tolerance": None, "message": "DB 未找到该 symbol"}]

    source = overview_source_key(safu.get("source_key") or safu.get("source") or db.get("source_key") or db.get("source"))
    diffs: list[dict[str, Any]] = []
    for field in COMPARE_FIELDS:
        safu_raw_value = number_or_none(safu.get(field))
        db_raw_value = number_or_none(db.get(field))
        if field == "net_volume" and db_raw_value is None:
            continue
        if field in {"market_volume_usd", "last_quote", "close_lots", "unrealised_eod", "realised_eod", "unrealised_mt", "realised_mt", "swap_eod", "volume_traded_usd", "commission", "company_pnl"} and db_raw_value is None:
            comparison_mode = overview_comparison_mode(field, source=source)
            diffs.append(
                {
                    "field": field,
                    "label": FIELD_LABELS[field],
                    "safu": round(safu_raw_value or 0.0, 6),
                    "db": None,
                    "diff": None,
                    "comparison_mode": comparison_mode,
                    "tolerance": FIELD_TOLERANCES[field],
                    "message": f"{FIELD_LABELS[field]} 数据库计算不可用",
                }
            )
            continue
        safu_value = round(safu_raw_value or 0.0, 6)
        db_value = round(db_raw_value or 0.0, 6)
        comparison_mode = overview_comparison_mode(field, source=source)
        safu_comparison_value = abs(safu_value) if comparison_mode == "absolute_value" else safu_value
        db_comparison_value = (
            -db_value
            if comparison_mode == "inverse_sign"
            else abs(db_value) if comparison_mode == "absolute_value" else db_value
        )
        diff_value = round(safu_comparison_value - db_comparison_value, 6)
        tolerance_ratio = FIELD_RELATIVE_TOLERANCES.get(field)
        tolerance = (
            max(abs(db_comparison_value) * tolerance_ratio, 0.000001)
            if tolerance_ratio is not None
            else FIELD_TOLERANCES[field]
        )
        if abs(diff_value) > tolerance:
            diffs.append(
                {
                    "field": field,
                    "label": FIELD_LABELS[field],
                    "safu": safu_value,
                    "db": db_value,
                    "diff": diff_value,
                    "raw_diff": round(safu_value - db_value, 6),
                    "db_comparison_value": db_comparison_value,
                    "comparison_mode": comparison_mode,
                    "tolerance": tolerance,
                    "tolerance_mode": "relative" if tolerance_ratio is not None else "absolute",
                    "tolerance_ratio": tolerance_ratio,
                    "message": (
                        f"{FIELD_LABELS[field]} 反号口径不一致"
                        if comparison_mode == "inverse_sign"
                        else f"{FIELD_LABELS[field]} 绝对值不一致"
                        if comparison_mode == "absolute_value"
                        else (
                            f"{FIELD_LABELS[field]} 超出相对容差 {tolerance_ratio * 100:.4f}%"
                            if tolerance_ratio is not None
                            else f"{FIELD_LABELS[field]} 不一致"
                        )
                    ),
                }
            )
    return diffs


def overview_comparison_mode(field: str, *, source: str = "") -> str:
    if field in ABSOLUTE_VALUE_COMPARE_FIELDS:
        return "absolute_value"
    if field in INVERSE_SIGN_COMPARE_FIELDS:
        return "inverse_sign"
    return "direct"


def write_websocket_artifact(run_id: str, frames: list[dict[str, Any]], parsed_rows: list[dict[str, Any]]) -> str:
    run_dir = Path(settings.artifact_dir) / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "safu_overview_websocket_frames.json"
    payload = {
        "run_id": run_id,
        "frame_count": len(frames),
        "parsed_row_count": len(parsed_rows),
        "frames": frames,
        "parsed_rows": parsed_rows,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def frame_samples(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    samples = []
    for frame in frames[:8]:
        payload = text_or_empty(frame.get("payload"))
        frame_type = text_or_empty(frame.get("frame_type") or "text")
        event_name = socketio_event_name(json_loads_loose(payload)) if payload else text_or_empty(frame.get("decoded_event"))
        preview = text_or_empty(frame.get("decoded_preview") or frame.get("sample") or payload)
        samples.append(
            {
                "index": frame.get("index"),
                "size": frame.get("size"),
                "type": frame_type,
                "event": event_name,
                "sample": preview[:1200],
                "hex_prefix": frame.get("hex_prefix") or "",
            }
        )
    return samples


def safu_overview_base_url() -> str:
    return str(settings.safurisk_test_base_url or settings.safurisk_base_url).rstrip("/")


def safu_overview_page_url() -> str:
    # Overview is the authenticated root route in the current Safurisk build.
    # /dashboard/overview renders the application's 404 page.
    return f"{safu_overview_base_url()}/"


def safu_overview_storage_state_path() -> Path:
    return Path(settings.safurisk_test_storage_state_path or settings.safurisk_storage_state_path)


def websocket_auth_error(frames: list[dict[str, Any]]) -> str | None:
    for frame in frames:
        payload = text_or_empty(frame.get("payload"))
        if "auth:error" not in payload and "Invalid token" not in payload:
            continue
        obj = json_loads_loose(payload)
        if isinstance(obj, list) and obj and obj[0] == "auth:error":
            detail = obj[1] if len(obj) > 1 and isinstance(obj[1], dict) else {}
            message = detail.get("message") or detail.get("msg") or "Invalid token"
            code = detail.get("code")
            return f"Safurisk 登录态无效或已过期，请重新登录 Safu 并刷新 .auth/。WebSocket auth error code={code}: {message}"
        return "Safurisk 登录态无效或已过期，请重新登录 Safu 并刷新 .auth/。WebSocket auth error: Invalid token"
    return None


def first_present(row: dict[str, Any], keys: list[str]) -> Any:
    by_lower = {str(key).strip().lower(): value for key, value in row.items()}
    by_canonical = {canonical_key(key): value for key, value in row.items()}
    for key in keys:
        if key in row:
            return row[key]
        normalized = key.strip().lower()
        if normalized in by_lower:
            return by_lower[normalized]
        canonical = canonical_key(key)
        if canonical in by_canonical:
            return by_canonical[canonical]
    return None


def first_non_empty_present(row: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = first_present(row, [key])
        if value not in {None, ""}:
            return value
    return None


def canonical_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).strip().lower())


def number_or_none(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, str):
        value = value.replace(",", "").replace("%", "").strip()
        if not value or value in {"-", "--"}:
            return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def text_or_empty(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def canonical_source_filter(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return SOURCE_ALL
    normalized = re.sub(r"[^A-Z0-9]+", "", raw.upper())
    if normalized in {"ALL", "全部", "SOURCEALL"}:
        return SOURCE_ALL
    if normalized in {"MT4", "MT4LIVE"}:
        return SOURCE_MT4
    if normalized in {"MT5", "MT5LIVE"}:
        return SOURCE_MT5
    return SOURCE_ALL


def canonical_overview_group_by(values: list[str] | None) -> list[str]:
    raw_values = values if isinstance(values, list) else SAFURISK_OVERVIEW_GROUP_BY
    dimensions: list[str] = []
    aliases = {
        "coresym": "coreSym",
        "coreSym": "coreSym",
        "symbol": "symbol",
        "source": "source",
    }
    for value in raw_values:
        raw = str(value or "").strip()
        key = aliases.get(raw) or aliases.get(raw.lower())
        if not key or key in dimensions:
            continue
        dimensions.append(key)
    if not any(dimension in dimensions for dimension in {"symbol", "coreSym"}):
        dimensions.insert(0, "symbol")
    return [dimension for dimension in dimensions if dimension in OVERVIEW_DIMENSION_OPTIONS]


def overview_compare_key(symbol: Any, source: Any | None = None) -> str:
    symbol_key = text_or_empty(symbol).strip().upper()
    source_key = overview_source_key(source) if source else ""
    return f"{symbol_key}::{source_key}" if source_key and source_key != SOURCE_ALL else symbol_key


def overview_source_key(value: Any) -> str:
    canonical = canonical_source_filter(value)
    if canonical != SOURCE_ALL:
        return canonical
    raw = text_or_empty(value).strip()
    if not raw:
        return SOURCE_ALL
    return re.sub(r"[^A-Z0-9]+", "", raw.upper()) or SOURCE_ALL


def source_display_label(value: Any) -> str:
    canonical = canonical_source_filter(value)
    if canonical == SOURCE_MT4:
        return "MT4 LIVE"
    if canonical == SOURCE_MT5:
        return "MT5 LIVE"
    raw = text_or_empty(value).strip()
    return raw or "全部"


def db_source_label(source: str) -> str:
    if source == SOURCE_MT4:
        return "MT4 mt4_report.MT4_TRADES"
    if source == SOURCE_MT5:
        return "MT5 mt5_report.mt5_positions"
    return "MT4 mt4_report.MT4_TRADES + MT5 mt5_report.mt5_positions"


def safurisk_source_request_label(source: str) -> str:
    if source == SOURCE_MT4:
        return "MT4Live(41)"
    if source == SOURCE_MT5:
        return "MT5Live(51)"
    return "ALL"


def _validate_db_config_for_source(source: str) -> None:
    if source in {SOURCE_ALL, SOURCE_MT4} and (not settings.mt_db_host or not settings.mt_db_user or not settings.mt_db_password):
        raise ValueError("MT4 DB config missing. Required env: MT_DB_HOST, MT_DB_USER, MT_DB_PASSWORD.")
    if source in {SOURCE_ALL, SOURCE_MT5} and (not mt5_db_host() or not mt5_db_user() or not mt5_db_password()):
        raise ValueError(
            "MT5 DB config missing. Required env: MYSQL_MT5_1_HOST, MYSQL_MT5_1_USER, MYSQL_MT5_1_PASSWORD "
            "or fallback MT_DB_HOST, MT_DB_USER, MT_DB_PASSWORD."
        )
