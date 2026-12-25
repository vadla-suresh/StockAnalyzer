"""Free Telegram Bot & Gmail SMTP email alert dispatcher."""
from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import requests

from alerts.report_gen import format_telegram_message, generate_html_report, generate_markdown_report
from config import settings

logger = logging.getLogger(__name__)


def send_telegram_alert(message_html: str) -> tuple[bool, str]:
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if not token or not chat_id:
        return False, "Telegram not configured (set TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID in .env)."
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        # Telegram limit ~4096 chars per message
        text = message_html[:4000]
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
        if resp.status_code == 200:
            return True, "Telegram alert sent."
        return False, f"Telegram API error ({resp.status_code}): {resp.text[:200]}"
    except Exception as exc:
        return False, f"Telegram send failed: {exc}"


def send_email_alert(subject: str, html_body: str, plain_body: str) -> tuple[bool, str]:
    user = settings.smtp_user
    pw = settings.smtp_app_password
    to_addr = settings.email_to or user
    if not user or not pw or not to_addr:
        return False, "Email not configured (set SMTP_USER, SMTP_APP_PASSWORD, EMAIL_TO in .env)."
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to_addr
        msg.attach(MIMEText(plain_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.login(user, pw)
            server.sendmail(user, [to_addr], msg.as_string())
        return True, f"Email alert sent to {to_addr}."
    except Exception as exc:
        return False, f"Email send failed: {exc}"


def dispatch_scan_alerts(scan: dict[str, Any]) -> dict[str, str]:
    results: dict[str, str] = {}
    tg_msg = format_telegram_message(scan)
    ok_tg, info_tg = send_telegram_alert(tg_msg)
    results["telegram"] = info_tg
    logger.info("Telegram: %s", info_tg)

    subject = f"NSE Strategy Brief ({scan.get('scan_date')}) — {scan.get('regime', {}).get('label', 'N/A')}"
    ok_em, info_em = send_email_alert(
        subject=subject,
        html_body=generate_html_report(scan),
        plain_body=generate_markdown_report(scan),
    )
    results["email"] = info_em
    logger.info("Email: %s", info_em)
    return results
