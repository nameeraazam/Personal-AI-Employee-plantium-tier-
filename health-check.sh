#!/bin/bash
# ──────────────────────────────────────────────────────────────
# AI Employee Health Check Script
# Usage: ./health-check.sh
# ──────────────────────────────────────────────────────────────

echo "╔══════════════════════════════════════════════════════════╗"
echo "║         AI Employee (Gold Tier) - Health Check          ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
echo "Date: $(date)"
echo "Host: $(hostname)"
echo ""

# ── PM2 Status ────────────────────────────────────────────────
echo "┌─ PM2 Process Status ──────────────────────────────────┐"
pm2 status
echo ""

# ── Process Count ────────────────────────────────────────────
TOTAL=$(pm2 jlist | python3 -c "import sys,json; procs=json.load(sys.stdin); print(len(procs))" 2>/dev/null || echo "?")
ONLINE=$(pm2 jlist | python3 -c "import sys,json; procs=json.load(sys.stdin); print(sum(1 for p in procs if p.get('pm2_env',{}).get('status')=='online'))" 2>/dev/null || echo "?")
echo "Processes: $ONLINE / $TOTAL online"
echo ""

# ── Memory Usage ─────────────────────────────────────────────
echo "┌─ Memory Usage ────────────────────────────────────────┐"
pm2 status | grep -E "│.*│" | tail -n +3 | awk -F'│' '{printf "  %-25s %s\n", $3, $9}' 2>/dev/null
echo ""

# ── Recent Errors ────────────────────────────────────────────
echo "┌─ Recent Errors (Last 20 lines) ───────────────────────┐"
if [ -d "logs" ]; then
    tail -20 logs/*error.log 2>/dev/null || echo "  No error logs found"
else
    echo "  Logs directory not found"
fi
echo ""

# ── Disk Space ───────────────────────────────────────────────
echo "┌─ Disk Space ──────────────────────────────────────────┐"
df -h . | tail -1 | awk '{printf "  Filesystem: %s\n  Size: %s\n  Used: %s (%s)\n  Available: %s\n", $1, $2, $3, $5, $4}'
echo ""

# ── Uptime ───────────────────────────────────────────────────
echo "┌─ System Uptime ───────────────────────────────────────┐"
uptime
echo ""

# ── Recommendations ──────────────────────────────────────────
echo "┌─ Recommendations ─────────────────────────────────────┐"
if [ "$ONLINE" != "$TOTAL" ] && [ "$TOTAL" != "?" ]; then
    echo "  ⚠️  Some processes are not online!"
    echo "  → Run: pm2 restart all"
    echo "  → Check logs: pm2 logs"
else
    echo "  ✅ All processes appear to be running"
fi
echo ""
echo "Useful commands:"
echo "  pm2 logs                  - View live logs"
echo "  pm2 monit                 - Real-time monitoring"
echo "  pm2 restart all           - Restart everything"
echo "  pm2 save                  - Save process list"
echo ""
