---
name: git-identity-scrub
description: >-
  Audits and sanitizes Git author/committer identity, local Git config overrides,
  and hardcoded personal emails, local user paths, or accidental secrets across local
  Git repositories without squashing commit history. Use whenever the user asks to
  scrub, audit, sanitize, or rewrite Git author/committer identity or repo privacy leaks.
---

# Git Identity & Privacy Scrub

Audit and sanitize Git author/committer identity across local Git repositories under a user-specified root directory or repo list (or discover local repos and ask the user to confirm the target list first).

## Target Identity

- **Name:** `Alan`
- **Email:** `6239170+flowac@users.noreply.github.com`

---

## Step 1: Configure Git Defaults

1. Set global Git defaults:
   ```bash
   git config --global user.name "Alan"
   git config --global user.email "6239170+flowac@users.noreply.github.com"
   ```
2. For each target repo, update any local `.git/config` `user.name`/`user.email` overrides to match — or unset redundant local overrides (`git config --unset user.name` / `user.email`) so they inherit the global config cleanly.

---

## Step 2: Pre-Flight Audit (Read-Only First — Show Table Before Rewriting)

Before modifying any repository history, perform a read-only audit and present a summary table to the user for confirmation:

1. **Repository Inventory Table:** For each target repo, list:
   - Path
   - Remote URL(s)
   - Branches & tags
   - Total commit count
   - Dirty / uncommitted working tree status
   - Local `.git/config` `user.name` / `user.email` overrides (if any)
   - All unique `author <email>` and `committer <email>` pairs currently in history
2. **Fork & Multi-Author Protection:**
   - Flag any repos that are forks or contain commits by other authors.
   - **NEVER overwrite other contributors' commits** — ONLY rewrite commits matching the user's old email(s)/name(s).
3. **Leak & Privacy Scan (Tracked Files & History):**
   - Scan tracked files and commit history for hardcoded personal emails, local user paths (e.g., `C:\Users\<user>` or `/Users/<user>`), and accidental secrets/tokens.

Wait for the user to confirm the target repo list, old identity match list, and any file/blob sanitization choices before proceeding to Step 3.

---

## Step 3: Backup & Non-Squashing History Rewrite (After Confirmation)

1. **Backup First:**
   - Create a local backup copy of each target repo in a temporary folder before rewriting.
2. **Non-Squashing Rewrite:**
   - Rewrite history **without squashing any commits** — keep every individual commit, timestamp, and commit message intact, and verify `beforeCount == afterCount`.
   - Use `git filter-repo` (preferred if installed, e.g., via `--mailmap` or `--commit-callback` scoped strictly to the user's old emails/names) or `git filter-branch --env-filter` across all branches and tags (`--tag-name-filter cat -- --all`), rewriting **only** the user's commits so:
     - `GIT_AUTHOR_NAME="Alan"`
     - `GIT_COMMITTER_NAME="Alan"`
     - `GIT_AUTHOR_EMAIL="6239170+flowac@users.noreply.github.com"`
     - `GIT_COMMITTER_EMAIL="6239170+flowac@users.noreply.github.com"`
   - Re-verify remotes after `git filter-repo` (it strips `origin` by default unless restored).
3. **Tracked File / Blob Sanitization:**
   - If any tracked scripts or config files contain hardcoded personal emails or local user paths, sanitize them cleanly (**ask the user before modifying historical blobs** if unsure).
4. **Reflog & GC Cleanup:**
   - Purge `refs/original/` (if `git filter-branch` was used), expire reflogs (`git reflog expire --expire=now --all`), and run `git gc --prune=now`.

---

## Step 4: Verify & Force-Push

1. **Post-Rewrite Verification:**
   - Verify for every rewritten repo:
     - Identical commit count (`beforeCount == afterCount`)
     - Every one of the user's commits shows `Alan <6239170+flowac@users.noreply.github.com>` (and other contributors' commits remain untouched)
     - Zero targeted personal email, path, or secret leaks remain in history
2. **Explicit Force-Push Gate:**
   - Show the verification summary and **wait for the user's OK** before force-pushing (`git push --force --all` and `git push --force --tags` where applicable).
3. **Cleanup:**
   - Delete temporary backup copies **only after** all pushes succeed cleanly.
