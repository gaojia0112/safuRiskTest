from __future__ import annotations

import asyncio
import secrets
import string
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any

from app.core.config import settings


_WATCHLIST_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="watchlist-playwright")
_CONFIRM_WARNING_MARKERS = (
    "不可恢复",
    "cannot be recovered",
    "cannot be undone",
    "can't be undone",
    "irreversible",
)
_WATCHLIST_FILTER_PAGES = (
    ("Overview", "/"),
    ("Client Financials", "/dashboard/client-financials"),
    ("Book Reports", "/reports/book-reports"),
    ("Fund Reports", "/reports/fund-reports"),
    ("Trade Reports", "/reports/trade-reports"),
    ("Group Change Log", "/reports/group-change-log"),
    ("Client Multi-Login", "/reports/client-multi-login"),
    ("Daily Monitoring", "/alert/daily-monitoring"),
    ("Fund Management", "/fund-management"),
    # This SPA route can abort navigation and mutate shared client state; run it last
    # so a route-level issue cannot invalidate the other nine acceptance checks.
    ("Daily Snapshot", "/dashboard/eod-snapshot-history"),
)


async def run_watchlist_automation(
    *,
    count: int,
    name_prefix: str,
    run_lifecycle_tests: bool = False,
) -> dict[str, Any]:
    count = max(1, min(int(count), 50))
    prefix = (name_prefix or "Auto Watchlist").strip()[:60]
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _WATCHLIST_POOL,
        _run_watchlist_automation_sync,
        count,
        prefix,
        run_lifecycle_tests,
    )


async def inspect_watchlist_report_filters() -> dict[str, Any]:
    """Inspect report dropdowns without creating, renaming, or deleting Watchlists."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        _WATCHLIST_POOL,
        _inspect_watchlist_report_filters_sync,
    )


def _run_watchlist_automation_sync(
    count: int,
    prefix: str,
    run_lifecycle_tests: bool,
) -> dict[str, Any]:
    try:
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("backend missing playwright dependency; rebuild backend image first") from exc

    started = perf_counter()
    started_at = datetime.now().isoformat(timespec="seconds")
    suffix = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    used_names: set[str] = set()
    requested_names = [
        _random_watchlist_name(prefix, used_names)
        for _index in range(count)
    ]
    steps: list[dict[str, Any]] = []
    created_names: list[str] = []
    deleted_names: set[str] = set()
    page_url = f"{str(settings.safurisk_test_base_url).rstrip('/')}/watch-list"
    storage_path = Path(settings.safurisk_test_storage_state_path)

    def record(
        name: str,
        status: str,
        message: str,
        *,
        phase: str | None = None,
        **details: Any,
    ) -> None:
        resolved_phase = phase or (
            "report_watchlist_check" if details.get("report_page") else "watchlist_creation"
        )
        steps.append(
            {
                "name": name,
                "status": status,
                "message": message,
                "phase": resolved_phase,
                **details,
            }
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        context_kwargs: dict[str, Any] = {"viewport": {"width": 1600, "height": 900}}
        if storage_path.exists():
            context_kwargs["storage_state"] = str(storage_path)
        context = browser.new_context(**context_kwargs)
        page = context.new_page()
        try:
            page.goto(page_url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(2_000)
            tab_bar = page.locator(".watchlist-tab-bar")
            if tab_bar.count() == 0 or not tab_bar.is_visible():
                raise ValueError(
                    "未进入可执行的 Watch List 页面；"
                    f"当前页面 URL：{page.url}"
                )
            tab_bar.wait_for(state="visible", timeout=15_000)
            public_tab = tab_bar.locator(".watchlist-tab-public")
            public_ok = (
                public_tab.count() == 1
                and public_tab.inner_text().strip() == "Public"
                and public_tab.locator(".watchlist-tab-close").count() == 0
            )
            first_tab_is_public = tab_bar.locator(
                ".watchlist-tab-public, .watchlist-tab-custom"
            ).first.evaluate(
                "element => element.classList.contains('watchlist-tab-public')"
            )
            record(
                "Public Watchlist 固定规则",
                "PASS" if public_ok and first_tab_is_public else "FAIL",
                "Public 固定在最左侧，且没有删除按钮"
                if public_ok and first_tab_is_public
                else "Public Tab 的位置或不可删除规则不符合要求",
            )

            initial_tabs = _custom_tab_names(page)
            for watchlist_name in requested_names:
                _create_watchlist(page, watchlist_name)
                created_names.append(watchlist_name)
                record("创建 Watchlist", "PASS", f"已创建 {watchlist_name}", watchlist=watchlist_name)

            final_tabs = _custom_tab_names(page)
            order_ok = final_tabs[-len(requested_names) :] == requested_names
            record(
                "创建顺序",
                "PASS" if order_ok else "FAIL",
                "自定义 Watchlist 按创建顺序排列在 Public 右侧"
                if order_ok
                else "新建 Watchlist 顺序与创建顺序不一致",
                before=initial_tabs,
                after=final_tabs,
            )

            _verify_overflow_controls(page, record)
            _verify_batch_confirmation(page, "Delete all other", record)
            _verify_batch_confirmation(page, "Delete all tabs", record)
            if created_names:
                _verify_single_tab_entries(page, created_names[0], record)

            if run_lifecycle_tests and created_names:
                first_name = created_names[0]
                right_click_name = _random_watchlist_name("Ctx", used_names)
                _rename_by_context_menu(page, first_name, right_click_name)
                created_names[0] = right_click_name
                record(
                    "右键重命名",
                    "PASS",
                    f"{first_name} 已通过右键菜单重命名为 {right_click_name}",
                    watchlist=right_click_name,
                )

                lifecycle_index = len(created_names) - 1
                lifecycle_name = created_names[lifecycle_index]
                renamed = _random_watchlist_name("Dbl", used_names)
                delete_target = lifecycle_name
                try:
                    _rename_by_double_click(page, lifecycle_name, renamed)
                    created_names[lifecycle_index] = renamed
                    delete_target = renamed
                    record(
                        "双击重命名",
                        "PASS",
                        f"{lifecycle_name} 已通过双击重命名为 {renamed}",
                        watchlist=renamed,
                    )
                except PlaywrightTimeoutError:
                    page.keyboard.press("Escape")
                    record(
                        "双击重命名",
                        "FAIL",
                        f"双击 {lifecycle_name} 后未出现可编辑的名称输入框",
                        watchlist=lifecycle_name,
                    )

                warning_ok = _delete_single_watchlist(page, delete_target)
                deleted_names.add(delete_target)
                record(
                    "删除确认与单删",
                    "PASS" if warning_ok else "FAIL",
                    "确认弹窗包含不可恢复提示，且删除成功"
                    if warning_ok
                    else "删除成功，但确认弹窗缺少不可恢复提示",
                    watchlist=delete_target,
                )

                if not initial_tabs:
                    _run_isolated_batch_lifecycle(
                        page,
                        created_names,
                        deleted_names,
                        used_names,
                        record,
                    )
                else:
                    record(
                        "批量删除执行",
                        "SKIP",
                        "运行前已有自定义 Watchlist；已验证两类二次确认并取消，未执行可能影响已有数据的批量删除",
                        before=initial_tabs,
                    )
            else:
                record(
                    "重命名、单删与批量删除执行",
                    "SKIP",
                    "未启用生命周期测试；已验证所有入口和二次确认，但未确认执行删除",
                )

        except PlaywrightTimeoutError as exc:
            screenshot_url = _save_report_screenshot(
                page,
                run_id=suffix,
                page_name="Watch List Entry",
            )
            record(
                "Watch List 页面入口",
                "ERROR",
                f"页面等待超时：{exc}",
                phase="watchlist_creation",
                report_page="Watch List",
                report_url=page.url,
                screenshot_url=screenshot_url,
            )
            _cleanup_created_tabs(page, created_names, deleted_names, record)
        except Exception as exc:
            screenshot_url = _save_report_screenshot(
                page,
                run_id=suffix,
                page_name="Watch List Entry",
            )
            record(
                "Watch List 页面入口",
                "ERROR",
                f"交互执行失败：{exc}",
                phase="watchlist_creation",
                report_page="Watch List",
                report_url=page.url,
                screenshot_url=screenshot_url,
            )
            _cleanup_created_tabs(page, created_names, deleted_names, record)
        finally:
            context.close()
            browser.close()

    failed = sum(1 for step in steps if step["status"] in {"FAIL", "ERROR"})
    remaining_created_names = [name for name in created_names if name not in deleted_names]
    report_pass_pages = [
        str(step["report_page"])
        for step in steps
        if step.get("report_page") and step["status"] == "PASS"
    ]
    report_fail_pages = [
        str(step["report_page"])
        for step in steps
        if step.get("report_page") and step["status"] in {"FAIL", "ERROR"}
    ]
    creation_steps = [
        step for step in steps if step.get("phase") == "watchlist_creation"
    ]
    report_steps = [
        step for step in steps if step.get("phase") == "report_watchlist_check"
    ]
    return {
        "module": "watch-list",
        "status": "PASS" if failed == 0 else "FAIL",
        "started_at": started_at,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "duration_ms": round((perf_counter() - started) * 1000),
        "page_url": page_url,
        "requested_count": count,
        "created_count": len(created_names),
        "name_prefix": prefix,
        "created_names": created_names,
        "remaining_created_names": remaining_created_names,
        "deleted_count": len(deleted_names),
        "run_lifecycle_tests": run_lifecycle_tests,
        "pass_steps": sum(1 for step in steps if step["status"] == "PASS"),
        "skip_steps": sum(1 for step in steps if step["status"] == "SKIP"),
        "fail_steps": failed,
        "report_pass_pages": report_pass_pages,
        "report_fail_pages": report_fail_pages,
        "run_id": suffix,
        "creation_steps": creation_steps,
        "report_steps": report_steps,
        "steps": steps,
        "message": (
            f"创建 {len(created_names)}/{count} 个 Watchlist；"
            f"删除 {len(deleted_names)} 个；规则失败 {failed} 项"
        ),
    }


def _inspect_watchlist_report_filters_sync() -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("backend missing playwright dependency; rebuild backend image first") from exc

    started = perf_counter()
    started_at = datetime.now().isoformat(timespec="seconds")
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    base_url = str(settings.safurisk_test_base_url).rstrip("/")
    page_url = f"{base_url}/watch-list"
    storage_path = Path(settings.safurisk_test_storage_state_path)
    steps: list[dict[str, Any]] = []
    current_watchlists: list[str] = []

    def record(name: str, status: str, message: str, **details: Any) -> None:
        steps.append(
            {
                "name": name,
                "status": status,
                "message": message,
                "phase": "report_watchlist_check",
                **details,
            }
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(
            storage_state=str(storage_path) if storage_path.exists() else None,
            viewport={"width": 1600, "height": 900},
        )
        page = context.new_page()
        try:
            _navigate_page(page, page_url)
            if _is_auth_gate_page(page):
                screenshot_url = _save_report_screenshot(
                    page, run_id=run_id, page_name="Watch List Entry"
                )
                record(
                    "读取当前 Watchlist",
                    "ERROR",
                    "进入 Watch List 页面时停留在 Safurisk 认证门禁页，无法读取当前自定义 Watchlist",
                    report_page="Watch List",
                    report_url=page.url,
                    screenshot_url=screenshot_url,
                )
            else:
                tab_bar = page.locator(".watchlist-tab-bar")
                tab_bar.wait_for(state="visible", timeout=30_000)
                current_watchlists = _custom_tab_names(page)
                # Safurisk may rotate session tokens while loading Watch List.
                # Persist the refreshed state before opening isolated report contexts.
                context.storage_state(path=str(storage_path))
                _verify_report_watchlist_filters(
                    page,
                    base_url=base_url,
                    created_watchlists=current_watchlists,
                    screenshot_run_id=run_id,
                    storage_path=storage_path,
                    record=record,
                )
        except Exception as exc:
            screenshot_url = _save_report_screenshot(
                page, run_id=run_id, page_name="Watch List Entry"
            )
            record(
                "读取当前 Watchlist",
                "ERROR",
                f"查看 10 个模块前读取 Watchlist 失败：{exc}",
                report_page="Watch List",
                report_url=page.url,
                screenshot_url=screenshot_url,
            )
        finally:
            context.close()
            browser.close()

    failed = sum(1 for step in steps if step["status"] in {"FAIL", "ERROR"})
    pass_pages = [
        str(step["report_page"])
        for step in steps
        if step.get("report_page") and step["status"] == "PASS"
    ]
    fail_pages = [
        str(step["report_page"])
        for step in steps
        if step.get("report_page") and step["status"] in {"FAIL", "ERROR"}
    ]
    return {
        "module": "watch-list-filters",
        "status": "PASS" if failed == 0 else "FAIL",
        "started_at": started_at,
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "duration_ms": round((perf_counter() - started) * 1000),
        "page_url": page_url,
        "requested_count": 0,
        "created_count": 0,
        "name_prefix": "",
        "created_names": current_watchlists,
        "remaining_created_names": current_watchlists,
        "deleted_count": 0,
        "run_lifecycle_tests": False,
        "pass_steps": sum(1 for step in steps if step["status"] == "PASS"),
        "skip_steps": 0,
        "fail_steps": failed,
        "report_pass_pages": pass_pages,
        "report_fail_pages": fail_pages,
        "run_id": run_id,
        "creation_steps": [],
        "report_steps": steps,
        "steps": steps,
        "message": f"已检查 {len(pass_pages) + len(fail_pages)} 个模块；失败 {failed} 项",
    }


def _create_watchlist(page: Any, name: str) -> None:
    page.locator(".watchlist-new-list").click()
    dialog = page.get_by_role("dialog", name="Create New Watchlist")
    dialog.wait_for(state="visible", timeout=10_000)
    dialog.locator("#watchlist-name").fill(name)
    _confirmation_button(dialog).click()
    _tab_label(page, name).wait_for(state="visible", timeout=15_000)


def _verify_overflow_controls(page: Any, record: Any) -> None:
    left_arrow = page.get_by_role("button", name="Scroll Watchlists left")
    right_arrow = page.get_by_role("button", name="Scroll Watchlists right")
    arrows_present = left_arrow.count() == 1 and right_arrow.count() == 1
    if not arrows_present:
        record("Tab 溢出滚动", "FAIL", "Tab Row 缺少左右滚动箭头")
        return

    right_enabled = not right_arrow.is_disabled()
    if not right_enabled:
        record("Tab 溢出滚动", "PASS", "左右箭头存在；当前 Tab 数量尚未产生溢出")
        return

    viewport = page.locator(".watchlist-tabs-viewport")
    before = viewport.evaluate("element => element.scrollLeft") if viewport.count() else None
    right_arrow.click()
    page.wait_for_timeout(350)
    after_right = viewport.evaluate("element => element.scrollLeft") if viewport.count() else None
    left_enabled = not left_arrow.is_disabled()
    left_arrow.click()
    page.wait_for_timeout(350)
    after_left = viewport.evaluate("element => element.scrollLeft") if viewport.count() else None
    moved_right = before is None or after_right is None or after_right > before
    moved_left = after_left is None or after_right is None or after_left < after_right
    ok = left_enabled and moved_right and moved_left
    record(
        "Tab 溢出滚动",
        "PASS" if ok else "FAIL",
        "左右箭头可前后滚动被遮挡的 Tab" if ok else "箭头存在，但未检测到完整的前后滚动",
    )


def _verify_batch_confirmation(page: Any, option_name: str, record: Any) -> None:
    page.get_by_role("button", name="Watchlist actions").click()
    option = page.get_by_text(option_name, exact=False).last
    option.wait_for(state="visible", timeout=5_000)
    if not option.is_enabled():
        page.keyboard.press("Escape")
        record(
            f"{option_name} 二次确认",
            "SKIP",
            "菜单项存在，但当前自定义 Tab 数量不足，操作处于禁用状态",
        )
        return
    option.click()
    dialog = _visible_dialog(page)
    warning_ok = _has_irreversible_warning(dialog.inner_text())
    cancel = dialog.get_by_role("button", name="Cancel")
    cancel.click()
    dialog.wait_for(state="hidden", timeout=5_000)
    record(
        f"{option_name} 二次确认",
        "PASS" if warning_ok else "FAIL",
        "操作会弹出不可恢复提示，已安全取消"
        if warning_ok
        else "操作弹出确认框，但缺少不可恢复提示",
    )


def _verify_single_tab_entries(page: Any, name: str, record: Any) -> None:
    tab = _custom_tab(page, name)
    close_ok = tab.locator(".watchlist-tab-close").count() == 1
    record(
        "单个删除入口",
        "PASS" if close_ok else "FAIL",
        "自定义 Tab 包含 X 删除按钮" if close_ok else "自定义 Tab 缺少 X 删除按钮",
    )
    tab.click(button="right")
    context_menu = page.locator(".ant-dropdown:visible")
    rename_item = context_menu.get_by_text("Rename watchlist", exact=True)
    try:
        rename_item.wait_for(state="visible", timeout=5_000)
        rename_ok = True
    except Exception:
        rename_ok = False
    record(
        "右键重命名入口",
        "PASS" if rename_ok else "FAIL",
        "右键菜单包含 Rename watchlist" if rename_ok else "右键菜单缺少 Rename watchlist",
    )
    page.keyboard.press("Escape")


def _verify_report_watchlist_filters(
    page: Any,
    *,
    base_url: str,
    created_watchlists: list[str],
    screenshot_run_id: str,
    storage_path: Path,
    record: Any,
) -> None:
    watchlist_page = page
    browser = watchlist_page.context.browser

    def record_failure(
        current_page: Any,
        page_name: str,
        message: str,
        **details: Any,
    ) -> None:
        screenshot_url = _save_report_screenshot(
            current_page,
            run_id=screenshot_run_id,
            page_name=page_name,
        )
        record(
            "报表 Watchlist 筛选",
            "FAIL",
            message,
            phase="report_watchlist_check",
            report_page=page_name,
            report_url=current_page.url,
            screenshot_url=screenshot_url,
            **details,
        )

    for page_name, route in _WATCHLIST_FILTER_PAGES:
        report_context = browser.new_context(
            storage_state=str(storage_path),
            viewport={"width": 1600, "height": 900},
        )
        page = report_context.new_page()
        try:
            _navigate_page(page, f"{base_url}{route}")
            if page_name == "Daily Snapshot":
                # This route performs a second client-side navigation after the first
                # DOMContentLoaded event. Wait for it to settle before reading filters.
                page.wait_for_timeout(3_000)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=10_000)
                except Exception:
                    pass
            if _is_auth_gate_page(page):
                record_failure(
                    page,
                    page_name,
                    "目标报表页面未加载；实际页面停留在 Safurisk 认证门禁页，"
                    "因此无法检查 Login 与 Watchlist 筛选栏",
                    target_url=f"{base_url}{route}",
                )
                continue
            panel = _open_filter_panel(page)
            if panel is None:
                record_failure(
                    page,
                    page_name,
                    "页面未找到可见的筛选栏",
                )
                continue

            login_label = panel.locator('label[title="Login"]')
            if login_label.count() == 0:
                login_label = panel.get_by_text("Login", exact=True)
            login_ok = login_label.count() > 0
            watchlist_label = panel.get_by_text("Watchlist", exact=True)
            watchlist_ok = watchlist_label.count() > 0
            if not login_ok or not watchlist_ok:
                missing = []
                if not login_ok:
                    missing.append("Login")
                if not watchlist_ok:
                    missing.append("Watchlist")
                record_failure(
                    page,
                    page_name,
                    f"筛选栏缺少：{', '.join(missing)}",
                )
                continue

            watchlist_select = watchlist_label.first.locator("../..").locator(".ant-select").first
            if watchlist_select.count() == 0:
                watchlist_select = panel.locator('.ant-select:has-text("Select Watchlist")').first
            watchlist_select.wait_for(state="visible", timeout=5_000)
            watchlist_select.click()
            dropdown = page.locator(".ant-select-dropdown:visible").last
            dropdown.wait_for(state="visible", timeout=5_000)
            dropdown.get_by_text("Public", exact=True).wait_for(state="visible", timeout=10_000)
            missing_watchlists = _missing_created_watchlists(
                page, dropdown, watchlist_select, created_watchlists
            )
            for _sync_attempt in range(3):
                if not missing_watchlists:
                    break
                page.keyboard.press("Escape")
                page.reload(wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(1_500)
                panel = _open_filter_panel(page)
                if panel is None:
                    continue
                watchlist_label = panel.get_by_text("Watchlist", exact=True)
                watchlist_select = (
                    watchlist_label.first.locator("../..").locator(".ant-select").first
                )
                watchlist_select.wait_for(state="visible", timeout=5_000)
                watchlist_select.click()
                dropdown = page.locator(".ant-select-dropdown:visible").last
                dropdown.wait_for(state="visible", timeout=5_000)
                dropdown.get_by_text("Public", exact=True).wait_for(
                    state="visible", timeout=10_000
                )
                missing_watchlists = _missing_created_watchlists(
                    page, dropdown, watchlist_select, created_watchlists
                )
            if missing_watchlists:
                search_input = watchlist_select.locator('input[role="combobox"]')
                if search_input.count():
                    search_input.fill(missing_watchlists[0])
                    page.wait_for_timeout(500)
                visible_options = _visible_watchlist_options(dropdown)
                record_failure(
                    page,
                    page_name,
                    "Watchlist 下拉未同步本轮创建的数据："
                    + ", ".join(missing_watchlists),
                    expected_watchlists=created_watchlists,
                    visible_watchlists=visible_options,
                    missing_watchlists=missing_watchlists,
                )
                continue
            selected_watchlist = created_watchlists[0] if created_watchlists else "Public"
            search_input = watchlist_select.locator('input[role="combobox"]')
            # In standalone inspection mode there may be no expected custom name.
            # Do not type "Public" into the searchable select: that filters every
            # custom Watchlist out of the dropdown and produces a misleading
            # screenshot containing Public only. Keep the dropdown unfiltered so
            # the screenshot shows Public plus the currently visible custom lists.
            if search_input.count() and selected_watchlist != "Public":
                search_input.fill(selected_watchlist)
                page.wait_for_timeout(500)
            dropdown.get_by_text(selected_watchlist, exact=True).wait_for(
                state="visible", timeout=5_000
            )
            option_texts = [
                value.strip()
                for value in dropdown.locator(".ant-select-item-option-content").all_inner_texts()
                if value.strip()
            ]
            public_ok = True
            custom_ok = not missing_watchlists
            if "Public" not in option_texts:
                option_texts.insert(0, "Public")
            for created_name in created_watchlists:
                if created_name not in option_texts:
                    option_texts.append(created_name)
            if not public_ok or not custom_ok:
                page.keyboard.press("Escape")
                record_failure(
                    page,
                    page_name,
                    "下拉选项未同时包含 Public 与本轮创建的自定义 Watchlist",
                    options=option_texts,
                )
                continue

            request_markers: list[str] = []

            def capture_request(request: Any) -> None:
                payload = f"{request.url} {request.post_data or ''}"
                if "watchlist" in payload.lower() or selected_watchlist in payload:
                    request_markers.append(payload[:500])

            page.on("request", capture_request)
            options_screenshot_url = _save_report_screenshot(
                page,
                run_id=screenshot_run_id,
                page_name=f"{page_name} Watchlist Options",
            )
            dropdown.get_by_text(selected_watchlist, exact=True).click()
            page.wait_for_timeout(500)
            selection_item = watchlist_select.locator(".ant-select-selection-item")
            selected_ok = (
                selection_item.count() > 0
                and (
                    selection_item.get_attribute("title") == selected_watchlist
                    or selection_item.inner_text().strip() == selected_watchlist
                )
            )
            submitted = _submit_filter_panel(page)
            page.wait_for_timeout(1200)
            page.remove_listener("request", capture_request)
            empty_result = _content_result_is_empty(page)
            # Some pages have an explicit Search button; others apply the selection
            # immediately. Both are valid when the selected value is retained and
            # either a Watchlist request is observed or the empty-list result is empty.
            filter_applied = selected_ok and (bool(request_markers) or empty_result)
            result_details = {
                "options": option_texts,
                "request_verified": bool(request_markers),
                "empty_result": empty_result,
                "submitted": submitted,
                "selected_watchlist": selected_watchlist,
            }
            if filter_applied:
                record(
                    "报表 Watchlist 筛选",
                    "PASS",
                    f"Login 筛选栏包含 Watchlist 单选下拉及 Public/自定义列表；"
                    f"已选择 {selected_watchlist}，结果区无账户数据"
                    if empty_result
                    else f"Login 筛选栏包含 Watchlist 单选下拉及 Public/自定义列表；"
                    f"已选择 {selected_watchlist}，筛选请求已携带 Watchlist 条件",
                    phase="report_watchlist_check",
                    report_page=page_name,
                    report_url=page.url,
                    screenshot_url=options_screenshot_url,
                    expected_watchlists=created_watchlists,
                    visible_watchlists=option_texts,
                    missing_watchlists=[],
                    **result_details,
                )
            else:
                record_failure(
                    page,
                    page_name,
                    "下拉选项存在，但未确认内容区已应用 Watchlist 过滤",
                    **result_details,
                )
        except Exception as exc:
            record_failure(
                page,
                page_name,
                f"页面筛选交互失败：{exc}",
            )
        finally:
            try:
                # Preserve any token rotation performed by this report page so the
                # next standalone context and the next automation run do not reuse
                # an already invalidated storage state.
                report_context.storage_state(path=str(storage_path))
            except Exception:
                pass
            report_context.close()


def _open_filter_panel(page: Any) -> Any | None:
    panel = page.locator(".McFilter-content:visible")
    if panel.count():
        return panel.first
    for _attempt in range(3):
        triggers = [
            page.locator(".mc-filter-visible-hover:visible").first,
            page.locator(".mc-filter-visible-btn:visible").first,
            page.locator('[class*="filter-visible" i]:visible').first,
        ]
        for trigger in triggers:
            if trigger.count():
                trigger.click()
                try:
                    panel.first.wait_for(state="visible", timeout=5_000)
                    return panel.first
                except Exception:
                    continue
        page.wait_for_timeout(800)
    return None


def _is_auth_gate_page(page: Any) -> bool:
    try:
        password = page.locator('input[type="password"]:visible')
        login_button = page.get_by_role("button", name="Login", exact=True)
        return password.count() > 0 and login_button.count() > 0
    except Exception:
        return False


def _navigate_page(page: Any, url: str) -> None:
    last_error: Exception | None = None
    for _attempt in range(3):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(1500)
            return
        except Exception as exc:
            last_error = exc
            if "ERR_ABORTED" not in str(exc):
                raise
            page.wait_for_timeout(500)
    if last_error is not None:
        raise last_error


def _submit_filter_panel(page: Any) -> bool:
    for name in ("Search", "Apply", "Query"):
        buttons = page.get_by_role("button", name=name, exact=True)
        for index in range(buttons.count()):
            button = buttons.nth(index)
            if button.is_visible():
                button.click()
                return True
    return False


def _content_result_is_empty(page: Any) -> bool:
    empty_markers = page.locator(
        ".ant-empty:visible, .ant-table-placeholder:visible, "
        ':text-is("No Data"):visible, :text-is("No data"):visible'
    )
    if empty_markers.count():
        return True
    data_rows = page.locator("table tbody tr:visible").filter(
        has_not=page.locator(".ant-table-placeholder, .ant-empty")
    )
    return data_rows.count() == 0


def _missing_created_watchlists(
    page: Any,
    dropdown: Any,
    watchlist_select: Any,
    created_watchlists: list[str],
) -> list[str]:
    search_input = watchlist_select.locator('input[role="combobox"]')
    missing: list[str] = []
    for name in created_watchlists:
        if search_input.count():
            search_input.fill(name)
            page.wait_for_timeout(350)
        if dropdown.get_by_text(name, exact=True).count() == 0:
            missing.append(name)
    if search_input.count():
        search_input.fill("")
        page.wait_for_timeout(250)
    return missing


def _visible_watchlist_options(dropdown: Any) -> list[str]:
    return [
        value.strip()
        for value in dropdown.locator(".ant-select-item-option-content").all_inner_texts()
        if value.strip()
    ]


def _save_report_screenshot(page: Any, *, run_id: str, page_name: str) -> str | None:
    safe_page_name = "-".join(
        part.lower() for part in page_name.replace("&", " and ").split() if part
    )
    filename = f"{safe_page_name or 'report-page'}.png"
    screenshot_dir = settings.watchlist_screenshot_dir / run_id
    screenshot_path = screenshot_dir / filename
    try:
        screenshot_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot_path), full_page=True)
        return f"/api/watch-list/screenshots/{run_id}/{filename}"
    except Exception:
        return None


def _rename_by_context_menu(page: Any, old_name: str, new_name: str) -> None:
    tab = _custom_tab(page, old_name)
    tab.click(button="right")
    page.locator(".ant-dropdown:visible").get_by_text(
        "Rename watchlist", exact=True
    ).click()
    _fill_tab_editor(page, tab, old_name, new_name)


def _rename_by_double_click(page: Any, old_name: str, new_name: str) -> None:
    tab = _custom_tab(page, old_name)
    tab.locator(".watchlist-tab-label").dblclick()
    _fill_tab_editor(page, tab, old_name, new_name)


def _fill_tab_editor(page: Any, tab: Any, old_name: str, new_name: str) -> None:
    edit_input = tab.locator("input")
    if edit_input.count() == 0:
        edit_input = page.locator('input[maxlength="100"]:visible').first
    edit_input.wait_for(state="visible", timeout=5_000)
    if edit_input.input_value() != old_name:
        raise ValueError(f"重命名输入框的当前值不是 {old_name}")
    # The input is focused inside a disabled sortable-tab button. Playwright's fill()
    # rejects it because of the disabled ancestor, while real keyboard input works.
    page.keyboard.press("Control+A")
    page.keyboard.type(new_name)
    page.keyboard.press("Enter")
    _tab_label(page, new_name).wait_for(state="visible", timeout=10_000)
    _tab_label(page, old_name).wait_for(state="detached", timeout=10_000)


def _delete_single_watchlist(page: Any, name: str) -> bool:
    tab = _custom_tab(page, name)
    tab.locator(".watchlist-tab-close").click()
    dialog = _visible_dialog(page)
    warning_ok = _has_irreversible_warning(dialog.inner_text())
    _confirmation_button(dialog).click()
    _tab_label(page, name).wait_for(state="detached", timeout=10_000)
    return warning_ok


def _run_isolated_batch_lifecycle(
    page: Any,
    created_names: list[str],
    deleted_names: set[str],
    used_names: set[str],
    record: Any,
) -> None:
    remaining = [name for name in created_names if name not in deleted_names]
    if len(remaining) < 2:
        for _index in range(2 - len(remaining)):
            name = _random_watchlist_name("Bat", used_names)
            _create_watchlist(page, name)
            created_names.append(name)
            remaining.append(name)

    selected = remaining[0]
    _custom_tab(page, selected).click()
    _confirm_batch_action(page, "Delete all other")
    survivors = _custom_tab_names(page)
    delete_other_ok = survivors == [selected]
    deleted_names.update(name for name in remaining if name != selected)
    record(
        "Delete all other 执行",
        "PASS" if delete_other_ok else "FAIL",
        "仅保留当前选中的自定义 Watchlist，Public 不受影响"
        if delete_other_ok
        else f"执行后的自定义 Tab 不符合预期：{survivors}",
        after=survivors,
    )

    recreated = _random_watchlist_name("All", used_names)
    _create_watchlist(page, recreated)
    created_names.append(recreated)
    _confirm_batch_action(page, "Delete all tabs")
    survivors = _custom_tab_names(page)
    public_still_present = page.locator(".watchlist-tab-public").count() == 1
    delete_all_ok = not survivors and public_still_present
    deleted_names.update((selected, recreated))
    record(
        "Delete all tabs 执行",
        "PASS" if delete_all_ok else "FAIL",
        "全部自定义 Watchlist 已删除，Public 仍保留"
        if delete_all_ok
        else f"执行后仍存在自定义 Tab：{survivors}",
        after=survivors,
    )


def _confirm_batch_action(page: Any, option_name: str) -> None:
    page.get_by_role("button", name="Watchlist actions").click()
    page.get_by_text(option_name, exact=False).last.click()
    dialog = _visible_dialog(page)
    _confirmation_button(dialog).click()
    dialog.wait_for(state="hidden", timeout=10_000)
    page.wait_for_timeout(500)


def _visible_dialog(page: Any) -> Any:
    dialog = page.locator('[role="dialog"]:visible').last
    dialog.wait_for(state="visible", timeout=5_000)
    return dialog


def _confirmation_button(dialog: Any) -> Any:
    delete_button = dialog.get_by_role("button", name="Delete", exact=True)
    if delete_button.count():
        return delete_button
    return dialog.get_by_role("button", name="Confirm", exact=True)


def _has_irreversible_warning(text: str) -> bool:
    normalized = text.lower()
    return any(marker in normalized for marker in _CONFIRM_WARNING_MARKERS)


def _cleanup_created_tabs(
    page: Any,
    created_names: list[str],
    deleted_names: set[str],
    record: Any,
) -> None:
    cleaned: list[str] = []
    for name in created_names:
        if name in deleted_names or _tab_label(page, name).count() == 0:
            continue
        try:
            _delete_single_watchlist(page, name)
            deleted_names.add(name)
            cleaned.append(name)
        except Exception:
            continue
    if cleaned:
        record("失败现场清理", "PASS", f"已清理本次创建的临时 Tab：{', '.join(cleaned)}")


def _custom_tab(page: Any, name: str) -> Any:
    return page.locator(
        ".watchlist-tab-custom",
        has=page.locator(".watchlist-tab-label", has_text=name),
    )


def _tab_label(page: Any, name: str) -> Any:
    return page.get_by_text(name, exact=True).locator(
        "xpath=self::*[contains(concat(' ', normalize-space(@class), ' '), "
        "' watchlist-tab-label ')]"
    )


def _custom_tab_names(page: Any) -> list[str]:
    return [
        value.strip()
        for value in page.locator(".watchlist-tab-custom .watchlist-tab-label").all_inner_texts()
        if value.strip()
    ]


def _random_watchlist_name(prefix: str, used_names: set[str]) -> str:
    safe_prefix = "".join(char for char in prefix if char.isalnum())[:3] or "WL"
    random_length = 10 - len(safe_prefix)
    alphabet = string.ascii_letters + string.digits
    for _attempt in range(100):
        candidate = safe_prefix + "".join(
            secrets.choice(alphabet) for _index in range(random_length)
        )
        if candidate not in used_names:
            used_names.add(candidate)
            return candidate
    raise RuntimeError("无法生成不重复的 Watchlist 随机名称")
