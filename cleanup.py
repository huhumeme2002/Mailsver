#!/usr/bin/env python3
"""
Cron job: delete emails older than MAX_AGE_MINUTES.
Run via crontab: */5 * * * * /opt/mailserver/venv/bin/python3 /opt/mailserver/cleanup.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import MAX_AGE_MINUTES
from database import cleanup_old


def main():
    count = cleanup_old(MAX_AGE_MINUTES)
    if count > 0:
        print(f"Cleaned up {count} emails older than {MAX_AGE_MINUTES} minutes")


if __name__ == "__main__":
    main()
