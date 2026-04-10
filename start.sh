#!/bin/bash
# ──────────────────────────────────────────────────────────────
# AI Employee (Gold Tier) - Deployment Start Script
# For Ubuntu Linux VM
#
# Usage:
#   chmod +x start.sh
#   ./start.sh              # Full setup (first time only)
#   ./start.sh --quick      # Just start PM2 processes (subsequent runs)
# ──────────────────────────────────────────────────────────────

set -e  # Exit on error

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GOLD_DIR="$PROJECT_DIR/personal-employee-gold-FTEs"
VAULT_DIR="$GOLD_DIR/AI_Employee_Vault"
LOGS_DIR="$PROJECT_DIR/logs"
PYTHON_BIN="$PROJECT_DIR/venv/bin/python3"

# ──────────────────────────────────────────────────────────────
# Helper functions
# ──────────────────────────────────────────────────────────────
log_info()  { echo -e "${BLUE}[INFO]${NC}  $1"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}    $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

check_command() {
    if ! command -v "$1" &> /dev/null; then
        log_error "$1 is not installed. Please install it first."
        return 1
    fi
    return 0
}

# ──────────────────────────────────────────────────────────────
# Quick start mode (skip installation)
# ──────────────────────────────────────────────────────────────
if [ "$1" == "--quick" ]; then
    log_info "Quick start mode - skipping installation steps"

    # Check if virtual environment exists
    if [ ! -f "$PYTHON_BIN" ]; then
        log_error "Virtual environment not found at $PROJECT_DIR/venv"
        log_error "Run full setup first: ./start.sh"
        exit 1
    fi

    # Check if PM2 is installed
    if ! command -v pm2 &> /dev/null; then
        log_error "PM2 is not installed. Run full setup first: ./start.sh"
        exit 1
    fi

    # Create logs directory
    mkdir -p "$LOGS_DIR"

    # Install Playwright browsers (if not already done)
    log_info "Verifying Playwright browsers..."
    "$PYTHON_BIN" -m playwright install --with-deps chromium 2>/dev/null || log_warn "Playwright browser install skipped"

    # Start all PM2 processes
    log_info "Starting PM2 processes..."
    cd "$PROJECT_DIR"
    pm2 start ecosystem.config.js

    log_ok "All processes started!"
    log_info "Check status with: pm2 status"
    log_info "View logs with:    pm2 logs"
    log_info "Stop all with:     pm2 stop all"
    exit 0
fi

# ──────────────────────────────────────────────────────────────
# FULL SETUP (first-time deployment)
# ──────────────────────────────────────────────────────────────

echo "╔══════════════════════════════════════════════════════════╗"
echo "║     AI Employee (Gold Tier) - Ubuntu Deployment         ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# ── Step 1: System Dependencies ──────────────────────────────
log_info "Step 1/8: Installing system dependencies..."
sudo apt update
sudo apt install -y \
    python3 \
    python3-venv \
    python3-pip \
    curl \
    git \
    chromium-browser \
    chromium-chromedriver \
    fonts-liberation \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcups2 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    xdg-utils
log_ok "System dependencies installed"

# ── Step 2: Install Node.js (for PM2) ────────────────────────
log_info "Step 2/8: Setting up Node.js and PM2..."
if ! command -v node &> /dev/null; then
    # Install Node.js 20.x LTS
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt install -y nodejs
    log_ok "Node.js installed: $(node --version)"
else
    log_ok "Node.js already installed: $(node --version)"
fi

# Install PM2 globally
if ! command -v pm2 &> /dev/null; then
    sudo npm install -g pm2
    log_ok "PM2 installed"
else
    log_ok "PM2 already installed"
fi

# ── Step 3: Create Python Virtual Environment ────────────────
log_info "Step 3/8: Creating Python virtual environment..."
cd "$PROJECT_DIR"
if [ ! -d "venv" ]; then
    python3 -m venv venv
    log_ok "Virtual environment created"
else
    log_ok "Virtual environment already exists"
fi

# Activate and upgrade pip
source venv/bin/activate
pip install --upgrade pip

# ── Step 4: Install Python Dependencies ──────────────────────
log_info "Step 4/8: Installing Python dependencies..."

# Gold tier - AI Employee Vault dependencies
pip install \
    google-api-python-client \
    google-auth-httplib2 \
    google-auth-oauthlib \
    requests \
    playwright \
    watchdog \
    python-dotenv
log_ok "Vault dependencies installed"

# Install Playwright browser binaries
log_info "Installing Playwright browser binaries..."
python3 -m playwright install --with-deps chromium
log_ok "Playwright browsers installed"

# ── Step 5: Create .env file from template ───────────────────
log_info "Step 5/8: Setting up configuration..."

# Gold tier .env
if [ ! -f "$GOLD_DIR/.env" ]; then
    if [ -f "$GOLD_DIR/.env.example" ]; then
        cp "$GOLD_DIR/.env.example" "$GOLD_DIR/.env"
        log_warn "Created $GOLD_DIR/.env from template"
        log_warn "⚠️  EDIT THIS FILE with your actual credentials!"
    else
        log_warn ".env.example not found, skipping"
    fi
else
    log_ok ".env file already exists"
fi

# Vault .env
if [ ! -f "$VAULT_DIR/.env" ]; then
    if [ -f "$VAULT_DIR/.env.example" ]; then
        cp "$VAULT_DIR/.env.example" "$VAULT_DIR/.env"
        log_warn "Created $VAULT_DIR/.env from template"
        log_warn "⚠️  EDIT THIS FILE with your actual credentials!"
    else
        log_warn "Vault .env.example not found, skipping"
    fi
else
    log_ok "Vault .env file already exists"
fi

# ── Step 6: Create logs directory ────────────────────────────
log_info "Step 6/8: Creating logs directory..."
mkdir -p "$LOGS_DIR"
mkdir -p "$PROJECT_DIR/logs"
log_ok "Logs directory created: $LOGS_DIR"

# ── Step 7: Configure PM2 auto-start on reboot ───────────────
log_info "Step 7/8: Configuring PM2 auto-start..."
pm2 startup systemd -u $USER --hp $HOME
# The above command will print a sudo command - copy/paste and run it
pm2 save
log_ok "PM2 auto-start configured"

# ── Step 8: Start all processes ──────────────────────────────
log_info "Step 8/8: Starting all AI Employee processes..."
cd "$PROJECT_DIR"
pm2 start ecosystem.config.js
pm2 save
log_ok "All processes started and saved!"

# ──────────────────────────────────────────────────────────────
# Summary
# ──────────────────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║              ✅ DEPLOYMENT COMPLETE!                    ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
log_info "┌─────────────────────────────────────────────────────────┐"
log_info "│  USEFUL COMMANDS                                       │"
log_info "├─────────────────────────────────────────────────────────┤"
log_info "│  pm2 status                  - View all processes       │"
log_info "│  pm2 logs                    - View all logs            │"
log_info "│  pm2 logs <name>             - View specific process    │"
log_info "│  pm2 restart all             - Restart everything       │"
log_info "│  pm2 restart <name>          - Restart specific process │"
log_info "│  pm2 stop all                - Stop everything          │"
log_info "│  pm2 delete all              - Remove from PM2          │"
log_info "│  pm2 monit                   - Real-time monitoring     │"
log_info "│  pm2 save                    - Save current process list│"
log_info "└─────────────────────────────────────────────────────────┘"
echo ""
log_warn "┌─────────────────────────────────────────────────────────┐"
log_warn "│  ⚠️  REQUIRED: Edit .env files with your credentials!  │"
log_warn "├─────────────────────────────────────────────────────────┤"
log_warn "│  1. $GOLD_DIR/.env"
log_warn "│  2. $VAULT_DIR/.env"
log_warn "│                                                         │"
log_warn "│  Then run: pm2 restart all                             │"
log_warn "└─────────────────────────────────────────────────────────┘"
echo ""
log_info "First-time setup for WhatsApp: Run whatsapp-watcher interactively"
log_info "to scan QR code, then restart: pm2 restart whatsapp-watcher"
echo ""
