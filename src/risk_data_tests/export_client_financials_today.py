from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from risk_data_tests.browser import SafuriskBrowserSession
from risk_data_tests.collectors.client_financials import ClientFinancialsCollector
from risk_data_tests.config import ROOT_DIR, get_settings


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export current-day Client Financials data from Safurisk.",
    )
    parser.add_argument(
        "--business-date",
        help="Business date to export in YYYY-MM-DD format. Defaults to BUSINESS_DATE or today in BUSINESS_TIMEZONE.",
    )
    parser.add_argument(
        "--downloads-dir",
        default=str(ROOT_DIR / "downloads"),
        help="Directory where the exported file will be saved.",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run with a visible browser window. Useful for completing MFA manually.",
    )
    parser.add_argument(
        "--observe",
        action="store_true",
        help="Run visibly with slower steps so the export process can be observed.",
    )
    parser.add_argument(
        "--source",
        help="Source filter to apply before export. Defaults to DEFAULT_SOURCE from .env.",
    )
    parser.add_argument(
        "--step-delay-ms",
        type=int,
        default=0,
        help="Delay after key browser steps, in milliseconds.",
    )
    parser.add_argument(
        "--pause-before-export-ms",
        type=int,
        default=0,
        help="Extra delay before clicking the export icon, in milliseconds.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    if args.headed or args.observe:
        settings = replace(settings, headless=False)
    step_delay_ms = args.step_delay_ms
    pause_before_export_ms = args.pause_before_export_ms
    if args.observe:
        step_delay_ms = step_delay_ms or 1500
        pause_before_export_ms = pause_before_export_ms or 5000

    business_date = _resolve_business_date(
        explicit_date=args.business_date,
        env_date=settings.business_date,
        timezone=settings.business_timezone,
    )
    source = args.source or settings.default_source

    with SafuriskBrowserSession(settings) as session:
        page = session.ensure_logged_in()
        collector = ClientFinancialsCollector(
            page=page,
            base_url=settings.base_url,
            step_delay_ms=step_delay_ms,
        )
        output_path = collector.export_current_day_file(
            business_date=business_date,
            downloads_dir=Path(args.downloads_dir),
            source=source,
            pause_before_export_ms=pause_before_export_ms,
        )

    print(f"Exported Client Financials {business_date.isoformat()} source={source} to {output_path}")


def _resolve_business_date(
    explicit_date: str | None,
    env_date: str | None,
    timezone: str,
):
    if explicit_date:
        return datetime.strptime(explicit_date, "%Y-%m-%d").date()
    if env_date:
        return datetime.strptime(env_date, "%Y-%m-%d").date()
    return datetime.now(ZoneInfo(timezone)).date()


if __name__ == "__main__":
    main()
