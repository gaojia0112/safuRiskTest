from __future__ import annotations

from datetime import date
from pathlib import Path
import re
from typing import Any

import pandas as pd
from playwright.sync_api import Locator, Page, TimeoutError as PlaywrightTimeoutError

from risk_data_tests.collectors.network import NetworkJsonCollector
from risk_data_tests.normalizers import normalize_column_names


CLIENT_FINANCIALS_PATH = "/dashboard/client-financials"


class ClientFinancialsCollector:
    def __init__(self, page: Page, base_url: str, step_delay_ms: int = 0) -> None:
        self.page = page
        self.base_url = base_url.rstrip("/")
        self.step_delay_ms = step_delay_ms

    def collect_network_dataframe(self) -> pd.DataFrame:
        with NetworkJsonCollector(self.page, r"/api/reports/client-financials") as collector:
            self.page.goto(f"{self.base_url}{CLIENT_FINANCIALS_PATH}", wait_until="networkidle")
            self.page.wait_for_timeout(2500)

        payload = collector.first_json()
        rows = extract_rows(payload)
        return normalize_column_names(pd.DataFrame(rows))

    def collect_visible_table_dataframe(self) -> pd.DataFrame:
        self.page.goto(f"{self.base_url}{CLIENT_FINANCIALS_PATH}", wait_until="networkidle")
        self.page.wait_for_timeout(2500)
        table_text = self.page.locator("body").inner_text(timeout=10_000)
        return pd.DataFrame([{"raw_text": table_text}])

    def export_current_day_file(
        self,
        business_date: date,
        downloads_dir: Path,
        source: str | None = None,
        pause_before_export_ms: int = 0,
    ) -> Path:
        downloads_dir.mkdir(parents=True, exist_ok=True)

        self.page.goto(f"{self.base_url}{CLIENT_FINANCIALS_PATH}", wait_until="networkidle")
        self.page.wait_for_timeout(2500)
        self._pause()
        self._ensure_filters_panel_open()
        self._pause()
        self._set_business_date_filter(business_date)
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(300)
        if source:
            self._set_source_filter(source)
            self._pause()
        self._submit_filters()
        self._pause()
        if pause_before_export_ms > 0:
            self.page.wait_for_timeout(pause_before_export_ms)

        download = self._trigger_export_download()
        extension = Path(download.suggested_filename).suffix or ".xlsx"
        target = downloads_dir / f"client_financials_{business_date.isoformat()}{extension}"
        download.save_as(target)
        return target

    def _ensure_filters_panel_open(self) -> None:
        if self.page.locator(".McFilter-content:visible").count() > 0:
            return

        trigger = self._first_visible_locator(
            [
                self.page.locator(".mc-filter-visible-hover"),
                self.page.locator(".mc-filter-visible-btn"),
            ]
        )
        if trigger is None:
            raise RuntimeError("Could not find the Client Financials filters panel trigger.")

        trigger.click()
        self.page.locator(".McFilter-content").wait_for(state="visible", timeout=10_000)

    def _set_source_filter(self, source: str) -> None:
        source_select = self.page.locator('.McFilter-content .ant-select:has-text("Source")').first
        source_select.wait_for(state="visible", timeout=10_000)
        source_select.click()
        self._pause()

        option = self.page.get_by_text(source, exact=True).last
        option.wait_for(state="visible", timeout=10_000)
        option.click()

    def _set_business_date_filter(self, business_date: date) -> None:
        date_text = business_date.isoformat()

        native_date_inputs = self.page.locator('input[type="date"]:visible')
        if native_date_inputs.count() > 0:
            for index in range(min(native_date_inputs.count(), 2)):
                native_date_inputs.nth(index).fill(date_text)
            return

        date_inputs = self.page.locator("input:visible")
        likely_date_inputs: list[Locator] = []
        for index in range(date_inputs.count()):
            field = date_inputs.nth(index)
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
            value = (field.input_value(timeout=500) or "").strip()
            if (
                "date" in attrs
                or "start" in attrs
                or "end" in attrs
                or "日期" in attrs
                or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
            ):
                likely_date_inputs.append(field)

        if not likely_date_inputs:
            return

        for field in likely_date_inputs[:2]:
            field.click()
            field.press("Control+A")
            field.fill(date_text)
            field.press("Enter")
        self.page.keyboard.press("Escape")

    def _submit_filters(self) -> None:
        submit = self._first_visible_locator(
            [
                self.page.get_by_role("button", name=re.compile(r"search|query|apply|submit|查询|搜索", re.I)),
                self.page.locator('button:has-text("Search")'),
                self.page.locator('button:has-text("Query")'),
                self.page.locator('button:has-text("查询")'),
                self.page.locator('button:has-text("搜索")'),
            ]
        )
        if submit:
            submit.click()
            self.page.wait_for_load_state("networkidle", timeout=30_000)
            self.page.wait_for_timeout(1500)

    def _pause(self) -> None:
        if self.step_delay_ms > 0:
            self.page.wait_for_timeout(self.step_delay_ms)

    def _trigger_export_download(self):
        export_button = self._first_visible_locator(
            [
                self.page.get_by_role(
                    "button",
                    name=re.compile(r"export|download|excel|csv|导出|下载", re.I),
                ),
                self.page.get_by_text(re.compile(r"export|download|excel|csv|导出|下载", re.I)),
                self.page.locator(
                    'button:has-text("Export"), button:has-text("Download"), '
                    'button:has-text("Excel"), button:has-text("CSV"), '
                    'button:has-text("导出"), button:has-text("下载")'
                ),
            ]
        )

        if export_button is not None:
            try:
                with self.page.expect_download(timeout=15_000) as download_info:
                    export_button.click()
                return download_info.value
            except PlaywrightTimeoutError:
                pass

        try:
            with self.page.expect_download(timeout=15_000) as download_info:
                clicked = self.page.evaluate(
                    """
                    () => {
                      const viewportWidth = window.innerWidth;
                      const candidates = Array.from(document.querySelectorAll('div,button,a'))
                        .filter((el) => {
                          const rect = el.getBoundingClientRect();
                          const style = window.getComputedStyle(el);
                          return rect.width >= 20
                            && rect.width <= 32
                            && rect.height >= 20
                            && rect.height <= 32
                            && rect.x >= viewportWidth - 80
                            && rect.y >= 50
                            && rect.y <= 100
                            && style.cursor === 'pointer'
                            && style.visibility !== 'hidden'
                            && style.display !== 'none';
                        })
                        .sort((left, right) => {
                          const leftRect = left.getBoundingClientRect();
                          const rightRect = right.getBoundingClientRect();
                          return leftRect.x - rightRect.x;
                        });
                      const exportIcon = candidates[candidates.length - 1];
                      if (!exportIcon) {
                        return false;
                      }
                      exportIcon.click();
                      return true;
                    }
                    """
                )
                if not clicked:
                    raise RuntimeError("Could not find an export/download control on Client Financials page.")
            return download_info.value
        except PlaywrightTimeoutError:
            pass

        menu_item = self._first_visible_locator(
            [
                self.page.get_by_role(
                    "menuitem",
                    name=re.compile(r"excel|csv|export|download|导出|下载", re.I),
                ),
                self.page.get_by_text(re.compile(r"excel|csv|export|download|导出|下载", re.I)),
            ]
        )
        if menu_item is None:
            raise RuntimeError("Clicked export control, but no downloadable menu item appeared.")

        with self.page.expect_download(timeout=30_000) as download_info:
            menu_item.click()
        return download_info.value

    @staticmethod
    def _first_visible_locator(candidates: list[Locator]) -> Locator | None:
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


def extract_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data", payload)
    candidates = [
        data.get("list") if isinstance(data, dict) else None,
        data.get("rows") if isinstance(data, dict) else None,
        data.get("records") if isinstance(data, dict) else None,
        data.get("items") if isinstance(data, dict) else None,
        data if isinstance(data, list) else None,
    ]
    for candidate in candidates:
        if isinstance(candidate, list):
            return [row for row in candidate if isinstance(row, dict)]
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and all(isinstance(row, dict) for row in value[:5]):
                return value
    return []
