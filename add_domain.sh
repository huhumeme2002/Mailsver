#!/bin/bash
###############################################################################
# Add a new domain to the mail server.
# Usage: sudo bash add_domain.sh yourdomain.com
#
# After adding, set DNS:
#   MX  @    mail.yourdomain.com  priority 10
#   A   mail 157.66.100.94
###############################################################################
set -euo pipefail

INSTALL_DIR="/opt/mailserver"
DOMAINS_FILE="$INSTALL_DIR/domains.txt"
VPS_IP="157.66.100.94"

DOMAIN="${1:-}"

if [ -z "$DOMAIN" ]; then
    echo "Usage: sudo bash $0 <domain>"
    echo "Example: sudo bash $0 example.com"
    exit 1
fi

# Normalize
DOMAIN=$(echo "$DOMAIN" | tr '[:upper:]' '[:lower:]' | xargs)

# Check if already exists
if grep -qxF "$DOMAIN" "$DOMAINS_FILE" 2>/dev/null; then
    echo "Domain '$DOMAIN' is already configured."
    exit 0
fi

# Add domain
echo "$DOMAIN" >> "$DOMAINS_FILE"

# Reload Postfix to pick up the new domain
postfix reload 2>/dev/null || systemctl reload postfix

echo ""
echo "Domain '$DOMAIN' added successfully!"
echo ""
echo "Set these DNS records:"
echo "  MX  @    mail.$DOMAIN  priority 10"
echo "  A   mail $VPS_IP"
echo ""
echo "Current domains:"
cat "$DOMAINS_FILE" | sed 's/^/  - /'
