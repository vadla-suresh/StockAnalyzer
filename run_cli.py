"""Headless CLI runner for automated daily scans, reports, and Telegram/Email alerts."""
from __future__ import annotations

import argparse
import logging
import sys

from alerts.notifier import dispatch_scan_alerts
from alerts.report_gen import save_daily_reports
from config import settings
from engine.orchestrator import run_full_scan

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Indian NSE Stock Market Analyzer CLI")
    parser.add_argument(
        "--mode",
        choices=["full", "morning", "post_open", "evening", "intraday", "swing"],
        default="full",
        help="Scan mode to execute",
    )
    parser.add_argument("--capital", type=float, default=settings.capital_inr, help="Trading capital in INR")
    parser.add_argument("--universe", choices=["NIFTY50", "NIFTY100"], default=settings.scan_universe)
    parser.add_argument("--no-alerts", action="store_true", help="Skip Telegram/Email alerts")
    args = parser.parse_args()

    scan = run_full_scan(mode=args.mode, capital_inr=args.capital, universe_level=args.universe)
    html_path, md_path = save_daily_reports(scan)

    print("\n" + "=" * 68)
    print(f"SCAN COMPLETE | {scan['scan_date']} ({scan['mode']}) | Regime: {scan['regime']['label']} ({scan['regime']['score']}/100)")
    print("=" * 68)
    print(scan["summary_text"])
    print("-" * 68)
    print(f"Intraday Picks: {len(scan['intraday_picks'])} | Swing/Delivery Picks: {len(scan['swing_picks'])}")
    print(f"HTML Report: {html_path}")
    print(f"MD Report:   {md_path}")
    if not args.no_alerts:
        alert_res = dispatch_scan_alerts(scan)
        print(f"Telegram: {alert_res['telegram']}")
        print(f"Email:    {alert_res['email']}")
    print("=" * 68 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
