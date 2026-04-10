# Vault Git Sync - Conflict Resolution Guide

## 🔄 How Sync Works

```
┌─────────────────────────────────────────────────────────────────┐
│                        SYNC ARCHITECTURE                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│   LOCAL MACHINE                          CLOUD VM               │
│   ┌──────────────┐                      ┌──────────────┐       │
│   │  You edit    │                      │  Watchers    │       │
│   │  files       │                      │  create .md  │       │
│   └──────┬───────┘                      └──────┬───────┘       │
│          │                                     │               │
│          ▼                                     ▼               │
│   ┌──────────────┐                      ┌──────────────┐       │
│   │  ./sync.sh   │                      │  cron job    │       │
│   │  push        │────── push ─────────→│  (every 5m)  │       │
│   └──────────────┘                      └──────┬───────┘       │
│                                                │               │
│   ┌──────────────┐                      ┌──────▼───────┐       │
│   │  ./sync.sh   │←───── pull ─────────│  cron job    │       │
│   │  pull        │                      │  (every 2m)  │       │
│   └──────────────┘                      └──────────────┘       │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### File Flow

| File Type | Created By | Sync Direction | Conflict Strategy |
|-----------|-----------|----------------|-------------------|
| `Needs_Action/*_gmail_*` | Gmail Watcher | Cloud → Local | **Cloud wins** (overwrite) |
| `Needs_Action/*_linkedin_*` | LinkedIn Watcher | Cloud → Local | **Cloud wins** (overwrite) |
| `Needs_Action/*_facebook_*` | Facebook Integration | Cloud → Local | **Cloud wins** (overwrite) |
| `Needs_Action/*_whatsapp_*` | WhatsApp Watcher | Cloud → Local | **Cloud wins** (overwrite) |
| `Needs_Action/*_file_*` | File System Watcher | Cloud → Local | **Cloud wins** (overwrite) |
| `Done/*` | Human completion | Both directions | **Cloud wins** (overwrite) |
| `Company_Handbook.md` | Human edit | Both directions | **Merge** (review conflicts) |
| `Dashboard.md` | Human edit | Both directions | **Merge** (review conflicts) |
| Custom `.md` files | Human edit | Both directions | **Merge** (review conflicts) |

---

## 🛡️ Conflict Prevention Strategy

### Why Conflicts Are Rare

1. **Watchers only create** new files, they don't edit existing ones
2. **Humans mostly edit** handbook/dashboard, not auto-generated files
3. **Different files** = no conflicts (only same-file edits conflict)

### When Conflicts Can Happen

| Scenario | Likelihood | Impact |
|----------|-----------|--------|
| You edit a file on local WHILE cloud watcher creates it | Low | Auto-generated files: cloud wins |
| You edit same file on local AND cloud simultaneously | Medium | Hand-edited files: manual merge |
| Both machines commit at exact same second | Very Low | Git handles this naturally |
| You move/rename a file that cloud also changed | Low | Manual resolution needed |

---

## 🔧 Resolving Conflicts

### Quick Check: Am I in a Conflict State?

```bash
./sync.sh status
# Look for "Conflicted" in the output
```

### Method 1: Accept Cloud Version (Recommended for Auto-Generated Files)

When watchers created new files on cloud and you happened to edit the same files locally:

```bash
./sync.sh resolve --theirs
```

This accepts the cloud version for all conflicted files. Safe because:
- Auto-generated `.md` files are identical in structure
- Cloud version is the most up-to-date watcher output
- Local edits to auto-generated files are usually accidental

### Method 2: Keep Local Version (For Your Edits)

When you made important changes to a file and want to keep them:

```bash
./sync.sh resolve --ours
```

⚠️ **Warning**: This discards cloud changes to the conflicted file. Only use for files YOU edited intentionally.

### Method 3: Smart Auto-Resolution

Let the script decide based on file type:

```bash
./sync.sh resolve --auto
```

This does:
- Auto-generated files (`*_gmail_*`, `*_linkedin_*`, etc.) → **Cloud wins**
- Hand-edited files (`Company_Handbook.md`, etc.) → **Requires manual review**

### Method 4: Manual Resolution

For hand-edited files where both versions matter:

```bash
./sync.sh resolve --interactive
```

Then for each conflicted file:

```bash
# Open the file in your editor
nano "personal-employee-gold-FTEs/AI_Employee_Vault/Company_Handbook.md"
```

Look for conflict markers:

```markdown
<<<<<<< HEAD (Your local changes)
This is your local edit.
=======
This is the cloud version change.
>>>>>>> origin/main
```

Edit to combine both:

```markdown
This is the combined version with both changes.
```

Then mark as resolved:

```bash
git add "personal-employee-gold-FTEs/AI_Employee_Vault/Company_Handbook.md"
git rebase --continue
```

---

## 🚨 Emergency Procedures

### "Everything is Broken - I Just Want It Working"

```bash
# Option A: Reset to cloud version (lose local unpushed changes)
cd personal-employee-gold-FTEs/AI_Employee_Vault
git reset --hard origin/main

# Option B: Reset to local version (lose cloud changes)
cd personal-employee-gold-FTEs/AI_Employee_Vault
git checkout -b temp-backup
git reset --hard HEAD
git checkout main
git reset --hard temp-backup
git branch -D temp-backup
```

### "I Committed Something Wrong"

```bash
# Undo last commit (keep changes in working tree)
cd personal-employee-gold-FTEs/AI_Employee_Vault
git reset --soft HEAD~1

# Completely discard last commit
git reset --hard HEAD~1
```

### "Cron is Making a Mess"

```bash
# Stop cron jobs
crontab -e
# Delete the vault-sync lines, save and exit

# Or remove all cron jobs
crontab -r

# Check what cron did
tail -100 ~/plantium/logs/vault-sync.log
```

---

## 📋 Best Practices

### For Humans (Local Machine)

1. **Run `./sync.sh pull` before editing** - Always get latest from cloud
2. **Run `./sync.sh push` after editing** - Don't let changes pile up
3. **Don't edit `Needs_Action/*` files** - These are auto-generated by watchers
4. **Edit `Company_Handbook.md`, `Dashboard.md`**, custom files freely
5. **Move completed items to `Done/`** - Prevents reprocessing

### For the Cloud VM

1. **Let cron run** - Don't manually edit vault files on the server
2. **Check logs weekly** - `tail -50 ~/plantium/logs/vault-sync.log`
3. **Restart watchers if needed** - `pm2 restart all`

### File Organization Tips

```
AI_Employee_Vault/
├── Company_Handbook.md      ← Edit freely (hand-edited, merges safely)
├── Dashboard.md             ← Edit freely (hand-edited, merges safely)
├── Inbox/                   ← Your notes (hand-edited)
├── Needs_Action/            ← WATCHERS ONLY (auto-generated, cloud wins)
│   ├── 2026-04-09_gmail_...
│   ├── 2026-04-09_linkedin_...
│   └── 2026-04-09_file_...
└── Done/                    ← Both (but usually cloud → local sync)
    └── 2026-04-08_gmail_...
```

---

## 🔍 Troubleshooting

### Sync Fails with "Non-Fast-Forward"

```bash
# Cloud has commits you don't have locally
./sync.sh pull          # Pull first
./sync.sh push          # Then push
```

### "Diverged Branches" Error

```bash
# Local and cloud have completely different histories
cd personal-employee-gold-FTEs/AI_Employee_Vault

# Backup local changes
git checkout -b local-backup

# Reset to cloud
git reset --hard origin/main

# If you need local-backup changes, cherry-pick:
git cherry-pick local-backup~0  # One commit at a time

# Clean up
git branch -D local-backup
```

### Git Says "Please Commit or Stash"

```bash
# Save your changes
git stash

# Pull cloud changes
./sync.sh pull

# Restore your changes
git stash pop

# Push everything
./sync.sh push
```

### Conflict After Stash Pop

```bash
# Stash pop created conflicts
git diff --name-only --diff-filter=U   # See conflicted files

# Resolve (pick one):
./sync.sh resolve --theirs   # Accept cloud
./sync.sh resolve --ours     # Keep local
./sync.sh resolve --auto     # Smart resolution

# Or manually:
# 1. Edit files, remove <<<<<<< >>>>>>> markers
# 2. git add <file>
# 3. git stash drop
```

### Cron Not Running

```bash
# Check if cron is active
systemctl status cron

# Start it
sudo systemctl start cron
sudo systemctl enable cron

# Verify jobs are installed
crontab -l

# Check cron executed
grep CRON /var/log/syslog | tail -20
```

### Files Not Syncing

```bash
# 1. Check .gitignore isn't blocking them
git check-ignore -v "path/to/file.md"

# 2. Check git status
cd personal-employee-gold-FTEs/AI_Employee_Vault
git status

# 3. Force add if needed
git add -f "path/to/file.md"

# 4. Manual sync
cd ~/plantium
./sync.sh push    # On local
./sync.sh pull    # On cloud
```

---

## 📊 Sync Log Interpretation

```
[2026-04-09 14:32:01] OK: Already up to date          ← No new cloud changes
[2026-04-09 14:34:01] INFO: Pulling 2 commit(s)...    ← New cloud commits found
[2026-04-09 14:34:02] COMMITTED: 3 file(s)...         ← Local changes committed
[2026-04-09 14:34:03] OK: Pushed 3 file(s) to cloud    ← Push succeeded
[2026-04-09 14:34:03] ERROR: git push failed          ← Push failed (check auth)
[2026-04-09 14:34:03] RESOLVED: file.md (accepted...)  ← Conflict auto-resolved
```

---

## 🎯 Summary

| Situation | Command | Result |
|-----------|---------|--------|
| Regular local → cloud | `./sync.sh push` | Commits + pushes |
| Regular cloud → local | `./sync.sh pull` | Pulls changes |
| Conflict on auto file | `./sync.sh resolve --theirs` | Cloud wins |
| Conflict on hand-edited | `./sync.sh resolve --auto` | Smart merge |
| Complex conflict | `./sync.sh resolve --interactive` | Manual review |
| Nuclear option | `git reset --hard origin/main` | Match cloud exactly |
