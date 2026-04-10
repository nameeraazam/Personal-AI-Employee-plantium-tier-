#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CEO Weekly Briefing Generator — AI Employee Vault

Reads vault data, Odoo accounting/sales data, and social analytics
to produce a comprehensive weekly CEO briefing every Sunday.

Briefing sections:
  1. Executive Summary
  2. Revenue & Sales (from Odoo)
  3. Completed Tasks (from Done/)
  4. Pending Approvals (from Pending_Approval/)
  5. Active Issues & Errors (from logs)
  6. Social Media Analytics
  7. System Health
  8. Recommendations

Output: /Vault/Briefings/YYYY-MM-DD_CEO_Briefing.md

Usage:
  python ceo_briefing.py generate          # Generate briefing now
  python ceo_briefing.py preview           # Print to stdout without saving
  python ceo_briefing.py --date 2026-04-06 # Generate for specific week ending
"""

import os
import sys
import json
import glob
import shutil
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path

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
BRIEFINGS_DIR = os.path.join(VAULT_PATH, "Briefings")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Odoo connection (optional — briefing works without it)
ODOO_URL = os.getenv("ODOO_URL", "http://localhost:8069")
ODOO_DB = os.getenv("ODOO_DB", "postgres")
ODOO_USERNAME = os.getenv("ODOO_USERNAME", "admin")
ODOO_PASSWORD = os.getenv("ODOO_PASSWORD", "")

# ──────────────────────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────────────────────
LOG_DIR = os.path.join(VAULT_PATH, "Logs")
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(BRIEFINGS_DIR, exist_ok=True)

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(LOG_DIR, "ceo-briefing.log")),
    ],
)
logger = logging.getLogger("ceo-briefing")


# ──────────────────────────────────────────────────────────────
# Odoo Revenue Reader
# ──────────────────────────────────────────────────────────────
class OdooRevenueReader:
    """Reads revenue, sales, and invoice data from Odoo ERP.

    Falls back gracefully if Odoo is unavailable.
    """

    def __init__(self, url: str = ODOO_URL, db: str = ODOO_DB,
                 username: str = ODOO_USERNAME, password: str = ODOO_PASSWORD):
        self.url = url.rstrip("/")
        self.db = db
        self.username = username
        self.password = password
        self._uid = None
        self._connected = False

    def connect(self) -> bool:
        """Authenticate with Odoo. Returns True on success."""
        try:
            import xmlrpc.client

            common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
            self._uid = common.authenticate(self.db, self.username, self.password, {})
            if self._uid:
                self._models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
                self._connected = True
                logger.info(f"Connected to Odoo as {self.username} (uid={self._uid})")
                return True
            else:
                logger.warning("Odoo authentication failed")
                return False
        except ImportError:
            logger.warning("xmlrpc.client not available (should be stdlib)")
            return False
        except Exception as e:
            logger.warning(f"Could not connect to Odoo: {e}")
            return False

    def get_weekly_revenue(self, start_date: datetime, end_date: datetime) -> Dict[str, Any]:
        """Get revenue data for a date range from Odoo sale.order."""
        if not self._connected:
            return self._empty_revenue()

        try:
            start_str = start_date.strftime("%Y-%m-%d 00:00:00")
            end_str = end_date.strftime("%Y-%m-%d 23:59:59")

            # Confirmed sales orders (revenue)
            orders = self._models.execute_kw(
                self.db, self._uid, self.password,
                "sale.order", "search_read",
                [[
                    ["state", "in", ["sale", "done"]],
                    ["date_order", ">=", start_str],
                    ["date_order", "<=", end_str],
                ]],
                {"fields": ["name", "amount_total", "amount_untaxed",
                           "state", "date_order", "partner_id"]},
            )

            # Invoices
            invoices = self._models.execute_kw(
                self.db, self._uid, self.password,
                "account.move", "search_read",
                [[
                    ["move_type", "=", "out_invoice"],
                    ["state", "=", "posted"],
                    ["date", ">=", start_date.strftime("%Y-%m-%d")],
                    ["date", "<=", end_date.strftime("%Y-%m-%d")],
                ]],
                {"fields": ["name", "amount_total", "amount_untaxed",
                           "state", "date", "partner_id"]},
            )

            # Payments received
            payments = self._models.execute_kw(
                self.db, self._uid, self.password,
                "account.payment", "search_read",
                [[
                    ["payment_type", "=", "inbound"],
                    ["state", "=", "posted"],
                    ["date", ">=", start_date.strftime("%Y-%m-%d")],
                    ["date", "<=", end_date.strftime("%Y-%m-%d")],
                ]],
                {"fields": ["name", "amount", "state", "date", "partner_id", "communication"]},
            )

            total_revenue = sum(o.get("amount_total", 0) for o in orders) if orders else 0
            total_invoiced = sum(i.get("amount_total", 0) for i in invoices) if invoices else 0
            total_payments = sum(p.get("amount", 0) for p in payments) if payments else 0

            return {
                "available": True,
                "orders_count": len(orders) if orders else 0,
                "orders": orders or [],
                "total_revenue": round(total_revenue, 2),
                "invoices_count": len(invoices) if invoices else 0,
                "invoices": invoices or [],
                "total_invoiced": round(total_invoiced, 2),
                "payments_count": len(payments) if payments else 0,
                "payments": payments or [],
                "total_payments": round(total_payments, 2),
                "currency": "USD",  # Default — could be read from Odoo
            }

        except Exception as e:
            logger.error(f"Error reading Odoo revenue: {e}")
            result = self._empty_revenue()
            result["error"] = str(e)
            return result

    def get_pending_quotations(self) -> List[Dict]:
        """Get draft quotations awaiting confirmation."""
        if not self._connected:
            return []

        try:
            orders = self._models.execute_kw(
                self.db, self._uid, self.password,
                "sale.order", "search_read",
                [[["state", "=", "draft"]]],
                {"fields": ["name", "amount_total", "partner_id", "date_order"],
                 "limit": 20},
            )
            return orders or []
        except Exception as e:
            logger.error(f"Error reading pending quotations: {e}")
            return []

    def get_top_clients(self, start_date: datetime, end_date: datetime,
                        limit: int = 5) -> List[Dict]:
        """Get top clients by revenue in date range."""
        if not self._connected:
            return []

        try:
            start_str = start_date.strftime("%Y-%m-%d 00:00:00")
            end_str = end_date.strftime("%Y-%m-%d 23:59:59")

            orders = self._models.execute_kw(
                self.db, self._uid, self.password,
                "sale.order", "search_read",
                [[
                    ["state", "in", ["sale", "done"]],
                    ["date_order", ">=", start_str],
                    ["date_order", "<=", end_str],
                ]],
                {"fields": ["partner_id", "amount_total"]},
            )

            if not orders:
                return []

            # Aggregate by client
            clients: Dict[str, float] = {}
            for order in orders:
                partner = order.get("partner_id")
                if isinstance(partner, list) and len(partner) == 2:
                    name = partner[1]
                else:
                    name = str(partner)
                clients[name] = clients.get(name, 0) + order.get("amount_total", 0)

            # Sort and return top N
            sorted_clients = sorted(clients.items(), key=lambda x: x[1], reverse=True)
            return [{"name": name, "revenue": round(rev, 2)}
                    for name, rev in sorted_clients[:limit]]

        except Exception as e:
            logger.error(f"Error reading top clients: {e}")
            return []

    @staticmethod
    def _empty_revenue() -> Dict[str, Any]:
        return {
            "available": False,
            "orders_count": 0,
            "orders": [],
            "total_revenue": 0,
            "invoices_count": 0,
            "invoices": [],
            "total_invoiced": 0,
            "payments_count": 0,
            "payments": [],
            "total_payments": 0,
            "currency": "USD",
        }


# ──────────────────────────────────────────────────────────────
# Vault Data Reader
# ──────────────────────────────────────────────────────────────
class VaultDataReader:
    """Reads completed tasks, pending approvals, and issues from the vault."""

    def __init__(self, vault_path: str):
        self.vault_path = vault_path

    # ── Completed Tasks (Done/) ────────────────────────────────
    def get_completed_tasks(self, start_date: datetime, end_date: datetime) -> List[Dict]:
        """Read Done/ folder for tasks completed in the date range."""
        done_dir = os.path.join(self.vault_path, "Done")
        if not os.path.exists(done_dir):
            return []

        tasks = []
        for filename in os.listdir(done_dir):
            if not filename.endswith(".md"):
                continue

            filepath = os.path.join(done_dir, filename)
            metadata = self._parse_frontmatter(filepath)

            # Check completion date
            completed_str = metadata.get("completed", metadata.get("created", ""))
            try:
                completed_date = datetime.strptime(completed_str[:10], "%Y-%m-%d")
                if start_date <= completed_date <= end_date:
                    tasks.append({
                        "filename": filename,
                        "title": metadata.get("title", filename.replace(".md", "")),
                        "source": metadata.get("source", "Unknown"),
                        "priority": metadata.get("priority", "medium"),
                        "completed": completed_str[:10],
                        "tags": metadata.get("tags", ""),
                        "filepath": filepath,
                    })
            except (ValueError, TypeError):
                # If date parsing fails, include it anyway
                tasks.append({
                    "filename": filename,
                    "title": metadata.get("title", filename.replace(".md", "")),
                    "source": metadata.get("source", "Unknown"),
                    "priority": metadata.get("priority", "medium"),
                    "completed": completed_str[:10] if completed_str else "Unknown",
                    "tags": metadata.get("tags", ""),
                    "filepath": filepath,
                })

        # Sort by date descending
        tasks.sort(key=lambda t: t["completed"], reverse=True)
        return tasks

    def get_completed_by_source(self, tasks: List[Dict]) -> Dict[str, int]:
        """Count completed tasks by source."""
        counts: Dict[str, int] = {}
        for task in tasks:
            source = task["source"].split(":")[0].strip()  # "Gmail: ..." → "Gmail"
            counts[source] = counts.get(source, 0) + 1
        return counts

    def get_completed_by_priority(self, tasks: List[Dict]) -> Dict[str, int]:
        """Count completed tasks by priority."""
        counts: Dict[str, int] = {}
        for task in tasks:
            p = task["priority"]
            counts[p] = counts.get(p, 0) + 1
        return counts

    # ── Pending Approvals ──────────────────────────────────────
    def get_pending_approvals(self) -> List[Dict]:
        """Read Pending_Approval/ folder for items awaiting review."""
        items = []

        for zone_type in ["email", "social"]:
            pa_dir = os.path.join(self.vault_path, "Pending_Approval", zone_type)
            if not os.path.exists(pa_dir):
                continue

            for filename in os.listdir(pa_dir):
                if not filename.endswith(".md"):
                    continue

                filepath = os.path.join(pa_dir, filename)
                metadata = self._parse_frontmatter(filepath)

                items.append({
                    "filename": filename,
                    "type": metadata.get("type", zone_type),
                    "zone_type": zone_type,
                    "created": metadata.get("created", "Unknown"),
                    "status": metadata.get("status", "draft"),
                    "filepath": filepath,
                })

        return items

    # ── Active Issues (from logs) ──────────────────────────────
    def get_active_issues(self) -> List[Dict]:
        """Scan log files for recent errors and critical issues."""
        issues = []
        log_dir = os.path.join(self.vault_path, "Logs")

        if not os.path.exists(log_dir):
            return issues

        for log_file in os.listdir(log_dir):
            if not log_file.endswith(".log"):
                continue
            filepath = os.path.join(log_dir, log_file)
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()
                    # Check last 100 lines
                    for line in lines[-100:]:
                        if any(kw in line.upper() for kw in ["ERROR", "CRITICAL", "EXCEPTION", "FAILED"]):
                            timestamp = line[:19] if len(line) > 19 else ""
                            issues.append({
                                "source": log_file,
                                "timestamp": timestamp.strip(),
                                "message": line.strip()[:300],
                            })
            except (IOError, OSError):
                pass

        # Deduplicate similar errors
        seen = set()
        unique_issues = []
        for issue in issues:
            key = issue["message"][:100]
            if key not in seen:
                seen.add(key)
                unique_issues.append(issue)

        return unique_issues[-20:]  # Max 20 unique issues

    # ── Needs Action Backlog ───────────────────────────────────
    def get_needs_action_count(self) -> Dict[str, int]:
        """Count items in Needs_Action folders."""
        counts = {"email": 0, "social": 0, "total": 0}

        # New zone structure
        for zone_type in ["email", "social"]:
            na_dir = os.path.join(self.vault_path, "Needs_Action", zone_type)
            if os.path.exists(na_dir):
                count = len([f for f in os.listdir(na_dir) if f.endswith(".md")])
                counts[zone_type] = count
                counts["total"] += count

        # Legacy: also check root Needs_Action/
        legacy_dir = os.path.join(self.vault_path, "Needs_Action")
        if os.path.exists(legacy_dir):
            legacy_count = len([
                f for f in os.listdir(legacy_dir)
                if f.endswith(".md") and os.path.isfile(os.path.join(legacy_dir, f))
            ])
            counts["total"] += legacy_count

        return counts

    # ── System Health ──────────────────────────────────────────
    def get_system_health(self) -> Dict[str, Any]:
        """Read the latest system_health.md if available."""
        health_file = os.path.join(self.vault_path, "Logs", "system_health.md")
        if not os.path.exists(health_file):
            return {"available": False}

        try:
            with open(health_file, "r", encoding="utf-8") as f:
                content = f.read()

            # Extract key metrics from markdown
            status = "Unknown"
            for line in content.split("\n"):
                if "**Overall Status:**" in line:
                    status = line.split("**Overall Status:**")[-1].strip()
                    break

            return {
                "available": True,
                "overall_status": status,
                "report_file": health_file,
            }
        except Exception as e:
            return {"available": False, "error": str(e)}

    # ── Frontmatter Parser ─────────────────────────────────────
    @staticmethod
    def _parse_frontmatter(filepath: str) -> Dict[str, str]:
        """Parse YAML frontmatter from a markdown file."""
        metadata: Dict[str, str] = {}
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()

            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    yaml_block = parts[1].strip()
                    for line in yaml_block.split("\n"):
                        if ":" in line:
                            key, _, value = line.partition(":")
                            metadata[key.strip()] = value.strip().strip('"')
        except Exception:
            pass
        return metadata


# ──────────────────────────────────────────────────────────────
# CEO Briefing Generator
# ──────────────────────────────────────────────────────────────
class CEOBriefingGenerator:
    """Generates a comprehensive weekly CEO briefing."""

    def __init__(self, vault_path: str = VAULT_PATH, project_root: str = PROJECT_ROOT):
        self.vault_path = os.path.abspath(vault_path)
        self.project_root = os.path.abspath(project_root)
        self.briefings_dir = BRIEFINGS_DIR
        self.vault_data = VaultDataReader(vault_path)
        self.odoo = OdooRevenueReader()

        os.makedirs(self.briefings_dir, exist_ok=True)

    def generate(self, week_ending: Optional[datetime] = None) -> str:
        """Generate the CEO briefing for the week ending on the given date.

        Args:
            week_ending: The Sunday date for the briefing. Defaults to most recent Sunday.

        Returns:
            Path to the generated briefing file.
        """
        if week_ending is None:
            # Most recent Sunday
            today = datetime.now()
            days_since_sunday = today.weekday() + 1  # Monday=0, Sunday=6
            week_ending = today - timedelta(days=days_since_sunday)
            week_ending = week_ending.replace(hour=23, minute=59, second=59)

        week_start = week_ending - timedelta(days=6)
        week_start = week_start.replace(hour=0, minute=0, second=0)

        logger.info(f"Generating CEO Briefing for week {week_start.strftime('%Y-%m-%d')} "
                     f"to {week_ending.strftime('%Y-%m-%d')}")

        # ── Gather Data ───────────────────────────────────────
        # Connect to Odoo
        odoo_connected = self.odoo.connect()

        # Revenue data
        revenue = self.odoo.get_weekly_revenue(week_start, week_ending)
        pending_quotes = self.odoo.get_pending_quotations()
        top_clients = self.odoo.get_top_clients(week_start, week_ending)

        # Vault data
        completed_tasks = self.vault_data.get_completed_tasks(week_start, week_ending)
        completed_by_source = self.vault_data.get_completed_by_source(completed_tasks)
        completed_by_priority = self.vault_data.get_completed_by_priority(completed_tasks)
        pending_approvals = self.vault_data.get_pending_approvals()
        active_issues = self.vault_data.get_active_issues()
        needs_action = self.vault_data.get_needs_action_count()
        system_health = self.vault_data.get_system_health()

        # ── Build Briefing ──────────────────────────────────────
        briefing = self._build_briefing(
            week_start=week_start,
            week_ending=week_ending,
            revenue=revenue,
            odoo_connected=odoo_connected,
            pending_quotes=pending_quotes,
            top_clients=top_clients,
            completed_tasks=completed_tasks,
            completed_by_source=completed_by_source,
            completed_by_priority=completed_by_priority,
            pending_approvals=pending_approvals,
            active_issues=active_issues,
            needs_action=needs_action,
            system_health=system_health,
        )

        # ── Save ────────────────────────────────────────────────
        date_str = week_ending.strftime("%Y-%m-%d")
        filename = f"{date_str}_CEO_Briefing.md"
        filepath = os.path.join(self.briefings_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(briefing)

        logger.info(f"CEO Briefing saved to {filepath}")
        return filepath

    def _build_briefing(self, **data) -> str:
        """Assemble the full briefing markdown."""
        week_ending = data["week_ending"]
        week_start = data["week_start"]
        revenue = data["revenue"]
        odoo_connected = data["odoo_connected"]
        pending_quotes = data["pending_quotes"]
        top_clients = data["top_clients"]
        completed_tasks = data["completed_tasks"]
        completed_by_source = data["completed_by_source"]
        completed_by_priority = data["completed_by_priority"]
        pending_approvals = data["pending_approvals"]
        active_issues = data["active_issues"]
        needs_action = data["needs_action"]
        system_health = data["system_health"]

        date_str = week_ending.strftime("%Y-%m-%d")
        week_label = f"Week of {week_start.strftime('%B %d')} – {week_ending.strftime('%B %d, %Y')}"

        lines = [
            f"---",
            f"created: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"type: ceo_briefing",
            f"week_ending: {date_str}",
            f"week_start: {week_start.strftime('%Y-%m-%d')}",
            f"generated_by: AI Employee Briefing Generator",
            f"status: final",
            f"---",
            f"",
            f"# 📊 CEO Weekly Briefing",
            f"",
            f"**{week_label}**",
            f"",
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"",
            f"---",
            f"",
        ]

        # ── 1. Executive Summary ───────────────────────────────
        lines.extend(self._executive_summary(
            revenue, completed_tasks, pending_approvals,
            active_issues, system_health,
        ))

        # ── 2. Revenue & Sales ──────────────────────────────────
        lines.extend(self._revenue_section(
            revenue, odoo_connected, pending_quotes, top_clients,
        ))

        # ── 3. Completed Tasks ──────────────────────────────────
        lines.extend(self._completed_tasks_section(
            completed_tasks, completed_by_source, completed_by_priority,
        ))

        # ── 4. Pending Approvals ────────────────────────────────
        lines.extend(self._pending_approvals_section(pending_approvals))

        # ── 5. Active Issues & Errors ───────────────────────────
        lines.extend(self._issues_section(active_issues))

        # ── 6. System Health ────────────────────────────────────
        lines.extend(self._system_health_section(system_health, needs_action))

        # ── 7. Recommendations ──────────────────────────────────
        lines.extend(self._recommendations(
            revenue, completed_tasks, pending_approvals,
            active_issues, pending_quotes, top_clients, needs_action,
        ))

        # ── Footer ──────────────────────────────────────────────
        lines.extend([
            f"",
            f"---",
            f"",
            f"*Briefing generated automatically by AI Employee Briefing Generator*",
            f"*Next briefing: Sunday { (week_ending + timedelta(days=7)).strftime('%B %d, %Y')}*",
            f"",
        ])

        return "\n".join(lines)

    # ── Section: Executive Summary ─────────────────────────────
    @staticmethod
    def _executive_summary(revenue, completed_tasks, pending_approvals,
                           active_issues, system_health) -> List[str]:
        lines = [
            f"## 1. Executive Summary",
            f"",
        ]

        # Revenue headline
        if revenue.get("available"):
            total_rev = revenue["total_revenue"]
            lines.append(f"- **Revenue this week:** ${total_rev:,.2f} ({revenue.get('currency', 'USD')})")
            lines.append(f"  - {revenue['orders_count']} confirmed orders")
            lines.append(f"  - ${revenue.get('total_invoiced', 0):,.2f} invoiced")
            lines.append(f"  - ${revenue.get('total_payments', 0):,.2f} payments received")
        else:
            lines.append(f"- **Revenue this week:** Data unavailable (Odoo not connected)")

        lines.append(f"- **Tasks completed:** {len(completed_tasks)}")
        lines.append(f"- **Pending your approval:** {len(pending_approvals)}")
        lines.append(f"- **Active issues:** {len(active_issues)}")

        # System status
        sh_status = system_health.get("overall_status", "Unknown")
        status_icon = "🟢" if "OK" in sh_status.upper() else "🟡" if "WARN" in sh_status.upper() else "🔴"
        lines.append(f"- **System status:** {status_icon} {sh_status}")

        lines.append("")
        return lines

    # ── Section: Revenue & Sales ────────────────────────────────
    @staticmethod
    def _revenue_section(revenue, odoo_connected, pending_quotes, top_clients) -> List[str]:
        lines = [
            f"## 2. Revenue & Sales",
            f"",
        ]

        if not odoo_connected:
            lines.append(f"> ⚠️ Odoo ERP is not connected. Revenue data is unavailable.")
            lines.append(f">")
            lines.append(f"> Connect Odoo by setting ODOO_URL, ODOO_USERNAME, and ODOO_PASSWORD in .env")
            lines.append("")
            return lines

        if not revenue.get("available"):
            lines.append(f"No revenue data found for this week.")
            lines.append("")
            return lines

        # Revenue overview
        currency = revenue.get("currency", "USD")
        lines.append(f"### Revenue Overview")
        lines.append(f"")
        lines.append(f"| Metric | Amount |")
        lines.append(f"|--------|--------|")
        lines.append(f"| Confirmed Orders | {revenue['orders_count']} |")
        lines.append(f"| Total Revenue | {currency} {revenue['total_revenue']:,.2f} |")
        lines.append(f"| Invoices Generated | {revenue['invoices_count']} |")
        lines.append(f"| Total Invoiced | {currency} {revenue.get('total_invoiced', 0):,.2f} |")
        lines.append(f"| Payments Received | {revenue['payments_count']} |")
        lines.append(f"| Total Payments | {currency} {revenue.get('total_payments', 0):,.2f} |")
        lines.append(f"")

        # Orders table
        if revenue.get("orders"):
            lines.append(f"### Orders This Week")
            lines.append(f"")
            lines.append(f"| Order | Client | Amount | Date |")
            lines.append(f"|-------|--------|--------|------|")
            for order in revenue["orders"][:10]:  # Top 10
                name = order.get("name", "N/A")
                partner = order.get("partner_id")
                if isinstance(partner, list) and len(partner) == 2:
                    client = partner[1]
                else:
                    client = str(partner)
                amount = order.get("amount_total", 0)
                date = order.get("date_order", "")[:10]
                lines.append(f"| {name} | {client} | {currency} {amount:,.2f} | {date} |")
            lines.append(f"")

        # Top clients
        if top_clients:
            lines.append(f"### Top Clients This Week")
            lines.append(f"")
            lines.append(f"| Client | Revenue |")
            lines.append(f"|--------|---------|")
            for client in top_clients:
                lines.append(f"| {client['name']} | {currency} {client['revenue']:,.2f} |")
            lines.append(f"")

        # Pending quotations
        if pending_quotes:
            total_pending = sum(q.get("amount_total", 0) for q in pending_quotes)
            lines.append(f"### Pending Quotations ({len(pending_quotes)} pending)")
            lines.append(f"")
            lines.append(f"**Total value awaiting confirmation:** {currency} {total_pending:,.2f}")
            lines.append(f"")
            lines.append(f"| Quotation | Client | Amount | Date |")
            lines.append(f"|-----------|--------|--------|------|")
            for quote in pending_quotes[:10]:
                name = quote.get("name", "N/A")
                partner = quote.get("partner_id")
                if isinstance(partner, list) and len(partner) == 2:
                    client = partner[1]
                else:
                    client = str(partner)
                amount = quote.get("amount_total", 0)
                date = quote.get("date_order", "")[:10]
                lines.append(f"| {name} | {client} | {currency} {amount:,.2f} | {date} |")
            lines.append(f"")

        return lines

    # ── Section: Completed Tasks ────────────────────────────────
    @staticmethod
    def _completed_tasks_section(completed_tasks, by_source, by_priority) -> List[str]:
        lines = [
            f"## 3. Completed Tasks",
            f"",
            f"**Total completed this week:** {len(completed_tasks)}",
            f"",
        ]

        # By source
        if by_source:
            lines.append(f"### By Source")
            lines.append(f"")
            lines.append(f"| Source | Count |")
            lines.append(f"|--------|-------|")
            for source, count in sorted(by_source.items(), key=lambda x: x[1], reverse=True):
                lines.append(f"| {source} | {count} |")
            lines.append(f"")

        # By priority
        if by_priority:
            lines.append(f"### By Priority")
            lines.append(f"")
            lines.append(f"| Priority | Count |")
            lines.append(f"|----------|-------|")
            for priority, count in sorted(by_priority.items()):
                lines.append(f"| {priority.capitalize()} | {count} |")
            lines.append(f"")

        # Recent completions
        if completed_tasks:
            lines.append(f"### Recent Completions")
            lines.append(f"")
            lines.append(f"| Task | Source | Priority | Completed |")
            lines.append(f"|------|--------|----------|-----------|")
            for task in completed_tasks[:15]:
                title = task["title"][:60]
                lines.append(
                    f"| {title} | {task['source'][:30]} | {task['priority']} | {task['completed']} |"
                )
            if len(completed_tasks) > 15:
                lines.append(f"| ... | | | (+{len(completed_tasks) - 15} more) |")
            lines.append(f"")

        return lines

    # ── Section: Pending Approvals ──────────────────────────────
    @staticmethod
    def _pending_approvals_section(pending_approvals) -> List[str]:
        lines = [
            f"## 4. Pending Approvals",
            f"",
            f"**Items awaiting your review:** {len(pending_approvals)}",
            f"",
        ]

        if not pending_approvals:
            lines.append(f"All clear! No items pending approval.")
            lines.append("")
            return lines

        by_type: Dict[str, int] = {}
        for item in pending_approvals:
            zone = item["zone_type"]
            by_type[zone] = by_type.get(zone, 0) + 1

        lines.append(f"### By Category")
        lines.append(f"")
        lines.append(f"| Category | Count |")
        lines.append(f"|----------|-------|")
        for zone, count in by_type.items():
            lines.append(f"| {zone.capitalize()} | {count} |")
        lines.append(f"")

        lines.append(f"### Items")
        lines.append(f"")
        lines.append(f"| File | Type | Created |")
        lines.append(f"|------|------|---------|")
        for item in pending_approvals[:20]:
            lines.append(
                f"| {item['filename'][:50]} | {item['type']} | {item['created'][:10]} |"
            )
        if len(pending_approvals) > 20:
            lines.append(f"| ... | | (+{len(pending_approvals) - 20} more) |")
        lines.append(f"")

        return lines

    # ── Section: Active Issues ──────────────────────────────────
    @staticmethod
    def _issues_section(issues) -> List[str]:
        lines = [
            f"## 5. Active Issues & Errors",
            f"",
            f"**Total unique issues:** {len(issues)}",
            f"",
        ]

        if not issues:
            lines.append(f"No active issues detected. All systems operational.")
            lines.append("")
            return lines

        # Categorize severity
        critical = [i for i in issues if "CRITICAL" in i["message"].upper()]
        errors = [i for i in issues if "ERROR" in i["message"].upper() and "CRITICAL" not in i["message"].upper()]
        warnings = [i for i in issues if "WARNING" in i["message"].upper() or "FAILED" in i["message"].upper()]

        if critical:
            lines.append(f"### 🚨 Critical ({len(critical)})")
            lines.append(f"")
            for issue in critical[:5]:
                lines.append(f"- **{issue['source']}** ({issue['timestamp']}): `{issue['message'][:150]}`")
            lines.append(f"")

        if errors:
            lines.append(f"### 🔴 Errors ({len(errors)})")
            lines.append(f"")
            for issue in errors[:5]:
                lines.append(f"- **{issue['source']}** ({issue['timestamp']}): `{issue['message'][:150]}`")
            lines.append(f"")

        if warnings:
            lines.append(f"### 🟡 Warnings ({len(warnings)})")
            lines.append(f"")
            for issue in warnings[:5]:
                lines.append(f"- **{issue['source']}** ({issue['timestamp']}): `{issue['message'][:150]}`")
            lines.append(f"")

        return lines

    # ── Section: System Health ──────────────────────────────────
    @staticmethod
    def _system_health_section(system_health, needs_action) -> List[str]:
        lines = [
            f"## 6. System Health",
            f"",
        ]

        if system_health.get("available"):
            lines.append(f"**Overall Status:** {system_health.get('overall_status', 'Unknown')}")
        else:
            lines.append(f"**Overall Status:** Health monitoring not configured")
            lines.append(f"")
            lines.append(f"> Install the health watchdog: see DEPLOYMENT.md for setup instructions.")

        lines.append(f"")
        lines.append(f"### Task Backlog")
        lines.append(f"")
        lines.append(f"| Zone | Count |")
        lines.append(f"|------|-------|")
        lines.append(f"| Needs Action (Email) | {needs_action.get('email', 0)} |")
        lines.append(f"| Needs Action (Social) | {needs_action.get('social', 0)} |")
        lines.append(f"| **Total Backlog** | **{needs_action.get('total', 0)}** |")
        lines.append(f"")

        return lines

    # ── Section: Recommendations ────────────────────────────────
    @staticmethod
    def _recommendations(revenue, completed_tasks, pending_approvals,
                         active_issues, pending_quotes, top_clients,
                         needs_action) -> List[str]:
        lines = [
            f"## 7. Recommendations",
            f"",
        ]

        recommendations = []

        # Revenue-based
        if revenue.get("available"):
            if revenue["total_revenue"] == 0:
                recommendations.append(
                    "⚠️ **No revenue recorded this week.** Verify Odoo connection and sales pipeline."
                )
            elif revenue.get("orders_count", 0) == 0:
                recommendations.append(
                    "📊 Revenue shows ${:,.2f} but 0 confirmed orders. Check data source.".format(
                        revenue["total_revenue"]
                    )
                )

        # Pending quotation alerts
        if pending_quotes:
            total_pending = sum(q.get("amount_total", 0) for q in pending_quotes)
            if total_pending > 0:
                recommendations.append(
                    f"💰 **{len(pending_quotes)} quotations pending** (total value: ${total_pending:,.2f}). "
                    f"Review and confirm to convert to revenue."
                )

        # Pending approvals backlog
        if len(pending_approvals) > 5:
            recommendations.append(
                f"📋 **{len(pending_approvals)} items pending approval.** "
                f"Review Pending_Approval/ folder to clear the queue."
            )

        # Task backlog
        if needs_action.get("total", 0) > 20:
            recommendations.append(
                f"📥 **Task backlog of {needs_action['total']} items.** "
                f"Consider prioritizing Needs_Action/ review."
            )

        # Issues
        critical_count = sum(
            1 for i in active_issues if "CRITICAL" in i.get("message", "").upper()
        )
        if critical_count > 0:
            recommendations.append(
                f"🚨 **{critical_count} critical issue(s) detected.** "
                f"Review Active Issues section immediately."
            )
        elif len(active_issues) > 10:
            recommendations.append(
                f"⚠️ **{len(active_issues)} log issues detected.** "
                f"Schedule a maintenance review."
            )

        # Completed tasks trend
        if len(completed_tasks) == 0:
            recommendations.append(
                "📭 **No tasks completed this week.** Verify watchers are running and detecting items."
            )

        if not recommendations:
            recommendations.append("✅ All systems operating normally. No immediate actions required.")

        for rec in recommendations:
            lines.append(f"- {rec}")
            lines.append(f"")

        return lines


# ──────────────────────────────────────────────────────────────
# CLI Entry Point
# ──────────────────────────────────────────────────────────────
def main():
    """CLI for CEO Briefing Generator."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python ceo_briefing.py generate           # Generate this week's briefing")
        print("  python ceo_briefing.py preview            # Print briefing to stdout")
        print("  python ceo_briefing.py --date YYYY-MM-DD  # Generate for specific week ending")
        print("  python ceo_briefing.py --file <path>      # Generate from specific vault path")
        sys.exit(1)

    command = sys.argv[1].lower()
    vault_path = VAULT_PATH
    date_override = None

    # Parse arguments
    i = 2
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--date" and i + 1 < len(sys.argv):
            i += 1
            try:
                date_override = datetime.strptime(sys.argv[i], "%Y-%m-%d")
                # Make it Sunday end-of-day
                date_override = date_override.replace(hour=23, minute=59, second=59)
            except ValueError:
                print(f"Invalid date format: {sys.argv[i]}. Use YYYY-MM-DD")
                sys.exit(1)
        elif arg == "--vault" and i + 1 < len(sys.argv):
            i += 1
            vault_path = sys.argv[i]
        i += 1

    generator = CEOBriefingGenerator(vault_path=vault_path)

    if command == "generate":
        filepath = generator.generate(week_ending=date_override)
        print(f"\n✅ CEO Briefing generated: {filepath}")

    elif command == "preview":
        # Generate without saving
        briefing = generator.generate(week_ending=date_override)
        with open(briefing, "r", encoding="utf-8") as f:
            content = f.read()
        print(content)
        # Clean up the temp file
        try:
            os.remove(briefing)
        except OSError:
            pass

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
