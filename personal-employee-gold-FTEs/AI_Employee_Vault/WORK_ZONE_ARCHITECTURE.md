# Work Zone Architecture

## Overview

The AI Employee uses a **Cloud vs Local** work-zone architecture to separate
automated drafting (cloud) from human-controlled execution (local).

```
┌────────────────────────────┐     ┌────────────────────────────┐
│        CLOUD (VM)          │     │     LOCAL (Your Machine)   │
│                            │     │                            │
│  ✓ Detects emails          │     │  ✓ Reviews drafts          │
│  ✓ Triages & classifies    │     │  ✓ Approves/rejects        │
│  ✓ Drafts replies          │     │  ✓ Sends final emails      │
│  ✓ Drafts social posts     │     │  ✓ Publishes posts         │
│  ✓ Writes approval files   │     │  ✓ Manages WhatsApp        │
│  ✓ Updates Dashboard       │     │  ✓ Processes payments      │
│                            │     │  ✓ Updates Dashboard       │
└────────────┬───────────────┘     └──────────────┬─────────────┘
             │                                     │
             │  Git Sync (push/pull)               │
             └──────────────┬──────────────────────┘
                            │
                   Vault repository
```

---

## Folder Structure

```
AI_Employee_Vault/
│
├── Needs_Action/                    ← Incoming triaged items
│   ├── email/                       ← Cloud: triaged emails
│   └── social/                      ← Cloud: triaged social items
│
├── Pending_Approval/                ← Drafts awaiting human review
│   ├── email/                       ← Cloud: draft replies
│   └── social/                      ← Cloud: draft posts
│
├── Approved/                        ← Human-approved, ready to execute
│   ├── email/                       ← Local: ready to send
│   └── social/                      ← Local: ready to publish
│
├── In_Progress/                     ← Currently being processed (LOCKED)
│   ├── cloud/                       ← Cloud is working on these
│   └── local/                       ← Local is working on these
│
├── Done/                            ← Archive of completed items
│
├── Inbox/                           ← Manual notes
├── drop_folder/                     ← File intake
├── Logs/                            ← Activity logs
├── Dashboard.md                     ← Single-writer status dashboard
└── Company_Handbook.md              ← Operating guidelines
```

---

## Processing Logic

### Cloud Pipeline (work_zone.py)

```
1. WATCHER detects new item (email, LinkedIn message, Facebook comment, etc.)
   ↓
2. CLASSIFY: determine zone_type
   - source contains "gmail"/"email" → Needs_Action/email/
   - source contains "linkedin"/"facebook"/"whatsapp" → Needs_Action/social/
   ↓
3. CREATE action file in Needs_Action/<type>/
   - YAML frontmatter: created, source, priority, status, zone_type
   - Markdown body: summary, details, content
   ↓
4. DRAFT response
   - Email → draft reply with contextual body
   - Social → draft post for the platform
   ↓
5. WRITE to Pending_Approval/<type>/
   - Frontmatter: type, status=draft, requires_approval=true
   ↓
6. UPDATE Dashboard.md (single-writer via file lock)
```

### Local Pipeline (local_executor.py)

```
1. SCAN Approved/<type>/ for files with status=approved
   ↓
2. CLAIM file → move to In_Progress/local/
   (Claim-by-Move rule: only one worker processes at a time)
   ↓
3. EXECUTE action
   - draft_reply     → Gmail API send
   - draft_social_post → LinkedIn/Facebook API publish
   - payment         → Payment processor API
   ↓
4. UPDATE file with execution metadata
   - status: executed
   - Execution section with timestamp and details
   ↓
5. MOVE to Approved/<type>/ (cloud picks up → moves to Done/)
   ↓
6. UPDATE Dashboard.md (single-writer via file lock)
```

### Human Approval Workflow

```
1. Open Pending_Approval/email/ (or social/)
2. Review draft_reply.md or draft_social_post.md
3. Edit content if needed
4. Move file to Approved/<type>/
   OR run: python -m watchers.local_executor --approve <filepath>
5. Local executor picks it up automatically
```

---

## Core Rules

### 1. Claim-by-Move Rule

**No file is ever processed by two workers simultaneously.**

When a worker (cloud or local) wants to process a file, it FIRST moves it
to its own `In_Progress/<worker>/` folder. If the move fails (file already
gone), the worker skips it.

```python
# Atomic claim operation
def claim_file(filepath, worker):
    dest = f"In_Progress/{worker}/{filename}"
    try:
        shutil.move(filepath, dest)   # Atomic on POSIX
        return True                    # Claimed
    except OSError:
        return False                   # Already claimed by someone else
```

**Guarantee:** Only one worker holds the file at any time.

### 2. Single-Writer Dashboard Rule

**Only ONE process writes Dashboard.md at a time.**

Implemented via advisory file locking:

```python
# POSIX: fcntl.flock(LOCK_EX | LOCK_NB)
# Windows: lock file with exclusive open
fd = open(".dashboard.lock", "w")
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
# ... write Dashboard.md ...
fcntl.flock(fd, fcntl.LOCK_UN)
fd.close()
```

If the lock can't be acquired, the process skips the dashboard update
(another process is already writing). Next cycle it retries.

**Guarantee:** Dashboard.md is never corrupted by concurrent writes.

### 3. One-Way Flow Rule

Files move forward only:

```
Needs_Action → Pending_Approval → Approved → In_Progress → Done
     ↑                                                          |
     └──────────────────────────────────────────────────────────┘
                        (archived by cloud)
```

No file ever moves backward. If a draft needs revision, the human
edits it in Pending_Approval/ before approving.

---

## Example Workflows

### Workflow 1: Email Triage → Reply → Send

```
[Cloud] Gmail Watcher detects: "Urgent: Invoice #1234" from vendor@corp.com
  ↓
[Cloud] Classifies as "email" → Needs_Action/email/2026-04-09_email_Urgent_Invoice_1234.md
  ↓
[Cloud] Generates draft reply:
  "Hi Vendor Team, I've received your invoice and will process it promptly."
  ↓
[Cloud] Writes to Pending_Approval/email/2026-04-09_draft_Urgent_Invoice_1234.md
  ↓
[Cloud] Updates Dashboard.md → Pending Approval: Email = 1
  ↓
[Git Sync] Cron pushes changes to repo → local machine pulls
  ↓
[Human] Opens Pending_Approval/email/, reviews draft
  ↓
[Human] Edits reply to add specific payment timeline
  ↓
[Human] Moves file to Approved/email/
  ↓
[Git Sync] Local pushes → cloud pulls (cloud sees the approval)
  ↓
[Local] local_executor.py scans Approved/email/, finds the file
  ↓
[Local] Claims file → In_Progress/local/
  ↓
[Local] Sends email via Gmail API
  ↓
[Local] Updates file: status=executed, adds execution timestamp
  ↓
[Local] Moves to Approved/email/ (cloud will archive to Done/)
  ↓
[Cloud] process_approvals() sees file in Approved/, moves to Done/
  ↓
[Cloud] Updates Dashboard.md → Done = +1, Pending = -1
```

### Workflow 2: LinkedIn Lead → Draft Post → Publish

```
[Cloud] LinkedIn Watcher detects: New connection from "John Doe - VP at Acme"
  Sales keyword match: "looking for a solution"
  ↓
[Cloud] Classifies as "social" → Needs_Action/social/2026-04-09_social_Linkedin_John_Doe.md
  ↓
[Cloud] Generates draft post:
  "Great connecting with John from Acme! Excited to explore collaboration."
  ↓
[Cloud] Writes to Pending_Approval/social/
  ↓
[Git Sync] → Local machine
  ↓
[Human] Reviews draft, personalizes tone, adds hashtags
  ↓
[Human] Moves to Approved/social/
  ↓
[Local] local_executor.py claims file → In_Progress/local/
  ↓
[Local] Publishes via LinkedIn API (or linkedin_post.py)
  ↓
[Local] Moves to Approved/social/ → Cloud archives to Done/
```

### Workflow 3: Payment Request

```
[Cloud] Gmail detects: "Invoice payment reminder" from billing@service.com
  Priority: HIGH (keyword: "payment")
  ↓
[Cloud] Creates action file + draft reply acknowledging
  ↓
[Cloud] Writes to Pending_Approval/email/
  ↓
[Human] Reviews, decides to approve payment
  ↓
[Human] Moves to Approved/email/
  ↓
[Local] local_executor.py detects payment-related file
  ↓
[Local] Triggers payment workflow (Stripe/PayPal API)
  ↓
[Local] Records transaction in file metadata
  ↓
[Local] → Approved/ → Cloud → Done/
```

---

## Commands

### Cloud Machine

```bash
# Start work zone manager (runs continuously)
cd ~/plantium/personal-employee-gold-FTEs/AI_Employee_Vault
python -m watchers.work_zone start

# Check zone status
python -m watchers.work_zone status

# Print dashboard
python -m watchers.work_zone dashboard

# Classify a source string
python -m watchers.work_zone classify "Gmail: user@example.com"
# Output: Source: 'Gmail: user@example.com' → Zone: email
```

### Local Machine

```bash
# Start local executor (runs continuously)
cd C:\plantium\plantium\personal-employee-gold-FTEs\AI_Employee_Vault
python -m watchers.local_executor --start

# Process once and exit (for cron/scheduled tasks)
python -m watchers.local_executor --run-once

# Check zone status
python -m watchers.local_executor --status

# Manually approve a draft file
python -m watchers.local_executor --approve "Pending_Approval/email/2026-04-09_draft_Urgent_Invoice.md"
```

---

## Integration with Existing Watchers

The existing watchers (Gmail, LinkedIn, Facebook, WhatsApp, FileSystem)
continue to work as before. The work zone manager acts as a **post-processor**
that picks up their output and routes it through the approval pipeline.

```
Existing watcher → creates file in Needs_Action/ (old behavior)
         ↓
Work Zone Manager → detects file, classifies, moves to correct zone
         ↓
Draft generation → Pending_Approval/
         ↓
Human approval → Approved/
         ↓
Local executor → Execute → Done/
```

### Adapting Existing Watchers (Optional)

To have watchers write directly to the new zone folders, modify their
`create_action_file()` method to accept a `zone_type` parameter:

```python
# Old (writes to Needs_Action/ root):
def create_action_file(self, item):
    path = os.path.join(self.vault_path, "Needs_Action", filename)

# New (writes to zone subfolder):
def create_action_file(self, item):
    zone_type = WorkZoneManager.classify_source(item.get("source", ""))
    path = os.path.join(self.vault_path, "Needs_Action", zone_type, filename)
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `VAULT_PATH` | Auto-detected | Path to AI_Employee_Vault root |
| `WORK_ZONE_CHECK_INTERVAL` | 30 | Seconds between cloud processing cycles |
| `LOCAL_EXECUTOR_CHECK_INTERVAL` | 60 | Seconds between local execution cycles |
| `LOG_LEVEL` | INFO | DEBUG, INFO, WARNING, ERROR |

---

## Troubleshooting

### Dashboard.md not updating

```bash
# Check if lock file is stale
ls -la Logs/.dashboard.lock

# Remove stale lock (if no process is writing)
rm Logs/.dashboard.lock
```

### File stuck in In_Progress

```bash
# Check which worker claimed it
ls -la In_Progress/cloud/
ls -la In_Progress/local/

# If worker crashed, move file back manually
mv In_Progress/cloud/filename.md Pending_Approval/email/
```

### Approval not picked up by local executor

```bash
# Verify file has status=approved
head -10 Approved/email/filename.md

# Run executor manually
python -m watchers.local_executor --run-once

# Check logs
tail -f Logs/local-executor.log
```

### Cloud not seeing local changes

```bash
# Run sync pull on cloud
cd ~/plantium
./sync.sh pull

# Or check cron log
tail -f ~/plantium/logs/vault-sync.log
```
