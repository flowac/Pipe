# macOS Disk Sweep (Antigravity Skill)

A public-safe, zero-PII, read-only macOS disk audit skill and Python 3.9+ stdlib CLI (`scripts/sweep.py`) for uncovering reclaimable disk bloat across:

- **Orphaned App Leftovers (`apps`):** Cross-references installed `.app` bundles (`Contents/Info.plist`) against `~/Library/{Containers,Group Containers,Application Support,Caches,Saved Application State,HTTPStorages,Preferences}`, `Preferences/ByHost`, `/Library/Application Support`, and `/Users/Shared`—with Team-ID/extension prefix matching, TCC-safe top-level classification, and Logic Pro / GarageBand shared `Instrument Library` protection.
- **Steam Manifest Diffing (`steam`):** Parses `libraryfolders.vdf` (with `config/` fallback) and `appmanifest_*.acf` across mounted libraries, safely skipping unmounted external drives and diffing `common`, `workshop/content`, `shadercache`, `downloading`, and `userdata`.
- **Xcode & Simulators (`xcode`):** Resolves `simctl` without triggering Command Line Tools GUI prompts, uses read-only `list` verbs only, avoids double-counting `Volumes`/`Images`, and measures `CoreSimulator/{Caches,Temp}` and `Xcode/{*DeviceSupport,DerivedData,Archives}`.
- **Mobile SDKs (`mobile`):** Measures `~/.android`, `~/Library/Android/sdk`, and `~/.gradle`.
- **Temp & XDG Caches (`caches`):** Measures `/private/tmp`, `$TMPDIR`, and top consumers under `~/.cache`.
- **Coding-Agent Scratch (`scratch`):** Data-driven scan of common agent scratch/cache directories reporting aggregate sizes and counts only (zero inner filenames), protecting directories modified within `< 24h`.
- **Downloaded Installers (`installers`, opt-in):** Lists `.dmg`/`.pkg` files in `~/Downloads` only when `--include-downloads` or `--categories all` is passed.

## Guarantees

- **Strictly Read-Only:** `scripts/sweep.py` never deletes files, modifies preferences, or writes logs/reports to disk.
- **Zero PII & Public-Safe:** No hardcoded usernames, machine paths, or concrete Steam IDs. Exact `$HOME` -> `~` and Steam `userdata/<steam_id>` redaction are enabled by default; `--redact-home` additionally redacts `/Users/<user>`, `brain/<uuid>`, and `$TMPDIR` prefixes.
- **Zero Dependencies:** Pure Python 3.9+ standard library.

## Installation (Antigravity Global Skill)

Place this directory at:

```text
~/.gemini/config/skills/macos-disk-sweep/
```

See [SKILL.md](./SKILL.md) for the agent runbook and [references/deletion-safety.md](./references/deletion-safety.md) for macOS deletion safety playbooks.

## CLI Usage

```bash
# Default prompt-safe Markdown report (excludes ~/Downloads unless opted in)
PYTHONDONTWRITEBYTECODE=1 python3 ./scripts/sweep.py --redact-home

# Targeted categories with JSON output
PYTHONDONTWRITEBYTECODE=1 python3 ./scripts/sweep.py --format json --redact-home --categories apps,steam,xcode,scratch

# Opt in to scanning ~/Downloads installers with a 10 MB threshold
PYTHONDONTWRITEBYTECODE=1 python3 ./scripts/sweep.py --include-downloads --min-mb 10
```

## Running Tests

The unit test and zero-PII audit suite uses synthetic `tempfile` fixtures and requires no external packages:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s ./tests -v
```
