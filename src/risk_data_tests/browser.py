from __future__ import annotations

import re

import pyotp
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from risk_data_tests.config import Settings, WebAppSettings


class SafuriskBrowserSession:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.playwright: Playwright | None = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    def __enter__(self) -> "SafuriskBrowserSession":
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=self.settings.headless)
        storage_state = self.settings.storage_state if self.settings.storage_state.exists() else None
        self.context = self.browser.new_context(
            storage_state=str(storage_state) if storage_state else None,
            viewport={"width": 1440, "height": 1000},
            accept_downloads=True,
        )
        self.page = self.context.new_page()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

    def ensure_logged_in(self) -> Page:
        page = self._page
        page.goto(f"{self.settings.base_url}/", wait_until="networkidle")
        if "/login" not in page.url:
            return page

        if not self.settings.has_web_credentials:
            raise RuntimeError("SAFURISK_USER and SAFURISK_PASSWORD are required for web login.")

        page.locator("input").nth(0).fill(self.settings.username or "")
        page.locator('input[type="password"]').first.fill(self.settings.password or "")
        page.get_by_role("button", name=re.compile("login", re.I)).click()
        page.wait_for_timeout(1200)

        if "/login" in page.url and self._page_has_mfa_inputs(page):
            self._fill_mfa(page)

        page.wait_for_load_state("networkidle", timeout=45_000)
        page.wait_for_timeout(2000)
        if "/login" in page.url:
            raise RuntimeError("Login did not complete. Check MFA or credentials.")

        self.settings.storage_state.parent.mkdir(parents=True, exist_ok=True)
        self._context.storage_state(path=str(self.settings.storage_state))
        return page

    def _fill_mfa(self, page: Page) -> None:
        code = self.settings.totp_code
        if not code and self.settings.totp_secret:
            code = pyotp.TOTP(self.settings.totp_secret).now()
        if not code:
            if not self.settings.headless:
                print("MFA is required. Complete verification in the browser window...")
                page.wait_for_url(lambda url: "/login" not in url, timeout=180_000)
                return
            raise RuntimeError("MFA is required. Set SAFURISK_TOTP_SECRET or SAFURISK_TOTP_CODE.")

        visible_inputs: list[int] = []
        inputs = page.locator("input")
        for index in range(inputs.count()):
            if inputs.nth(index).bounding_box():
                visible_inputs.append(index)
        for index, digit in zip(visible_inputs, code):
            inputs.nth(index).fill(digit)
        page.get_by_role("button", name=re.compile("verify|confirm|submit", re.I)).click()

    @staticmethod
    def _page_has_mfa_inputs(page: Page) -> bool:
        body = page.locator("body").inner_text(timeout=10_000).lower()
        return "two-factor" in body or "authentication code" in body or "verify" in body

    @property
    def _page(self) -> Page:
        if self.page is None:
            raise RuntimeError("Browser session is not started.")
        return self.page

    @property
    def _context(self) -> BrowserContext:
        if self.context is None:
            raise RuntimeError("Browser context is not started.")
        return self.context


class WebAppBrowserSession:
    def __init__(self, settings: WebAppSettings, playwright: Playwright | None = None) -> None:
        self.settings = settings
        self.playwright: Playwright | None = playwright
        self._owns_playwright = playwright is None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    def __enter__(self) -> "WebAppBrowserSession":
        if self.playwright is None:
            self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=self.settings.headless)
        storage_state = self.settings.storage_state if self.settings.storage_state.exists() else None
        self.context = self.browser.new_context(
            storage_state=str(storage_state) if storage_state else None,
            viewport={"width": 1440, "height": 1000},
            accept_downloads=True,
        )
        self.page = self.context.new_page()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright and self._owns_playwright:
            self.playwright.stop()

    def open_ready_page(self, url: str, manual_login: bool = False) -> Page:
        page = self._page
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(1500)

        if self._looks_like_login_page(page):
            if self.settings.has_credentials:
                self._attempt_password_login(page)
                page.wait_for_timeout(1500)
            if self._looks_like_login_page(page) and manual_login:
                print(
                    "Login is required. Complete login/MFA in the browser window. "
                    "The script will continue after the login page is gone."
                )
                self._wait_for_manual_login(page)
            if self._looks_like_login_page(page):
                raise RuntimeError(
                    "Login did not complete. Run with --manual-login/--observe or configure credentials."
                )

        self.settings.storage_state.parent.mkdir(parents=True, exist_ok=True)
        self._context.storage_state(path=str(self.settings.storage_state))
        return page

    def _attempt_password_login(self, page: Page) -> None:
        username = self.settings.username or ""
        password = self.settings.password or ""

        user_inputs = page.locator(
            'input[type="email"], input[name*="user" i], input[name*="login" i], '
            'input[name*="account" i], input[placeholder*="user" i], '
            'input[placeholder*="email" i], input[placeholder*="login" i], input[type="text"]'
        )
        password_inputs = page.locator('input[type="password"]')

        if user_inputs.count() > 0:
            user_inputs.first.fill(username)
        if password_inputs.count() > 0:
            password_inputs.first.fill(password)

        submit = page.get_by_role("button", name=re.compile(r"log\s*in|login|sign\s*in|submit", re.I))
        if submit.count() > 0:
            submit.first.click()
        else:
            page.keyboard.press("Enter")

        page.wait_for_timeout(1200)
        self._fill_totp_if_present(page)
        page.wait_for_load_state("networkidle", timeout=45_000)

    def _fill_totp_if_present(self, page: Page) -> None:
        code = self.settings.totp_code
        if not code and self.settings.totp_secret:
            code = pyotp.TOTP(self.settings.totp_secret).now()
        if not code:
            return

        visible_inputs = []
        inputs = page.locator("input")
        for index in range(inputs.count()):
            if inputs.nth(index).bounding_box():
                visible_inputs.append(inputs.nth(index))

        if len(visible_inputs) >= len(code):
            for field, digit in zip(visible_inputs, code):
                field.fill(digit)
        elif visible_inputs:
            visible_inputs[-1].fill(code)

        submit = page.get_by_role("button", name=re.compile(r"verify|confirm|submit|continue", re.I))
        if submit.count() > 0:
            submit.first.click()
        else:
            page.keyboard.press("Enter")

    def _wait_for_manual_login(self, page: Page) -> None:
        deadline_ms = 180_000
        step_ms = 1000
        waited_ms = 0
        while waited_ms < deadline_ms:
            page.wait_for_timeout(step_ms)
            waited_ms += step_ms
            if not self._looks_like_login_page(page):
                page.wait_for_load_state("networkidle", timeout=45_000)
                page.wait_for_timeout(1500)
                return
        raise RuntimeError("Manual login did not complete within 180 seconds.")

    @staticmethod
    def _looks_like_login_page(page: Page) -> bool:
        url = page.url.lower()
        if any(token in url for token in ["/login", "/signin", "auth", "sso"]):
            return True
        try:
            password_inputs = page.locator('input[type="password"]')
            return password_inputs.count() > 0 and password_inputs.first.is_visible(timeout=500)
        except Exception:
            return False

    @property
    def _page(self) -> Page:
        if self.page is None:
            raise RuntimeError("Browser session is not started.")
        return self.page

    @property
    def _context(self) -> BrowserContext:
        if self.context is None:
            raise RuntimeError("Browser context is not started.")
        return self.context
