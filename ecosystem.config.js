# PM2 Ecosystem Configuration for AI Employee (Gold Tier)
# Deploy on Ubuntu Linux VM
#
# Usage:
#   pm2 start ecosystem.config.js
#   pm2 stop all
#   pm2 restart all
#   pm2 delete all
#   pm2 save        # Save process list for auto-start on reboot
#   pm2 startup     # Generate systemd startup script

module.exports = {
  apps: [
    // ──────────────────────────────────────────────
    // 1. VAULT ORCHESTRATOR (Gmail + File watchers)
    // ──────────────────────────────────────────────
    {
      name: "vault-orchestrator",
      cwd: "./personal-employee-gold-FTEs/AI_Employee_Vault",
      script: "python3",
      args: "-m watchers.orchestrator start",
      interpreter: "none",
      autorestart: true,
      restart_delay: 5000,       // 5s delay before restart
      max_restarts: 50,          // Max restart attempts
      min_uptime: "10s",         // Min uptime before restart count resets
      max_memory_restart: "500M",
      env: {
        PYTHONUNBUFFERED: "1",
        NODE_ENV: "production",
      },
      error_file: "./logs/vault-orchestrator-error.log",
      out_file: "./logs/vault-orchestrator-out.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss Z",
      merge_logs: true,
    },

    // ──────────────────────────────────────────────
    // 2. LINKEDIN WATCHER (Playwright-based)
    // ──────────────────────────────────────────────
    {
      name: "linkedin-watcher",
      cwd: "./personal-employee-gold-FTEs",
      script: "python3",
      args: "scripts/linkedin_watcher.py",
      interpreter: "none",
      autorestart: true,
      restart_delay: 5000,
      max_restarts: 50,
      min_uptime: "10s",
      max_memory_restart: "1G",     // Playwright browsers are memory-heavy
      env: {
        PYTHONUNBUFFERED: "1",
        LINKEDIN_HEADLESS: "true",  // CRITICAL: must be true for server
      },
      error_file: "./logs/linkedin-watcher-error.log",
      out_file: "./logs/linkedin-watcher-out.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss Z",
      merge_logs: true,
    },

    // ──────────────────────────────────────────────
    // 3. WHATSAPP WATCHER (Playwright-based)
    // ──────────────────────────────────────────────
    {
      name: "whatsapp-watcher",
      cwd: "./personal-employee-gold-FTEs",
      script: "python3",
      args: "whatsapp_watcher.py --headless",
      interpreter: "none",
      autorestart: true,
      restart_delay: 5000,
      max_restarts: 50,
      min_uptime: "10s",
      max_memory_restart: "1G",
      env: {
        PYTHONUNBUFFERED: "1",
      },
      error_file: "./logs/whatsapp-watcher-error.log",
      out_file: "./logs/whatsapp-watcher-out.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss Z",
      merge_logs: true,
    },

    // ──────────────────────────────────────────────
    // 4. GOLD TIER ORCHESTRATOR (Facebook + Odoo)
    // ──────────────────────────────────────────────
    {
      name: "gold-tier-orchestrator",
      cwd: "./personal-employee-gold-FTEs",
      script: "python3",
      args: "scripts/gold_tier_orchestrator.py --start",
      interpreter: "none",
      autorestart: true,
      restart_delay: 5000,
      max_restarts: 50,
      min_uptime: "10s",
      max_memory_restart: "500M",
      env: {
        PYTHONUNBUFFERED: "1",
      },
      error_file: "./logs/gold-tier-orchestrator-error.log",
      out_file: "./logs/gold-tier-orchestrator-out.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss Z",
      merge_logs: true,
    },

    // ──────────────────────────────────────────────
    // 5. SYSTEM HEALTH WATCHDOG
    // ──────────────────────────────────────────────
    {
      name: "health-watchdog",
      cwd: "./personal-employee-gold-FTEs/AI_Employee_Vault",
      script: "python3",
      args: "-m watchers.watchdog start",
      interpreter: "none",
      autorestart: true,
      restart_delay: 10000,      // 10s delay — lower priority than app processes
      max_restarts: 10,          // Lower max — if this crashes, something is very wrong
      min_uptime: "30s",
      max_memory_restart: "200M",
      env: {
        PYTHONUNBUFFERED: "1",
        WATCHDOG_CHECK_INTERVAL: "300",  // Check every 5 minutes
        WATCHDOG_MAX_RESTARTS: "5",      // Max 5 restarts per hour per process
      },
      error_file: "./logs/health-watchdog-error.log",
      out_file: "./logs/health-watchdog-out.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss Z",
      merge_logs: true,
    },

    // ──────────────────────────────────────────────
    // 6. WORK ZONE MANAGER (Cloud)
    // ──────────────────────────────────────────────
    {
      name: "work-zone-manager",
      cwd: "./personal-employee-gold-FTEs/AI_Employee_Vault",
      script: "python3",
      args: "-m watchers.work_zone start",
      interpreter: "none",
      autorestart: true,
      restart_delay: 5000,
      max_restarts: 50,
      min_uptime: "10s",
      max_memory_restart: "300M",
      env: {
        PYTHONUNBUFFERED: "1",
        WORK_ZONE_CHECK_INTERVAL: "30",
      },
      error_file: "./logs/work-zone-manager-error.log",
      out_file: "./logs/work-zone-manager-out.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss Z",
      merge_logs: true,
    },
  ],
};
