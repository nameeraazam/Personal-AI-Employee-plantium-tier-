# 🔑 PLANTIUM MASTER KEY

> Complete running guide for the entire AI Employee system.
> One reference. All commands. Every tier.

---

## 📋 QUICK REFERENCE CARD

```bash
# ── DEPLOY (first time, Ubuntu VM) ─────────────────────────────
cd ~/plantium && chmod +x start.sh && ./start.sh

# ── STATUS (any time) ──────────────────────────────────────────
pm2 status && ./health-check.sh

# ── RESTART (after config changes) ─────────────────────────────
pm2 restart all && pm2 save

# ── CEO BRIEFING (manual) ──────────────────────────────────────
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.ceo_briefing generate
```

---

## 🏗️ SYSTEM ARCHITECTURE

```
┌─────────────────────────────────────────────────────────────────────┐
│                        PLANTIUM SYSTEM                              │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  CLOUD VM (Ubuntu)                          LOCAL MACHINE           │
│  ┌─────────────────────────────┐           ┌─────────────────────┐ │
│  │  PM2 Process Manager        │           │  You (Human)        │ │
│  │                             │           │                     │ │
│  │  1. vault-orchestrator      │           │  Review drafts      │ │
│  │  2. linkedin-watcher        │           │  Approve items      │ │
│  │  3. whatsapp-watcher        │           │  Send final emails  │ │
│  │  4. gold-tier-orchestrator  │           │  Publish posts      │ │
│  │  5. health-watchdog  ◄──────┼───git─────┤  Process payments   │ │
│  │  6. work-zone-manager       │   sync    │                     │ │
│  │                             │           │  Local Executor     │ │
│  │  Vault Work Zones:          │           │  (optional)         │ │
│  │  Needs_Action/  → Drafts    │           └─────────────────────┘ │
│  │  Pending_Approval/          │                                     │
│  │  Approved/        → Execute │                                     │
│  │  In_Progress/     → Locked  │                                     │
│  │  Done/            → Archive │                                     │
│  │                             │                                     │
│  │  Weekly: CEO Briefing ──────┼─── Sunday 8:00 AM ──────────────   │
│  └─────────────────────────────┘                                     │
│                                                                      │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 🚀 STARTING THE SYSTEM

### Option A: PM2 (Recommended — Cloud VM)

```bash
cd ~/plantium

# First-time full deploy
chmod +x start.sh && ./start.sh

# Subsequent starts
./start.sh --quick
```

**What starts:**

| # | Process | What It Does |
|---|---------|-------------|
| 1 | `vault-orchestrator` | Starts Gmail + File watchers |
| 2 | `linkedin-watcher` | Monitors LinkedIn messages/connections |
| 3 | `whatsapp-watcher` | Monitors WhatsApp Web (headless) |
| 4 | `gold-tier-orchestrator` | Facebook + Odoo monitoring |
| 5 | `health-watchdog` | Checks system every 5 min, auto-repairs |
| 6 | `work-zone-manager` | Processes cloud work zones every 30s |

### Option B: Manual (Development / Debugging)

```bash
cd ~/plantium
source venv/bin/activate

# ── Terminal 1: Vault Orchestrator ──
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.orchestrator start

# ── Terminal 2: LinkedIn Watcher ──
cd personal-employee-gold-FTEs
python3 scripts/linkedin_watcher.py

# ── Terminal 3: WhatsApp Watcher ──
cd personal-employee-gold-FTEs
python3 whatsapp_watcher.py --headless

# ── Terminal 4: Gold Tier Orchestrator ──
cd personal-employee-gold-FTEs
python3 scripts/gold_tier_orchestrator.py --start

# ── Terminal 5: Health Watchdog ──
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.watchdog start

# ── Terminal 6: Work Zone Manager ──
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.work_zone start
```

### Option C: Windows Local Machine

```cmd
cd C:\plantium\plantium

REM Activate venv
personal-employee-gold-FTEs\..\venv\Scripts\activate.bat

REM Run individual watchers
cd personal-employee-gold-FTEs\AI_Employee_Vault
python -m watchers.orchestrator start

REM CEO Briefing
python -m watchers.ceo_briefing generate

REM Local Executor (processes approved items)
python -m watchers.local_executor --start
```

---

## 🔧 CREDENTIALS CHECKLIST

Before running, you MUST configure these files:

### Gold Tier — Required

| File | What Goes Here |
|------|---------------|
| `personal-employee-gold-FTEs/.env` | Facebook token, Odoo credentials |
| `personal-employee-gold-FTEs/AI_Employee_Vault/.env` | Gmail, LinkedIn, Facebook, Odoo |
| `credentials.json` (project root or vault) | Google Cloud OAuth secrets |

### Bronze Tier — Required

| File | What Goes Here |
|------|---------------|
| `personal-employe-bronze-FTEs/.env` | LinkedIn credentials |
| `personal-employe-bronze-FTEs/AI_Employee_Vault/.env` | Gmail, File watcher settings |
| `credentials.json` | Google Cloud OAuth secrets |

### Setup Commands

```bash
# Copy templates
cp personal-employee-gold-FTEs/.env.example personal-employee-gold-FTEs/.env
cp personal-employee-gold-FTEs/AI_Employee_Vault/.env.example \
   personal-employee-gold-FTEs/AI_Employee_Vault/.env

# Edit with your real credentials
nano personal-employee-gold-FTEs/.env
nano personal-employee-gold-FTEs/AI_Employee_Vault/.env
```

---

## 📂 VAULT FOLDER STRUCTURE

```
AI_Employee_Vault/
│
├── Needs_Action/                 ← Incoming detected items
│   ├── email/                    ← Gmail + FileSystem detections
│   └── social/                   ← LinkedIn + Facebook + WhatsApp
│
├── Pending_Approval/             ← Cloud-generated drafts
│   ├── email/                    ← Draft email replies
│   └── social/                   ← Draft social posts
│
├── Approved/                     ← Human-approved, ready to execute
│   ├── email/
│   └── social/
│
├── In_Progress/                  ← Currently being processed (LOCKED)
│   ├── cloud/                    ← Cloud worker holds these
│   └── local/                    ← Local worker holds these
│
├── Done/                         ← Completed items archive
├── Briefings/                    ← CEO weekly briefings (auto-generated)
├── Inbox/                        ← Manual notes
├── drop_folder/                  ← File intake
├── Logs/
│   ├── system_health.md          ← Auto-updated every 5 min
│   ├── watchdog.log
│   ├── work-zone.log
│   ├── local-executor.log
│   ├── ceo-briefing.log
│   └── *.log                     ← Per-watcher logs
├── Dashboard.md                  ← Auto-updated status
└── Company_Handbook.md           ← Operating guidelines
```

---

## 🔄 DATA FLOW (Complete Pipeline)

```
1. EXTERNAL SERVICE
   Gmail API / LinkedIn / WhatsApp Web / Facebook Graph API
   ↓
2. WATCHER DETECTS (cloud)
   Creates: Needs_Action/email/2026-04-13_email_Invoice_1234.md
   ↓
3. WORK ZONE MANAGER (cloud)
   Classifies → Drafts reply → Writes: Pending_Approval/email/2026-04-13_draft_Invoice_1234.md
   ↓
4. GIT SYNC (cron, every 2 min pull / 5 min push)
   Cloud pushes → Local pulls
   ↓
5. HUMAN REVIEW (local)
   Opens Pending_Approval/, edits draft if needed
   Moves to: Approved/email/
   ↓
6. LOCAL EXECUTOR (local, continuous or --run-once)
   Claims file → In_Progress/local/
   Executes (sends email / publishes post / processes payment)
   Moves back to: Approved/ (for cloud to archive)
   ↓
7. GIT SYNC
   Local pushes → Cloud pulls
   ↓
8. WORK ZONE MANAGER (cloud)
   Detects file in Approved/ with status=executed
   Moves to: Done/
   ↓
9. DASHBOARD + HEALTH WATCHDOG
   Updates system_health.md + Dashboard.md
```

---

## 📊 MONITORING COMMANDS

### PM2 Dashboard

```bash
pm2 monit              # Real-time terminal dashboard
pm2 status             # Table view
pm2 logs               # Live logs from all processes
pm2 logs <name>        # Logs for specific process
pm2 logs --lines 100   # Last 100 lines
```

### Health Watchdog

```bash
# View current health report
cat personal-employee-gold-FTEs/AI_Employee_Vault/Logs/system_health.md

# Run check manually
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.watchdog status     # Compact status
python3 -m watchers.watchdog report     # Full markdown report
python3 -m watchers.watchdog write      # Write to system_health.md
python3 -m watchers.watchdog check      # JSON output
```

### Quick Health Check

```bash
./health-check.sh
```

### CEO Briefing

```bash
# Generate this week's briefing
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.ceo_briefing generate

# Preview without saving
python3 -m watchers.ceo_briefing preview

# Specific week
python3 -m watchers.ceo_briefing --date 2026-04-13

# View all briefings
ls -la Briefings/
```

### Vault Sync Status

```bash
# Check sync state
./sync.sh status

# Manual push
./sync.sh push

# Manual pull
./sync.sh pull

# Resolve conflicts
./sync.sh resolve --theirs    # Accept cloud version
./sync.sh resolve --ours      # Keep local version
./sync.sh resolve --auto      # Smart resolution
```

---

## ⚡ COMMON OPERATIONS

### After Editing .env Files

```bash
pm2 restart all && pm2 save
```

### WhatsApp QR Scan (First Time)

```bash
pm2 stop whatsapp-watcher
cd ~/plantium/personal-employee-gold-FTEs
~/plantium/venv/bin/python3 whatsapp_watcher.py
# Scan QR code with phone → Ctrl+C
pm2 restart whatsapp-watcher && pm2 save
```

### Approve a Draft Manually

```bash
cd personal-employee-gold-FTEs/AI_Employee_Vault
python3 -m watchers.local_executor --approve \
  "Pending_Approval/email/2026-04-13_draft_Invoice_1234.md"
```

### Check What's Pending

```bash
# Pending approvals
ls personal-employee-gold-FTEs/AI_Employee_Vault/Pending_Approval/email/
ls personal-employee-gold-FTEs/AI_Employee_Vault/Pending_Approval/social/

# Needs Action backlog
ls personal-employee-gold-FTEs/AI_Employee_Vault/Needs_Action/email/
ls personal-employee-gold-FTEs/AI_Employee_Vault/Needs_Action/social/

# Done items
ls personal-employee-gold-FTEs/AI_Employee_Vault/Done/ | wc -l
```

### CEO Briefing via Email

```bash
# Install mail
sudo apt install mailutils

# Add to .env
echo "BRIEFING_EMAIL=ceo@yourcompany.com" >> personal-employee-gold-FTEs/.env

# Next Sunday it auto-emails. Or send now:
./scripts/ceo-briefing-cron.sh
```

---

## 🛑 STOPPING THE SYSTEM

```bash
# Stop everything
pm2 stop all

# Stop one process
pm2 stop whatsapp-watcher

# Remove from PM2 entirely
pm2 delete all

# Disable auto-start on reboot
pm2 unstartup
```

---

## 📅 AUTOMATED SCHEDULES

| What | When | How |
|------|------|-----|
| **Vault pull** (cloud) | Every 2 min | Cron → `scripts/vault-pull-cron.sh` |
| **Vault push** (cloud) | Every 5 min | Cron → `scripts/vault-push-cron.sh` |
| **Health check** | Every 5 min | PM2 `health-watchdog` process |
| **Health check** (backup) | Every 5 min | Cron → `scripts/health-check-cron.sh` |
| **CEO Briefing** | Sunday 8:00 AM | Cron → `scripts/ceo-briefing-cron.sh` |

### View All Cron Jobs

```bash
crontab -l
```

### View Cron Logs

```bash
tail -f logs/vault-sync.log
tail -f logs/health-cron.log
tail -f logs/ceo-briefing-cron.log
```

---

## 🐛 TROUBLESHOOTING QUICK FIXES

| Problem | Fix |
|---------|-----|
| Process keeps restarting | `pm2 logs <name>` → check error → fix .env |
| WhatsApp not connecting | `pm2 stop whatsapp-watcher` → run interactively → scan QR → restart |
| Gmail auth failed | Delete `gmail_token.json` → restart orchestrator → re-auth |
| Disk full | `df -h` → clear `logs/` → `pm2 flush` |
| Git sync stuck | `./sync.sh resolve --theirs` → `pm2 restart all` |
| Dashboard not updating | `rm Logs/.dashboard.lock` → restart work-zone-manager |
| Process won't start | `pm2 delete <name>` → `pm2 start ecosystem.config.js` |
| Can't see PM2 processes | `pm2 resurrect` → `pm2 save` |

---

## 📁 FILE INVENTORY

### Shell Scripts (run from project root)

| Script | What It Does |
|--------|-------------|
| `start.sh` | Full deployment or `--quick` PM2 start |
| `sync.sh` | Vault git sync (push/pull/status/resolve) |
| `health-check.sh` | System health report |
| `setup-cron-sync.sh` | Install vault sync cron jobs |
| `setup-health-monitor.sh` | Install health check cron job |
| `setup-ceo-briefing-cron.sh` | Install Sunday briefing cron |

### Python Modules (run from vault directory)

| Module | Command |
|--------|---------|
| `watchers.orchestrator` | `python3 -m watchers.orchestrator start` |
| `watchers.work_zone` | `python3 -m watchers.work_zone start` |
| `watchdog` | `python3 -m watchers.watchdog start` |
| `local_executor` | `python3 -m watchers.local_executor --start` |
| `ceo_briefing` | `python3 -m watchers.ceo_briefing generate` |

### Documentation

| File | What It Covers |
|------|---------------|
| `README.md` | Project overview, quick start |
| `DEPLOYMENT.md` | Full Ubuntu VM deployment guide |
| `VAULT_SYNC_CONFLICTS.md` | Git sync architecture + conflict resolution |
| `WORK_ZONE_ARCHITECTURE.md` | Cloud vs Local work-zone design (in gold vault) |

---

## 🎯 THE 5-MINUTE STARTUP CHECKLIST

```
[ ] 1. cd ~/plantium && source venv/bin/activate
[ ] 2. Check .env files have real credentials
[ ] 3. pm2 start ecosystem.config.js
[ ] 4. pm2 save
[ ] 5. pm2 status → all 6 processes "online"
[ ] 6. ./sync.sh status → vault in sync
[ ] 7. crontab -l → 3 cron jobs installed (vault sync, health, briefing)
[ ] 8. ./health-check.sh → overall status OK
```

---

*Plantium System — Master Key v1.0*
*Generated: 2026-04-13*
