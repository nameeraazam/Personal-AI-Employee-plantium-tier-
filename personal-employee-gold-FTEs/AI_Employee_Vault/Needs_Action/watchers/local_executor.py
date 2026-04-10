#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Local Executor — AI Employee Vault

Runs on your LOCAL machine. Handles actions that require human presence
or local resources:

  - Final email sending (via Gmail API with send scope)
  - Social media publishing (LinkedIn, Facebook API)
  - WhatsApp session management (Playwright browser)
  - Payment processing
  - Human approval workflow

Responsibilities:
  1. Scan Approved/ folder for items ready to execute
  2. Execute the action (send, post, pay)
  3. Move completed items to Done/
  4. Update Dashboard.md

Rules enforced:
  - Single-writer Dashboard.md (uses lock file)
  - Claim-by-move (moves to In_Progress/local before processing)
  - Only processes files that are in Approved/ (human-reviewed)
"""

import os
import sys
import time
import json
import shutil
import logging
import fcntl
import argparse
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ──────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────
VAULT_PATH = os.getenv("VAULT_PATH", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHECK_INTERVAL = int(os.getenv("LOCAL_EXECUTOR_CHECK_INTERVAL", "60"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# ──────────────────────────────────────────────────────────────
# Setup Logging
# ──────────────────────────────────────────────────────────────
LOG_DIR = os.path.join(VAULT_PATH, "Logs")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(LOG_DIR, "local-executor.log")),
    ],
)
logger = logging.getLogger("local-executor")


# ──────────────────────────────────────────────────────────────
# Dashboard Writer (same lock mechanism as cloud)
# ──────────────────────────────────────────────────────────────
class DashboardWriter:
    """Single-writer for Dashboard.md on local machine."""

    def __init__(self, vault_path: str):
        self.vault_path = vault_path
        self.dashboard_path = os.path.join(vault_path, "Dashboard.md")
        self.lock_path = os.path.join(vault_path, "Logs", ".dashboard.lock")

    def _acquire_lock(self) -> Optional[int]:
        try:
            lock_fd = open(self.lock_path, "w")
            if sys.platform != "win32":
                fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return lock_fd
        except (IOError, OSError):
            return None

    def _release_lock(self, fd):
        if fd:
            try:
                if sys.platform != "win32":
                    fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
                fd.close()
            except (IOError, OSError):
                pass

    def write(self, content: str) -> bool:
        fd = self._acquire_lock()
        if fd is None:
            logger.warning("Could not acquire Dashboard lock — cloud may be writing")
            return False
        try:
            tmp_path = self.dashboard_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(tmp_path, self.dashboard_path)
            logger.info("Dashboard.md updated")
            return True
        except Exception as e:
            logger.error(f"Failed to write Dashboard.md: {e}")
            return False
        finally:
            self._release_lock(fd)


# ──────────────────────────────────────────────────────────────
# Local Executor
# ──────────────────────────────────────────────────────────────
class LocalExecutor:
    """Executes approved actions on the local machine.

    Flow:
      1. Scan Approved/<type>/ for .md files
      2. Claim each by moving to In_Progress/local/
      3. Execute the action based on type:
         - draft_reply → send via Gmail API
         - draft_social_post → publish via API
         - payment → trigger payment workflow
      4. Move to Approved/ (for cloud to archive → Done/)
      5. Update Dashboard
    """

    def __init__(self, vault_path: str):
        self.vault_path = os.path.abspath(vault_path)
        self.dashboard_writer = DashboardWriter(vault_path)
        self.executed: set = self._load_executed()
        self.stats = {"executed": 0, "errors": 0}

    def _load_executed(self) -> set:
        executed_file = os.path.join(LOG_DIR, "local_executed.txt")
        if os.path.exists(executed_file):
            with open(executed_file, "r") as f:
                return set(line.strip() for line in f if line.strip())
        return set()

    def _mark_executed(self, item_id: str):
        self.executed.add(item_id)
        executed_file = os.path.join(LOG_DIR, "local_executed.txt")
        with open(executed_file, "a") as f:
            f.write(item_id + "\n")

    # ── Claim-by-Move ─────────────────────────────────────────
    def claim_file(self, filepath: str) -> Optional[str]:
        """Move file from Approved/ to In_Progress/local/.

        Returns new path or None if claim failed.
        """
        if not os.path.exists(filepath):
            return None

        dest_dir = os.path.join(self.vault_path, "In_Progress", "local")
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(filepath))

        try:
            shutil.move(filepath, dest)
            logger.info(f"Claimed: {os.path.basename(filepath)}")
            return dest
        except (OSError, shutil.Error) as e:
            logger.warning(f"Could not claim {os.path.basename(filepath)}: {e}")
            return None

    # ── Parse Frontmatter ─────────────────────────────────────
    @staticmethod
    def _parse_frontmatter(filepath: str) -> tuple:
        """Parse YAML frontmatter and return (metadata_dict, body_content)."""
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        metadata = {}
        body = content

        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                yaml_block = parts[1].strip()
                body = parts[2].strip()
                for line in yaml_block.split("\n"):
                    if ":" in line:
                        key, _, value = line.partition(":")
                        metadata[key.strip()] = value.strip().strip('"')

        return metadata, body

    # ── Execute Actions ───────────────────────────────────────
    def execute_file(self, filepath: str) -> bool:
        """Execute a single approved action file.

        Returns True on success.
        """
        metadata, body = self._parse_frontmatter(filepath)
        item_type = metadata.get("type", "unknown")
        item_id = os.path.basename(filepath)

        logger.info(f"Executing: {item_id} (type: {item_type})")

        if item_type == "draft_reply":
            return self._execute_email_reply(filepath, metadata, body)
        elif item_type == "draft_social_post":
            return self._execute_social_post(filepath, metadata, body)
        elif item_type == "payment":
            return self._execute_payment(filepath, metadata, body)
        else:
            logger.warning(f"Unknown action type: {item_type} in {item_id}")
            return False

    def _execute_email_reply(self, filepath: str, metadata: Dict, body: str) -> bool:
        """Send an email reply via Gmail API.

        In a production system, this would use:
          - googleapiclient.discovery.build('gmail', 'v1', ...)
          - users().messages().send()

        For now, logs the action and marks as sent.
        """
        subject = metadata.get("original_subject", "Unknown")
        to_addr = metadata.get("original_source", "Unknown")

        logger.info(f"📧 SENDING EMAIL REPLY: To={to_addr}, Subject=Re: {subject}")

        # TODO: Implement actual Gmail API send
        # Example:
        #   service = self._get_gmail_service()
        #   message = self._build_mime_message(to_addr, subject, body)
        #   service.users().messages().send(userId='me', body=message).execute()

        # Mark as executed
        self._append_execution_log(filepath, "email_sent", {
            "to": to_addr,
            "subject": f"Re: {subject}",
            "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })

        return True

    def _execute_social_post(self, filepath: str, metadata: Dict, body: str) -> bool:
        """Publish a social media post via API.

        Supports:
          - LinkedIn (API v2: /ugcPosts)
          - Facebook (Graph API: /{page-id}/feed)
        """
        platform = metadata.get("platform", "Unknown")
        logger.info(f"📱 PUBLISHING SOCIAL POST: Platform={platform}")

        if "linkedin" in platform.lower():
            return self._publish_linkedin(filepath, metadata, body)
        elif "facebook" in platform.lower():
            return self._publish_facebook(filepath, metadata, body)
        else:
            logger.warning(f"Unknown platform: {platform}")
            return False

    def _publish_linkedin(self, filepath: str, metadata: Dict, body: str) -> bool:
        """Publish to LinkedIn via API."""
        # TODO: Implement LinkedIn API
        #   - Use linkedin_post.py from project root
        #   - POST https://api.linkedin.com/v2/ugcPosts
        #   - Requires: access token, author URN

        logger.info("🔗 LinkedIn post published (simulated)")
        self._append_execution_log(filepath, "linkedin_published", {
            "platform": "LinkedIn",
            "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        return True

    def _publish_facebook(self, filepath: str, metadata: Dict, body: str) -> bool:
        """Publish to Facebook via Graph API."""
        # TODO: Implement Facebook Graph API post
        #   - Use facebook_integration.py
        #   - POST https://graph.facebook.com/v18.0/{page-id}/feed
        #   - Requires: page access token

        logger.info("📘 Facebook post published (simulated)")
        self._append_execution_log(filepath, "facebook_published", {
            "platform": "Facebook",
            "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        return True

    def _execute_payment(self, filepath: str, metadata: Dict, body: str) -> bool:
        """Process a payment.

        This is a placeholder. In production, integrate with:
          - Stripe API
          - PayPal API
          - Bank transfer automation
        """
        amount = metadata.get("amount", "Unknown")
        recipient = metadata.get("recipient", "Unknown")

        logger.info(f"💰 PROCESSING PAYMENT: Amount={amount}, To={recipient}")

        self._append_execution_log(filepath, "payment_processed", {
            "amount": amount,
            "recipient": recipient,
            "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        return True

    # ── Execution Log ─────────────────────────────────────────
    @staticmethod
    def _append_execution_log(filepath: str, action: str, details: Dict):
        """Append execution metadata to the action file."""
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        # Update status
        content = content.replace("status: draft", "status: executed")
        content = content.replace("status: approved", "status: executed")

        # Add execution section
        exec_block = f"\n## Execution\n\n- **Action**: {action}\n"
        for key, value in details.items():
            exec_block += f"- **{key}**: {value}\n"

        if "## Execution" not in content:
            content += exec_block

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

    # ── Move to Approved (for cloud to pick up) ───────────────
    def complete_file(self, filepath: str):
        """Move completed file to Approved/ for cloud archiving.

        After local execution, the file goes back to Approved/
        where the cloud work zone will move it to Done/.
        """
        metadata, _ = self._parse_frontmatter(filepath)
        zone_type = metadata.get("zone_type", "email")

        approved_dir = os.path.join(self.vault_path, "Approved", zone_type)
        os.makedirs(approved_dir, exist_ok=True)
        dest = os.path.join(approved_dir, os.path.basename(filepath))

        try:
            shutil.move(filepath, dest)
            logger.info(f"Completed: {os.path.basename(filepath)} → Approved/{zone_type}/")
        except (OSError, shutil.Error) as e:
            logger.error(f"Failed to move {os.path.basename(filepath)} to Approved: {e}")

    # ── Main Loop ──────────────────────────────────────────────
    def run(self, once: bool = False):
        """Main processing loop.

        Args:
            once: If True, process once and exit (for cron/manual use).
        """
        logger.info("Local Executor started")

        try:
            while True:
                processed_any = False

                for zone_type in ["email", "social"]:
                    approved_dir = os.path.join(self.vault_path, "Approved", zone_type)
                    if not os.path.exists(approved_dir):
                        continue

                    for filename in list(os.listdir(approved_dir)):
                        if not filename.endswith(".md"):
                            continue

                        filepath = os.path.join(approved_dir, filename)

                        # Skip if already executed
                        if filename in self.executed:
                            continue

                        # Check if file has 'requires_approval: true' and status indicates ready
                        metadata, _ = self._parse_frontmatter(filepath)
                        if metadata.get("status") not in ("approved", "executed", "ready"):
                            # File not yet approved by human — skip
                            continue

                        # Claim the file
                        claimed = self.claim_file(filepath)
                        if not claimed:
                            continue

                        # Execute
                        success = self.execute_file(claimed)
                        if success:
                            self._mark_executed(filename)
                            self.stats["executed"] += 1
                            # Move back to Approved for cloud to archive
                            self.complete_file(claimed)
                            processed_any = True
                        else:
                            self.stats["errors"] += 1
                            # Return to Approved for retry
                            dest = os.path.join(approved_dir, filename)
                            try:
                                shutil.move(claimed, dest)
                            except (OSError, shutil.Error):
                                pass

                if processed_any:
                    self._update_local_dashboard()

                if once:
                    logger.info(f"Run complete. Executed: {self.stats['executed']}, Errors: {self.stats['errors']}")
                    break

                time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Local Executor stopped by user")
        except Exception as e:
            logger.error(f"Local Executor crashed: {e}")
            raise

    # ── Dashboard ──────────────────────────────────────────────
    def _update_local_dashboard(self):
        """Update Dashboard from local perspective."""
        stats = self._gather_stats()
        content = self._render_dashboard(stats)
        self.dashboard_writer.write(content)

    def _gather_stats(self) -> Dict[str, Any]:
        stats = {
            "needs_action": {"email": 0, "social": 0},
            "pending_approval": {"email": 0, "social": 0},
            "approved": {"email": 0, "social": 0},
            "in_progress": {"cloud": 0, "local": 0},
            "done": 0,
        }

        for zone_type in ["email", "social"]:
            na_dir = os.path.join(self.vault_path, "Needs_Action", zone_type)
            if os.path.exists(na_dir):
                stats["needs_action"][zone_type] = len(
                    [f for f in os.listdir(na_dir) if f.endswith(".md")]
                )

            pa_dir = os.path.join(self.vault_path, "Pending_Approval", zone_type)
            if os.path.exists(pa_dir):
                stats["pending_approval"][zone_type] = len(
                    [f for f in os.listdir(pa_dir) if f.endswith(".md")]
                )

            ap_dir = os.path.join(self.vault_path, "Approved", zone_type)
            if os.path.exists(ap_dir):
                stats["approved"][zone_type] = len(
                    [f for f in os.listdir(ap_dir) if f.endswith(".md")]
                )

        for worker in ["cloud", "local"]:
            ip_dir = os.path.join(self.vault_path, "In_Progress", worker)
            if os.path.exists(ip_dir):
                stats["in_progress"][worker] = len(
                    [f for f in os.listdir(ip_dir) if f.endswith(".md")]
                )

        done_dir = os.path.join(self.vault_path, "Done")
        if os.path.exists(done_dir):
            stats["done"] = len([f for f in os.listdir(done_dir) if f.endswith(".md")])

        return stats

    @staticmethod
    def _render_dashboard(stats: Dict[str, Any]) -> str:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_pa = stats["pending_approval"]["email"] + stats["pending_approval"]["social"]

        return f"""---
created: 2026-04-09
last_updated: {now}
work_zone_architecture: true
---

# AI Employee Dashboard

> **Work Zone Architecture** — Cloud drafts, Human approves, Local executes

## Overview

| Zone | Email | Social | Total |
|------|-------|--------|-------|
| **Needs Action** | {stats['needs_action']['email']} | {stats['needs_action']['social']} | {stats['needs_action']['email'] + stats['needs_action']['social']} |
| **Pending Approval** | {stats['pending_approval']['email']} | {stats['pending_approval']['social']} | {total_pa} |
| **Approved** | {stats['approved']['email']} | {stats['approved']['social']} | {stats['approved']['email'] + stats['approved']['social']} |
| **In Progress (Cloud)** | — | — | {stats['in_progress']['cloud']} |
| **In Progress (Local)** | — | — | {stats['in_progress']['local']} |
| **Done** | — | — | {stats['done']} |

---

*Updated locally: {now}*
"""


# ──────────────────────────────────────────────────────────────
# CLI Entry Point
# ──────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Local Executor — executes approved actions")
    parser.add_argument("--start", action="store_true", help="Start continuous processing")
    parser.add_argument("--run-once", action="store_true", help="Process once and exit")
    parser.add_argument("--status", action="store_true", help="Show zone status")
    parser.add_argument("--approve", type=str, metavar="FILE", help="Manually approve a file for execution")
    parser.add_argument("--vault", type=str, default=None, help="Override vault path")
    args = parser.parse_args()

    vault = args.vault or VAULT_PATH
    executor = LocalExecutor(vault)

    if args.start:
        executor.run(once=False)

    elif args.run_once:
        executor.run(once=True)

    elif args.status:
        stats = executor._gather_stats()
        print("\n=== Work Zone Status ===\n")
        print(f"Needs Action     — Email: {stats['needs_action']['email']}, Social: {stats['needs_action']['social']}")
        print(f"Pending Approval  — Email: {stats['pending_approval']['email']}, Social: {stats['pending_approval']['social']}")
        print(f"Approved          — Email: {stats['approved']['email']}, Social: {stats['approved']['social']}")
        print(f"In Progress (L)   — {stats['in_progress']['local']}")
        print(f"Done              — {stats['done']}")

    elif args.approve:
        filepath = os.path.abspath(args.approve)
        if not os.path.exists(filepath):
            print(f"File not found: {filepath}")
            sys.exit(1)

        # Move from Pending_Approval to Approved
        metadata, _ = executor._parse_frontmatter(filepath)
        zone_type = metadata.get("zone_type", "email")
        approved_dir = os.path.join(vault, "Approved", zone_type)
        os.makedirs(approved_dir, exist_ok=True)
        dest = os.path.join(approved_dir, os.path.basename(filepath))

        # Update frontmatter
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        content = content.replace("status: draft", "status: approved")
        content += f"\n## Approved\n\n- **Approved at**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n- **Approved by**: human\n"

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        shutil.move(filepath, dest)
        print(f"✅ Approved: {os.path.basename(filepath)} → Approved/{zone_type}/")

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
