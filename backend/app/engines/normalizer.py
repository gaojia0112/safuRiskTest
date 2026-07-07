from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TimeSeriesPoint:
    time: int
    value: float


@dataclass(frozen=True)
class NormalizedSeries:
    system: str
    dataset: str
    target_id: str
    login: str
    server: str
    symbol: str
    source_count: int | None
    points: list[TimeSeriesPoint]
    metadata: dict[str, Any]


def normalize_safurisk_time_decay(response: dict[str, Any], target: dict[str, Any]) -> NormalizedSeries:
    ensure_business_success(response, "Safurisk")
    response = _unwrap_safurisk_chart_payload(response)
    if _has_series_shape(response):
        return normalize_series_time_decay_response(
            response=response,
            target=target,
            system="safurisk",
            dataset="safurisk_time_decay_curve",
            server=str(target["safurisk_mt"]),
        )
    x_axis = response.get("x_axis") or []
    average = (response.get("data") or {}).get("average") or []
    if len(x_axis) != len(average):
        raise ValueError(f"Safurisk x_axis length {len(x_axis)} != average length {len(average)}")

    points = [
        TimeSeriesPoint(time=parse_time_label(time_label), value=float(value))
        for time_label, value in zip(x_axis, average)
    ]
    trades = (response.get("data") or {}).get("all") or []
    symbol_counts = _safurisk_symbol_counts(response)
    return NormalizedSeries(
        system="safurisk",
        dataset="safurisk_time_decay_curve",
        target_id=str(target["target_id"]),
        login=str(target["login"]),
        server=str(target["safurisk_mt"]),
        symbol=str(target["symbol"]),
        source_count=len(trades),
        points=points,
        metadata={
            "x_axis_points": len(x_axis),
            "trade_count": len(trades),
            "symbol_count": symbol_counts.get(str(target["symbol"]).upper()),
            "symbols": symbol_counts,
        },
    )


def normalize_riskhub_time_decay(response: dict[str, Any], target: dict[str, Any]) -> NormalizedSeries:
    ensure_business_success(response, "RiskHub")
    symbol = str(target["symbol"])
    if "x_axis" in response and "data" in response and isinstance((response.get("data") or {}).get("average"), list):
        return normalize_x_axis_time_decay_response(
            response=response,
            target=target,
            system="riskhub",
            dataset="riskhub_time_decay_curve",
            server=str(target["riskhub_server_id"]),
        )

    return normalize_series_time_decay_response(
        response=response,
        target=target,
        system="riskhub",
        dataset="riskhub_time_decay_curve",
        server=str(target["riskhub_server_id"]),
    )


def normalize_series_time_decay_response(
    response: dict[str, Any],
    target: dict[str, Any],
    system: str,
    dataset: str,
    server: str,
) -> NormalizedSeries:
    symbol = str(target["symbol"])
    series_list = ((response.get("data") or {}).get("series") or response.get("series") or [])
    series = next((item for item in series_list if str(item.get("name")).upper() == symbol.upper()), None)
    if series is None:
        available = [str(item.get("name")) for item in series_list if item.get("name") is not None]
        suffix = f"; available={available}" if available else ""
        raise ValueError(f"{system} response has no exact series for symbol={symbol}{suffix}")

    raw_points = series.get("data") or []
    points = [
        TimeSeriesPoint(time=parse_time_label(item["time"]), value=float(item["value"]))
        for item in raw_points
    ]
    return NormalizedSeries(
        system=system,
        dataset=dataset,
        target_id=str(target["target_id"]),
        login=str(target["login"]),
        server=server,
        symbol=symbol,
        source_count=int(series["count"]) if series.get("count") is not None else None,
        points=points,
        metadata={
            "response_shape": "series",
            "series_name": series.get("name"),
            "series_count": series.get("count"),
            "series_points": len(raw_points),
        },
    )


def normalize_x_axis_time_decay_response(
    response: dict[str, Any],
    target: dict[str, Any],
    system: str,
    dataset: str,
    server: str,
) -> NormalizedSeries:
    x_axis = response.get("x_axis") or []
    average = (response.get("data") or {}).get("average") or []
    if len(x_axis) != len(average):
        raise ValueError(f"{system} x_axis length {len(x_axis)} != average length {len(average)}")
    trades = (response.get("data") or {}).get("all") or []
    return NormalizedSeries(
        system=system,
        dataset=dataset,
        target_id=str(target["target_id"]),
        login=str(target["login"]),
        server=server,
        symbol=str(target["symbol"]),
        source_count=len(trades) if isinstance(trades, list) else None,
        points=[
            TimeSeriesPoint(time=parse_time_label(time_label), value=float(value))
            for time_label, value in zip(x_axis, average)
        ],
        metadata={
            "response_shape": "x_axis_average",
            "x_axis_points": len(x_axis),
            "trade_count": len(trades) if isinstance(trades, list) else None,
        },
    )


def _unwrap_safurisk_chart_payload(response: dict[str, Any]) -> dict[str, Any]:
    data = response.get("data")
    if not isinstance(data, dict):
        return response
    if "x_axis" in data or isinstance(data.get("series"), list):
        return data
    return response


def _safurisk_symbol_counts(response: dict[str, Any]) -> dict[str, int]:
    raw_symbols = response.get("_symbols")
    if not isinstance(raw_symbols, list):
        return {}
    result: dict[str, int] = {}
    for item in raw_symbols:
        if not isinstance(item, dict):
            continue
        symbol = item.get("symbol")
        count = item.get("count")
        if symbol is None or count is None:
            continue
        try:
            result[str(symbol).upper()] = int(count)
        except (TypeError, ValueError):
            continue
    return result


def ensure_business_success(response: dict[str, Any], system: str) -> None:
    if "code" not in response:
        return
    code = response.get("code")
    if code in {0, 200, "0", "200"}:
        return
    message = response.get("message") or response.get("msg") or "unknown error"
    raise ValueError(f"{system} API business error code={code}: {message}")


def _has_series_shape(response: dict[str, Any]) -> bool:
    return isinstance((response.get("data") or {}).get("series"), list) or isinstance(response.get("series"), list)


def parse_time_label(value: Any) -> int:
    text = str(value).strip()
    match = re.match(r"^(-?\d+)\s*s?$", text)
    if not match:
        raise ValueError(f"Unsupported time label: {value}")
    return int(match.group(1))
