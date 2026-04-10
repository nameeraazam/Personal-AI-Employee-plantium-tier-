#!/bin/bash
# ──────────────────────────────────────────────────────────────
# Setup cron-based vault sync on cloud VM (Ubuntu)
#
# This script configures the cloud VM to:
#   1. Pull vault changes from git every 2 minutes
#   2. Commit and push any new auto-generated files every 5 minutes
#   3. Log all sync activity
#
# Usage (on cloud VM):
#   chmod +x setup-cron-sync.sh
#   ./setup-cron-sync.sh
# ──────────────────────────────────────────────────────────────

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SYNC_SCRIPT="$PROJECT_DIR/sync.sh"
LOG_DIR="$PROJECT_DIR/logs"
SYNC_LOG="$LOG_DIR/vault-sync.log"

log_info()  { echo -e "${BLUE}[INFO]${NC}  $1"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}    $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# ── Prerequisites ────────────────────────────────────────────
log_info "Setting up vault sync cron on cloud VM"
echo ""

# Check cron is installed
if ! command -v crontab &>/dev/null; then
    log_info "Installing cron..."
    sudo apt update
    sudo apt install -y cron
    sudo systemctl enable cron
    sudo systemctl start cron
    log_ok "Cron installed and started"
fi

# Check git SSH agent or credential helper
if ! ssh-add -l &>/dev/null && ! git config --get credential.helper &>/dev/null; then
    log_warn "No SSH key or credential helper configured for git"
    log_info "For GitHub/GitLab, set up SSH keys:"
    log_info "  ssh-keygen -t ed25519 -C \"your-email@example.com\""
    log_info "  cat ~/.ssh/id_ed25519.pub   # Add to GitHub/GitLab"
    log_info "  ssh-add ~/.ssh/id_ed25519"
    echo ""
    log_info "Or use credential helper for HTTPS:"
    log_info "  git config --global credential.helper store"
    echo ""
fi

# Create logs directory
mkdir -p "$LOG_DIR"

# ── Create Pull Script ───────────────────────────────────────
PULL_SCRIPT="$PROJECT_DIR/scripts/vault-pull-cron.sh"
mkdir -p "$PROJECT_DIR/scripts"

cat > "$PULL_SCRIPT" << 'PULL_EOF'
#!/bin/bash
# ── Cron: Pull cloud vault changes every 2 minutes ──────────
# Called by cron. Logs output for debugging.
# ─────────────────────────────────────────────────────────────

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_FILE="$PROJECT_DIR/logs/vault-sync.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

log() {
    echo "[$TIMESTAMP] $1" >> "$LOG_FILE"
}

cd "$PROJECT_DIR" || {
    log "ERROR: Cannot enter project directory"
    exit 1
}

# Fetch latest
if ! git fetch origin main 2>>"$LOG_FILE"; then
    log "ERROR: git fetch failed"
    exit 1
fi

# Check if there are new commits
LOCAL=$(git rev-parse HEAD)
REMOTE=$(git rev-parse origin/main 2>/dev/null || echo "$LOCAL")

if [ "$LOCAL" = "$REMOTE" ]; then
    log "OK: Already up to date"
    exit 0
fi

BEHIND=$(git rev-list --count HEAD..origin/main 2>/dev/null || echo "0")

if [ "$BEHIND" -eq 0 ]; then
    log "OK: No new commits on cloud"
    exit 0
fi

# Pull with --strategy=theirs for auto-generated files to avoid conflicts
# This means: if cloud has newer auto-generated files, accept them
log "INFO: Pulling $BEHIND commit(s) from cloud..."

cd "personal-employee-gold-FTEs/AI_Employee_Vault" 2>/dev/null && {
    git pull --rebase --autostash origin main >> "$LOG_FILE" 2>&1 || {
        # On conflict, accept remote for auto-generated files
        CONFLICTED=$(git diff --name-only --diff-filter=U 2>/dev/null || true)
        if [ -n "$CONFLICTED" ]; then
            for file in $CONFLICTED; do
                # Auto-generated files always take cloud version
                if [[ "$file" == *gmail_* ]] || [[ "$file" == *linkedin_* ]] || \
                   [[ "$file" == *facebook_* ]] || [[ "$file" == *whatsapp_* ]] || \
                   [[ "$file" == *file_* ]] || [[ "$file" == Done/* ]]; then
                    git checkout --theirs "$file" 2>/dev/null
                    git add "$file"
                    log "RESOLVED: $file (accepted cloud version)"
                fi
            done
            git rebase --continue >> "$LOG_FILE" 2>&1 || {
                log "ERROR: Rebase failed after conflict resolution. Aborting."
                git rebase --abort 2>/dev/null
                exit 1
            }
        fi
    }
    cd "$PROJECT_DIR"
}

log "OK: Pulled $BEHIND commit(s) from cloud"
PULL_EOF

chmod +x "$PULL_SCRIPT"

# ── Create Push Script ──────────────────────────────────────
PUSH_SCRIPT="$PROJECT_DIR/scripts/vault-push-cron.sh"

cat > "$PUSH_SCRIPT" << 'PUSH_EOF'
#!/bin/bash
# ── Cron: Commit & push new auto-generated files every 5 min ─
# Called by cron. Commits any new .md files created by watchers.
# ─────────────────────────────────────────────────────────────

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_FILE="$PROJECT_DIR/logs/vault-sync.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

log() {
    echo "[$TIMESTAMP] $1" >> "$LOG_FILE"
}

cd "$PROJECT_DIR" || {
    log "ERROR: Cannot enter project directory"
    exit 1
}

TOTAL_COMMITTED=0

# Check each vault
for vault in "personal-employee-gold-FTEs/AI_Employee_Vault" "personal-employe-bronze-FTEs/AI_Employee_Vault"; do
    if [ ! -d "$vault" ]; then
        continue
    fi

    cd "$PROJECT_DIR/$vault"

    # Check for untracked or modified files
    CHANGES=$(git status --porcelain . 2>/dev/null || true)

    if [ -z "$CHANGES" ]; then
        continue
    fi

    # Count changes
    CHANGE_COUNT=$(echo "$CHANGES" | wc -l)

    # Add all changes
    git add -A .

    # Commit
    SHORT_TS=$(date '+%H:%M')
    git commit -m "auto-sync: $vault - $SHORT_TS" >> "$LOG_FILE" 2>&1 || {
        # Might have been committed by pull in the meantime
        log "INFO: Nothing new to commit in $(basename $vault) (may have been pulled)"
        continue
    }

    log "COMMITTED: $CHANGE_COUNT file(s) in $(basename $vault)"
    TOTAL_COMMITTED=$((TOTAL_COMMITTED + CHANGE_COUNT))

    cd "$PROJECT_DIR"
done

# Push if we committed anything
if [ "$TOTAL_COMMITTED" -gt 0 ]; then
    # Pull first to avoid non-fast-forward
    git pull --rebase --autostash origin main >> "$LOG_FILE" 2>&1 || {
        log "WARN: Pull rebase failed during push cycle, retrying..."
        sleep 5
        git pull --rebase --autostash origin main >> "$LOG_FILE" 2>&1 || {
            log "ERROR: Pull failed again. Push skipped for this cycle."
            exit 1
        }
    }

    git push origin main >> "$LOG_FILE" 2>&1 || {
        log "ERROR: git push failed"
        exit 1
    }

    log "OK: Pushed $TOTAL_COMMITTED file(s) to cloud"
else
    log "OK: No new files to push"
fi
PUSH_EOF

chmod +x "$PUSH_SCRIPT"

# ── Install Cron Jobs ───────────────────────────────────────
log_info "Installing cron jobs..."

# Create cron entries
CRON_PULL="*/2 * * * * $PULL_SCRIPT"
CRON_PUSH="*/5 * * * * $PUSH_SCRIPT"

# Check if already installed
CURRENT_CRON=$(crontab -l 2>/dev/null || true)

if echo "$CURRENT_CRON" | grep -q "vault-pull-cron.sh"; then
    log_warn "Pull cron job already exists. Updating..."
    # Remove old entry
    CURRENT_CRON=$(echo "$CURRENT_CRON" | grep -v "vault-pull-cron.sh")
fi

if echo "$CURRENT_CRON" | grep -q "vault-push-cron.sh"; then
    log_warn "Push cron job already exists. Updating..."
    CURRENT_CRON=$(echo "$CURRENT_CRON" | grep -v "vault-push-cron.sh")
fi

# Add new entries
(echo "$CURRENT_CRON"; echo "$CRON_PULL"; echo "$CRON_PUSH") | crontab -

log_ok "Cron jobs installed!"

# ── Summary ──────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║           ✅ Vault Sync Cron Setup Complete              ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
log_info "┌─ Schedule ──────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  Every 2 minutes:  Pull changes from cloud repo     │"
log_info "│  Every 5 minutes:  Commit & push new vault files    │"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_info "┌─ Commands ──────────────────────────────────────────┐"
log_info "│                                                     │"
log_info "│  View sync log:     tail -f $SYNC_LOG"
log_info "│  View cron log:     grep CRON /var/log/syslog"
log_info "│  List cron jobs:    crontab -l"
log_info "│  Remove cron jobs:  crontab -r"
log_info "│  Manual pull:       $PULL_SCRIPT"
log_info "│  Manual push:       $PUSH_SCRIPT"
log_info "│                                                     │"
log_info "└─────────────────────────────────────────────────────┘"
echo ""
log_warn "┌─ Important ─────────────────────────────────────────┐"
log_warn "│                                                     │"
log_warn "│  Make sure git authentication is set up:            │"
log_warn "│    - SSH keys added to GitHub/GitLab                │"
log_warn "│    - OR credential.helper configured for HTTPS      │"
log_warn "│                                                     │"
log_warn "│  Test now:                                          │"
log_warn "│    $PULL_SCRIPT"
log_warn "│    $PUSH_SCRIPT"
log_warn "│                                                     │"
log_warn "└─────────────────────────────────────────────────────┘"
