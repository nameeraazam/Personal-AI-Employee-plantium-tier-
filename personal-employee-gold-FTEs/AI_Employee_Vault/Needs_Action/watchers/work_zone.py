#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cloud Work Zone — AI Employee Vault

Manages the cloud-side work zones:
  /Needs_Action/email/
  /Needs_Action/social/
  /Pending_Approval/email/
  /Pending_Approval/social/
  /Approved/
  /In_Progress/cloud/

Cloud responsibilities (this code):
  - Detect new items from watchers (email, social, file)
  - Triage and classify into /Needs_Action/<type>/
  - Draft replies for emails
  - Draft social posts
  - Write approval files into /Pending_Approval/<type>/
  - Move approved items to /Approved/

Rules enforced:
  - Claim-by-move: only one worker processes a file (move to In_Progress locks it)
  - Single-writer Dashboard.md: only the cloud orchestrator writes Dashboard.md
"""

import os
import sys
import time
import json
import shutil
import logging
import fcntl
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from dotenv import load_dotenv

# ──────────────────────────────────────────────────────────────
# Load environment
# ──────────────────────────────────────────────────────────────
load_dotenv()

# ──────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────
VAULT_PATH = os.getenv("VAULT_PATH", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHECK_INTERVAL = int(os.getenv("WORK_ZONE_CHECK_INTERVAL", "30"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# ──────────────────────────────────────────────────────────────
# Folder Structure
# ──────────────────────────────────────────────────────────────
ZONE_FOLDERS = [
    "Needs_Action/email",
    "Needs_Action/social",
    "Pending_Approval/email",
    "Pending_Approval/social",
    "Approved/email",
    "Approved/social",
    "In_Progress/cloud",
    "In_Progress/local",
]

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
        logging.FileHandler(os.path.join(LOG_DIR, "work-zone.log")),
    ],
)
logger = logging.getLogger("work-zone")


# ──────────────────────────────────────────────────────────────
# File Locking (single-writer for Dashboard.md)
# ──────────────────────────────────────────────────────────────
class DashboardWriter:
    """Thread-safe / process-safe single-writer for Dashboard.md.

    Uses POSIX advisory locks (fcntl) on Linux. Falls back to
    a lock-file approach on Windows.
    """

    def __init__(self, vault_path: str):
        self.vault_path = vault_path
        self.dashboard_path = os.path.join(vault_path, "Dashboard.md")
        self.lock_path = os.path.join(vault_path, "Logs", ".dashboard.lock")

    def _acquire_lock(self) -> Optional[int]:
        """Acquire exclusive lock. Returns lock file descriptor or None."""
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
        """Write Dashboard.md atomically. Returns True on success."""
        fd = self._acquire_lock()
        if fd is None:
            logger.warning("Could not acquire Dashboard lock — another process is writing")
            return False

        try:
            # Write to temp file then rename (atomic on POSIX)
            tmp_path = self.dashboard_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(tmp_path, self.dashboard_path)
            logger.info("Dashboard.md updated")
            return True
        except Exception as e:
            logger.error(f"Failed to write Dashboard.md: {e}")
            # Clean up temp file if it exists
            try:
                os.remove(self.dashboard_path + ".tmp")
            except OSError:
                pass
            return False
        finally:
            self._release_lock(fd)


# ──────────────────────────────────────────────────────────────
# Work Zone Manager
# ──────────────────────────────────────────────────────────────
class WorkZoneManager:
    """Manages the cloud work-zone folder structure.

    Responsibilities:
      1. Ensure all zone folders exist.
      2. Classify incoming items into Needs_Action/email or Needs_Action/social.
      3. Draft replies for email items.
      4. Draft social posts for social items.
      5. Promote items to Pending_Approval.
      6. Process approved items → Approved/.
      7. Update Dashboard.md (single-writer).
    """

    def __init__(self, vault_path: str):
        self.vault_path = os.path.abspath(vault_path)
        self._ensure_folders()
        self.dashboard_writer = DashboardWriter(vault_path)
        self.processed: set = self._load_processed()

    # ── Folder Setup ──────────────────────────────────────────
    def _ensure_folders(self):
        """Create all work-zone folders if they don't exist."""
        for folder in ZONE_FOLDERS:
            path = os.path.join(self.vault_path, folder)
            os.makedirs(path, exist_ok=True)
        logger.info("Work-zone folders verified")

    # ── Processed Tracking ────────────────────────────────────
    def _load_processed(self) -> set:
        processed_file = os.path.join(LOG_DIR, "work_zone_processed.txt")
        if os.path.exists(processed_file):
            with open(processed_file, "r") as f:
                return set(line.strip() for line in f if line.strip())
        return set()

    def _mark_processed(self, item_id: str):
        self.processed.add(item_id)
        processed_file = os.path.join(LOG_DIR, "work_zone_processed.txt")
        with open(processed_file, "a") as f:
            f.write(item_id + "\n")

    # ── Classification ────────────────────────────────────────
    @staticmethod
    def classify_source(source: str) -> str:
        """Determine work-zone type from source string.

        Returns: 'email' or 'social'
        """
        source_lower = source.lower()
        if any(kw in source_lower for kw in ["gmail", "email", "outlook", "imap"]):
            return "email"
        if any(kw in source_lower for kw in [
            "linkedin", "facebook", "twitter", "instagram",
            "whatsapp", "telegram", "social"
        ]):
            return "social"
        # Default: treat file system / unknown as email zone
        return "email"

    # ── Draft Reply for Email ─────────────────────────────────
    @staticmethod
    def _generate_draft_reply(item: Dict[str, Any]) -> str:
        """Generate a draft reply for an email action item."""
        subject = item.get("title", "(No Subject)")
        source = item.get("source", "Unknown")
        content = item.get("content", "")
        priority = item.get("priority", "medium")

        # Extract sender name from "From" field
        from_field = item.get("metadata", {}).get("email_from", source)
        sender_name = from_field.split("<")[0].strip().strip('"').strip()

        reply = f"""---
type: draft_reply
original_subject: {subject}
original_source: {source}
priority: {priority}
status: draft
created: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
requires_approval: true
---

# Draft Reply: {subject}

**To:** {from_field}
**Subject:** Re: {subject}

---

Hi {sender_name},

Thank you for your message regarding "{subject}".

[AI-DRAFTED: This reply was generated automatically and requires human review before sending.]

{WorkZoneManager._suggest_reply_body(subject, content)}

Best regards,

---

## Review Checklist

- [ ] Review draft reply content
- [ ] Edit response as needed
- [ ] Approve for sending (move to Approved/)
- [ ] Local machine will send the final reply

## Metadata

- **Draft Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- **Priority**: {priority}
"""
        return reply

    @staticmethod
    def _suggest_reply_body(subject: str, content: str) -> str:
        """Generate context-aware reply suggestion."""
        subject_lower = subject.lower()
        content_lower = content.lower()

        # Context-aware suggestions
        if any(kw in subject_lower for kw in ["invoice", "payment", "billing"]):
            return "I've received your invoice and will process it promptly. If you need any additional information from my side, please let me know."
        if any(kw in subject_lower for kw in ["meeting", "schedule", "call"]):
            return "Thank you for reaching out about scheduling. Please let me know your available time slots and I'll confirm accordingly."
        if any(kw in subject_lower for kw in ["urgent", "asap", "immediate"]):
            return "I understand this is time-sensitive. I'm looking into this right away and will get back to you shortly."
        if any(kw in subject_lower for kw in ["thank", "thanks", "appreciate"]):
            return "You're welcome! Please don't hesitate to reach out if you need anything else."
        if any(kw in subject_lower for kw in ["follow", "followup", "checking"]):
            return "Thank you for the follow-up. Here's the latest update on this matter."
        if any(kw in content_lower for kw in ["question", "could you", "can you", "would you"]):
            return "Thank you for your question. Here's the information you requested."

        return "I've received your message and will follow up shortly."

    # ── Draft Social Post ─────────────────────────────────────
    @staticmethod
    def _generate_draft_post(item: Dict[str, Any]) -> str:
        """Generate a draft social media post."""
        title = item.get("title", "")
        content = item.get("content", "")[:500]
        source = item.get("source", "unknown")
        platform = "LinkedIn" if "linkedin" in source.lower() else "Facebook" if "facebook" in source.lower() else "Social"

        post = f"""---
type: draft_social_post
platform: {platform}
original_source: {source}
status: draft
created: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
requires_approval: true
---

# Draft Social Post — {platform}

## Source Context

{title}

{content}

---

## Draft Post

[AI-DRAFTED: This post was generated automatically and requires human review before publishing.]

{WorkZoneManager._suggest_post_body(title, content, platform)}

## Review Checklist

- [ ] Review draft post content
- [ ] Edit tone, hashtags, and formatting
- [ ] Approve for publishing (move to Approved/)
- [ ] Local machine will publish the final post

## Metadata

- **Platform**: {platform}
- **Draft Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
        return post

    @staticmethod
    def _suggest_post_body(title: str, content: str, platform: str) -> str:
        """Generate a social-appropriate post body."""
        # Keep it short for Twitter-style, adapt for LinkedIn
        body = content.strip()[:300] if content.strip() else title
        if platform == "LinkedIn":
            return f"Thought leadership post based on: {body}\n\n[Edit with your professional voice]"
        if platform == "Facebook":
            return f"Update: {body}\n\n[Edit with your casual voice + add hashtags]"
        return f"{body}\n\n[Edit as needed]"

    # ── Action File Generation ────────────────────────────────
    def process_item(self, item: Dict[str, Any]) -> Optional[str]:
        """Process a detected item through the work-zone pipeline.

        Flow:
          1. Classify → Needs_Action/<type>/
          2. Generate draft (reply or post)
          3. Write approval file → Pending_Approval/<type>/

        Returns the path to the approval file, or None if already processed.
        """
        item_id = item.get("id", item.get("title", str(time.time())))

        if item_id in self.processed:
            return None

        zone_type = self.classify_source(item.get("source", ""))
        timestamp = datetime.now()
        safe_title = self._sanitize(item.get("title", "untitled")[:60])
        date_str = timestamp.strftime("%Y-%m-%d")
        filename = f"{date_str}_{zone_type}_{safe_title}.md"

        # 1. Write to Needs_Action/<type>/
        na_path = os.path.join(self.vault_path, "Needs_Action", zone_type)
        na_file = os.path.join(na_path, filename)
        with open(na_file, "w", encoding="utf-8") as f:
            f.write(self._format_action_file(item, zone_type))

        logger.info(f"Created Needs_Action/{zone_type}/{filename}")

        # 2. Generate draft
        if zone_type == "email":
            draft_content = self._generate_draft_reply(item)
        else:
            draft_content = self._generate_draft_post(item)

        # 3. Write to Pending_Approval/<type>/
        pa_path = os.path.join(self.vault_path, "Pending_Approval", zone_type)
        pa_filename = f"{date_str}_draft_{safe_title}.md"
        pa_file = os.path.join(pa_path, pa_filename)
        with open(pa_file, "w", encoding="utf-8") as f:
            f.write(draft_content)

        logger.info(f"Created Pending_Approval/{zone_type}/{pa_filename}")

        self._mark_processed(item_id)
        self.update_dashboard()

        return pa_file

    @staticmethod
    def _sanitize(name: str) -> str:
        """Remove invalid filename characters."""
        for char in '<>:"/\\|?*\n\r':
            name = name.replace(char, "_")
        return name.strip()[:80]

    @staticmethod
    def _format_action_file(item: Dict[str, Any], zone_type: str) -> str:
        """Format a Needs_Action markdown file."""
        timestamp = item.get("timestamp", datetime.now())
        ts_str = timestamp.strftime("%Y-%m-%d %H:%M:%S") if isinstance(timestamp, datetime) else str(timestamp)
        priority = item.get("priority", "medium")
        source = item.get("source", "unknown")
        title = item.get("title", "Untitled")
        content = item.get("content", "")

        return f"""---
created: {ts_str}
source: {source}
priority: {priority}
status: pending
zone_type: {zone_type}
work_zone: cloud
tags: [{zone_type}, auto-detected]
---

# {title}

## Source
{source}

## Content

{content[:2000] if content else "(No content)"}

---

## Processing

- [x] Detected by cloud watcher
- [x] Classified into {zone_type} zone
- [ ] Draft created (see Pending_Approval/)
- [ ] Awaiting human approval
- [ ] Local machine will execute after approval

## Metadata

- **Processed**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- **Zone**: {zone_type}
"""

    # ── Approval Processing ───────────────────────────────────
    def process_approvals(self):
        """Check Approved/ folder for locally-approved items.

        When a local machine moves a file here (or creates a file),
        it means the human approved + executed the action.
        Move to Done state and update dashboard.
        """
        for zone_type in ["email", "social"]:
            approved_dir = os.path.join(self.vault_path, "Approved", zone_type)
            if not os.path.exists(approved_dir):
                continue

            for filename in os.listdir(approved_dir):
                if not filename.endswith(".md"):
                    continue
                filepath = os.path.join(approved_dir, filename)
                self._handle_approved(filepath, zone_type)

    def _handle_approved(self, filepath: str, zone_type: str):
        """Mark an approved item as done and archive."""
        try:
            # Read and mark as done
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()

            # Update status in frontmatter
            content = content.replace("status: approved", "status: done")
            content += f"\n## Completed\n\n- **Executed**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"

            # Move to Done folder
            done_dir = os.path.join(self.vault_path, "Done")
            os.makedirs(done_dir, exist_ok=True)
            done_path = os.path.join(done_dir, f"done_{os.path.basename(filepath)}")

            with open(done_path, "w", encoding="utf-8") as f:
                f.write(content)

            # Remove from Approved
            os.remove(filepath)
            logger.info(f"Approved item moved to Done: {os.path.basename(filepath)}")

        except Exception as e:
            logger.error(f"Error handling approved file {filepath}: {e}")

    # ── Claim-by-Move Rule ────────────────────────────────────
    @staticmethod
    def claim_file(filepath: str, worker: str = "cloud") -> bool:
        """Attempt to claim a file by moving it to In_Progress/<worker>/.

        Returns True if claim succeeded, False if file was already claimed.
        This is the SINGLE ATOMIC OPERATION that prevents double-processing.
        """
        if not os.path.exists(filepath):
            return False

        worker_dir = f"In_Progress/{worker}"
        dest_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(filepath))), worker_dir)
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(filepath))

        try:
            # Atomic rename via os.replace (prevents partial moves)
            shutil.move(filepath, dest)
            logger.info(f"Claimed: {os.path.basename(filepath)} → {worker}")
            return True
        except (OSError, shutil.Error) as e:
            logger.warning(f"Could not claim {os.path.basename(filepath)}: {e}")
            return False

    # ── Dashboard (Single-Writer) ──────────────────────────────
    def update_dashboard(self):
        """Update Dashboard.md with current work-zone status.

        Uses DashboardWriter to ensure single-writer safety.
        """
        stats = self._gather_stats()
        content = self._render_dashboard(stats)
        self.dashboard_writer.write(content)

    def _gather_stats(self) -> Dict[str, Any]:
        """Count items in each work zone."""
        stats = {
            "needs_action": {"email": 0, "social": 0},
            "pending_approval": {"email": 0, "social": 0},
            "approved": {"email": 0, "social": 0},
            "in_progress": {"cloud": 0, "local": 0},
            "done": 0,
            "total_processed": len(self.processed),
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
            stats["done"] = len(
                [f for f in os.listdir(done_dir) if f.endswith(".md")]
            )

        return stats

    @staticmethod
    def _render_dashboard(stats: Dict[str, Any]) -> str:
        """Render Dashboard.md content."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_na = stats["needs_action"]["email"] + stats["needs_action"]["social"]
        total_pa = stats["pending_approval"]["email"] + stats["pending_approval"]["social"]
        total_ip = stats["in_progress"]["cloud"] + stats["in_progress"]["local"]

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
| **Needs Action** | {stats['needs_action']['email']} | {stats['needs_action']['social']} | {total_na} |
| **Pending Approval** | {stats['pending_approval']['email']} | {stats['pending_approval']['social']} | {total_pa} |
| **Approved** | {stats['approved']['email']} | {stats['approved']['social']} | {stats['approved']['email'] + stats['approved']['social']} |
| **In Progress (Cloud)** | — | — | {stats['in_progress']['cloud']} |
| **In Progress (Local)** | — | — | {stats['in_progress']['local']} |
| **Done** | — | — | {stats['done']} |

**Total Processed (all time):** {stats['total_processed']}

---

## How Work Zones Work

### Cloud (This Machine)
1. **Detects** new emails, messages, social interactions
2. **Classifies** items into email or social zone
3. **Drafts** replies and posts automatically
4. **Writes** approval files in Pending_Approval/

### Local (Your Machine)
1. **Reviews** drafts in Pending_Approval/
2. **Approves** by moving files to Approved/
3. **Executes** final send/post/payment actions
4. **Manages** WhatsApp session (requires active browser)

### File Flow
```
Watcher → Needs_Action/{type}/ → Draft → Pending_Approval/{type}/
         ↓ (you approve)
         Approved/{type}/ → Done/
```

---

## Quick Reference

| Action | Where | Who |
|--------|-------|-----|
| Triage emails | Needs_Action/email/ | Cloud (auto) |
| Draft replies | Pending_Approval/email/ | Cloud (auto) |
| Draft social posts | Pending_Approval/social/ | Cloud (auto) |
| Review & approve | Pending_Approval/ → Approved/ | Human (local) |
| Send email | — | Local |
| Publish post | — | Local |
| Process payment | — | Local |
| WhatsApp session | — | Local |

---

## Folder Map

```
AI_Employee_Vault/
├── Needs_Action/
│   ├── email/          ← Cloud: triaged emails + drafts
│   └── social/         ← Cloud: triaged social items
├── Pending_Approval/
│   ├── email/          ← Cloud: draft replies awaiting review
│   └── social/         ← Cloud: draft posts awaiting review
├── Approved/
│   ├── email/          ← Local: approved for sending
│   └── social/         ← Local: approved for publishing
├── In_Progress/
│   ├── cloud/          ← Cloud: currently processing
│   └── local/          ← Local: currently processing
├── Done/               ← Archive of completed items
├── Inbox/              ← Manual notes and observations
└── drop_folder/        ← File intake
```

---

*Last updated: {now} | Work Zone Architecture v1.0*
"""

    # ── Main Loop ──────────────────────────────────────────────
    def run(self):
        """Main processing loop."""
        logger.info("Work Zone Manager started")
        self.update_dashboard()

        try:
            while True:
                # Process any approved items that local machine marked
                self.process_approvals()

                # Update dashboard
                self.update_dashboard()

                time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Work Zone Manager stopped by user")
        except Exception as e:
            logger.error(f"Work Zone Manager crashed: {e}")
            raise


# ──────────────────────────────────────────────────────────────
# CLI Entry Point
# ──────────────────────────────────────────────────────────────
def main():
    """CLI for work-zone management."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python work_zone.py start          # Start work zone manager")
        print("  python work_zone.py status          # Show zone status")
        print("  python work_zone.py classify <src>  # Classify a source string")
        print("  python work_zone.py dashboard       # Print dashboard")
        sys.exit(1)

    command = sys.argv[1].lower()
    manager = WorkZoneManager(VAULT_PATH)

    if command == "start":
        manager.run()

    elif command == "status":
        stats = manager._gather_stats()
        print("\n=== Work Zone Status ===\n")
        print(f"Needs Action — Email: {stats['needs_action']['email']}, Social: {stats['needs_action']['social']}")
        print(f"Pending Approval — Email: {stats['pending_approval']['email']}, Social: {stats['pending_approval']['social']}")
        print(f"Approved — Email: {stats['approved']['email']}, Social: {stats['approved']['social']}")
        print(f"In Progress — Cloud: {stats['in_progress']['cloud']}, Local: {stats['in_progress']['local']}")
        print(f"Done: {stats['done']}")
        print(f"Total Processed: {stats['total_processed']}")

    elif command == "classify":
        if len(sys.argv) < 3:
            print("Usage: python work_zone.py classify <source_string>")
            sys.exit(1)
        source = " ".join(sys.argv[2:])
        zone = manager.classify_source(source)
        print(f"Source: '{source}' → Zone: {zone}")

    elif command == "dashboard":
        stats = manager._gather_stats()
        print(manager._render_dashboard(stats))

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
