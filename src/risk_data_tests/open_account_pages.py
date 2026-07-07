from __future__ import annotations

import argparse
import os
import re
import time
from dataclasses import replace

from playwright.sync_api import Locator, Page, sync_playwright

from risk_data_tests.browser import WebAppBrowserSession
from risk_data_tests.config import get_riskhub_settings, get_safurisk_account_settings, load_project_env
from risk_data_tests.output_cleanup import clean_generated_outputs


def parse_args() -> argparse.Namespace:
    load_project_env()
    parser = argparse.ArgumentParser(
        description="Open Safurisk and RiskHub pages, search a login from the UI, and keep both pages open.",
    )
    parser.add_argument(
        "--login",
        default=os.getenv("ACCOUNT_LOGIN", "9900584"),
        help="Account login to search from both pages.",
    )
    parser.add_argument(
        "--mt",
        default=os.getenv("ACCOUNT_MT", "53"),
        help="Expected MT server id for the Safurisk account details page.",
    )
    parser.add_argument(
        "--riskhub-page",
        choices=["time-decay", "linked-accounts"],
        default="time-decay",
        help="RiskHub page to open and search from.",
    )
    parser.add_argument(
        "--step-delay-ms",
        type=int,
        default=800,
        help="Small visible delay between page actions.",
    )
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="Do not clear artifacts, downloads, and reports before opening pages.",
    )
    parser.add_argument(
        "--no-manual-login",
        action="store_true",
        help="Fail instead of waiting when manual login or MFA is required.",
    )
    parser.add_argument(
        "--exit-after-open",
        action="store_true",
        help="Close browsers after navigation succeeds. By default windows stay open.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.no_clean:
        clean_generated_outputs()

    safurisk_settings = replace(get_safurisk_account_settings(), headless=False)
    riskhub_settings = replace(get_riskhub_settings(), headless=False)
    manual_login = not args.no_manual_login

    sessions: list[WebAppBrowserSession] = []
    with sync_playwright() as playwright:
        try:
            safurisk_session = WebAppBrowserSession(safurisk_settings, playwright=playwright)
            riskhub_session = WebAppBrowserSession(riskhub_settings, playwright=playwright)
            sessions.extend([safurisk_session, riskhub_session])
            safurisk_session.__enter__()
            riskhub_session.__enter__()

            safurisk_page = safurisk_session.open_ready_page(
                f"{safurisk_settings.base_url}/dashboard/account-details",
                manual_login=manual_login,
            )
            open_safurisk_account_detail(
                page=safurisk_page,
                login=args.login,
                expected_mt=args.mt,
                step_delay_ms=args.step_delay_ms,
            )

            riskhub_path = "/time-decay" if args.riskhub_page == "time-decay" else "/linked-accounts"
            riskhub_page = riskhub_session.open_ready_page(
                f"{riskhub_settings.base_url}{riskhub_path}",
                manual_login=manual_login,
            )
            if args.riskhub_page == "time-decay":
                open_riskhub_time_decay_user(
                    page=riskhub_page,
                    login=args.login,
                    step_delay_ms=args.step_delay_ms,
                )
            else:
                open_riskhub_linked_accounts_user(
                    page=riskhub_page,
                    login=args.login,
                    step_delay_ms=args.step_delay_ms,
                )

            print(f"Safurisk opened account details for login={args.login}.", flush=True)
            print(f"RiskHub opened {args.riskhub_page} and searched login={args.login}.", flush=True)

            if not args.exit_after_open:
                print("Browser windows will stay open. Close both windows to stop this command.", flush=True)
                wait_until_browsers_close(sessions)
        finally:
            for session in reversed(sessions):
                close_session(session)


def open_safurisk_account_detail(
    page: Page,
    login: str,
    expected_mt: str,
    step_delay_ms: int,
) -> None:
    page.wait_for_load_state("domcontentloaded", timeout=30_000)
    page.wait_for_timeout(1500)

    login_button = first_visible_locator(
        [
            page.get_by_role("button", name=re.compile(r"^\s*login\s*$", re.I)),
            page.locator('button:has-text("Login")'),
        ]
    )
    if login_button is None:
        raise RuntimeError("Could not find Safurisk Login filter button.")
    login_button.click(force=True)
    pause(page, step_delay_ms)

    login_input = first_visible_locator(
        [
            page.locator('input[placeholder="Search"]'),
            page.locator('input[placeholder*="login" i]'),
            page.locator("input:visible"),
        ]
    )
    if login_input is None:
        raise RuntimeError("Could not find Safurisk login search input.")
    login_input.click()
    login_input.press("Control+A")
    login_input.fill(login)
    pause(page, step_delay_ms)

    search_button = first_visible_locator(
        [
            page.get_by_role("button", name=re.compile(r"^\s*search\s*$", re.I)),
            page.locator('button:has-text("Search")'),
        ]
    )
    if search_button is None:
        raise RuntimeError("Could not find Safurisk Search button.")
    search_button.click(force=True)
    wait_for_settle(page)
    pause(page, step_delay_ms)

    if f"login={login}" not in page.url:
        raise RuntimeError(f"Safurisk did not open account details for login={login}. Current URL: {page.url}")
    if expected_mt and f"mt={expected_mt}" not in page.url:
        print(
            f"Safurisk opened login={login}, but URL did not contain mt={expected_mt}: {page.url}",
            flush=True,
        )


def open_riskhub_time_decay_user(page: Page, login: str, step_delay_ms: int) -> None:
    page.wait_for_load_state("domcontentloaded", timeout=30_000)
    page.wait_for_timeout(1500)

    login_input = first_visible_locator(
        [
            page.locator('input[placeholder*="登录"]'),
            page.locator('input[placeholder*="login" i]'),
            page.locator('input[placeholder*="account" i]'),
            page.locator("input:visible"),
        ]
    )
    if login_input is None:
        raise RuntimeError("Could not find RiskHub login input.")
    login_input.click()
    login_input.press("Control+A")
    login_input.fill(login)
    pause(page, step_delay_ms)

    search_button = first_visible_locator(
        [
            page.get_by_role("button", name=re.compile(r"搜\s*索|search", re.I)),
            page.locator("button:visible").first,
        ]
    )
    if search_button is None:
        raise RuntimeError("Could not find RiskHub search button.")
    search_button.click(force=True)
    wait_for_settle(page)
    if not wait_for_login_text(page, login, timeout_ms=10_000):
        login_input.press("Enter")
        wait_for_settle(page)
        wait_for_login_text(page, login, timeout_ms=10_000)

    row = first_visible_locator(
        [
            page.locator(f'tr:has-text("{login}")'),
            page.locator(f'.ant-table-row:has-text("{login}")'),
            page.locator("tr").filter(has_text=login),
            page.locator(".ant-table-row").filter(has_text=login),
        ]
    )
    if row is None:
        login_text = first_visible_locator([page.get_by_text(login)])
        if login_text is None:
            raise RuntimeError(f"RiskHub did not show login={login} after search.")
        return
    select_row_checkbox(row, page)


def open_riskhub_linked_accounts_user(page: Page, login: str, step_delay_ms: int) -> None:
    page.wait_for_load_state("domcontentloaded", timeout=30_000)
    page.wait_for_timeout(1500)

    search_input = first_visible_locator(
        [
            page.locator('input[placeholder="输入搜索条件"]'),
            page.locator('input[placeholder*="搜索"]'),
            page.locator('input[placeholder*="search" i]'),
            page.locator("input:visible").nth(1),
        ]
    )
    if search_input is None:
        raise RuntimeError("Could not find RiskHub linked-account search input.")
    search_input.click()
    search_input.press("Control+A")
    search_input.fill(login)
    pause(page, step_delay_ms)

    search_button = first_visible_locator(
        [
            page.get_by_role("button", name=re.compile(r"搜\s*索|search", re.I)),
            page.locator("button:visible").first,
        ]
    )
    if search_button is None:
        raise RuntimeError("Could not find RiskHub linked-account search button.")
    search_button.click(force=True)
    wait_for_settle(page)
    page.wait_for_timeout(1500)


def select_row_checkbox(row: Locator, page: Page) -> None:
    checkbox = first_visible_locator(
        [
            row.locator('input[type="checkbox"]'),
            row.locator(".ant-checkbox"),
        ]
    )
    if checkbox is None:
        row.click(force=True)
        page.wait_for_timeout(500)
        return
    checkbox.click(force=True)
    page.wait_for_timeout(500)


def wait_for_settle(page: Page) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        pass


def wait_for_login_text(page: Page, login: str, timeout_ms: int) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        locator = page.get_by_text(login)
        try:
            if locator.count() > 0 and locator.first.is_visible(timeout=500):
                return True
        except Exception:
            pass
        page.wait_for_timeout(500)
    return False


def pause(page: Page, step_delay_ms: int) -> None:
    if step_delay_ms > 0:
        page.wait_for_timeout(step_delay_ms)


def wait_until_browsers_close(sessions: list[WebAppBrowserSession]) -> None:
    while any(session.browser and session.browser.is_connected() for session in sessions):
        time.sleep(1)


def close_session(session: WebAppBrowserSession) -> None:
    try:
        session.__exit__(None, None, None)
    except Exception:
        pass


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


if __name__ == "__main__":
    main()
