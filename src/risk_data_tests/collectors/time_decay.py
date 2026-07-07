from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from playwright.sync_api import Locator, Page, Response

from risk_data_tests.normalizers import normalize_column_names


@dataclass(frozen=True)
class TimeDecayQuery:
    login: str
    mt: str
    symbol: str
    side: str
    position: str
    start_time: str
    end_time: str


@dataclass(frozen=True)
class TimeDecayCapture:
    system: str
    screenshot_path: Path
    responses_path: Path
    best_series_path: Path | None
    candidates_dir: Path
    filters_path: Path


class JsonResponseRecorder:
    def __init__(self, page: Page, url_pattern: str = r".*") -> None:
        self.page = page
        self.url_regex = re.compile(url_pattern, re.I)
        self.responses: list[dict[str, Any]] = []

    def __enter__(self) -> "JsonResponseRecorder":
        self.page.on("response", self._on_response)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.page.remove_listener("response", self._on_response)

    def _on_response(self, response: Response) -> None:
        if not self.url_regex.search(response.url):
            return
        try:
            content_type = response.headers.get("content-type", "")
            if "json" not in content_type.lower() and not re.search(
                r"time|decay|trade|chart|kline|candle|account", response.url, re.I
            ):
                return
            data = response.json()
        except Exception:
            return

        self.responses.append(
            {
                "url": response.url,
                "status": response.status,
                "json": data,
            }
        )


class SafuriskTimeDecayCollector:
    def __init__(self, page: Page, base_url: str, step_delay_ms: int = 0) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")
        self.step_delay_ms = step_delay_ms

    def capture(self, query: TimeDecayQuery, artifacts_dir: Path) -> TimeDecayCapture:
        url = f"{self.base_url}/dashboard/account-details?login={query.login}&mt={query.mt}"
        system_dir = artifacts_dir / "safurisk"
        system_dir.mkdir(parents=True, exist_ok=True)

        with JsonResponseRecorder(self.page) as recorder:
            self.page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            self.page.wait_for_timeout(2500)
            self._pause()
            self._click_tab("Trades")
            self._pause()
            self._scroll_to_time_decay()
            self._pause()
            self._set_time_range(query.start_time, query.end_time)
            self._set_symbol(query.symbol)
            if query.side != "Default":
                self._set_side(query.side)
            if query.position != "Default":
                self._set_position(query.position)
            self._submit()
            self.page.wait_for_timeout(2500)

        return write_time_decay_capture(
            system="safurisk",
            page=self.page,
            responses=recorder.responses,
            system_dir=system_dir,
            preferred_series_name=query.symbol,
        )

    def _click_tab(self, text: str) -> None:
        tab = first_visible_locator(
            [
                self.page.locator(".mc-tabs-tab").filter(has_text=text),
                self.page.get_by_role("tab", name=re.compile(re.escape(text), re.I)),
            ]
        )
        if tab is None:
            raise RuntimeError(f"Could not find Safurisk tab: {text}")
        tab.click(force=True)
        try:
            self.page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            pass
        self.page.wait_for_timeout(1500)

    def _scroll_to_time_decay(self) -> None:
        time_decay = first_visible_locator(
            [
                self.page.locator(".card-container").filter(has_text="Time Decay"),
                self.page.get_by_text("Time Decay", exact=True),
            ]
        )
        if time_decay is None:
            raise RuntimeError("Could not find Safurisk Time Decay section.")
        time_decay.scroll_into_view_if_needed()
        self.page.wait_for_timeout(800)

    def _click_text(self, text: str) -> None:
        candidates = [
            self.page.get_by_role("tab", name=re.compile(re.escape(text), re.I)),
            self.page.get_by_role("button", name=re.compile(re.escape(text), re.I)),
            self.page.get_by_text(text, exact=True),
            self.page.get_by_text(re.compile(re.escape(text), re.I)),
        ]
        locator = first_visible_locator(candidates)
        if locator is None:
            raise RuntimeError(f"Could not find Safurisk control: {text}")
        locator.click()
        self.page.wait_for_load_state("networkidle", timeout=30_000)

    def _set_time_range(self, start_time: str, end_time: str) -> None:
        fill_safurisk_time_range(self.page, start_time, end_time)

    def _set_symbol(self, symbol: str) -> None:
        time_decay_symbol_container = first_visible_locator(
            [
                self.page.locator(".time-decay-symbol"),
                self.page.locator(".ant-select").filter(has_text=re.compile(r"Symbol\s*:", re.I)),
            ]
        )
        if time_decay_symbol_container is None:
            select_filter_value(self.page, "Symbol", symbol)
            return

        time_decay_symbol = first_visible_locator(
            [
                time_decay_symbol_container.locator(".ant-select").filter(
                    has_text=re.compile(r"Symbol\s*:", re.I)
                ),
                time_decay_symbol_container.locator(".ant-select"),
                time_decay_symbol_container,
            ]
        )
        if time_decay_symbol is None:
            raise RuntimeError("Could not find Safurisk Time Decay symbol selector.")
        time_decay_symbol.click(force=True)
        self._pause()
        self._clear_time_decay_symbols(time_decay_symbol_container)
        if self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").count() == 0:
            time_decay_symbol.click(force=True)
            self.page.wait_for_timeout(500)
        option = first_visible_locator(
            [
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(
                    re.compile(rf"^\s*{re.escape(symbol)}\(\d+\)\s*$", re.I)
                ),
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(
                    re.compile(rf"^\s*{re.escape(symbol)}\s*$", re.I)
                ),
                self.page.locator(
                    ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
                ).filter(
                    has_text=re.compile(rf"^\s*{re.escape(symbol)}\s*$", re.I)
                ),
                self.page.get_by_role("option", name=re.compile(rf"^\s*{re.escape(symbol)}\s*$", re.I)),
            ]
        )
        if option is None:
            raise RuntimeError(f"Could not find Safurisk Time Decay symbol option: {symbol}")
        option.click(force=True)
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(800)
        self._assert_single_symbol(symbol)

    def _set_side(self, side: str) -> None:
        select_safurisk_time_decay_value(self.page, "Side", side)
        self._pause()

    def _wait_for_symbol_select_ready(self, symbol_select: Locator) -> None:
        for _ in range(40):
            try:
                class_name = symbol_select.get_attribute("class") or ""
                if "ant-select-disabled" not in class_name and "ant-select-loading" not in class_name:
                    return
            except Exception:
                pass
            self.page.wait_for_timeout(500)
        class_name = symbol_select.get_attribute("class") or ""
        raise RuntimeError(f"RiskHub symbol selector did not become ready: {class_name}")

    def _wait_for_symbol_select_ready(self, symbol_select: Locator) -> None:
        for _ in range(40):
            try:
                class_name = symbol_select.get_attribute("class") or ""
                if "ant-select-disabled" not in class_name and "ant-select-loading" not in class_name:
                    return
            except Exception:
                pass
            self.page.wait_for_timeout(500)
        class_name = symbol_select.get_attribute("class") or ""
        raise RuntimeError(f"RiskHub symbol selector did not become ready: {class_name}")

    def _set_position(self, position: str) -> None:
        select_safurisk_time_decay_value(self.page, "Position", position)
        self._pause()

    def _clear_time_decay_symbols(self, time_decay_symbol_container: Locator) -> None:
        dropdown = self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
        clear_all = dropdown.get_by_text("Clear All", exact=True)
        try:
            if clear_all.count() > 0 and clear_all.first.is_visible(timeout=500):
                clear_all.first.click(force=True)
                self.page.wait_for_timeout(500)
                return
        except Exception:
            pass

        try:
            time_decay_symbol_container.hover(force=True)
            self.page.wait_for_timeout(300)
        except Exception:
            pass

        clear = time_decay_symbol_container.locator(".ant-select-clear")
        try:
            if clear.count() > 0 and clear.first.is_visible(timeout=500):
                clear.first.click(force=True)
                self.page.wait_for_timeout(500)
        except Exception:
            pass

        for _ in range(12):
            remove_buttons = time_decay_symbol_container.locator(".ant-select-selection-item-remove")
            if remove_buttons.count() == 0:
                break
            try:
                remove_buttons.first.click(force=True)
                self.page.wait_for_timeout(200)
            except Exception:
                break

        select = first_visible_locator(
            [
                time_decay_symbol_container.locator(".ant-select"),
                time_decay_symbol_container,
            ]
        )
        if select is not None:
            try:
                select.click(force=True)
                self.page.keyboard.press("Control+A")
                self.page.keyboard.press("Backspace")
                self.page.keyboard.press("Escape")
                self.page.wait_for_timeout(300)
            except Exception:
                pass

    def _assert_single_symbol(self, symbol: str) -> None:
        self.page.wait_for_timeout(500)
        responses = self.page.locator(".time-decay-symbol .ant-select-selection-item")
        visible_values: list[str] = []
        for index in range(responses.count()):
            item = responses.nth(index)
            try:
                if item.is_visible(timeout=300):
                    visible_values.append(item.inner_text(timeout=300).strip())
            except Exception:
                continue
        matching = [value for value in visible_values if value.upper() == symbol.upper()]
        unexpected = [value for value in visible_values if value and value.upper() != symbol.upper()]
        if unexpected or (visible_values and not matching):
            raise RuntimeError(
                f"Safurisk Time Decay symbol selection is not single {symbol}: {visible_values}"
            )

    def _submit(self) -> None:
        click_submit(self.page)

    def _pause(self) -> None:
        if self.step_delay_ms > 0:
            self.page.wait_for_timeout(self.step_delay_ms)


class RiskhubTimeDecayCollector:
    def __init__(self, page: Page, base_url: str, step_delay_ms: int = 0) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")
        self.step_delay_ms = step_delay_ms

    def capture(self, query: TimeDecayQuery, artifacts_dir: Path) -> TimeDecayCapture:
        url = f"{self.base_url}/time-decay"
        system_dir = artifacts_dir / "riskhub"
        system_dir.mkdir(parents=True, exist_ok=True)

        with JsonResponseRecorder(self.page) as recorder:
            self.page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            self.page.wait_for_timeout(2500)
            self._pause()
            self._set_login(query.login)
            self._search_login(query.login)
            self._set_time_range(query.start_time, query.end_time)
            self._set_symbol(query.symbol)
            if query.position != "Default":
                self._set_position(query.position)
            if query.side != "Default":
                self._set_side(query.side)
            self._submit()
            chart_response = self._fetch_chart_response(query)
            if chart_response:
                recorder.responses.append(chart_response)
            self.page.wait_for_timeout(2500)

        return write_time_decay_capture(
            system="riskhub",
            page=self.page,
            responses=recorder.responses,
            system_dir=system_dir,
            preferred_series_name=None,
        )

    def _set_login(self, login: str) -> None:
        candidates = [
            self.page.locator(
                'input[placeholder*="login" i], input[placeholder*="account" i], '
                'input[placeholder*="user" i], input[name*="login" i], '
                'input[name*="account" i], input[name*="user" i]'
            ),
            self.page.locator("input:visible"),
        ]
        locator = first_visible_locator(candidates)
        if locator is None:
            raise RuntimeError("Could not find RiskHub login/account input.")
        locator.click()
        locator.press("Control+A")
        locator.fill(login)
        self._pause()

    def _search_login(self, login: str) -> None:
        search = first_visible_locator(
            [
                self.page.get_by_role("button", name=re.compile(r"search|搜索", re.I)),
                self.page.locator("button:visible").first,
            ]
        )
        if search is None:
            raise RuntimeError("Could not find RiskHub account search button.")

        search.click()
        try:
            self.page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            pass
        self.page.wait_for_timeout(1500)
        self._select_login_row(login)
        self._pause()

    def _select_login_row(self, login: str) -> None:
        row = first_visible_locator(
            [
                self.page.locator("tr").filter(has_text=login),
                self.page.locator(".ant-table-row").filter(has_text=login),
            ]
        )
        if row is None:
            return
        checkbox = first_visible_locator(
            [
                row.locator('input[type="checkbox"]'),
                row.locator(".ant-checkbox"),
            ]
        )
        if checkbox is None:
            return
        try:
            if checkbox.get_attribute("checked") is not None:
                return
        except Exception:
            pass
        try:
            checkbox.click(force=True)
            self.page.wait_for_timeout(800)
        except Exception:
            pass

    def _set_time_range(self, start_time: str, end_time: str) -> None:
        expected_start = _date_part_for_riskhub(start_time)
        expected_end = _date_part_for_riskhub(end_time)
        start_input = self.page.locator('input[placeholder="Start date"]').first
        end_input = self.page.locator('input[placeholder="End date"]').first
        for field, value in [
            (start_input, expected_start),
            (end_input, expected_end),
        ]:
            field.click()
            field.press("Control+A")
            field.fill(value)
            field.press("Enter")
            self.page.keyboard.press("Escape")
            self.page.wait_for_timeout(300)
        actual_start = _normalize_date_display(start_input.input_value())
        actual_end = _normalize_date_display(end_input.input_value())
        if actual_start != _normalize_date_display(expected_start) or actual_end != _normalize_date_display(expected_end):
            raise RuntimeError(
                "RiskHub displayed time range does not match requested range: "
                f"expected {expected_start} to {expected_end}, got {actual_start} to {actual_end}"
            )
        self._pause()

    def _set_symbol(self, symbol: str) -> None:
        symbol_select = first_visible_locator(
            [
                self.page.locator(".ant-select:visible").nth(1),
                self.page.locator('.ant-select:has-text("选择Symbol")'),
                self.page.locator('.ant-select:has-text("Symbol")'),
            ]
        )
        if symbol_select is None:
            select_filter_value(self.page, "Symbol", symbol)
            return

        self._wait_for_symbol_select_ready(symbol_select)
        clear_multiselect(symbol_select, self.page)
        if select_exact_riskhub_symbol(self.page, symbol_select, symbol):
            self._pause()
            return
        try:
            with self.page.expect_response(re.compile(r"symbol-by-login-server", re.I), timeout=10_000):
                symbol_select.click()
        except Exception:
            symbol_select.click()
        self.page.wait_for_timeout(1000)
        self.page.keyboard.type(symbol)
        self.page.wait_for_timeout(800)
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(800)
        selected_text = " ".join(symbol_select.inner_text(timeout=1000).split())
        if symbol.upper() in selected_text.upper() and not re.search(r"\+\s*[1-9]", selected_text):
            self.page.keyboard.press("Escape")
            self._pause()
            return

        visible_options = self.page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content"
        )
        if visible_options.count() == 0:
            symbol_select.click()
            self.page.wait_for_timeout(1000)

        selected_before = " ".join(symbol_select.inner_text(timeout=1000).split())
        if re.search(r"\+\s*[1-9]", selected_before):
            select_all = self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(
                re.compile(r"^\s*全\s*选\s*$")
            )
            if select_all.count() > 0:
                select_all.first.click(force=True)
                self.page.wait_for_timeout(500)

        exact_option = first_visible_locator(
            [
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(
                    re.compile(rf"^\s*{re.escape(symbol)}\s*$", re.I)
                ),
                self.page.get_by_role("option", name=re.compile(rf"^\s*{re.escape(symbol)}\(\d+\)", re.I)),
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(
                    re.compile(rf"^\s*{re.escape(symbol)}\(\d+\)\s*$", re.I)
                ),
            ]
        )
        if exact_option is not None:
            exact_option.click(force=True)
            self.page.keyboard.press("Escape")
            self.page.wait_for_timeout(500)
            ensure_single_riskhub_symbol(self.page, symbol_select, symbol)
            self._pause()
            return

        option = first_visible_locator(
            [
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(
                    re.compile(re.escape(symbol), re.I)
                ),
                self.page.get_by_role("option", name=re.compile(re.escape(symbol), re.I)),
                self.page.get_by_text(re.compile(re.escape(symbol), re.I)),
            ]
        )
        if option is None:
            raise RuntimeError(f"Could not find RiskHub symbol option: {symbol}")

        option.click()
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(500)
        ensure_single_riskhub_symbol(self.page, symbol_select, symbol)
        self._pause()

    def _wait_for_symbol_select_ready(self, symbol_select: Locator) -> None:
        for _ in range(40):
            try:
                class_name = symbol_select.get_attribute("class") or ""
                if "ant-select-disabled" not in class_name and "ant-select-loading" not in class_name:
                    return
            except Exception:
                pass
            self.page.wait_for_timeout(500)
        class_name = symbol_select.get_attribute("class") or ""
        raise RuntimeError(f"RiskHub symbol selector did not become ready: {class_name}")

    def _set_position(self, position: str) -> None:
        select_riskhub_select_by_index(self.page, select_index=2, values=riskhub_position_labels(position))
        self._pause()

    def _set_side(self, side: str) -> None:
        select_riskhub_select_by_index(self.page, select_index=3, values=riskhub_side_labels(side))
        self._pause()

    def _submit(self) -> None:
        buttons = self.page.locator("button:visible")
        if buttons.count() <= 3:
            raise RuntimeError("Could not find RiskHub generate button.")
        generate = buttons.nth(3)
        try:
            with self.page.expect_response(re.compile(r"/time-decay/chart", re.I), timeout=20_000):
                generate.click(force=True)
        except Exception:
            generate.click(force=True)
            self.page.wait_for_timeout(20_000)
        self.page.wait_for_load_state("networkidle", timeout=30_000)
        self.page.wait_for_timeout(3000)

    def _fetch_chart_response(self, query: TimeDecayQuery) -> dict[str, Any] | None:
        users_response = self.page.request.get(
            f"https://api-mh.sigmarisk.com.au/api/v1/time-decay/broker-server-user?login={query.login}"
        )
        if not users_response.ok:
            return None
        users = users_response.json()
        if not isinstance(users, list) or not users:
            return None
        server_id = users[0].get("server_id")
        if server_id is None:
            return None

        start_date = _date_part_for_api(query.start_time)
        end_date = _date_part_for_api(query.end_time)
        chart_url = (
            "https://api-mh.sigmarisk.com.au/api/v1/time-decay/chart"
            f"?start_date={start_date}"
            f"&end_date={end_date}"
            f"&login_server={query.login},{server_id}"
            f"&symbol={query.symbol}"
            "&mode=DPM"
            f"&action={riskhub_position_code(query.position)}"
            f"&cmd={riskhub_side_code(query.side)}"
            "&time_decay_min=-30"
            "&time_decay_max=1800"
            "&time_ranges="
        )
        chart_response = self.page.request.get(chart_url)
        if not chart_response.ok:
            return None
        return {"url": chart_url, "status": chart_response.status, "json": chart_response.json()}

    def _pause(self) -> None:
        if self.step_delay_ms > 0:
            self.page.wait_for_timeout(self.step_delay_ms)


def fill_time_range(page: Page, start_time: str, end_time: str) -> None:
    likely_inputs = []
    inputs = page.locator("input:visible")
    for index in range(inputs.count()):
        field = inputs.nth(index)
        attrs = " ".join(
            value
            for value in [
                field.get_attribute("placeholder"),
                field.get_attribute("aria-label"),
                field.get_attribute("name"),
                field.get_attribute("id"),
            ]
            if value
        ).lower()
        value = ""
        try:
            value = field.input_value(timeout=500)
        except Exception:
            pass
        if (
            "date" in attrs
            or "time" in attrs
            or "start" in attrs
            or "end" in attrs
            or re.search(r"\d{4}[-/]\d{2}[-/]\d{2}", value)
        ):
            likely_inputs.append(field)

    if len(likely_inputs) < 2:
        likely_inputs = [
            inputs.nth(index)
            for index in range(min(inputs.count(), 8))
            if inputs.nth(index).bounding_box()
        ]

    if len(likely_inputs) < 2:
        raise RuntimeError("Could not find two visible time/date inputs.")

    for field, value in zip(likely_inputs[:2], [start_time, end_time]):
        field.click()
        field.press("Control+A")
        field.fill(value)
        field.press("Enter")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)


def fill_safurisk_time_range(page: Page, start_time: str, end_time: str) -> None:
    expected_start = _date_part_for_api(start_time)
    expected_end = _date_part_for_api(end_time)

    container = first_visible_locator(
        [
            page.locator(".card-container").filter(has_text="Time Decay"),
            page.locator("div").filter(has_text=re.compile(r"Time Decay", re.I)),
        ]
    )
    scope = container or page
    inputs = scope.locator("input:visible")
    date_inputs: list[Locator] = []
    for index in range(inputs.count()):
        field = inputs.nth(index)
        try:
            value = field.input_value(timeout=500)
        except Exception:
            value = ""
        if re.search(r"\d{4}[-/]\d{2}[-/]\d{2}", value):
            date_inputs.append(field)

    if len(date_inputs) < 2:
        date_inputs = [
            inputs.nth(index)
            for index in range(min(inputs.count(), 2))
            if inputs.nth(index).bounding_box()
        ]

    if len(date_inputs) < 2:
        raise RuntimeError("Could not find Safurisk Time Decay date inputs.")

    _write_date_inputs(page, date_inputs[:2], expected_start, expected_end)
    actual_start, actual_end = _read_date_inputs(date_inputs[:2])
    if actual_start == _shift_date(expected_start, days=1) and actual_end == _shift_date(expected_end, days=1):
        _write_date_inputs(
            page,
            date_inputs[:2],
            _shift_date(expected_start, days=-1),
            _shift_date(expected_end, days=-1),
        )
        actual_start, actual_end = _read_date_inputs(date_inputs[:2])

    if actual_start != expected_start or actual_end != expected_end:
        raise RuntimeError(
            "Safurisk displayed time range does not match requested range: "
            f"expected {expected_start} to {expected_end}, got {actual_start} to {actual_end}"
        )


def _write_date_inputs(page: Page, fields: list[Locator], start_date: str, end_date: str) -> None:
    for field, value in zip(fields, [start_date, end_date]):
        field.click()
        field.press("Control+A")
        field.fill(value)
        field.press("Enter")
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)


def _read_date_inputs(fields: list[Locator]) -> tuple[str, str]:
    return (
        _normalize_date_display(fields[0].input_value()),
        _normalize_date_display(fields[1].input_value()),
    )


def _date_part_for_riskhub(value: str) -> str:
    return value.split()[0].replace("-", "/")


def _date_part_for_api(value: str) -> str:
    return value.split()[0].replace("/", "-")


def _shift_date(value: str, days: int) -> str:
    return (datetime.strptime(value, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")


def _normalize_date_display(value: str) -> str:
    match = re.search(r"\d{4}[-/]\d{2}[-/]\d{2}", value)
    if not match:
        return value.strip()
    return match.group(0).replace("/", "-")


def select_filter_value(page: Page, label: str, value: str) -> None:
    escaped_label = re.escape(label)
    candidates = [
        page.get_by_label(re.compile(escaped_label, re.I)),
        page.locator(f'.ant-select:has-text("{label}")'),
        page.locator(f'[placeholder*="{label}" i]'),
        page.get_by_text(label, exact=True),
    ]
    control = first_visible_locator(candidates)
    if control is None:
        raise RuntimeError(f"Could not find filter control: {label}")

    control.click()
    page.wait_for_timeout(500)

    option = first_visible_locator(
        [
            page.get_by_role("option", name=re.compile(re.escape(value), re.I)),
            page.locator(".ant-select-dropdown:visible").get_by_text(value, exact=True),
            page.get_by_text(value, exact=True),
            page.get_by_text(re.compile(re.escape(value), re.I)),
        ]
    )
    if option is None:
        raise RuntimeError(f"Could not find option '{value}' for filter '{label}'.")

    option.click()
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def select_safurisk_time_decay_value(page: Page, label: str, value: str) -> None:
    container = first_visible_locator(
        [
            page.locator(".card-container").filter(has_text="Time Decay"),
            page.locator("div").filter(has_text=re.compile(r"Time Decay", re.I)),
        ]
    )
    scope = container or page
    control = first_visible_locator(
        [
            scope.locator(".ant-select").filter(has_text=re.compile(rf"{re.escape(label)}\s*:", re.I)),
            scope.locator(".ant-select").filter(has_text=re.compile(re.escape(label), re.I)),
        ]
    )
    if control is None:
        raise RuntimeError(f"Could not find Safurisk Time Decay {label} selector.")

    control.click(force=True)
    page.wait_for_timeout(500)
    option = first_visible_locator(
        [
            page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content").filter(
                has_text=re.compile(rf"^\s*{re.escape(value)}\s*$", re.I)
            ),
            page.get_by_role("option", name=re.compile(rf"^\s*{re.escape(value)}\s*$", re.I)),
            page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").get_by_text(value, exact=True),
        ]
    )
    if option is None:
        raise RuntimeError(f"Could not find Safurisk Time Decay {label} option: {value}")
    option.click(force=True)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def clear_multiselect(select: Locator, page: Page) -> None:
    try:
        select.hover(force=True)
        page.wait_for_timeout(300)
    except Exception:
        pass
    clear = select.locator(".ant-select-clear")
    try:
        if clear.count() > 0 and clear.first.is_visible(timeout=500):
            clear.first.click(force=True)
            page.wait_for_timeout(500)
            return
    except Exception:
        pass
    for _ in range(12):
        remove_buttons = select.locator(".ant-select-selection-item-remove")
        if remove_buttons.count() == 0:
            break
        try:
            remove_buttons.first.click(force=True)
            page.wait_for_timeout(200)
        except Exception:
            break


def select_exact_riskhub_symbol(page: Page, symbol_select: Locator, symbol: str) -> bool:
    if page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)").count() == 0:
        symbol_select.click(force=True)
        page.wait_for_timeout(1000)

    option = page.locator(
        f'.ant-select-dropdown:not(.ant-select-dropdown-hidden) '
        f'.ant-select-item-option[title^="{symbol}("]'
    )
    if option.count() == 0:
        return False

    option.first.click(force=True)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)
    selected_text = " ".join(symbol_select.inner_text(timeout=1000).split())
    if not riskhub_symbol_selection_matches(selected_text, symbol):
        raise RuntimeError(f"RiskHub symbol selection is not single {symbol}: {selected_text}")
    return True


def ensure_single_riskhub_symbol(page: Page, symbol_select: Locator, symbol: str) -> None:
    selected_text = " ".join(symbol_select.inner_text(timeout=1000).split())
    if riskhub_symbol_selection_matches(selected_text, symbol):
        return

    selected_symbols = {
        match.upper()
        for match in re.findall(r"\b([A-Z0-9._-]+)\(\d+\)", selected_text, flags=re.I)
    }
    symbol_select.click(force=True)
    page.wait_for_timeout(800)
    if symbol.upper() in selected_text.upper() and re.search(r"\+\s*[1-9]", selected_text):
        for option_symbol in riskhub_parent_symbol_options(page):
            if option_symbol.upper() != symbol.upper():
                click_riskhub_symbol_option(page, option_symbol)
                page.wait_for_timeout(300)
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        selected_text = " ".join(symbol_select.inner_text(timeout=1000).split())
        if riskhub_symbol_selection_matches(selected_text, symbol):
            return
        symbol_select.click(force=True)
        page.wait_for_timeout(800)

    for selected_symbol in sorted(selected_symbols):
        if selected_symbol == symbol.upper():
            continue
        click_riskhub_symbol_option(page, selected_symbol)
        page.wait_for_timeout(300)
    click_riskhub_symbol_option(page, symbol)
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)

    selected_text = " ".join(symbol_select.inner_text(timeout=1000).split())
    if not riskhub_symbol_selection_matches(selected_text, symbol):
        raise RuntimeError(f"RiskHub symbol selection is not single {symbol}: {selected_text}")


def riskhub_symbol_selection_matches(selected_text: str, symbol: str) -> bool:
    symbols = {
        match.upper()
        for match in re.findall(r"\b([A-Z0-9._-]+)\(\d+\)", selected_text, flags=re.I)
    }
    if symbols:
        return symbols == {symbol.upper()}
    return symbol.upper() in selected_text.upper()


def click_riskhub_symbol_option(page: Page, symbol: str) -> None:
    dropdown = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
    if dropdown.count() == 0:
        raise RuntimeError("RiskHub symbol dropdown is not open.")
    option = first_visible_locator(
        [
            dropdown.get_by_text(re.compile(rf"^\s*{re.escape(symbol)}\s*$", re.I)),
            dropdown.get_by_text(re.compile(rf"^\s*{re.escape(symbol)}\(\d+\)\s*$", re.I)),
        ]
    )
    if option is None:
        raise RuntimeError(f"Could not click RiskHub symbol option: {symbol}")
    option.click(force=True)


def riskhub_parent_symbol_options(page: Page) -> list[str]:
    dropdown = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
    if dropdown.count() == 0:
        return []
    texts = dropdown.get_by_text(re.compile(r"^[A-Za-z0-9._-]+$"))
    result: list[str] = []
    for index in range(texts.count()):
        try:
            text = texts.nth(index).inner_text(timeout=300).strip()
        except Exception:
            continue
        if text and re.fullmatch(r"[A-Za-z0-9._-]+", text):
            result.append(text)
    return list(dict.fromkeys(result))


def select_riskhub_select_by_index(page: Page, select_index: int, values: list[str]) -> None:
    select = page.locator(".ant-select:visible").nth(select_index)
    select.click()
    page.wait_for_timeout(500)
    exact_patterns = [re.compile(rf"^\s*{re.escape(value)}\s*$", re.I) for value in values]
    option = first_visible_locator(
        [
            page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content").filter(
                has_text=pattern
            )
            for pattern in exact_patterns
        ]
        + [
            page.get_by_role("option", name=pattern)
            for pattern in exact_patterns
        ]
    )
    if option is None:
        raise RuntimeError(f"Could not find RiskHub select option: {'/'.join(values)}")
    option.click()
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)


def riskhub_position_labels(position: str) -> list[str]:
    return {
        "Open": ["仅开仓", "开仓", "Open"],
        "Close": ["仅平仓", "平仓", "Close"],
    }[normalize_position(position)]


def riskhub_side_labels(side: str) -> list[str]:
    return {
        "Buy": ["仅买入", "买入", "Buy"],
        "Sell": ["仅卖出", "卖出", "Sell"],
    }[normalize_side(side)]


def riskhub_position_code(position: str) -> str:
    if position == "Default":
        return "0,1"
    return {
        "Open": "1",
        "Close": "0",
    }[normalize_position(position)]


def riskhub_side_code(side: str) -> str:
    if side == "Default":
        return "0,1"
    return {
        "Buy": "0",
        "Sell": "1",
    }[normalize_side(side)]


def normalize_position(position: str) -> str:
    normalized = position.strip().lower()
    if normalized in {"open", "开仓"}:
        return "Open"
    if normalized in {"close", "平仓"}:
        return "Close"
    raise ValueError(f"Unsupported position: {position}")


def normalize_side(side: str) -> str:
    normalized = side.strip().lower()
    if normalized in {"buy", "买入"}:
        return "Buy"
    if normalized in {"sell", "卖出"}:
        return "Sell"
    raise ValueError(f"Unsupported side: {side}")


def click_submit(page: Page) -> None:
    submit = first_visible_locator(
        [
            page.get_by_role("button", name=re.compile(r"generate", re.I)),
            page.locator('button:has-text("Generate")'),
            page.get_by_role("button", name=re.compile(r"search|query|apply|submit", re.I)),
            page.locator('button:has-text("Search")'),
            page.locator('button:has-text("Query")'),
            page.locator('button:has-text("Apply")'),
            page.locator('button:has-text("Submit")'),
        ]
    )
    if submit is not None:
        submit.click()
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            pass
        page.wait_for_timeout(1000)


def write_time_decay_capture(
    system: str,
    page: Page,
    responses: list[dict[str, Any]],
    system_dir: Path,
    preferred_series_name: str | None,
) -> TimeDecayCapture:
    screenshot_path = system_dir / "time_decay.png"
    responses_path = system_dir / "responses.json"
    filters_path = system_dir / "filters.json"
    candidates_dir = system_dir / "series_candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)

    page.screenshot(path=str(screenshot_path), full_page=True)
    responses_path.write_text(json.dumps(responses, ensure_ascii=False, indent=2), encoding="utf-8")
    filters_path.write_text(
        json.dumps(capture_visible_filters(page), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    candidates = extract_series_candidates(responses)
    preferred_index = preferred_series_index(system, candidates, preferred_series_name)
    best_path: Path | None = None
    for index, candidate in enumerate(candidates):
        path = candidates_dir / f"candidate_{index:02d}.csv"
        candidate.to_csv(path, index=False, encoding="utf-8-sig")
        if index == preferred_index:
            best_path = path

    return TimeDecayCapture(
        system=system,
        screenshot_path=screenshot_path,
        responses_path=responses_path,
        best_series_path=best_path,
        candidates_dir=candidates_dir,
        filters_path=filters_path,
    )


def capture_visible_filters(page: Page) -> dict[str, Any]:
    values: list[str] = []
    inputs = page.locator("input:visible")
    for index in range(inputs.count()):
        field = inputs.nth(index)
        try:
            value = field.input_value(timeout=300)
        except Exception:
            continue
        if value:
            values.append(value)

    text = ""
    try:
        text = page.locator("body").inner_text(timeout=1000)
    except Exception:
        pass

    selects: list[str] = []
    select_locators = page.locator(".ant-select:visible")
    for index in range(select_locators.count()):
        select = select_locators.nth(index)
        try:
            value = " ".join(select.inner_text(timeout=300).split())
        except Exception:
            continue
        if value:
            selects.append(value)

    return {
        "visible_inputs": values,
        "visible_selects": selects,
        "dates": [_normalize_date_display(value) for value in values if re.search(r"\d{4}[-/]\d{2}[-/]\d{2}", value)],
        "has_gbpusd": "GBPUSD" in text,
        "has_average": "Average" in text,
    }


def preferred_series_index(system: str, candidates: list[pd.DataFrame], preferred_series_name: str | None) -> int:
    if system == "safurisk" and preferred_series_name:
        for index, candidate in enumerate(candidates):
            if "__series_name" not in candidate.columns:
                continue
            names = candidate["__series_name"].dropna().astype(str).str.upper()
            if not names.empty and (names == preferred_series_name.upper()).all():
                return index
    if system == "safurisk":
        for index, candidate in enumerate(candidates):
            if "__series_name" not in candidate.columns:
                continue
            names = candidate["__series_name"].dropna().astype(str).str.lower()
            if not names.empty and (names == "average").all():
                return index
    return 0


def extract_series_candidates(responses: list[dict[str, Any]]) -> list[pd.DataFrame]:
    candidates: list[tuple[int, pd.DataFrame]] = []
    for response_index, response in enumerate(responses):
        url = str(response.get("url", ""))
        payload = response.get("json")
        for path, df in iter_chart_dataframes(payload):
            if df.empty:
                continue
            score = len(df) + len(df.columns) * 10
            if re.search(r"time|decay|trade|chart|kline|candle", url + " " + path, re.I):
                score += 1500
            if re.search(r"/time-decay", url, re.I):
                score += 1_000_000
            score += response_index
            df.insert(0, "__source_url", url)
            df.insert(1, "__json_path", path)
            candidates.append((score, normalize_column_names(df)))

        for path, rows, metadata in iter_list_of_dicts(payload):
            if len(rows) < 2:
                continue
            df = normalize_column_names(pd.DataFrame(rows))
            time_columns = [column for column in df.columns if re.search(r"time|date|timestamp", column)]
            numeric_columns = [
                column
                for column in df.columns
                if column not in time_columns and pd.to_numeric(df[column], errors="coerce").notna().any()
            ]
            if not time_columns or not numeric_columns:
                continue
            score = len(df) + len(numeric_columns) * 10
            if re.search(r"time|decay|trade|chart|kline|candle", url + " " + path, re.I):
                score += 1000
            if re.search(r"/time-decay", url, re.I):
                score += 1_000_000
            score += response_index
            df.insert(0, "__source_url", url)
            df.insert(1, "__json_path", path)
            for key, value in reversed(list(metadata.items())):
                df.insert(2, key, value)
            candidates.append((score, df))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [candidate for _, candidate in candidates]


def iter_chart_dataframes(value: Any, path: str = "$"):
    if isinstance(value, dict):
        x_axis = value.get("x_axis") or value.get("xAxis") or value.get("x")
        data = value.get("data") or value.get("series")
        if isinstance(x_axis, list) and isinstance(data, dict):
            rows: list[dict[str, Any]] = []
            for index, x_value in enumerate(x_axis):
                row: dict[str, Any] = {"time": x_value}
                for key, values in data.items():
                    if isinstance(values, list) and index < len(values):
                        row[str(key)] = values[index]
                rows.append(row)
            if rows:
                yield path, pd.DataFrame(rows)
        elif isinstance(x_axis, list) and isinstance(data, list):
            rows = []
            for index, x_value in enumerate(x_axis):
                row = {"time": x_value}
                for series in data:
                    if not isinstance(series, dict):
                        continue
                    name = str(series.get("name") or series.get("key") or "value")
                    values = series.get("data") or series.get("values")
                    if isinstance(values, list) and index < len(values):
                        row[name] = values[index]
                rows.append(row)
            if rows:
                yield path, pd.DataFrame(rows)

        for key, item in value.items():
            yield from iter_chart_dataframes(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_chart_dataframes(item, f"{path}[{index}]")


def iter_list_of_dicts(value: Any, path: str = "$", metadata: dict[str, Any] | None = None):
    metadata = metadata or {}
    if isinstance(value, list):
        if value and all(isinstance(row, dict) for row in value):
            yield path, value, metadata
        for index, item in enumerate(value):
            yield from iter_list_of_dicts(item, f"{path}[{index}]", metadata)
    elif isinstance(value, dict):
        next_metadata = dict(metadata)
        if "name" in value:
            next_metadata["__series_name"] = value.get("name")
        if "count" in value:
            next_metadata["__series_count"] = value.get("count")
        for key, item in value.items():
            yield from iter_list_of_dicts(item, f"{path}.{key}", next_metadata)


def compare_best_series(
    safurisk_path: Path | None,
    riskhub_path: Path | None,
    diff_path: Path,
    tolerance: float,
    value_column: str | None = None,
    max_time_exclusive: float | None = None,
) -> tuple[bool, str]:
    if safurisk_path is None or riskhub_path is None:
        return False, "No comparable numeric series candidate was extracted from one or both systems."

    safurisk = pd.read_csv(safurisk_path)
    riskhub = pd.read_csv(riskhub_path)
    safurisk = normalize_column_names(safurisk)
    riskhub = normalize_column_names(riskhub)

    saf_time = first_matching_column(safurisk, r"time|date|timestamp")
    risk_time = first_matching_column(riskhub, r"time|date|timestamp")
    if saf_time is None or risk_time is None:
        return False, "Extracted series does not contain a time/date column in one or both systems."

    if value_column:
        saf_value = value_column
        risk_value = value_column
    else:
        common_numeric = [
            column
            for column in safurisk.columns.intersection(riskhub.columns)
            if pd.to_numeric(safurisk[column], errors="coerce").notna().any()
            and pd.to_numeric(riskhub[column], errors="coerce").notna().any()
            and not re.search(r"time|date|timestamp|login|mt", column)
        ]
        if common_numeric:
            saf_value = risk_value = common_numeric[0]
        else:
            saf_value = first_numeric_column(safurisk)
            risk_value = first_numeric_column(riskhub)

    if saf_value is None or risk_value is None:
        return False, "No comparable numeric value column was found."

    saf_comp = pd.DataFrame(
        {
            "time": safurisk[saf_time].map(normalize_time_key),
            "safurisk": pd.to_numeric(safurisk[saf_value], errors="coerce"),
        }
    )
    risk_comp = pd.DataFrame(
        {
            "time": riskhub[risk_time].map(normalize_time_key),
            "riskhub": pd.to_numeric(riskhub[risk_value], errors="coerce"),
        }
    )
    merged = saf_comp.merge(risk_comp, on="time", how="outer", indicator=True)
    merged["diff"] = merged["safurisk"] - merged["riskhub"]
    if max_time_exclusive is not None:
        merged["time_sort"] = merged["time"].map(numeric_time_key)
        merged = merged[merged["time_sort"] < max_time_exclusive].drop(columns=["time_sort"])
    failures = merged[(merged["_merge"] != "both") | (merged["diff"].abs() > tolerance)].copy()
    diff_path.parent.mkdir(parents=True, exist_ok=True)
    failures.to_csv(diff_path, index=False, encoding="utf-8-sig")

    if failures.empty:
        scope = f" for time < {max_time_exclusive}" if max_time_exclusive is not None else ""
        return True, f"Series matched within tolerance {tolerance}{scope} using columns {saf_value}/{risk_value}."
    scope = f" for time < {max_time_exclusive}" if max_time_exclusive is not None else ""
    return False, f"Found {len(failures)} mismatched rows{scope}. Diff written to {diff_path}."


def first_matching_column(df: pd.DataFrame, pattern: str) -> str | None:
    for column in df.columns:
        if re.search(pattern, column, re.I):
            return column
    return None


def normalize_time_key(value: object) -> str:
    text = str(value).strip()
    if re.fullmatch(r"-?\d+(\.0+)?s?", text):
        text = text.rstrip("s")
        if text.endswith(".0"):
            text = text[:-2]
    return text


def numeric_time_key(value: object) -> float:
    text = normalize_time_key(value)
    try:
        return float(text)
    except ValueError:
        return float("inf")


def first_numeric_column(df: pd.DataFrame) -> str | None:
    for column in df.columns:
        if column.startswith("__") or re.search(r"time|date|timestamp|login|mt", column):
            continue
        if pd.to_numeric(df[column], errors="coerce").notna().any():
            return column
    return None


def first_visible_locator(candidates: list[Locator]) -> Locator | None:
    for candidate in candidates:
        try:
            count = candidate.count()
        except Exception:
            continue
        for index in range(count):
            item = candidate.nth(index)
            try:
                if item.is_visible(timeout=500):
                    return item
            except Exception:
                continue
    return None
