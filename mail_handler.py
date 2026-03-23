#!/usr/bin/env python3
"""
Postfix pipe handler — receives raw email from stdin, parses it,
extracts links, and stores in SQLite.

Postfix calls this via transport_maps:
  mailserver unix - n n - 10 pipe
    flags=F user=mailserver argv=/opt/mailserver/venv/bin/python3
    /opt/mailserver/mail_handler.py ${recipient}
"""
import sys
import email
import email.policy
import json
import re
import logging
from pathlib import Path

# Add project to path
sys.path.insert(0, str(Path(__file__).parent))

from database import store_email

logging.basicConfig(
    filename="/opt/mailserver/data/mail_handler.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

# Regex to extract URLs from text and HTML
URL_RE = re.compile(
    r'https?://[^\s<>"\')\]},;]+',
    re.IGNORECASE
)


def extract_links(text: str, html: str) -> list[str]:
    """Extract unique URLs from email body."""
    urls = set()
    for source in (text, html):
        if source:
            urls.update(URL_RE.findall(source))
    # Clean trailing punctuation that got captured
    cleaned = []
    for url in urls:
        url = url.rstrip(".")
        if url not in cleaned:
            cleaned.append(url)
    return sorted(cleaned)


def get_body(msg: email.message.Message) -> tuple[str, str]:
    """Extract plain text and HTML bodies from email message."""
    body_text = ""
    body_html = ""

    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            if ct == "text/plain" and not body_text:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    body_text = payload.decode(charset, errors="replace")
            elif ct == "text/html" and not body_html:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    body_html = payload.decode(charset, errors="replace")
    else:
        ct = msg.get_content_type()
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if ct == "text/html":
                body_html = decoded
            else:
                body_text = decoded

    return body_text, body_html


def main():
    if len(sys.argv) < 2:
        logging.error("No recipient argument provided")
        sys.exit(1)

    recipient = sys.argv[1].lower().strip()

    try:
        raw = sys.stdin.buffer.read()
        msg = email.message_from_bytes(raw, policy=email.policy.default)

        sender = msg.get("From", "unknown")
        subject = msg.get("Subject", "")
        body_text, body_html = get_body(msg)
        links = extract_links(body_text, body_html)

        row_id = store_email(
            sender=sender,
            recipient=recipient,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            links_json=json.dumps(links)
        )

        logging.info(f"Stored email id={row_id} to={recipient} from={sender} subject={subject[:80]}")

    except Exception as e:
        logging.exception(f"Failed to process email for {recipient}: {e}")
        # Exit 0 so Postfix doesn't bounce — we just lose the email
        sys.exit(0)


if __name__ == "__main__":
    main()
