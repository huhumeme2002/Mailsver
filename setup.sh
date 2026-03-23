#!/bin/bash
###############################################################################
# Lightweight Mail Server Setup — Ubuntu 22.04
# Receives email (catch-all) via Postfix, stores in SQLite, serves via API.
#
# Usage: sudo bash setup.sh [your-first-domain.com]
#
# After running:
#   1. Add domains:  sudo bash add_domain.sh yourdomain.com
#   2. Set API token: edit /opt/mailserver/.env
#   3. Point MX records to this VPS
###############################################################################
set -euo pipefail

INSTALL_DIR="/opt/mailserver"
VPS_IP="157.66.100.94"
SERVICE_USER="mailserver"
FIRST_DOMAIN="${1:-}"

echo "=========================================="
echo " Mail Server Setup"
echo " VPS IP: $VPS_IP"
echo "=========================================="

# --- 1. System packages ---
echo "[1/8] Installing system packages..."
export DEBIAN_FRONTEND=noninteractive

# Pre-seed Postfix config to avoid interactive prompt
debconf-set-selections <<< "postfix postfix/mailname string mail.localhost"
debconf-set-selections <<< "postfix postfix/main_mailer_type string 'Internet Site'"

apt-get update -qq
apt-get install -y -qq postfix python3 python3-venv python3-pip sqlite3 > /dev/null

# --- 2. Create service user ---
echo "[2/8] Creating service user..."
if ! id "$SERVICE_USER" &>/dev/null; then
    useradd --system --home-dir "$INSTALL_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi

# --- 3. Install application ---
echo "[3/8] Setting up application..."
mkdir -p "$INSTALL_DIR/data"

# Copy project files
cp config.py main.py database.py mail_handler.py cleanup.py requirements.txt "$INSTALL_DIR/"
cp add_domain.sh "$INSTALL_DIR/" 2>/dev/null || true

# Create Python venv
python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --quiet --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install --quiet -r "$INSTALL_DIR/requirements.txt"

# Create domains file
touch "$INSTALL_DIR/domains.txt"

# Create .env file with random API token
if [ ! -f "$INSTALL_DIR/.env" ]; then
    API_TOKEN=$("$INSTALL_DIR/venv/bin/python3" -c "import secrets; print(secrets.token_urlsafe(32))")
    cat > "$INSTALL_DIR/.env" <<ENVEOF
API_HOST=127.0.0.1
API_PORT=8899
API_TOKEN=$API_TOKEN
DB_PATH=$INSTALL_DIR/data/mail.db
DOMAINS_FILE=$INSTALL_DIR/domains.txt
MAX_AGE_MINUTES=60
ENVEOF
    echo "  API Token: $API_TOKEN"
    echo "  (saved in $INSTALL_DIR/.env)"
fi

# Fix permissions
chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"
chmod 600 "$INSTALL_DIR/.env"
chmod +x "$INSTALL_DIR/mail_handler.py"

# --- 4. Configure Postfix ---
echo "[4/8] Configuring Postfix..."

# Backup original config
cp /etc/postfix/main.cf /etc/postfix/main.cf.bak.$(date +%s) 2>/dev/null || true

cat > /etc/postfix/main.cf <<'POSTFIX_MAIN'
# --- Basic ---
smtpd_banner = $myhostname ESMTP
biff = no
append_dot_mydomain = no
readme_directory = no

# --- TLS (receive only, opportunistic) ---
smtpd_tls_cert_file = /etc/ssl/certs/ssl-cert-snakeoil.pem
smtpd_tls_key_file = /etc/ssl/private/ssl-cert-snakeoil.key
smtpd_tls_security_level = may

# --- Network ---
myhostname = mail.localhost
mydomain = localhost
myorigin = $mydomain
inet_interfaces = all
inet_protocols = ipv4

# --- Only receive, no relay ---
mydestination =
local_recipient_maps =
local_transport = error:no local mail delivery
relay_domains =
mynetworks = 127.0.0.0/8

# --- Virtual domains (catch-all) ---
virtual_mailbox_domains = /opt/mailserver/domains.txt
virtual_transport = mailserver

# --- Anti-spam / rate limit ---
smtpd_recipient_restrictions =
    permit_mynetworks,
    reject_unauth_destination,
    reject_invalid_hostname,
    reject_non_fqdn_sender,
    reject_non_fqdn_recipient,
    reject_unknown_sender_domain

# Rate limiting
smtpd_client_connection_rate_limit = 30
smtpd_client_message_rate_limit = 60
anvil_rate_time_unit = 60s

# Size limit (5MB)
message_size_limit = 5242880

# --- Misc ---
alias_maps = hash:/etc/aliases
alias_database = hash:/etc/aliases
mailbox_size_limit = 0
recipient_delimiter = +
POSTFIX_MAIN

# Configure the pipe transport in master.cf
# Remove existing mailserver entry if any
sed -i '/^mailserver /,/^[^ ]/{ /^mailserver /d; /^  /d; }' /etc/postfix/master.cf 2>/dev/null || true

cat >> /etc/postfix/master.cf <<MASTER_EOF

# --- Custom pipe to mail handler ---
mailserver unix - n n - 10 pipe
  flags=F user=$SERVICE_USER argv=$INSTALL_DIR/venv/bin/python3 $INSTALL_DIR/mail_handler.py \${recipient}
MASTER_EOF

# --- 5. Add first domain if provided ---
if [ -n "$FIRST_DOMAIN" ]; then
    echo "[5/8] Adding domain: $FIRST_DOMAIN"
    if ! grep -qxF "$FIRST_DOMAIN" "$INSTALL_DIR/domains.txt"; then
        echo "$FIRST_DOMAIN" >> "$INSTALL_DIR/domains.txt"
    fi
else
    echo "[5/8] No domain specified (add later with: sudo bash $INSTALL_DIR/add_domain.sh domain.com)"
fi

# --- 6. Systemd service for API ---
echo "[6/8] Creating systemd service..."
cat > /etc/systemd/system/mailserver-api.service <<SERVICEEOF
[Unit]
Description=Mail Inbox API
After=network.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$INSTALL_DIR
EnvironmentFile=$INSTALL_DIR/.env
ExecStart=$INSTALL_DIR/venv/bin/python3 -m uvicorn main:app --host \${API_HOST} --port \${API_PORT}
Restart=always
RestartSec=5

# Security hardening
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$INSTALL_DIR/data
ProtectHome=true

[Install]
WantedBy=multi-user.target
SERVICEEOF

systemctl daemon-reload
systemctl enable mailserver-api

# --- 7. Cron for cleanup ---
echo "[7/8] Setting up cleanup cron..."
CRON_CMD="*/5 * * * * cd $INSTALL_DIR && $INSTALL_DIR/venv/bin/python3 $INSTALL_DIR/cleanup.py >> $INSTALL_DIR/data/cleanup.log 2>&1"
(crontab -u "$SERVICE_USER" -l 2>/dev/null | grep -v "cleanup.py"; echo "$CRON_CMD") | crontab -u "$SERVICE_USER" -

# --- 8. Firewall ---
echo "[8/8] Configuring firewall..."
if command -v ufw &>/dev/null; then
    ufw allow 25/tcp comment "SMTP" > /dev/null 2>&1 || true
    # API only on localhost by default — no need to open port
fi

# --- Start services ---
echo ""
echo "Starting services..."
systemctl restart postfix
systemctl restart mailserver-api

echo ""
echo "=========================================="
echo " Setup complete!"
echo "=========================================="
echo ""
echo " API endpoint:  http://127.0.0.1:8899"
echo " API token:     $(grep API_TOKEN $INSTALL_DIR/.env | cut -d= -f2)"
echo ""
echo " Next steps:"
echo "  1. Add domains:  sudo bash $INSTALL_DIR/add_domain.sh yourdomain.com"
echo "  2. Set DNS records for each domain:"
echo "     MX  @    mail.yourdomain.com  priority 10"
echo "     A   mail $VPS_IP"
echo ""
echo " Test:"
echo "   curl -H 'Authorization: Bearer <token>' 'http://127.0.0.1:8899/api/mail/inbox?to=test@yourdomain.com'"
echo ""
echo " Logs:"
echo "   journalctl -u mailserver-api -f"
echo "   tail -f $INSTALL_DIR/data/mail_handler.log"
echo "   tail -f /var/log/mail.log"
echo "=========================================="
