# Pipe — Antigravity Customizations

Portable rules, Swarm stage agents, and domain skills for Google Antigravity (`~/.gemini/config/` layout).

## Contents

| Path | Type | Purpose |
| :--- | :--- | :--- |
| `rules/AGENTS.md` | Global Rule | Routes audio engineering/restoration/mastering/DJ-mixing tasks to `audio-engineering`, macOS disk audit/cleanup tasks to `macos-disk-sweep`, Git identity/privacy scrubs to `git-identity-scrub`, and non-trivial coding tasks through `/pi`. |
| `skills/pi/` | Skill | Master orchestrator for the 5-stage Swarm coding pipeline (`ingest -> plan checklist [-> red-team] -> fresh author per item -> verify gate`) with exact per-stage model pins. |
| `agents/*.md` | Agents | Role specs for `ingest`, `plan`, `red-team`, `author`, and `verify`. |
| `skills/audio-engineering/` | Skill | Diagnostic-first audio engineering, stem/vinyl/vocal restoration, mixing, mastering, seamless multi-track DJ mix assembly, and WAV/MP3/MP4 packaging (`SKILL.md` + `references/audio-playbooks.md`). |
| `skills/macos-disk-sweep/` | Skill | Strictly read-only, zero-PII macOS disk audit and guided cleanup for orphaned apps/games, Steam manifest diffs, Xcode simulators/caches, Android/Gradle caches, and temp/ML/agent scratch (`SKILL.md`, `scripts/sweep.py`, `references/deletion-safety.md`, `tests/test_sweep.py`). |
| `skills/git-identity-scrub/` | Skill | Audits and sanitizes Git author/committer identity, local config overrides, and personal email/path/secret leaks across local repositories without squashing history. |

## Importing into Antigravity IDE

All bundled skills (`pi`, `audio-engineering`, `macos-disk-sweep`, and `git-identity-scrub`) work cleanly across full global install, zero-copy `skills.json` mounting, or per-workspace `.agents/skills/` copies.

### 1. Full Global Install (`~/.gemini/config/`)
Copy (or symlink) the repo contents directly into your global Antigravity config directory:

```bash
mkdir -p ~/.gemini/config
cp -R agents rules skills ~/.gemini/config/
```

### 2. Zero-Copy Skills Link (`skills.json`)
To load skills directly from a cloned `~/Pipe` checkout without copying files, add `~/.gemini/config/skills.json`:

```json
{
  "entries": [
    { "path": "~/Pipe/skills" }
  ]
}
```

### 3. Per-Workspace Skill Import
To vendor a single skill (e.g. `audio-engineering` or `macos-disk-sweep`) into one project only:

```bash
mkdir -p <project-root>/.agents/skills
cp -R skills/macos-disk-sweep <project-root>/.agents/skills/
```
