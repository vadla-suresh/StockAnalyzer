"""Generates daily HTML & Markdown market briefings + concise Telegram message text."""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from config import REPORTS_DIR


def format_telegram_message(scan: dict[str, Any]) -> str:
    reg = scan.get("regime", {})
    lines = [
        f"📊 <b>NSE Market Brief — {scan.get('scan_date', '')}</b> ({scan.get('mode', 'FULL')})",
        f"Regime: <b>{html.escape(str(reg.get('label', 'N/A')))}</b> ({reg.get('score', 0)}/100)",
    ]
    if reg.get("nifty_close") is not None:
        lines.append(
            f"NIFTY 50: {reg['nifty_close']:,.2f} ({(reg.get('nifty_change_pct') or 0):+.2f}%) | VIX: {reg.get('vix', 'N/A')}"
        )
    lines.append(f"<i>{html.escape(str(reg.get('stance', '')))}</i>")

    leaders = [s["sector"] for s in scan.get("sectors", []) if s.get("status") == "LEADING"][:3]
    if leaders:
        lines.append(f"Leading Sectors: <b>{', '.join(leaders)}</b>")

    intraday = scan.get("intraday_picks", [])
    lines.append("\n⚡ <b>INTRADAY WATCHLIST</b>")
    if intraday:
        for p in intraday[:4]:
            icon = "🟢" if p["direction"] == "LONG" else "🔴"
            lines.append(
                f"{icon} <b>{p['symbol']}</b> ({p['direction']} · {p['score']}/100)\n"
                f"   Entry ₹{p['entry_mid']:,.1f} | SL ₹{p['stop_loss']:,.1f} | T1 ₹{p['target_1']:,.1f} | Qty {p['quantity']} (Est Chg ₹{p['est_charges_inr']:.0f})"
            )
    else:
        lines.append("• No high-conviction setups — preserve cash.")

    swing = scan.get("swing_picks", [])
    lines.append("\n📈 <b>DUAL-MOMENTUM SWING / DELIVERY (4–8w)</b>")
    if swing:
        for p in swing[:4]:
            tag = "🏆 CORE" if p.get("metrics", {}).get("is_core_pick") else "👀 WATCH"
            lines.append(
                f"{tag} <b>{p['symbol']}</b> ({p['confidence']} · {p['score']}/100)\n"
                f"   Buy {p['quantity']} @ ₹{p['entry_mid']:,.1f} (₹{p['position_value']:,.0f}) | Close-SL ₹{p['stop_loss']:,.1f} | T1 ₹{p['target_1']:,.1f} | Chg ₹{p['est_charges_inr']:.0f}"
            )
    else:
        lines.append("• Cash Shield active / no qualifying momentum leaders.")

    lines.append("\n⚠️ <i>Research decision-support only. Respect stops & DP/tax charges.</i>")
    return "\n".join(lines)


def generate_markdown_report(scan: dict[str, Any]) -> str:
    reg = scan.get("regime", {})
    lines = [
        f"# Indian Stock Market Strategy Brief — {scan.get('scan_date', '')} ({scan.get('mode', 'FULL')})",
        "",
        f"**Capital Basis:** ₹{scan.get('capital_inr', 10000):,.0f} | **Regime:** {reg.get('label', 'N/A')} ({reg.get('score', 0)}/100) | **NIFTY 50:** {reg.get('nifty_close', 'N/A')} ({(reg.get('nifty_change_pct') or 0):+.2f}%) | **India VIX:** {reg.get('vix', 'N/A')}",
        "",
        "## Strategist Executive Summary",
        "",
        scan.get("summary_text", ""),
        "",
        "## Intraday Watchlist (Same-Day)",
        "",
    ]
    if scan.get("intraday_picks"):
        lines.append("| Symbol | Dir | Score | Setup | Entry | SL | T1 | T2 | Qty | Charges | Net T1 | Net SL |")
        lines.append("|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for p in scan["intraday_picks"]:
            lines.append(
                f"| **{p['symbol']}** | {p['direction']} | {p['score']} | {p['setup_type']} | "
                f"₹{p['entry_mid']:,.1f} | ₹{p['stop_loss']:,.1f} | ₹{p['target_1']:,.1f} | ₹{p['target_2']:,.1f} | "
                f"{p['quantity']} | ₹{p['est_charges_inr']:,.1f} | ₹{p['net_t1_inr']:+,.0f} | ₹{p['net_sl_inr']:+,.0f} |"
            )
    else:
        lines.append("_No high-probability intraday setups passed today's filters._")

    lines += [
        "",
        "## Swing / Delivery — Dual-Momentum Leaders (4–8 Weeks)",
        "",
        "_Built from 3-year × 38-stock NSE backtest: Top-2 concentrated momentum leaders (>EMA200 + NIFTY cash shield) outperformed NIFTY ~4× net of exact DP/STT charges._",
        "",
    ]
    if scan.get("swing_picks"):
        lines.append("| Symbol | Score | Setup | Entry | SL | T1 (1–2w) | T2 (3–4w) | Qty | Charges (incl DP) | Net T1 | Net T2 |")
        lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for p in scan["swing_picks"]:
            lines.append(
                f"| **{p['symbol']}** | {p['score']} | {p['setup_type']} | "
                f"₹{p['entry_mid']:,.1f} | ₹{p['stop_loss']:,.1f} | ₹{p['target_1']:,.1f} | ₹{p['target_2']:,.1f} | "
                f"{p['quantity']} | ₹{p['est_charges_inr']:,.1f} | ₹{p['net_t1_inr']:+,.0f} | ₹{p['net_t2_inr']:+,.0f} |"
            )
        lines += ["", "### Why Each Swing Pick Was Selected", ""]
        for p in scan["swing_picks"]:
            lines.append(f"#### {p['symbol']} — {p['name']} ({p['sector']}) | Score {p['score']}/100")
            for r in p.get("reasons", []):
                lines.append(f"- {r}")
            if p.get("earnings_warning"):
                lines.append(f"- **WARNING:** {p['earnings_warning']}")
            lines.append(f"- **Invalidation:** {p.get('invalidation', '')}")
            lines.append("")
    else:
        lines.append("_No clean swing setups passed today's filters._")

    lines += ["---", "_Disclaimer: Automated research/educational analysis only, not SEBI-registered investment advice._"]
    return "\n".join(lines)


def generate_html_report(scan: dict[str, Any]) -> str:
    reg = scan.get("regime", {})

    def pick_cards(picks: list[dict[str, Any]], is_swing: bool) -> str:
        if not picks:
            return "<p style='color:#94a3b8;'>No high-probability setups passed today's strict filters.</p>"
        cards = []
        for p in picks:
            color = "#10b981" if p["direction"] == "LONG" else "#ef4444"
            reasons_html = "".join(f"<li>{html.escape(r)}</li>" for r in p.get("reasons", []))
            earn = f"<div style='color:#f59e0b;font-size:12px;margin-top:6px;'>⚠ {html.escape(p['earnings_warning'])}</div>" if p.get("earnings_warning") else ""
            cards.append(
                f"""
                <div style='background:#1e293b;border-left:4px solid {color};border-radius:8px;padding:14px;margin-bottom:12px;'>
                  <div style='display:flex;justify-content:space-between;align-items:center;'>
                    <div>
                      <span style='font-size:18px;font-weight:700;color:#f8fafc;'>{html.escape(p['symbol'])}</span>
                      <span style='color:#94a3b8;font-size:13px;margin-left:6px;'>{html.escape(p.get('sector',''))} · {html.escape(p.get('setup_type',''))}</span>
                    </div>
                    <span style='background:{color};color:#0f172a;padding:3px 10px;border-radius:12px;font-weight:700;font-size:12px;'>
                      {p['direction']} · {p['score']}/100
                    </span>
                  </div>
                  <div style='display:flex;gap:18px;flex-wrap:wrap;margin-top:10px;font-size:13px;color:#e2e8f0;'>
                    <div>Entry: <b>₹{p['entry_mid']:,.2f}</b></div>
                    <div>SL: <b style='color:#f87171;'>₹{p['stop_loss']:,.2f}</b></div>
                    <div>T1: <b style='color:#34d399;'>₹{p['target_1']:,.2f}</b></div>
                    <div>T2: <b style='color:#10b981;'>₹{p['target_2']:,.2f}</b></div>
                    <div>Qty: <b>{p['quantity']}</b> (₹{p['position_value']:,.0f})</div>
                    <div>Charges: <b>₹{p['est_charges_inr']:,.1f}</b></div>
                    <div>Net T1: <b style='color:#34d399;'>₹{p['net_t1_inr']:+,.0f}</b></div>
                    <div>Net SL: <b style='color:#f87171;'>₹{p['net_sl_inr']:+,.0f}</b></div>
                  </div>
                  <ul style='margin:8px 0 0 18px;color:#cbd5e1;font-size:13px;'>{reasons_html}</ul>
                  {earn}
                  <div style='color:#94a3b8;font-size:12px;margin-top:6px;'>Invalidation: {html.escape(p.get('invalidation',''))}</div>
                </div>
                """
            )
        return "\n".join(cards)

    summary_html = html.escape(scan.get("summary_text", "")).replace("\n", "<br>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>NSE Strategy Brief — {html.escape(str(scan.get('scan_date','')))}</title>
</head>
<body style="background:#0f172a;color:#f1f5f9;font-family:Segoe UI,Arial,sans-serif;max-width:960px;margin:0 auto;padding:24px;">
  <h1 style="margin:0;color:#38bdf8;">NSE Market Strategy Brief</h1>
  <p style="color:#94a3b8;margin:4px 0 18px 0;">
    Date: <b>{html.escape(str(scan.get('scan_date','')))}</b> · Mode: <b>{html.escape(str(scan.get('mode','')))}</b> · Capital: <b>₹{scan.get('capital_inr',10000):,.0f}</b>
  </p>
  <div style="background:#1e293b;border-radius:10px;padding:16px;margin-bottom:20px;">
    <div style="font-size:15px;font-weight:700;color:#facc15;margin-bottom:8px;">
      Regime: {html.escape(str(reg.get('label','N/A')))} ({reg.get('score',0)}/100) · NIFTY: {reg.get('nifty_close','N/A')} · India VIX: {reg.get('vix','N/A')}
    </div>
    <div style="font-size:13.5px;line-height:1.6;color:#e2e8f0;">{summary_html}</div>
  </div>
  <h2 style="color:#facc15;">⚡ Intraday Watchlist (Same-Day)</h2>
  {pick_cards(scan.get('intraday_picks', []), False)}
  <h2 style="color:#34d399;margin-top:24px;">📈 Swing / Delivery Picks (1 Week – 1 Month)</h2>
  {pick_cards(scan.get('swing_picks', []), True)}
  <hr style="border-color:#334155;margin-top:28px;">
  <p style="color:#64748b;font-size:12px;">Automated decision-support research report. Not SEBI-registered financial advice. Paper trade and verify levels before risking real capital.</p>
</body>
</html>"""


def save_daily_reports(scan: dict[str, Any]) -> tuple[Path, Path]:
    dt = str(scan.get("scan_date", "latest")).replace(":", "-")
    mode = str(scan.get("mode", "FULL")).lower()
    md_path = REPORTS_DIR / f"{dt}_{mode}.md"
    html_path = REPORTS_DIR / f"{dt}_{mode}.html"
    md_path.write_text(generate_markdown_report(scan), encoding="utf-8")
    html_path.write_text(generate_html_report(scan), encoding="utf-8")
    return html_path, md_path
