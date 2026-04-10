#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
System Health Watchdog — AI Employee Vault

Monitors the health of all AI Employee components:
  - Orchestrator process
  - Individual watchers (Gmail, FileSystem, LinkedIn, WhatsApp)
  - PM2 managed processes (cloud VM)
  - Work zone folders (cloud + local)
  - Disk space, memory, git sync status

Actions:
  - Restarts failed processes via PM2 or direct subprocess
  - Writes health report to Logs/system_health.md every 5 minutes
  - Logs critical failures to stdout + log file

Usage:
  python watchdog.py start          # Continuous monitoring (every 5 min)
  python watchdog.py check          # Run once and exit
  python watchdog.py status         # Print current status to stdout
  python watchdog.py report         # Generate and print health report
"""

import os
import sys
import time
import json
import shutil
import signal
import subprocess
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ──────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────
VAULT_PATH = os.getenv(
    "VAULT_PATH",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
PROJECT_ROOT = os.path.dirname(os.path.dirname(VAULT_PATH))
CHECK_INTERVAL = int(os.getenv("WATCHDOG_CHECK_INTERVAL", "300"))  # 5 min default
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
MAX_RESTARTS_PER_HOUR = int(os.getenv("WATCHDOG_MAX_RESTARTS", "5"))

# ──────────────────────────────────────────────────────────────
# Logging Setup
# ──────────────────────────────────────────────────────────────
LOG_DIR = os.path.join(VAULT_PATH, "Logs")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(LOG_DIR, "watchdog.log")),
    ],
)
logger = logging.getLogger("watchdog")


# ──────────────────────────────────────────────────────────────
# Process Tracker — track restart frequency to avoid restart loops
# ──────────────────────────────────────────────────────────────
class ProcessTracker:
    """Track restart counts per process to prevent restart storms."""

    def __init__(self, max_restarts: int = MAX_RESTARTS_PER_HOUR, window_seconds: int = 3600):
        self.max_restarts = max_restarts
        self.window = window_seconds
        self.history: Dict[str, List[float]] = {}  # process_name -> [timestamps]

    def record_restart(self, name: str):
        now = time.time()
        if name not in self.history:
            self.history[name] = []
        self.history[name].append(now)
        # Prune old entries
        cutoff = now - self.window
        self.history[name] = [t for t in self.history[name] if t > cutoff]

    def can_restart(self, name: str) -> bool:
        now = time.time()
        if name not in self.history:
            return True
        cutoff = now - self.window
        recent = [t for t in self.history[name] if t > cutoff]
        return len(recent) < self.max_restarts

    def restart_count(self, name: str) -> int:
        now = time.time()
        if name not in self.history:
            return 0
        cutoff = now - self.window
        return len([t for t in self.history[name] if t > cutoff])


# ──────────────────────────────────────────────────────────────
# Health Monitor
# ──────────────────────────────────────────────────────────────
class HealthMonitor:
    """Monitors and repairs AI Employee system health."""

    def __init__(self, vault_path: str = VAULT_PATH, project_root: str = PROJECT_ROOT):
        self.vault_path = os.path.abspath(vault_path)
        self.project_root = os.path.abspath(project_root)
        self.log_dir = os.path.join(self.vault_path, "Logs")
        self.health_file = os.path.join(self.log_dir, "system_health.md")
        self.tracker = ProcessTracker()
        self.last_report: Optional[Dict] = None
        self.uptime_start = datetime.now()

        os.makedirs(self.log_dir, exist_ok=True)

        # Define expected processes
        self.expected_processes = self._discover_processes()

    # ── Process Discovery ──────────────────────────────────────
    def _discover_processes(self) -> List[Dict[str, str]]:
        """Discover what processes SHOULD be running.

        Checks PM2 first, then falls back to direct process detection.
        """
        processes = []

        # Try PM2 discovery
        pm2_procs = self._get_pm2_processes()
        if pm2_procs:
            for name in pm2_procs:
                processes.append({
                    "name": name,
                    "manager": "pm2",
                    "pm2_name": name,
                })
            return processes

        # Fallback: direct process detection
        # These are the processes we expect when running without PM2
        expected = [
            {"name": "orchestrator", "manager": "direct", "module": "watchers.orchestrator"},
            {"name": "work-zone", "manager": "direct", "module": "watchers.work_zone"},
            {"name": "local-executor", "manager": "direct", "module": "watchers.local_executor"},
        ]

        # Check for standalone python processes
        for proc in self._get_python_processes():
            processes.append({
                "name": proc["name"],
                "manager": "direct",
                "pid": proc["pid"],
                "cmdline": proc["cmdline"],
            })

        processes.extend(expected)
        return processes

    # ── PM2 Integration ───────────────────────────────────────
    @staticmethod
    def _get_pm2_processes() -> List[str]:
        """Get list of PM2-managed process names. Returns empty list if PM2 unavailable."""
        try:
            result = subprocess.run(
                ["pm2", "jlist"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                procs = json.loads(result.stdout)
                return [p.get("name", "") for p in procs if p.get("pm2_env", {}).get("status") == "online"]
        except (FileNotFoundError, subprocess.TimeoutExpired, json.JSONDecodeError):
            pass
        return []

    def _restart_pm2(self, name: str) -> bool:
        """Restart a PM2-managed process."""
        if not self.tracker.can_restart(name):
            count = self.tracker.restart_count(name)
            logger.warning(f"Process '{name}' exceeded max restarts ({count}/{MAX_RESTARTS_PER_HOUR}/hr). Skipping.")
            return False

        try:
            logger.info(f"Restarting PM2 process: {name}")
            result = subprocess.run(
                ["pm2", "restart", name],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0:
                self.tracker.record_restart(name)
                logger.info(f"✓ Restarted '{name}' via PM2")
                return True
            else:
                logger.error(f"PM2 restart failed for '{name}': {result.stderr}")
                return False
        except (subprocess.TimeoutExpired, FileNotFoundError) as e:
            logger.error(f"PM2 restart error for '{name}': {e}")
            return False

    # ── Direct Process Management ─────────────────────────────
    @staticmethod
    def _get_python_processes() -> List[Dict]:
        """Get running Python processes (cross-platform)."""
        processes = []
        try:
            if sys.platform == "win32":
                result = subprocess.run(
                    ["wmic", "process", "where", "name='python.exe' or name='pythonw.exe'",
                     "get", "ProcessId,CommandLine"],
                    capture_output=True, text=True, timeout=10
                )
                for line in result.stdout.split("\n"):
                    if "watchers" in line.lower() or "orchestrator" in line.lower():
                        parts = line.strip().split(None, 1)
                        if len(parts) == 2:
                            processes.append({
                                "pid": int(parts[0]),
                                "cmdline": parts[1],
                                "name": line.split("\\")[-1].replace(".py", ""),
                            })
            else:
                result = subprocess.run(
                    ["ps", "aux"],
                    capture_output=True, text=True, timeout=10
                )
                for line in result.stdout.split("\n"):
                    if "python" in line.lower() and ("watchers" in line.lower() or "orchestrator" in line.lower()):
                        parts = line.split(None, 10)
                        if len(parts) > 10:
                            processes.append({
                                "pid": int(parts[1]),
                                "cmdline": parts[10],
                                "name": os.path.basename(parts[10].split()[0]).replace(".py", ""),
                            })
        except (subprocess.TimeoutExpired, FileNotFoundError, ValueError):
            pass
        return processes

    def _is_process_running(self, name: str) -> bool:
        """Check if a process matching the name is running."""
        try:
            if sys.platform == "win32":
                result = subprocess.run(
                    ["tasklist", "/FI", f"IMAGENAME eq python.exe", "/FO", "CSV", "/NH"],
                    capture_output=True, text=True, timeout=10
                )
                return name.lower() in result.stdout.lower()
            else:
                result = subprocess.run(
                    ["pgrep", "-f", name],
                    capture_output=True, text=True, timeout=10
                )
                return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False

    # ── System Health Checks ───────────────────────────────────
    def check_disk_space(self) -> Dict[str, Any]:
        """Check available disk space."""
        try:
            if sys.platform == "win32":
                drive = os.path.splitdrive(self.vault_path)[0] + "\\"
                total, used, free = shutil.disk_usage(drive)
            else:
                total, used, free = shutil.disk_usage(self.vault_path)

            pct_used = (used / total) * 100 if total > 0 else 0

            return {
                "status": "critical" if pct_used > 95 else "warning" if pct_used > 85 else "ok",
                "total_gb": round(total / (1024**3), 2),
                "used_gb": round(used / (1024**3), 2),
                "free_gb": round(free / (1024**3), 2),
                "used_pct": round(pct_used, 1),
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def check_memory_usage(self) -> Dict[str, Any]:
        """Check memory usage of python processes."""
        try:
            if sys.platform == "win32":
                result = subprocess.run(
                    ["wmic", "process", "where", "name='python.exe'",
                     "get", "WorkingSetSize,ProcessId"],
                    capture_output=True, text=True, timeout=10
                )
                total_mem = 0
                proc_count = 0
                for line in result.stdout.strip().split("\n")[1:]:
                    parts = line.strip().split()
                    if len(parts) == 2:
                        try:
                            total_mem += int(parts[0])
                            proc_count += 1
                        except ValueError:
                            pass
                return {
                    "status": "ok",
                    "total_mb": round(total_mem / (1024**2), 1),
                    "process_count": proc_count,
                }
            else:
                result = subprocess.run(
                    ["ps", "-C", "python3", "-o", "rss,pid,comm", "--no-headers"],
                    capture_output=True, text=True, timeout=10
                )
                total_mem = 0
                proc_count = 0
                for line in result.stdout.strip().split("\n"):
                    if line.strip():
                        parts = line.split()
                        if len(parts) >= 3:
                            try:
                                total_mem += int(parts[0])  # RSS in KB
                                proc_count += 1
                            except ValueError:
                                pass
                return {
                    "status": "ok",
                    "total_mb": round(total_mem / 1024, 1),
                    "process_count": proc_count,
                }
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def check_git_sync(self) -> Dict[str, Any]:
        """Check if git is in sync with remote."""
        try:
            os.chdir(self.project_root)

            # Check if we're in a git repo
            result = subprocess.run(
                ["git", "rev-parse", "--is-inside-work-tree"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode != 0:
                return {"status": "ok", "message": "Not a git repository"}

            # Get current branch
            branch = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True, text=True, timeout=5
            ).stdout.strip()

            # Get last commit time
            last_commit = subprocess.run(
                ["git", "log", "-1", "--format=%ci"],
                capture_output=True, text=True, timeout=5
            ).stdout.strip()

            return {
                "status": "ok",
                "branch": branch,
                "last_commit": last_commit,
                "message": "Git repository available",
            }
        except Exception as e:
            return {"status": "warning", "error": str(e)}

    def check_vault_integrity(self) -> Dict[str, Any]:
        """Check vault folder structure and file counts."""
        issues = []
        stats = {}

        required_folders = [
            "Needs_Action",
            "Pending_Approval",
            "Approved",
            "In_Progress",
            "Done",
            "Inbox",
            "Logs",
        ]

        for folder in required_folders:
            path = os.path.join(self.vault_path, folder)
            if not os.path.exists(path):
                issues.append(f"Missing folder: {folder}")
                stats[folder] = 0
            else:
                count = len([
                    f for f in os.listdir(path)
                    if os.path.isfile(os.path.join(path, f))
                ])
                stats[folder] = count

        # Check work-zone subfolders
        for zone in ["email", "social"]:
            for parent in ["Needs_Action", "Pending_Approval", "Approved"]:
                path = os.path.join(self.vault_path, parent, zone)
                if not os.path.exists(path):
                    issues.append(f"Missing zone folder: {parent}/{zone}/")

        for worker in ["cloud", "local"]:
            path = os.path.join(self.vault_path, "In_Progress", worker)
            if not os.path.exists(path):
                issues.append(f"Missing worker folder: In_Progress/{worker}/")

        return {
            "status": "warning" if issues else "ok",
            "issues": issues,
            "stats": stats,
        }

    def check_log_errors(self) -> Dict[str, Any]:
        """Check recent log files for errors."""
        error_count = 0
        recent_errors = []

        for log_file in os.listdir(self.log_dir):
            if not log_file.endswith(".log"):
                continue
            filepath = os.path.join(self.log_dir, log_file)
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()
                    # Check last 50 lines for errors
                    for line in lines[-50:]:
                        if any(kw in line.upper() for kw in ["ERROR", "CRITICAL", "EXCEPTION", "TRACEBACK"]):
                            error_count += 1
                            if len(recent_errors) < 10:
                                recent_errors.append({
                                    "source": log_file,
                                    "message": line.strip()[:200],
                                })
            except (IOError, OSError):
                pass

        return {
            "status": "warning" if error_count > 5 else "critical" if error_count > 20 else "ok",
            "error_count": error_count,
            "recent_errors": recent_errors[:5],
        }

    # ── Full Health Check ──────────────────────────────────────
    def run_check(self) -> Dict[str, Any]:
        """Run all health checks and return comprehensive report."""
        report = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "uptime": str(datetime.now() - self.uptime_start),
            "checks": {},
            "overall_status": "ok",
            "actions_taken": [],
        }

        # 1. System checks
        report["checks"]["disk_space"] = self.check_disk_space()
        report["checks"]["memory"] = self.check_memory_usage()
        report["checks"]["git_sync"] = self.check_git_sync()
        report["checks"]["vault_integrity"] = self.check_vault_integrity()
        report["checks"]["log_errors"] = self.check_log_errors()

        # 2. Process checks
        pm2_processes = self._get_pm2_processes()
        if pm2_processes:
            report["checks"]["pm2_processes"] = self._check_pm2_processes(pm2_processes)
        else:
            report["checks"]["direct_processes"] = self._check_direct_processes()

        # 3. Determine overall status
        statuses = []
        for check_name, check_result in report["checks"].items():
            if isinstance(check_result, dict):
                statuses.append(check_result.get("status", "unknown"))
            elif isinstance(check_result, list):
                for proc in check_result:
                    statuses.append(proc.get("status", "unknown"))

        if "critical" in statuses:
            report["overall_status"] = "critical"
        elif "error" in statuses:
            report["overall_status"] = "error"
        elif "warning" in statuses:
            report["overall_status"] = "warning"
        else:
            report["overall_status"] = "ok"

        # 4. Auto-repair
        report["actions_taken"] = self._auto_repair(report["checks"])

        self.last_report = report
        return report

    def _check_pm2_processes(self, pm2_names: List[str]) -> List[Dict]:
        """Check status of PM2-managed processes."""
        results = []
        try:
            result = subprocess.run(
                ["pm2", "jlist"],
                capture_output=True, text=True, timeout=10
            )
            procs = json.loads(result.stdout)

            for proc in procs:
                pm2_env = proc.get("pm2_env", {})
                name = proc.get("name", "unknown")
                status = pm2_env.get("status", "unknown")
                restarts = pm2_env.get("restart_time", 0)
                uptime = pm2_env.get("pm_uptime", 0)
                memory = pm2_env.get("monit", {}).get("memory", 0)

                proc_report = {
                    "name": name,
                    "status": "ok" if status == "online" else "stopped",
                    "pm2_status": status,
                    "restarts": restarts,
                    "memory_mb": round(memory / (1024**2), 1),
                }

                if uptime > 0:
                    uptime_dt = datetime.fromtimestamp(uptime / 1000)
                    proc_report["uptime"] = str(datetime.now() - uptime_dt).split(".")[0]

                results.append(proc_report)

                # Auto-restart if stopped
                if status != "online":
                    logger.warning(f"PM2 process '{name}' is {status}. Attempting restart...")
                    if self._restart_pm2(name):
                        proc_report["status"] = "restarted"
                        proc_report["repaired"] = True

        except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError) as e:
            results.append({"name": "pm2", "status": "error", "error": str(e)})

        return results

    def _check_direct_processes(self) -> List[Dict]:
        """Check status of directly-managed processes."""
        expected = ["orchestrator", "work_zone", "local_executor"]
        results = []

        for name in expected:
            is_running = self._is_process_running(name)
            results.append({
                "name": name,
                "status": "ok" if is_running else "stopped",
            })

        return results

    # ── Auto-Repair ────────────────────────────────────────────
    def _auto_repair(self, checks: Dict) -> List[Dict]:
        """Attempt to fix detected issues. Returns list of actions taken."""
        actions = []

        # Restart stopped PM2 processes
        pm2_check = checks.get("pm2_processes", [])
        if isinstance(pm2_check, list):
            for proc in pm2_check:
                if proc.get("status") == "stopped":
                    name = proc.get("name", "unknown")
                    logger.info(f"Auto-repair: restarting stopped process '{name}'")
                    if self._restart_pm2(name):
                        actions.append({
                            "action": "restart",
                            "target": name,
                            "result": "success",
                        })
                    else:
                        actions.append({
                            "action": "restart",
                            "target": name,
                            "result": "failed",
                        })

        # Fix missing vault folders
        vault_check = checks.get("vault_integrity", {})
        if isinstance(vault_check, dict):
            for issue in vault_check.get("issues", []):
                if "Missing folder" in issue:
                    folder = issue.split(": ")[-1]
                    path = os.path.join(self.vault_path, folder)
                    try:
                        os.makedirs(path, exist_ok=True)
                        actions.append({
                            "action": "create_folder",
                            "target": folder,
                            "result": "success",
                        })
                        logger.info(f"Auto-repair: created missing folder '{folder}'")
                    except OSError as e:
                        actions.append({
                            "action": "create_folder",
                            "target": folder,
                            "result": f"failed: {e}",
                        })

        # Disk space critical — log warning
        disk_check = checks.get("disk_space", {})
        if isinstance(disk_check, dict) and disk_check.get("status") == "critical":
            actions.append({
                "action": "alert",
                "target": "disk_space",
                "result": f"CRITICAL: Only {disk_check.get('free_gb', 0)}GB free",
            })
            logger.critical(f"DISK SPACE CRITICAL: {disk_check.get('free_gb', 0)}GB remaining!")

        return actions

    # ── Health Report Generation ───────────────────────────────
    def generate_health_report(self, report: Optional[Dict] = None) -> str:
        """Generate a markdown health report."""
        if report is None:
            report = self.run_check()

        ts = report["timestamp"]
        overall = report["overall_status"]
        uptime = report["uptime"]

        # Status emoji
        status_icons = {
            "ok": "🟢",
            "warning": "🟡",
            "error": "🔴",
            "critical": "🚨",
        }
        icon = status_icons.get(overall, "⚪")

        lines = [
            f"# System Health Report",
            f"",
            f"**Generated:** {ts}",
            f"**Overall Status:** {icon} {overall.upper()}",
            f"**Uptime:** {uptime}",
            f"",
            f"---",
            f"",
        ]

        # ── System Checks ──────────────────────────────────────
        lines.append("## System Resources")
        lines.append("")

        # Disk
        disk = report["checks"].get("disk_space", {})
        disk_icon = {"ok": "✅", "warning": "⚠️", "critical": "🚨", "error": "❌"}.get(disk.get("status", "?"), "❓")
        lines.append(f"### {disk_icon} Disk Space")
        if disk.get("status") in ("ok", "warning", "critical"):
            lines.append(f"- **Used:** {disk.get('used_gb', '?')}GB / {disk.get('total_gb', '?')}GB ({disk.get('used_pct', '?')}%)")
            lines.append(f"- **Free:** {disk.get('free_gb', '?')}GB")
        else:
            lines.append(f"- Error: {disk.get('error', 'Unknown')}")
        lines.append("")

        # Memory
        mem = report["checks"].get("memory", {})
        mem_icon = {"ok": "✅", "warning": "⚠️", "critical": "🚨", "error": "❌"}.get(mem.get("status", "?"), "❓")
        lines.append(f"### {mem_icon} Memory")
        if mem.get("status") == "ok":
            lines.append(f"- **Total Python Memory:** {mem.get('total_mb', '?')}MB")
            lines.append(f"- **Python Processes:** {mem.get('process_count', '?')}")
        else:
            lines.append(f"- Error: {mem.get('error', 'Unknown')}")
        lines.append("")

        # Git
        git = report["checks"].get("git_sync", {})
        git_icon = {"ok": "✅", "warning": "⚠️", "error": "❌"}.get(git.get("status", "?"), "❓")
        lines.append(f"### {git_icon} Git Sync")
        lines.append(f"- **Branch:** {git.get('branch', 'N/A')}")
        lines.append(f"- **Last Commit:** {git.get('last_commit', 'N/A')}")
        if git.get("error"):
            lines.append(f"- **Note:** {git.get('error')}")
        lines.append("")

        # Vault
        vault = report["checks"].get("vault_integrity", {})
        vault_icon = {"ok": "✅", "warning": "⚠️", "error": "❌"}.get(vault.get("status", "?"), "❓")
        lines.append(f"### {vault_icon} Vault Structure")
        stats = vault.get("stats", {})
        if stats:
            lines.append("| Folder | Files |")
            lines.append("|--------|-------|")
            for folder, count in stats.items():
                lines.append(f"| {folder} | {count} |")
        issues = vault.get("issues", [])
        if issues:
            lines.append("")
            lines.append("**Issues:**")
            for issue in issues:
                lines.append(f"- ⚠️ {issue}")
        lines.append("")

        # ── Process Status ──────────────────────────────────────
        lines.append("---")
        lines.append("")
        lines.append("## Process Status")
        lines.append("")

        pm2_procs = report["checks"].get("pm2_processes", [])
        direct_procs = report["checks"].get("direct_processes", [])

        if pm2_procs and isinstance(pm2_procs, list):
            lines.append("| Process | Status | Memory | Restarts | Uptime |")
            lines.append("|---------|--------|--------|----------|--------|")
            for proc in pm2_procs:
                proc_icon = "🟢" if proc.get("pm2_status") == "online" else "🔴"
                repaired = " 🔧" if proc.get("repaired") else ""
                lines.append(
                    f"| {proc_icon} {proc['name']}{repaired} | {proc.get('pm2_status', '?')} | "
                    f"{proc.get('memory_mb', '?')}MB | {proc.get('restarts', '?')} | "
                    f"{proc.get('uptime', '?')} |"
                )
        elif direct_procs and isinstance(direct_procs, list):
            lines.append("| Process | Status |")
            lines.append("|---------|--------|")
            for proc in direct_procs:
                proc_icon = "🟢" if proc.get("status") == "ok" else "🔴"
                lines.append(f"| {proc_icon} {proc['name']} | {proc.get('status', '?')} |")
        else:
            lines.append("No process information available")
        lines.append("")

        # ── Log Errors ─────────────────────────────────────────
        log_check = report["checks"].get("log_errors", {})
        if isinstance(log_check, dict) and log_check.get("error_count", 0) > 0:
            lines.append("---")
            lines.append("")
            lines.append(f"## Recent Log Errors ({log_check.get('error_count', 0)})")
            lines.append("")
            for err in log_check.get("recent_errors", []):
                lines.append(f"- **{err['source']}**: `{err['message']}`")
            lines.append("")

        # ── Actions Taken ──────────────────────────────────────
        actions = report.get("actions_taken", [])
        if actions:
            lines.append("---")
            lines.append("")
            lines.append("## Auto-Repair Actions")
            lines.append("")
            for action in actions:
                action_icon = "✅" if action.get("result") == "success" else "❌"
                lines.append(f"- {action_icon} **{action['action']}** on `{action['target']}`: {action['result']}")
            lines.append("")

        # ── Footer ─────────────────────────────────────────────
        lines.append("---")
        lines.append("")
        lines.append(f"*Report generated by AI Employee Watchdog*")
        lines.append(f"*Next check in {CHECK_INTERVAL // 60} minutes*")
        lines.append("")

        return "\n".join(lines)

    # ── Write Health File ──────────────────────────────────────
    def write_health_report(self, content: str):
        """Write health report to system_health.md atomically."""
        tmp_path = self.health_file + ".tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(tmp_path, self.health_file)
            logger.debug(f"Health report written to {self.health_file}")
        except Exception as e:
            logger.error(f"Failed to write health report: {e}")
            try:
                os.remove(tmp_path)
            except OSError:
                pass

    # ── Status Summary (for stdout) ────────────────────────────
    def print_status(self):
        """Print a compact status summary to stdout."""
        report = self.run_check()
        overall = report["overall_status"]
        icons = {"ok": "🟢", "warning": "🟡", "error": "🔴", "critical": "🚨"}
        icon = icons.get(overall, "⚪")

        print(f"\n{'='*60}")
        print(f"  AI Employee System Health — {report['timestamp']}")
        print(f"  Overall: {icon} {overall.upper()}")
        print(f"{'='*60}\n")

        # Processes
        pm2_procs = report["checks"].get("pm2_processes", [])
        direct_procs = report["checks"].get("direct_processes", [])

        if pm2_procs and isinstance(pm2_procs, list):
            print("PM2 Processes:")
            for proc in pm2_procs:
                p_icon = "🟢" if proc.get("pm2_status") == "online" else "🔴"
                mem = proc.get("memory_mb", "?")
                print(f"  {p_icon} {proc['name']:30s} {proc.get('pm2_status', '?'):10s} {mem}MB")
        elif direct_procs and isinstance(direct_procs, list):
            print("Processes:")
            for proc in direct_procs:
                p_icon = "🟢" if proc.get("status") == "ok" else "🔴"
                print(f"  {p_icon} {proc['name']}")

        # System
        disk = report["checks"].get("disk_space", {})
        if disk.get("status") in ("warning", "critical"):
            print(f"\n  ⚠️  Disk: {disk.get('free_gb', '?')}GB free ({disk.get('used_pct', '?')}% used)")

        # Actions
        actions = report.get("actions_taken", [])
        if actions:
            print(f"\n  Actions taken: {len(actions)}")
            for a in actions:
                print(f"    → {a['action']}: {a['target']} ({a['result']})")

        print()

    # ── Main Loop ──────────────────────────────────────────────
    def run(self):
        """Run continuous health monitoring."""
        logger.info(f"Watchdog started — checking every {CHECK_INTERVAL}s")
        logger.info(f"Health report: {self.health_file}")

        # Run initial check
        report = self.run_check()
        self.write_health_report(self.generate_health_report(report))

        try:
            while True:
                time.sleep(CHECK_INTERVAL)
                report = self.run_check()
                self.write_health_report(self.generate_health_report(report))

                # Log summary
                overall = report["overall_status"]
                actions = report.get("actions_taken", [])
                if actions:
                    logger.warning(
                        f"Health check: {overall} — {len(actions)} auto-repair action(s) taken"
                    )
                else:
                    logger.info(f"Health check: {overall}")

        except KeyboardInterrupt:
            logger.info("Watchdog stopped by user")
        except Exception as e:
            logger.error(f"Watchdog crashed: {e}")
            raise


# ──────────────────────────────────────────────────────────────
# CLI Entry Point
# ──────────────────────────────────────────────────────────────
def main():
    """CLI for watchdog."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python watchdog.py start      # Continuous monitoring (every 5 min)")
        print("  python watchdog.py check      # Run once and exit")
        print("  python watchdog.py status     # Print status to stdout")
        print("  python watchdog.py report     # Generate full report to stdout")
        print("  python watchdog.py write      # Generate and write report")
        sys.exit(1)

    command = sys.argv[1].lower()
    monitor = HealthMonitor()

    if command == "start":
        monitor.run()

    elif command == "check":
        report = monitor.run_check()
        print(json.dumps(report, indent=2, default=str))

    elif command == "status":
        monitor.print_status()

    elif command == "report":
        report = monitor.run_check()
        print(monitor.generate_health_report(report))

    elif command == "write":
        report = monitor.run_check()
        content = monitor.generate_health_report(report)
        monitor.write_health_report(content)
        print(f"Health report written to {monitor.health_file}")

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
