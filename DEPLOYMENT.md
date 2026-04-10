# AI Employee (Gold Tier) - Ubuntu VM Deployment Guide

## 📋 Prerequisites

- Ubuntu 20.04/22.04/24.04 LTS VM
- SSH access with sudo privileges
- At least 2GB RAM (4GB recommended due to Playwright browsers)
- At least 10GB free disk space

---

## 🚀 Quick Deploy (One-Liner)

```bash
git clone <your-repo-url> plantium && cd plantium && chmod +x start.sh && ./start.sh
```

---

## 📝 Step-by-Step Deployment

### Step 1: Upload Project to VM

```bash
# Option A: Clone from Git (recommended)
git clone <your-repo-url> ~/plantium
cd ~/plantium

# Option B: SCP upload
scp -r C:\plantium\plantium user@your-server:~/plantium
ssh user@your-server
cd ~/plantium
```

### Step 1.5: Configure Git Authentication (Required for Vault Sync)

The vault sync system needs git authentication. Choose one:

**Option A: SSH Key (Recommended)**

```bash
# Generate SSH key
ssh-keygen -t ed25519 -C "your-email@example.com" -f ~/.ssh/id_ed25519

# Show public key (copy to GitHub/GitLab)
cat ~/.ssh/id_ed25519.pub

# Add to SSH agent
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/id_ed25519

# Test connection
ssh -T git@github.com   # or git@gitlab.com
```

**Option B: HTTPS Credential Helper**

```bash
git config --global credential.helper store
# First git push/pull will prompt for username/password
```

### Step 2: Run Deployment Script

```bash
chmod +x start.sh
./start.sh
```

This script will:
1. Install system dependencies (Python, Node.js, Chromium libraries)
2. Create a Python virtual environment
3. Install all Python packages
4. Install Playwright browser binaries
5. Create `.env` files from templates
6. Configure PM2 for auto-start on reboot
7. Start all processes

### Step 3: Configure Credentials

**EDIT THESE FILES with your actual credentials:**

```bash
# Gold tier main config
nano ~/plantium/personal-employee-gold-FTEs/.env

# Vault config
nano ~/plantium/personal-employee-gold-FTEs/AI_Employee_Vault/.env
```

Required credentials:
- **Gmail**: `gmail_credentials.json` and `gmail_token.json` (OAuth)
- **LinkedIn**: `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`
- **Facebook**: `FACEBOOK_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID`
- **Odoo** (optional): `ODOO_URL`, `ODOO_DB`, `ODOO_USERNAME`, `ODOO_PASSWORD`

After editing, restart processes:

```bash
pm2 restart all
```

### Step 4: Set Up Vault Synchronization

This enables automatic git sync between cloud VM and your local machine.

```bash
# On the cloud VM
cd ~/plantium
chmod +x setup-cron-sync.sh
./setup-cron-sync.sh
```

This installs two cron jobs:
- **Every 2 minutes**: Pulls vault changes from git repo
- **Every 5 minutes**: Commits & pushes new auto-generated files

Verify it's working:

```bash
crontab -l                          # List cron jobs
tail -f ~/plantium/logs/vault-sync.log  # Watch sync activity
```

### Step 5: WhatsApp QR Code Scan (First Time Only)

WhatsApp Watcher requires initial QR code authentication:

```bash
# Stop the headless watcher
pm2 stop whatsapp-watcher

# Run interactively to scan QR code
cd ~/plantium/personal-employee-gold-FTEs
~/plantium/venv/bin/python3 whatsapp_watcher.py

# Scan QR code with your phone, then Ctrl+C

# Restart in headless mode
pm2 restart whatsapp-watcher
pm2 save
```

---

## 🔍 Health Check

### Check All Processes

```bash
pm2 status
```

Expected output:

```
┌────┬────────────────────────┬──────────┬──────┬───────────┬──────────┬──────────┐
│ id │ name                   │ mode     │ ↺    │ status    │ cpu      │ memory   │
├────┼────────────────────────┼──────────┼──────┼───────────┼──────────┼──────────┤
│ 0  │ vault-orchestrator     │ fork     │ 0    │ online    │ 0%       │ 45.2mb   │
│ 1  │ linkedin-watcher       │ fork     │ 0    │ online    │ 2%       │ 250.1mb  │
│ 2  │ whatsapp-watcher       │ fork     │ 0    │ online    │ 1%       │ 200.3mb  │
│ 3  │ gold-tier-orchestrator │ fork     │ 0    │ online    │ 0%       │ 50.7mb   │
│ 4  │ health-watchdog        │ fork     │ 0    │ online    │ 0%       │ 35.1mb   │
│ 5  │ work-zone-manager      │ fork     │ 0    │ online    │ 0%       │ 40.5mb   │
└────┴────────────────────────┴──────────┴──────┴───────────┴──────────┴──────────┘
```

### System Health Monitor

The **health-watchdog** process runs automatically and:
- Checks all processes every 5 minutes
- Auto-restarts stopped processes via PM2
- Writes health report to `system_health.md`
- Monitors disk space, memory, git sync, vault integrity

```bash
# View current health report
cat ~/plantium/personal-employee-gold-FTEs/AI_Employee_Vault/Logs/system_health.md

# Run watchdog manually
cd ~/plantium/personal-employee-gold-FTEs/AI_Employee_Vault
~/plantium/venv/bin/python3 -m watchers.watchdog status

# Generate full report
~/plantium/venv/bin/python3 -m watchers.watchdog report
```

### View Logs

```bash
# All processes
pm2 logs

# Specific process
pm2 logs vault-orchestrator
pm2 logs linkedin-watcher
pm2 logs whatsapp-watcher
pm2 logs gold-tier-orchestrator

# Last 100 lines
pm2 logs --lines 100
```

### Check Logs on Disk

```bash
ls -la ~/plantium/logs/

# View error logs
tail -f ~/plantium/logs/vault-orchestrator-error.log
tail -f ~/plantium/logs/linkedin-watcher-error.log
tail -f ~/plantium/logs/whatsapp-watcher-error.log
tail -f ~/plantium/logs/gold-tier-orchestrator-error.log
```

### Monitor in Real-Time

```bash
pm2 monit
```

---

## 🔧 Common Commands

```bash
# Restart all services
pm2 restart all

# Restart a specific service
pm2 restart linkedin-watcher

# Stop all services
pm2 stop all

# Stop a specific service
pm2 stop whatsapp-watcher

# Delete from PM2 (removes from process list)
pm2 delete all

# Save current process list (persists across reboots)
pm2 save

# View startup script
pm2 startup

# Update startup script after changes
pm2 save
```

---

## 🛡️ Auto-Restart Configuration

PM2 is already configured to:

- ✅ **Auto-restart on crash** - Each process has `autorestart: true`
- ✅ **Auto-start on system reboot** - PM2 systemd service is enabled
- ✅ **Restart delay** - 5 second delay before restarting after crash
- ✅ **Max restart attempts** - 50 max restarts, resets after 10s uptime
- ✅ **Memory limit** - Processes restart if they exceed memory limits

### Verify Auto-Start

```bash
# Check PM2 service is enabled
systemctl status pm2-$USER

# Check if it will start on boot
systemctl is-enabled pm2-$USER
```

---

## 📊 Process Details

| Process | Purpose | Memory Limit | Key Dependencies |
|---------|---------|-------------|------------------|
| **vault-orchestrator** | Manages Gmail + File watchers | 500MB | Gmail API, watchdog |
| **linkedin-watcher** | Monitors LinkedIn messages/connections | 1GB | Playwright (Chromium) |
| **whatsapp-watcher** | Monitors WhatsApp Web messages | 1GB | Playwright (Chromium) |
| **gold-tier-orchestrator** | Facebook + Odoo integration | 500MB | Facebook Graph API, Odoo RPC |
| **health-watchdog** | System health monitoring + auto-repair | 200MB | PM2, shutil, ps/proc |
| **work-zone-manager** | Cloud work-zone processing | 300MB | Gmail API, file system |

---

## 🔐 Security Recommendations

1. **Never commit `.env` files** - They contain API keys and secrets
2. **Use `.env.example`** as templates with placeholder values
3. **Run with non-root user** - Don't run as `root`
4. **Configure firewall** - Only allow SSH (port 22)
5. **Rotate credentials** regularly
6. **Monitor logs** for unauthorized access attempts

```bash
# Set proper permissions
chmod 600 ~/plantium/personal-employee-gold-FTEs/.env
chmod 600 ~/plantium/personal-employee-gold-FTEs/AI_Employee_Vault/.env
```

---

## 🐛 Troubleshooting

### Process keeps restarting

```bash
# View error logs
pm2 logs <process-name> --lines 50

# Common causes:
# - Missing .env credentials
# - Gmail OAuth token expired
# - Playwright browsers not installed
# - LinkedIn session expired
```

### Playwright browser errors

```bash
# Reinstall browser binaries
~/plantium/venv/bin/python3 -m playwright install --with-deps chromium
pm2 restart all
```

### Gmail OAuth token expired

```bash
# Delete old token
rm ~/plantium/personal-employee-gold-FTEs/AI_Employee_Vault/.credentials/gmail_token.json

# Restart to trigger re-authentication
pm2 restart vault-orchestrator
```

### Check Python environment

```bash
cd ~/plantium
source venv/bin/activate
python3 --version
pip list
```

### Manual process test

```bash
cd ~/plantium/personal-employee-gold-FTEs
~/plantium/venv/bin/python3 scripts/linkedin_watcher.py
# (Ctrl+C to stop)
```

---

## 📈 Monitoring & Alerts

### Simple Health Check Script

Create `~/plantium/health-check.sh`:

```bash
#!/bin/bash
echo "=== AI Employee Health Check ==="
echo ""
pm2 status
echo ""
echo "=== Memory Usage ==="
pm2 status | grep -E "online|stopped" | awk '{print $4, $6, $8}'
echo ""
echo "=== Recent Errors (last 10) ==="
tail -10 ~/plantium/logs/*error.log 2>/dev/null
```

```bash
chmod +x ~/plantium/health-check.sh
./health-check.sh
```

### Set Up Cron Monitoring (Optional)

```bash
# Run health check every 5 minutes and log
(crontab -l 2>/dev/null; echo "*/5 * * * * ~/plantium/health-check.sh >> ~/plantium/logs/health-check.log 2>&1") | crontab -
```

---

## 📞 Support

If processes fail after deployment:

1. Check `.env` files are properly configured
2. Verify OAuth tokens are valid
3. Review error logs: `pm2 logs`
4. Test manually: run scripts directly with `python3`
5. Restart with: `pm2 restart all && pm2 save`
