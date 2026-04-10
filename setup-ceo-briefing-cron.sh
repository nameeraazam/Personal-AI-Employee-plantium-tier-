#!/bin/bash
# ──────────────────────────────────────────────────────────────
# Setup Weekly CEO Briefing Cron Job
#
# Generates a CEO briefing every Sunday at 8:00 AM automatically.
#
# Usage (on cloud VM or local machine):
#   chmod +x setup-ceo-briefing-cron.sh
#   ./setup-ceo-briefing-cron.sh
# ──────────────────────────────────────────────────────────────

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VAULT_DIR="$PROJECT_DIR/personal-employee-gold-FTEs/AI_Employee_Vault"
VENV_PYTHON="$PROJECT_DIR/venv/bin/python3"
LOG_DIR="$PROJECT_DIR/logs"

log_info()  { echo -e "${BLUE}[INFO]${NC}  $1"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}    $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

echo "╔══════════════════════════════════════════════════════════╗"
echo "║     Weekly CEO Briefing — Cron Setup                    ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# ── Create Cron Script ────────────────────────────────────────
CRON_SCRIPT="$PROJECT_DIR/scripts/ceo-briefing-cron.sh"
mkdir -p "$PROJECT_DIR/scripts"
mkdir -p "$LOG_DIR"

cat > "$CRON_SCRIPT" << 'CRON_EOF'
#!/bin/bash
# ── Cron: Generate CEO Briefing every Sunday ──────────────────
# Runs at 8:00 AM every Sunday.
# Output: /Vault/Briefings/YYYY-MM-DD_CEO_Briefing.md
# ──────────────────────────────────────────────────────────────

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VAULT_DIR="$PROJECT_DIR/personal-employee-gold-FTEs/AI_Employee_Vault"
VENV_PYTHON="$PROJECT_DIR/venv/bin/python3"
LOG_FILE="$PROJECT_DIR/logs/ceo-briefing-cron.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
DAY_OF_WEEK=$(date '+%u')  # 1=Monday, 7=Sunday

log() {
    echo "[$TIMESTAMP] $1" >> "$LOG_FILE"
}

# Only run on Sunday (DAY_OF_WEEK == 7)
if [ "$DAY_OF_WEEK" != "7" ]; then
    log "INFO: Not Sunday (day=$DAY_OF_WEEK). Skipping briefing."
    exit 0
fi

cd "$PROJECT_DIR" || {
    log "ERROR: Cannot enter project directory"
    exit 1
}

log "INFO: Generating CEO Weekly Briefing..."

if [ ! -f "$VENV_PYTHON" ]; then
    log "ERROR: Python venv not found at $VENV_PYTHON"
    exit 1
fi

# Run briefing generator
cd "$VAULT_DIR"
OUTPUT=$("$VENV_PYTHON" -m watchers.ceo_briefing generate 2>&1)
EXIT_CODE=$?

if [ $EXIT_CODE -eq 0 ]; then
    log "OK: Briefing generated successfully"
    log "OUTPUT: $OUTPUT"

    # Find the latest briefing file
    LATEST=$(ls -t "$VAULT_DIR/Briefings/"*CEO_Briefing.md 2>/dev/null | head -1)
    if [ -n "$LATEST" ]; then
        log "FILE: $LATEST"

        # Optional: Email the briefing (if mail is configured)
        if command -v mail &>/dev/null; then
            # Extract email from .env if available
            NOTIFY_EMAIL=""
            if [ -f "$PROJECT_DIR/personal-employee-gold-FTEs/.env" ]; then
                NOTIFY_EMAIL=$(grep "BRIEFING_EMAIL=" "$PROJECT_DIR/personal-employee-gold-FTEs/.env" 2>/dev/null | cut -d'=' -f2 || echo "")
            fi

            if [ -n "$NOTIFY_EMAIL" ]; then
                SUBJECT="CEO Weekly Briefing - $(date '+%B %d, %Y')"
                cat "$LATEST" | mail -s "$SUBJECT" "$NOTIFY_EMAIL"
                log "EMAIL: Sent to $NOTIFY_EMAIL"
            fi
        fi
    fi
else
    log "ERROR: Briefing generation failed (exit code: $EXIT_CODE)"
    log "OUTPUT: $OUTPUT"
fi
CRON_EOF

chmod +x "$CRON_SCRIPT"

# ── Install Cron Job ──────────────────────────────────────────
log_info "Installing cron job..."

# Run every Sunday at 8:00 AM
CRON_ENTRY="0 8 * * 0 $CRON_SCRIPT"

CURRENT_CRON=$(crontab -l 2>/dev/null || true)

if echo "$CURRENT_CRON" | grep -q "ceo-briefing-cron.sh"; then
    log_warn "CEO briefing cron job already exists. Updating..."
    CURRENT_CRON=$(echo "$CURRENT_CRON" | grep -v "ceo-briefing-cron.sh")
fi

(echo "$CURRENT_CRON"; echo "$CRON_ENTRY") | crontab -

log_ok "Cron job installed!"

# ── Test Run ──────────────────────────────────────────────────
log_info "Running test briefing generation..."

if [ -f "$VENV_PYTHON" ]; then
    cd "$VAULT_DIR"
    "$VENV_PYTHON" -m watchers.ceo_briefing generate 2>&1 || log_warn "Test briefing failed (check Odoo connection and vault data)"

    # Show generated file
    LATEST=$(ls -t "$VAULT_DIR/Briefings/"*CEO_Briefing.md 2>/dev/null | head -1)
    if [ -n "$LATEST" ]; then
        echo ""
        log_ok "Test briefing generated:"
        echo "  $LATEST"
        echo ""
        log_info "Preview (first 30 lines):"
        head -30 "$LATEST"
        echo "  ..."
    fi
else
    log_warn "Python venv not found — skipping test run"
fi

# ── Summary ───────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║     ✅ CEO Briefing Cron Setup Complete                  ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
log_info "┌─ Schedule ──────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  Every Sunday at 8:00 AM                            │"
log_info "│  Output: Vault/Briefings/YYYY-MM-DD_CEO_Briefing.md │"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_info "┌─ Briefing Contents ─────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  1. Executive Summary                               │"
log_info "│  2. Revenue & Sales (from Odoo)                     │"
log_info "│  3. Completed Tasks (from Done/)                    │"
log_info "│  4. Pending Approvals                               │"
log_info "│  5. Active Issues & Errors                          │"
log_info "│  6. System Health                                   │"
log_info "│  7. Recommendations                                 │"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_info "┌─ Commands ──────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  Generate now:   cd $VAULT_DIR"
log_info "│                  ./venv/bin/python3 -m watchers.ceo_briefing generate"
log_info "│  Preview:        ... python3 -m watchers.ceo_briefing preview"
log_info "│  Specific week:  ... python3 -m watchers.ceo_briefing --date 2026-04-06"
log_info "│  View briefings: ls -la $VAULT_DIR/Briefings/"
log_info "│  View cron log:  tail -f $PROJECT_DIR/logs/ceo-briefing-cron.log"
log_info "│  List cron jobs: crontab -l"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_warn "┌─ Optional: Email Delivery ──────────────────────────┐"
log_warn "│                                                     │"
log_warn "│  To email briefings automatically:                   │"
log_warn "│  1. Install mail: sudo apt install mailutils         │"
log_warn "│  2. Add to .env: BRIEFING_EMAIL=ceo@company.com    │"
log_warn "│  3. The cron script will email each Sunday          │"
log_warn "│                                                     │"
log_warn "└─────────────────────────────────────────────────────┘"
