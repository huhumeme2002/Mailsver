"""Mail server configuration."""
import os
import secrets

# --- Server ---
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8899"))

# --- Auth ---
# Generate with: python3 -c "import secrets; print(secrets.token_urlsafe(32))"
API_TOKEN = os.getenv("API_TOKEN", "")

# --- Database ---
DB_PATH = os.getenv("DB_PATH", "/opt/mailserver/data/mail.db")

# --- Cleanup ---
MAX_AGE_MINUTES = int(os.getenv("MAX_AGE_MINUTES", "60"))  # 1 hour

# --- SMTP ---
VPS_IP = "157.66.100.94"
SMTP_PORT = 25

# --- Domains file (one domain per line) ---
DOMAINS_FILE = os.getenv("DOMAINS_FILE", "/opt/mailserver/domains.txt")
