#!/bin/bash
# ──────────────────────────────────────────────────────────────
# Cron-based Health Monitoring Setup
#
# For systems NOT using PM2, or as a backup health check
# alongside PM2. Runs every 5 minutes via cron.
#
# Usage (on cloud VM):
#   chmod +x setup-health-monitor.sh
#   ./setup-health-monitor.sh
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
echo "║     Health Monitoring — Cron Setup                      ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# ── Create cron health check script ───────────────────────────
CRON_SCRIPT="$PROJECT_DIR/scripts/health-check-cron.sh"
mkdir -p "$PROJECT_DIR/scripts"

cat > "$CRON_SCRIPT" << 'CRON_EOF'
#!/bin/bash
# ── Cron: Health check every 5 minutes ────────────────────────
# Checks processes, writes system_health.md, restarts if needed
# ──────────────────────────────────────────────────────────────

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VAULT_DIR="$PROJECT_DIR/personal-employee-gold-FTEs/AI_Employee_Vault"
VENV_PYTHON="$PROJECT_DIR/venv/bin/python3"
LOG_FILE="$PROJECT_DIR/logs/health-cron.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

log() {
    echo "[$TIMESTAMP] $1" >> "$LOG_FILE"
}

cd "$PROJECT_DIR" || {
    log "ERROR: Cannot enter project directory"
    exit 1
}

# Check if PM2 is available
if command -v pm2 &>/dev/null; then
    # Use PM2 to check processes
    PM2_STATUS=$(pm2 jlist 2>/dev/null | python3 -c "
import sys, json
try:
    procs = json.load(sys.stdin)
    online = sum(1 for p in procs if p.get('pm2_env',{}).get('status') == 'online')
    total = len(procs)
    stopped = [p['name'] for p in procs if p.get('pm2_env',{}).get('status') != 'online']
    print(f'{online}/{total}')
    if stopped:
        print('STOPPED: ' + ', '.join(stopped))
except:
    print('error')
" 2>/dev/null || echo "error")

    log "PM2: $PM2_STATUS"

    # Auto-restart stopped processes (except watchdog itself)
    STOPPED=$(echo "$PM2_STATUS" | grep "^STOPPED:" | sed 's/STOPPED: //' || true)
    if [ -n "$STOPPED" ]; then
        for proc in $STOPPED; do
            if [ "$proc" != "health-watchdog" ]; then
                log "Auto-restarting: $proc"
                pm2 restart "$proc" >> "$LOG_FILE" 2>&1 || log "Failed to restart $proc"
            fi
        done
    fi
else
    log "PM2 not available — checking python processes directly"
fi

# Run watchdog health check (writes system_health.md)
if [ -f "$VENV_PYTHON" ]; then
    cd "$VAULT_DIR"
    "$VENV_PYTHON" -m watchers.watchdog write >> "$LOG_FILE" 2>&1
    log "Health report written"
else
    log "WARN: Python venv not found at $VENV_PYTHON"
fi

# Check disk space
DISK_USAGE=$(df -h . | tail -1 | awk '{print $5}' | sed 's/%//')
if [ -n "$DISK_USAGE" ] && [ "$DISK_USAGE" -gt 90 ] 2>/dev/null; then
    log "WARNING: Disk usage at ${DISK_USAGE}%"
fi
CRON_EOF

chmod +x "$CRON_SCRIPT"

# ── Install Cron Job ──────────────────────────────────────────
log_info "Installing cron job..."

CRON_ENTRY="*/5 * * * * $CRON_SCRIPT"

CURRENT_CRON=$(crontab -l 2>/dev/null || true)

if echo "$CURRENT_CRON" | grep -q "health-check-cron.sh"; then
    log_warn "Health check cron job already exists. Updating..."
    CURRENT_CRON=$(echo "$CURRENT_CRON" | grep -v "health-check-cron.sh")
fi

# Also remove old watchdog entries if any
CURRENT_CRON=$(echo "$CURRENT_CRON" | grep -v "watchdog.py" || true)

(echo "$CURRENT_CRON"; echo "$CRON_ENTRY") | crontab -

log_ok "Cron job installed!"

# ── Test Run ──────────────────────────────────────────────────
log_info "Running initial health check..."
mkdir -p "$PROJECT_DIR/logs"

cd "$VAULT_DIR"
if [ -f "$VENV_PYTHON" ]; then
    "$VENV_PYTHON" -m watchers.watchdog write 2>&1 || log_warn "Initial watchdog run failed (may need dependencies)"
else
    log_warn "Python venv not found — skipping initial check"
fi

# ── Summary ───────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║     ✅ Health Monitoring Setup Complete                  ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
log_info "┌─ Schedule ──────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  Every 5 minutes:  Run health check                 │"
log_info "│                    Write system_health.md           │"
log_info "│                    Auto-restart stopped processes   │"
log_info "│                    Check disk space                 │"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_info "┌─ Files ─────────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  Health report:  $VAULT_DIR/Logs/system_health.md"
log_info "│  Cron log:       $PROJECT_DIR/logs/health-cron.log"
log_info "│  Watchdog log:   $VAULT_DIR/Logs/watchdog.log"
log_info "│  Cron script:    $CRON_SCRIPT"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_info "┌─ Commands ──────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  View health:    cat $VAULT_DIR/Logs/system_health.md"
log_info "│  View cron log:  tail -f $PROJECT_DIR/logs/health-cron.log"
log_info "│  List cron jobs: crontab -l"
log_info "│  Remove cron:    crontab -e  (delete the line)"
log_info "│  Manual check:   $CRON_SCRIPT"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
