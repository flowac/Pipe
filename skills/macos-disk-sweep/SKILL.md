---
name: macos-disk-sweep
description: Audits macOS disk usage in read-only mode for orphaned app/game leftovers, Steam manifest mismatches, Xcode simulator runtimes/caches, Android/Gradle caches, and temp/ML/agent scratch bloat, then guides safe, user-confirmed cleanup. Use whenever the user asks to reclaim macOS disk space, find deleted-app or Steam leftovers, clean Xcode/Android/Gradle caches, or audit local cache and scratch bloat.
---

# macOS Disk Sweep

Strictly read-only disk audit and guided cleanup runbook for macOS. Always run the read-only scanner first, present findings grouped by safety tier, and **never delete anything without explicit user confirmation on concrete targets**.

## 1. Run the Read-Only Sweep

Run [sweep.py](./scripts/sweep.py) with `PYTHONDONTWRITEBYTECODE=1` so no bytecode or report artifacts are written into the skill directory (or run `./scripts/sweep.py` relative to the loaded skill directory when mounted zero-copy via `skills.json`):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 ~/.gemini/config/skills/macos-disk-sweep/scripts/sweep.py --redact-home
```

Common flags:
- `--categories apps,steam,xcode,mobile,caches,scratch` — default set (deliberately excludes `installers` so macOS does not pop up a `~/Downloads` TCC prompt unless requested).
- `--include-downloads` or `--categories all` — opt in to scanning `~/Downloads` for `.dmg` / `.pkg` installers.
- `--min-mb 50` — display threshold for size-driven listings (`0` for full detail; manifest/runtime mismatches are always shown).
- `--format json` — structured JSON output matching the exact same safety contract as Markdown.
- `--redact-home` — additionally redacts `/Users/<user>`, `brain/<uuid>`, and `$TMPDIR` hash prefixes for safe sharing (exact `$HOME` -> `~` and Steam `userdata/<steam_id>` redaction are already enabled by default).

## 2. Unified Safety Classification

Every finding carries one of three safety tiers plus a `reason` and optional `partial` indicator (`*`):

| Tier | Meaning | Agent Action |
| --- | --- | --- |
| `safe` | High-confidence orphan or regenerable cache (unmatched reverse-DNS bundle ID, unreferenced Steam game dir, unavailable simulator devices, `DerivedData`, XDG caches). | Propose for removal; execute only after user confirmation. |
| `verify` | Ambiguous or potentially valuable data (human-named folders, vendor-prefix matches, Steam `userdata` local saves, `Steamworks Shared`/Proton, deletable Xcode runtimes, `Archives`, `~/Downloads` installers, agent scratch `>= 24h`). | Highlight risks and **recommend moving to Trash (`~/.Trash`)** instead of `rm -rf` once confirmed. |
| `protected` | Active or shared system dependency (Logic Pro shared `Instrument Library`, bundled `deletable=false` simulator runtimes, agent scratch modified `< 24h`). | **Never propose deleting.** |

## 3. Privacy, TCC & Active-Session Guardrails

- **No TCC prompt storms:** Active installed apps' `~/Library/Containers/*/Data` and `Group Containers/*` are never deep-walked; orphan detection inspects top-level names first and sizes only candidates.
- **No `~/Downloads` popup by default:** `installers` is strictly opt-in.
- **Never delete active agent sessions:** Never delete the current conversation's brain/session directory or any agent scratch folder modified within `< 24h` (`protected`). Agent scratch scans report only aggregate sizes and counts—never filenames or contents.
- **No report files inside the skill directory:** Print results to stdout; never persist scan logs or JSON dumps inside the skill directory.

## 4. Core macOS Deletion Safety Rules

Before proposing or running any cleanup command, consult [deletion-safety.md](./references/deletion-safety.md) for exact commands and edge cases:

1. **`containermanagerd` container root lock:** Deleting `~/Library/Containers/<id>` fails on `.com.apple.containermanagerd.metadata.plist`. Clean accessible subdirectories inside `Data/` instead of `rm -rf` on the container root.
2. **Preferences (`cfprefsd`):** Use `defaults delete <domain>` (or quit the app and `killall cfprefsd`) rather than raw `rm` on `~/Library/Preferences/*.plist`, otherwise `cfprefsd` rewrites the cached plist.
3. **Logic Pro & GarageBand shared audio:** When Logic Pro is installed, `/Library/Application Support/GarageBand/Instrument Library` is `protected`. Only GarageBand-exclusive folders (`Learn to Play`, `ChordTrainer`) are `safe` when GarageBand is uninstalled.
4. **Xcode Simulator cleanup pair:** Always pair `simctl runtime delete <UUID>` with `simctl delete unavailable` so orphaned simulator devices do not linger, and warn about Xcode's post-update platform prompt (`IDEPlatformsFirstLaunchPresentedSDKVersions-*`).
5. **Prefer Trash for `verify` items & check APFS snapshots:** Move `verify` targets to `~/.Trash` rather than permanent `rm -rf`, and remind the user about APFS local snapshots (`tmutil listlocalsnapshots /`) if free space does not rise immediately after deletion.
