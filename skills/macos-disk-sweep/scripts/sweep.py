#!/usr/bin/env python3
"""Read-only macOS disk sweep CLI for orphaned app/game/SDK/cache/scratch bloat.

Strictly read-only (never deletes files or writes reports to disk), Python 3.9+
stdlib-only, zero hardcoded usernames or machine paths.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import os
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

SAFETY_SAFE = "safe"
SAFETY_VERIFY = "verify"
SAFETY_PROTECTED = "protected"
SAFETY_ORDER = (SAFETY_SAFE, SAFETY_VERIFY, SAFETY_PROTECTED)

ALL_CATEGORIES = ("apps", "steam", "xcode", "mobile", "caches", "scratch", "installers")
DEFAULT_CATEGORIES = ("apps", "steam", "xcode", "mobile", "caches", "scratch")

APPLE_PREFIXES = ("com.apple.", "group.com.apple.", "systemgroup.com.apple.")
GARAGEBAND_SHARED_SUBPATH = "Instrument Library"
GARAGEBAND_EXCLUSIVE_DIRS = ("Learn to Play", "ChordTrainer")
STEAM_SHARED_RUNTIME_PREFIXES = (
    "steamworks shared",
    "proton",
    "steamlinuxruntime",
    "steam controller",
)

# Data-driven coding-agent scratch/cache roots (measured only if present).
# (label, relative_path_or_glob, is_glob)
AGENT_SCRATCH_SPECS: Tuple[Tuple[str, str, bool], ...] = (
    ("Antigravity brain scratch", ".gemini/antigravity/brain/*/scratch", True),
    ("Codex temp", ".codex/tmp", False),
    ("Codex cache", ".codex/cache", False),
    ("Cursor logs", ".cursor/logs", False),
    ("Cursor cached data", ".cursor/CachedData", False),
    ("Claude debug", ".claude/debug", False),
    ("Claude todos", ".claude/todos", False),
    ("Claude file-history", ".claude/file-history", False),
    ("Claude cache", ".cache/claude", False),
    ("Codex cache (XDG)", ".cache/codex", False),
    ("Cursor cache (XDG)", ".cache/cursor", False),
)

_TEAM_ID_RE = re.compile(r"^[A-Z0-9]{10}\.")
_BYHOST_UUID_RE = re.compile(r"\.[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")
_REVERSE_DNS_RE = re.compile(r"^[a-z]{2,}\.[a-z0-9_-]+(?:\.[a-z0-9_.-]+)+$")
_STEAM_USERDATA_RE = re.compile(r"(userdata/)(\d+)(?=/|$)")
_BRAIN_SESSION_RE = re.compile(r"(brain/)([0-9A-Fa-f-]{8,})(?=/|$)")
_VAR_FOLDERS_TMP_RE = re.compile(r"^/(?:private/)?var/folders/[^/]+/[^/]+/T(?=/|$)")


@dataclass
class WalkResult:
    size_bytes: int = 0
    file_count: int = 0
    dir_count: int = 0
    tcc_skipped: int = 0
    partial: bool = False
    latest_mtime: float = 0.0


@dataclass
class Finding:
    category: str
    name: str
    path: str
    size_bytes: int
    safety: str
    reason: str
    partial: bool = False
    mtime: Optional[float] = None
    meta: Dict[str, Any] = field(default_factory=dict)


@dataclass
class InstalledAppRegistry:
    bundle_ids: Set[str] = field(default_factory=set)
    vendor_prefixes: Set[str] = field(default_factory=set)
    app_names: Set[str] = field(default_factory=set)


@dataclass
class SweepReport:
    disk_total_bytes: int
    disk_used_bytes: int
    disk_free_bytes: int
    categories_run: List[str]
    installers_opted_in: bool
    tcc_skipped: int
    notes: List[str] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)


@dataclass
class SweepConfig:
    home: Path = field(default_factory=Path.home)
    app_roots: Optional[Sequence[Path]] = None
    system_library_app_support: Path = Path("/Library/Application Support")
    users_shared: Path = Path("/Users/Shared")
    system_coresimulator_caches: Path = Path("/Library/Developer/CoreSimulator/Caches")
    private_tmp: Path = Path("/private/tmp")
    tmpdir: Optional[Path] = None
    xcode_glob_root: Path = Path("/Applications")
    categories: Sequence[str] = DEFAULT_CATEGORIES
    min_mb: float = 50.0
    redact_home: bool = False
    max_entries_per_root: int = 50_000
    max_seconds_per_root: float = 5.0
    use_mdfind: bool = True
    now: Optional[float] = None
    runner: Optional[Callable[..., subprocess.CompletedProcess]] = None
    username: Optional[str] = None

    def resolved_app_roots(self) -> List[Path]:
        if self.app_roots is not None:
            return list(self.app_roots)
        return [
            Path("/Applications"),
            Path("/Applications/Setapp"),
            Path("/System/Applications"),
            Path("/System/Cryptexes/App/System/Applications"),
            Path("/System/Library/CoreServices"),
            self.home / "Applications",
            self.home / "Applications" / "Chrome Apps.localized",
        ]

    def resolved_tmpdir(self) -> Path:
        if self.tmpdir is not None:
            return self.tmpdir
        return Path(os.environ.get("TMPDIR") or tempfile.gettempdir())

    def resolved_username(self) -> str:
        return self.username if self.username is not None else self.home.name

    def resolved_now(self) -> float:
        return self.now if self.now is not None else time.time()

    def run_cmd(self, cmd: Sequence[str], timeout: float = 20.0) -> subprocess.CompletedProcess:
        runner = self.runner or subprocess.run
        try:
            return runner(
                list(cmd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return subprocess.CompletedProcess(list(cmd), returncode=127, stdout="", stderr=str(exc))


# ---------------------------------------------------------------------------
# Formatting & Path Redaction
# ---------------------------------------------------------------------------

def format_bytes(num_bytes: int) -> str:
    if num_bytes < 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    val = float(num_bytes)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} TB"


def _replace_exact_prefix(path_str: str, prefix: str, replacement: str) -> str:
    clean_prefix = prefix.rstrip("/")
    if not clean_prefix:
        return path_str
    if path_str == clean_prefix:
        return replacement
    if path_str.startswith(clean_prefix + "/"):
        return replacement + path_str[len(clean_prefix):]
    return path_str


def redact_path(
    raw_path: str,
    *,
    home: Path,
    username: str,
    tmpdir: Optional[Path] = None,
    redact_home: bool = False,
) -> str:
    result = _replace_exact_prefix(raw_path, str(home), "~")
    # Always redact Steam account IDs by default (PII in shared chat output).
    result = _STEAM_USERDATA_RE.sub(r"\1<steam_id>", result)

    if redact_home:
        if username:
            result = _replace_exact_prefix(result, f"/Users/{username}", "~")
        result = _BRAIN_SESSION_RE.sub(r"\1<id>", result)
        if tmpdir is not None:
            result = _replace_exact_prefix(result, str(tmpdir), "$TMPDIR")
        result = _VAR_FOLDERS_TMP_RE.sub("$TMPDIR", result)

    return result


def _display_path(path: Path, config: SweepConfig) -> str:
    return redact_path(
        str(path),
        home=config.home,
        username=config.resolved_username(),
        tmpdir=config.resolved_tmpdir(),
        redact_home=config.redact_home,
    )


# ---------------------------------------------------------------------------
# Safe Disk Usage Walker
# ---------------------------------------------------------------------------

def _allocated_size(st: os.stat_result) -> int:
    blocks = getattr(st, "st_blocks", None)
    if blocks is not None and blocks > 0:
        return int(blocks) * 512
    return int(st.st_size)


def walk_disk_usage(
    root: Path,
    *,
    max_entries: int = 50_000,
    max_seconds: float = 5.0,
    clock: Callable[[], float] = time.monotonic,
) -> WalkResult:
    """Measure allocated disk usage under `root` safely.

    - Captures `st_dev` per scan root (supports external volumes).
    - Never follows symlinks.
    - Deduplicates hardlinks via `(st_dev, st_ino)`.
    - Enforces entry and wall-clock budgets (`partial=True` if exceeded).
    - Catches `PermissionError`/`OSError` into `tcc_skipped`.
    """
    result = WalkResult()
    try:
        root_stat = os.lstat(root)
    except PermissionError:
        result.tcc_skipped += 1
        return result
    except OSError:
        return result

    result.latest_mtime = root_stat.st_mtime
    if stat.S_ISLNK(root_stat.st_mode):
        return result
    if not stat.S_ISDIR(root_stat.st_mode):
        result.size_bytes = _allocated_size(root_stat)
        result.file_count = 1
        return result

    root_dev = root_stat.st_dev
    seen_inodes: Set[Tuple[int, int]] = set()
    stack: List[str] = [str(root)]
    deadline = clock() + max_seconds
    visited_entries = 0

    while stack:
        if visited_entries >= max_entries or clock() >= deadline:
            result.partial = True
            break

        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    visited_entries += 1
                    if visited_entries > max_entries or clock() >= deadline:
                        result.partial = True
                        break
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except PermissionError:
                        result.tcc_skipped += 1
                        continue
                    except OSError:
                        continue

                    if st.st_mtime > result.latest_mtime:
                        result.latest_mtime = st.st_mtime

                    if stat.S_ISLNK(st.st_mode):
                        continue
                    if st.st_dev != root_dev:
                        continue

                    if stat.S_ISDIR(st.st_mode):
                        result.dir_count += 1
                        stack.append(entry.path)
                    elif stat.S_ISREG(st.st_mode):
                        inode_key = (st.st_dev, st.st_ino)
                        if st.st_nlink > 1:
                            if inode_key in seen_inodes:
                                continue
                            seen_inodes.add(inode_key)
                        result.size_bytes += _allocated_size(st)
                        result.file_count += 1
        except PermissionError:
            result.tcc_skipped += 1
        except OSError:
            continue

    return result


# ---------------------------------------------------------------------------
# Pure-Python Valve KeyValues (VDF / ACF) Parser
# ---------------------------------------------------------------------------

def _tokenize_vdf(text: str) -> List[str]:
    tokens: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i + 2)
            i = n if nl == -1 else nl + 1
            continue
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: List[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append("".join(buf))
            continue
        # Unquoted token
        start = i
        while i < n and text[i] not in ' \t\r\n{}"':
            i += 1
        tokens.append(text[start:i])
    return tokens


def parse_vdf(text: str) -> Dict[str, Any]:
    """Parse Valve KeyValues (.vdf / .acf) into nested dicts."""
    tokens = _tokenize_vdf(text)
    pos = 0
    length = len(tokens)

    def parse_block() -> Dict[str, Any]:
        nonlocal pos
        obj: Dict[str, Any] = {}
        while pos < length:
            tok = tokens[pos]
            if tok == "}":
                pos += 1
                break
            if tok == "{":
                pos += 1
                continue
            key = tok
            pos += 1
            if pos >= length:
                break
            nxt = tokens[pos]
            if nxt == "{":
                pos += 1
                obj[key] = parse_block()
            elif nxt == "}":
                pos += 1
                break
            else:
                obj[key] = nxt
                pos += 1
        return obj

    return parse_block()


def _ci_get(mapping: Dict[str, Any], key: str, default: Any = None) -> Any:
    target = key.lower()
    for k, v in mapping.items():
        if isinstance(k, str) and k.lower() == target:
            return v
    return default


# ---------------------------------------------------------------------------
# Dynamic Installed App Registry
# ---------------------------------------------------------------------------

def _normalize_app_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def _extract_vendor_prefix(bundle_id: str) -> Optional[str]:
    parts = bundle_id.lower().split(".")
    if len(parts) >= 2 and not bundle_id.lower().startswith(APPLE_PREFIXES):
        return f"{parts[0]}.{parts[1]}"
    return None


def _ingest_app_bundle(bundle: Path, registry: InstalledAppRegistry) -> None:
    stem = bundle.name[:-4] if bundle.name.endswith(".app") else bundle.name
    norm_stem = _normalize_app_name(stem)
    if norm_stem:
        registry.app_names.add(norm_stem)

    plist_candidates = [bundle / "Contents" / "Info.plist", bundle / "Info.plist"]
    wrapper_dir = bundle / "Wrapper"
    if wrapper_dir.is_dir():
        try:
            for child in wrapper_dir.iterdir():
                if child.name.endswith(".app"):
                    plist_candidates.append(child / "Info.plist")
        except OSError:
            pass

    for plist_path in plist_candidates:
        if not plist_path.is_file():
            continue
        try:
            with plist_path.open("rb") as fh:
                data = plistlib.load(fh)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue

        bid = data.get("CFBundleIdentifier")
        if isinstance(bid, str) and bid.strip():
            bid_l = bid.strip().lower()
            registry.bundle_ids.add(bid_l)
            vp = _extract_vendor_prefix(bid_l)
            if vp:
                registry.vendor_prefixes.add(vp)

        for key in ("CFBundleName", "CFBundleDisplayName"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                norm = _normalize_app_name(val)
                if norm:
                    registry.app_names.add(norm)


def discover_installed_apps(config: SweepConfig) -> InstalledAppRegistry:
    registry = InstalledAppRegistry()
    seen_dirs: Set[Tuple[int, int]] = set()
    max_depth = 3

    def scan_dir(directory: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            st = os.lstat(directory)
        except OSError:
            return
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            return
        key = (st.st_dev, st.st_ino)
        if key in seen_dirs:
            return
        seen_dirs.add(key)

        try:
            with os.scandir(directory) as it:
                for entry in it:
                    name = entry.name
                    if name.startswith("."):
                        continue
                    p = Path(entry.path)
                    if name.endswith(".app"):
                        _ingest_app_bundle(p, registry)
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            scan_dir(p, depth + 1)
                    except OSError:
                        continue
        except OSError:
            return

    for root in config.resolved_app_roots():
        if root.exists():
            scan_dir(root, 0)

    if config.use_mdfind:
        proc = config.run_cmd(
            ["mdfind", "kMDItemContentType == 'com.apple.application-bundle'"],
            timeout=5.0,
        )
        if proc.returncode == 0 and proc.stdout:
            for line in proc.stdout.splitlines():
                p = Path(line.strip())
                if p.name.endswith(".app") and p.is_dir():
                    _ingest_app_bundle(p, registry)

    return registry


# ---------------------------------------------------------------------------
# Orphaned App, Shared & Installer Scanner
# ---------------------------------------------------------------------------

def _strip_library_identifier(name: str, location: str) -> str:
    cleaned = name
    if location == "Preferences/ByHost" and cleaned.endswith(".plist"):
        cleaned = cleaned[:-6]
        cleaned = _BYHOST_UUID_RE.sub("", cleaned)
    elif location == "Preferences" and cleaned.endswith(".plist"):
        cleaned = cleaned[:-6]
    elif location == "Saved Application State" and cleaned.endswith(".savedState"):
        cleaned = cleaned[:-11]

    # Strip leading 10-char Team ID (e.g. ABCD123456.com.vendor.app)
    cleaned = _TEAM_ID_RE.sub("", cleaned)
    if cleaned.lower().startswith("group."):
        cleaned = cleaned[6:]
    return cleaned


def classify_library_entry(
    entry_name: str,
    location: str,
    registry: InstalledAppRegistry,
) -> Optional[Tuple[str, str]]:
    """Classify a top-level Library entry without traversing its contents.

    Returns `None` if it matches an installed app or Apple system namespace,
    else `(safety, reason)`.
    """
    if entry_name.startswith("."):
        return None

    low_raw = entry_name.lower()
    if low_raw.startswith(APPLE_PREFIXES):
        return None

    stripped = _strip_library_identifier(entry_name, location)
    low = stripped.lower()
    if not low or low.startswith(APPLE_PREFIXES):
        return None

    # Exact bundle ID match
    if low in registry.bundle_ids:
        return None

    # App extension prefix match (<installed_id>.*)
    for bid in registry.bundle_ids:
        if low.startswith(bid + "."):
            return None

    # Reverse-DNS shaped identifier
    if _REVERSE_DNS_RE.match(low):
        parts = low.split(".")
        vendor = f"{parts[0]}.{parts[1]}"
        if vendor in registry.vendor_prefixes:
            return (
                SAFETY_VERIFY,
                "Matches installed vendor prefix; verify before removing",
            )
        if location == "Containers":
            return (
                SAFETY_SAFE,
                "Unmatched bundle ID; clean accessible Data/ contents (containermanagerd locks container root)",
            )
        if location.startswith("Preferences"):
            return (
                SAFETY_SAFE,
                "Unmatched preference domain; prefer `defaults delete` over raw rm",
            )
        return (SAFETY_SAFE, "Unmatched reverse-DNS bundle ID (likely orphaned app data)")

    # Human-named directory/file
    norm = _normalize_app_name(stripped)
    if norm and norm in registry.app_names:
        return None

    return (
        SAFETY_VERIFY,
        "Unmatched human-named folder/file; verify before removing",
    )


def scan_apps(
    config: SweepConfig,
    registry: InstalledAppRegistry,
) -> Tuple[List[Finding], int, List[str]]:
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []
    min_bytes = int(config.min_mb * 1024 * 1024)
    lib = config.home / "Library"

    scan_locations: List[Tuple[str, Path]] = [
        ("Containers", lib / "Containers"),
        ("Group Containers", lib / "Group Containers"),
        ("Application Support", lib / "Application Support"),
        ("Caches", lib / "Caches"),
        ("Saved Application State", lib / "Saved Application State"),
        ("HTTPStorages", lib / "HTTPStorages"),
        ("Preferences", lib / "Preferences"),
        ("Preferences/ByHost", lib / "Preferences" / "ByHost"),
        ("/Library/Application Support", config.system_library_app_support),
        ("/Users/Shared", config.users_shared),
    ]

    logic_installed = "com.apple.logic10" in registry.bundle_ids
    garageband_installed = "com.apple.garageband10" in registry.bundle_ids

    for location, base_dir in scan_locations:
        if not base_dir.is_dir():
            continue
        try:
            with os.scandir(base_dir) as it:
                entries = list(it)
        except PermissionError:
            tcc_skipped += 1
            continue
        except OSError:
            continue

        for entry in entries:
            name = entry.name
            if name.startswith("."):
                continue
            entry_path = Path(entry.path)

            # Special guard for /Library/Application Support/GarageBand
            if location == "/Library/Application Support" and name == "GarageBand" and entry.is_dir(follow_symlinks=False):
                gb_shared = entry_path / GARAGEBAND_SHARED_SUBPATH
                if logic_installed and gb_shared.exists():
                    wr = walk_disk_usage(
                        gb_shared,
                        max_entries=config.max_entries_per_root,
                        max_seconds=config.max_seconds_per_root,
                    )
                    tcc_skipped += wr.tcc_skipped
                    findings.append(
                        Finding(
                            category="apps",
                            name="GarageBand/Instrument Library",
                            path=_display_path(gb_shared, config),
                            size_bytes=wr.size_bytes,
                            safety=SAFETY_PROTECTED,
                            reason="Shared audio content used by Logic Pro; do not delete",
                            partial=wr.partial,
                            mtime=wr.latest_mtime,
                        )
                    )
                if not garageband_installed:
                    for excl in GARAGEBAND_EXCLUSIVE_DIRS:
                        excl_path = entry_path / excl
                        if excl_path.exists():
                            wr = walk_disk_usage(
                                excl_path,
                                max_entries=config.max_entries_per_root,
                                max_seconds=config.max_seconds_per_root,
                            )
                            tcc_skipped += wr.tcc_skipped
                            findings.append(
                                Finding(
                                    category="apps",
                                    name=f"GarageBand/{excl}",
                                    path=_display_path(excl_path, config),
                                    size_bytes=wr.size_bytes,
                                    safety=SAFETY_SAFE,
                                    reason="GarageBand-exclusive lessons; safe to remove when GarageBand is uninstalled",
                                    partial=wr.partial,
                                    mtime=wr.latest_mtime,
                                )
                            )
                continue

            # Skip Logic's own folder when Logic is installed
            if location == "/Library/Application Support" and name == "Logic" and logic_installed:
                continue

            # Classify by top-level name FIRST — active installed apps' containers are NEVER deep-walked!
            classification = classify_library_entry(name, location, registry)
            if classification is None:
                continue

            safety, reason = classification
            wr = walk_disk_usage(
                entry_path,
                max_entries=config.max_entries_per_root,
                max_seconds=config.max_seconds_per_root,
            )
            tcc_skipped += wr.tcc_skipped

            if wr.size_bytes < min_bytes and min_bytes > 0:
                continue

            findings.append(
                Finding(
                    category="apps",
                    name=f"{location}/{name}",
                    path=_display_path(entry_path, config),
                    size_bytes=wr.size_bytes,
                    safety=safety,
                    reason=reason,
                    partial=wr.partial,
                    mtime=wr.latest_mtime,
                )
            )

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


def scan_installers(config: SweepConfig) -> Tuple[List[Finding], int, List[str]]:
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []
    downloads = config.home / "Downloads"
    if not downloads.is_dir():
        return findings, tcc_skipped, notes

    min_bytes = int(config.min_mb * 1024 * 1024)
    now = config.resolved_now()

    try:
        with os.scandir(downloads) as it:
            for entry in it:
                low = entry.name.lower()
                if not (low.endswith(".dmg") or low.endswith(".pkg")):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except PermissionError:
                    tcc_skipped += 1
                    continue
                except OSError:
                    continue
                size = _allocated_size(st)
                if size < min_bytes and min_bytes > 0:
                    continue
                age_days = max(0, int((now - st.st_mtime) / 86400))
                findings.append(
                    Finding(
                        category="installers",
                        name=entry.name,
                        path=_display_path(Path(entry.path), config),
                        size_bytes=size,
                        safety=SAFETY_VERIFY,
                        reason=f"Downloaded installer ({age_days}d old); verify before moving to Trash",
                        mtime=st.st_mtime,
                    )
                )
    except PermissionError:
        tcc_skipped += 1
    except OSError:
        pass

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


# ---------------------------------------------------------------------------
# Steam Manifest Differ
# ---------------------------------------------------------------------------

def _is_steam_shared_runtime(dirname: str) -> bool:
    low = dirname.lower()
    return any(low.startswith(prefix) for prefix in STEAM_SHARED_RUNTIME_PREFIXES)


def scan_steam(config: SweepConfig) -> Tuple[List[Finding], int, List[str]]:
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []

    steam_root = config.home / "Library" / "Application Support" / "Steam"
    vdf_candidates = [
        steam_root / "steamapps" / "libraryfolders.vdf",
        steam_root / "config" / "libraryfolders.vdf",
    ]
    vdf_path = next((p for p in vdf_candidates if p.is_file()), None)
    if vdf_path is None:
        return findings, tcc_skipped, notes

    try:
        parsed = parse_vdf(vdf_path.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return findings, tcc_skipped, notes

    folders_block = _ci_get(parsed, "libraryfolders", {})
    if not isinstance(folders_block, dict):
        return findings, tcc_skipped, notes

    mounted_libraries: List[Path] = []
    all_known_appids: Set[str] = set()

    for key, entry in folders_block.items():
        if not str(key).isdigit():
            continue
        if isinstance(entry, str):
            lib_path = Path(entry)
            apps_map: Dict[str, Any] = {}
        elif isinstance(entry, dict):
            raw_p = _ci_get(entry, "path")
            if not isinstance(raw_p, str) or not raw_p:
                continue
            lib_path = Path(raw_p)
            apps_map = _ci_get(entry, "apps", {})
            if not isinstance(apps_map, dict):
                apps_map = {}
        else:
            continue

        # Preserve appids from unmounted drives so shared userdata isn't falsely flagged
        for aid in apps_map.keys():
            if str(aid).isdigit():
                all_known_appids.add(str(aid))

        if not lib_path.exists():
            notes.append(f"Unmounted/skipped Steam library: {_display_path(lib_path, config)}")
            continue
        mounted_libraries.append(lib_path)

    for lib_path in mounted_libraries:
        sa = lib_path / "steamapps"
        if not sa.is_dir():
            continue

        installed_dirs: Set[str] = set()
        installed_appids: Set[str] = set()

        try:
            for acf in sa.glob("appmanifest_*.acf"):
                try:
                    acf_data = parse_vdf(acf.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
                app_state = _ci_get(acf_data, "AppState", {})
                if not isinstance(app_state, dict):
                    continue
                appid = str(_ci_get(app_state, "appid", "")).strip()
                installdir = str(_ci_get(app_state, "installdir", "")).strip()
                if appid.isdigit():
                    installed_appids.add(appid)
                    all_known_appids.add(appid)
                if installdir:
                    installed_dirs.add(installdir.lower())
        except OSError:
            pass

        # 1. Diff steamapps/common/*
        common_dir = sa / "common"
        if common_dir.is_dir():
            try:
                with os.scandir(common_dir) as it:
                    for entry in it:
                        if entry.name.startswith(".") or not entry.is_dir(follow_symlinks=False):
                            continue
                        if entry.name.lower() in installed_dirs:
                            continue
                        wr = walk_disk_usage(
                            Path(entry.path),
                            max_entries=config.max_entries_per_root,
                            max_seconds=config.max_seconds_per_root,
                        )
                        tcc_skipped += wr.tcc_skipped
                        if _is_steam_shared_runtime(entry.name):
                            safety = SAFETY_VERIFY
                            reason = "Shared Steam runtime/redistributable; verify before removing"
                        else:
                            safety = SAFETY_SAFE
                            reason = "Unreferenced Steam game directory (no matching appmanifest_*.acf)"
                        findings.append(
                            Finding(
                                category="steam",
                                name=f"common/{entry.name}",
                                path=_display_path(Path(entry.path), config),
                                size_bytes=wr.size_bytes,
                                safety=safety,
                                reason=reason,
                                partial=wr.partial,
                                mtime=wr.latest_mtime,
                            )
                        )
            except PermissionError:
                tcc_skipped += 1
            except OSError:
                pass

        # 2. Diff workshop/content/<appid>, shadercache/<appid>, downloading/*
        appid_dirs = (
            ("workshop", sa / "workshop" / "content", "Orphaned Steam Workshop content (app not installed)"),
            ("shadercache", sa / "shadercache", "Orphaned Steam shader cache (app not installed)"),
            ("downloading", sa / "downloading", "Leftover Steam download staging folder (app not installed)"),
        )
        for prefix, sub_root, reason in appid_dirs:
            if not sub_root.is_dir():
                continue
            try:
                with os.scandir(sub_root) as it:
                    for entry in it:
                        if entry.name.startswith("."):
                            continue
                        if entry.name.isdigit() and entry.name in all_known_appids:
                            continue
                        if prefix != "downloading" and not entry.name.isdigit():
                            continue
                        wr = walk_disk_usage(
                            Path(entry.path),
                            max_entries=config.max_entries_per_root,
                            max_seconds=config.max_seconds_per_root,
                        )
                        tcc_skipped += wr.tcc_skipped
                        findings.append(
                            Finding(
                                category="steam",
                                name=f"{prefix}/{entry.name}",
                                path=_display_path(Path(entry.path), config),
                                size_bytes=wr.size_bytes,
                                safety=SAFETY_SAFE,
                                reason=reason,
                                partial=wr.partial,
                                mtime=wr.latest_mtime,
                            )
                        )
            except PermissionError:
                tcc_skipped += 1
            except OSError:
                pass

    # 3. Diff userdata/<steam_id>/<appid> — ALWAYS verify (may hold sole local saves)
    userdata_root = steam_root / "userdata"
    if userdata_root.is_dir():
        try:
            with os.scandir(userdata_root) as accounts:
                for acct in accounts:
                    if not acct.name.isdigit() or not acct.is_dir(follow_symlinks=False):
                        continue
                    try:
                        with os.scandir(acct.path) as app_entries:
                            for entry in app_entries:
                                if not entry.name.isdigit():
                                    continue
                                if entry.name in all_known_appids:
                                    continue
                                wr = walk_disk_usage(
                                    Path(entry.path),
                                    max_entries=config.max_entries_per_root,
                                    max_seconds=config.max_seconds_per_root,
                                )
                                tcc_skipped += wr.tcc_skipped
                                findings.append(
                                    Finding(
                                        category="steam",
                                        name=f"userdata/{entry.name}",
                                        path=_display_path(Path(entry.path), config),
                                        size_bytes=wr.size_bytes,
                                        safety=SAFETY_VERIFY,
                                        reason="Unmatched Steam userdata; may hold sole local saves for non-cloud games",
                                        partial=wr.partial,
                                        mtime=wr.latest_mtime,
                                        meta={"appid": entry.name},
                                    )
                                )
                    except PermissionError:
                        tcc_skipped += 1
                    except OSError:
                        continue
        except PermissionError:
            tcc_skipped += 1
        except OSError:
            pass

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


# ---------------------------------------------------------------------------
# Xcode & Mobile SDK Inspector
# ---------------------------------------------------------------------------

def resolve_simctl(config: SweepConfig) -> Optional[List[str]]:
    """Locate `simctl` without triggering macOS CLT install GUI prompts."""
    proc = config.run_cmd(["xcode-select", "-p"], timeout=10.0)
    if proc.returncode == 0 and proc.stdout.strip():
        dev_dir = Path(proc.stdout.strip())
        candidate = dev_dir / "usr" / "bin" / "simctl"
        if dev_dir.is_dir() and candidate.is_file():
            return [str(candidate)]

    # Fallback: glob /Applications/Xcode*.app (newest mtime first, then name desc)
    if config.xcode_glob_root.is_dir():
        xcode_apps: List[Tuple[float, str, Path]] = []
        try:
            for bundle in config.xcode_glob_root.glob("Xcode*.app"):
                simctl = bundle / "Contents" / "Developer" / "usr" / "bin" / "simctl"
                if simctl.is_file():
                    try:
                        mtime = bundle.stat().st_mtime
                    except OSError:
                        mtime = 0.0
                    xcode_apps.append((mtime, bundle.name, simctl))
        except OSError:
            pass
        if xcode_apps:
            xcode_apps.sort(key=lambda item: (item[0], item[1]), reverse=True)
            return [str(xcode_apps[0][2])]

    return None


def scan_xcode(config: SweepConfig) -> Tuple[List[Finding], int, List[str]]:
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []
    min_bytes = int(config.min_mb * 1024 * 1024)

    simctl_cmd = resolve_simctl(config)
    if simctl_cmd is not None:
        # Read-only runtime list (never walk /Library/Developer/CoreSimulator/{Volumes,Images})
        rt_proc = config.run_cmd(simctl_cmd + ["runtime", "list", "-j"], timeout=20.0)
        if rt_proc.returncode == 0 and rt_proc.stdout.strip():
            try:
                rt_data = json.loads(rt_proc.stdout)
            except json.JSONDecodeError:
                rt_data = {}
            if isinstance(rt_data, dict):
                for uuid, info in rt_data.items():
                    if not isinstance(info, dict):
                        continue
                    version = str(info.get("version", "?"))
                    build = str(info.get("build", "?"))
                    rt_id = str(info.get("runtimeIdentifier", ""))
                    platform = "Runtime"
                    if "iOS" in rt_id:
                        platform = "Runtime iOS"
                    elif "watchOS" in rt_id:
                        platform = "Runtime watchOS"
                    elif "tvOS" in rt_id:
                        platform = "Runtime tvOS"
                    elif "xrOS" in rt_id or "visionOS" in rt_id:
                        platform = "Runtime visionOS"

                    deletable = bool(info.get("deletable", False))
                    size_bytes = int(info.get("sizeBytes", 0) or 0)
                    if not deletable:
                        safety = SAFETY_PROTECTED
                        reason = "Bundled with Xcode (deletable=false); do not remove"
                    else:
                        safety = SAFETY_VERIFY
                        reason = (
                            "Deletable simulator runtime; verify project targets, then pair "
                            "`simctl runtime delete <UUID>` with `simctl delete unavailable`"
                        )
                    findings.append(
                        Finding(
                            category="xcode",
                            name=f"{platform} {version} ({build})",
                            path=f"simctl://runtime/{uuid}",
                            size_bytes=size_bytes,
                            safety=safety,
                            reason=reason,
                            meta={"uuid": uuid, "deletable": deletable},
                        )
                    )

        # Read-only unavailable devices list
        dev_proc = config.run_cmd(simctl_cmd + ["list", "devices", "unavailable", "-j"], timeout=20.0)
        if dev_proc.returncode == 0 and dev_proc.stdout.strip():
            try:
                dev_data = json.loads(dev_proc.stdout)
            except json.JSONDecodeError:
                dev_data = {}
            devices_map = dev_data.get("devices", {}) if isinstance(dev_data, dict) else {}
            unavailable_count = sum(
                len(devs) for devs in devices_map.values() if isinstance(devs, list)
            )
            if unavailable_count > 0:
                findings.append(
                    Finding(
                        category="xcode",
                        name=f"Unavailable Simulator Devices ({unavailable_count})",
                        path="~/Library/Developer/CoreSimulator/Devices",
                        size_bytes=0,
                        safety=SAFETY_SAFE,
                        reason="Clean safely with `simctl delete unavailable` (pair after `simctl runtime delete`)",
                        meta={"unavailable_count": unavailable_count},
                    )
                )
    else:
        notes.append("Xcode `simctl` not found; skipped simulator runtime inspection.")

    # Measure safe Xcode/CoreSimulator cache & artifact directories (NEVER Volumes/Images)
    dev_root = config.home / "Library" / "Developer"
    xcode_dirs: List[Tuple[str, Path, str, str]] = [
        (
            "CoreSimulator System Caches",
            config.system_coresimulator_caches,
            SAFETY_SAFE,
            "System CoreSimulator dyld/runtime caches; regenerated automatically",
        ),
        (
            "CoreSimulator User Caches",
            dev_root / "CoreSimulator" / "Caches",
            SAFETY_SAFE,
            "User CoreSimulator caches; regenerated automatically",
        ),
        (
            "CoreSimulator Temp",
            dev_root / "CoreSimulator" / "Temp",
            SAFETY_SAFE,
            "Temporary CoreSimulator staging files",
        ),
        (
            "Xcode DerivedData",
            dev_root / "Xcode" / "DerivedData",
            SAFETY_SAFE,
            "Build intermediates and indexes; rebuilt by Xcode on next build",
        ),
        (
            "Xcode Archives",
            dev_root / "Xcode" / "Archives",
            SAFETY_VERIFY,
            "Signed app archives & dSYMs; verify before removing",
        ),
    ]

    xcode_root = dev_root / "Xcode"
    if xcode_root.is_dir():
        try:
            for child in xcode_root.iterdir():
                if child.is_dir() and child.name.endswith("DeviceSupport"):
                    xcode_dirs.append(
                        (
                            f"Xcode {child.name}",
                            child,
                            SAFETY_VERIFY,
                            "Device debugging symbols; re-downloaded when device reconnects",
                        )
                    )
        except OSError:
            pass

    for label, path, safety, reason in xcode_dirs:
        if not path.exists():
            continue
        wr = walk_disk_usage(
            path,
            max_entries=config.max_entries_per_root,
            max_seconds=config.max_seconds_per_root,
        )
        tcc_skipped += wr.tcc_skipped
        if wr.size_bytes < min_bytes and min_bytes > 0:
            continue
        findings.append(
            Finding(
                category="xcode",
                name=label,
                path=_display_path(path, config),
                size_bytes=wr.size_bytes,
                safety=safety,
                reason=reason,
                partial=wr.partial,
                mtime=wr.latest_mtime,
            )
        )

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


def scan_mobile(config: SweepConfig) -> Tuple[List[Finding], int, List[str]]:
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []
    min_bytes = int(config.min_mb * 1024 * 1024)

    targets: List[Tuple[str, Path, str, str]] = [
        ("Android AVD images", config.home / ".android" / "avd", SAFETY_VERIFY, "Android emulator disk images; verify before removing"),
        ("Android cache", config.home / ".android" / "cache", SAFETY_SAFE, "Android CLI/emulator cache; safe to clear"),
        ("Android SDK", config.home / "Library" / "Android" / "sdk", SAFETY_VERIFY, "Android SDK platforms & build-tools; manage via SDK Manager"),
        ("Gradle caches", config.home / ".gradle" / "caches", SAFETY_SAFE, "Gradle dependency & build caches; re-downloaded on demand"),
        ("Gradle daemon logs", config.home / ".gradle" / "daemon", SAFETY_SAFE, "Gradle daemon log files"),
        ("Gradle wrapper dists", config.home / ".gradle" / "wrapper", SAFETY_VERIFY, "Cached Gradle distributions; re-downloaded if removed"),
    ]

    for label, path, safety, reason in targets:
        if not path.exists():
            continue
        wr = walk_disk_usage(
            path,
            max_entries=config.max_entries_per_root,
            max_seconds=config.max_seconds_per_root,
        )
        tcc_skipped += wr.tcc_skipped
        if wr.size_bytes < min_bytes and min_bytes > 0:
            continue
        findings.append(
            Finding(
                category="mobile",
                name=label,
                path=_display_path(path, config),
                size_bytes=wr.size_bytes,
                safety=safety,
                reason=reason,
                partial=wr.partial,
                mtime=wr.latest_mtime,
            )
        )

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


# ---------------------------------------------------------------------------
# Temp, ML/Audio Caches & Coding-Agent Scratch Scanner
# ---------------------------------------------------------------------------

def scan_caches(config: SweepConfig) -> Tuple[List[Finding], int, List[str]]:
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []
    min_bytes = int(config.min_mb * 1024 * 1024)

    # 1. Temp directories
    for label, path, reason in (
        ("System temp (/private/tmp)", config.private_tmp, "Temporary files; avoid deleting sockets/files in active use"),
        ("User temp ($TMPDIR)", config.resolved_tmpdir(), "Per-user temp files; avoid deleting active process files"),
    ):
        if not path.exists():
            continue
        wr = walk_disk_usage(
            path,
            max_entries=config.max_entries_per_root,
            max_seconds=config.max_seconds_per_root,
        )
        tcc_skipped += wr.tcc_skipped
        if wr.size_bytes >= min_bytes or min_bytes == 0:
            findings.append(
                Finding(
                    category="caches",
                    name=label,
                    path=_display_path(path, config),
                    size_bytes=wr.size_bytes,
                    safety=SAFETY_VERIFY,
                    reason=reason,
                    partial=wr.partial,
                    mtime=wr.latest_mtime,
                )
            )

    # 2. Top consumers inside ~/.cache (e.g. huggingface, uv, whisper, pip)
    xdg_cache = config.home / ".cache"
    if xdg_cache.is_dir():
        try:
            with os.scandir(xdg_cache) as it:
                for entry in it:
                    if entry.name.startswith("."):
                        continue
                    wr = walk_disk_usage(
                        Path(entry.path),
                        max_entries=config.max_entries_per_root,
                        max_seconds=config.max_seconds_per_root,
                    )
                    tcc_skipped += wr.tcc_skipped
                    if wr.size_bytes < min_bytes and min_bytes > 0:
                        continue
                    findings.append(
                        Finding(
                            category="caches",
                            name=f"~/.cache/{entry.name}",
                            path=_display_path(Path(entry.path), config),
                            size_bytes=wr.size_bytes,
                            safety=SAFETY_SAFE,
                            reason="XDG cache directory (ML models/package cache); re-downloaded on demand",
                            partial=wr.partial,
                            mtime=wr.latest_mtime,
                        )
                    )
        except PermissionError:
            tcc_skipped += 1
        except OSError:
            pass

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


def scan_scratch(config: SweepConfig) -> Tuple[List[Finding], int, List[str]]:
    """Scan coding-agent scratch/cache roots with strict privacy & 24h active guard.

    Never records or prints inner filenames or file contents—strictly aggregate
    size, directory count, and file count.
    """
    findings: List[Finding] = []
    tcc_skipped = 0
    notes: List[str] = []
    min_bytes = int(config.min_mb * 1024 * 1024)
    now = config.resolved_now()
    active_window_secs = 24 * 3600

    for label, rel_spec, is_glob in AGENT_SCRATCH_SPECS:
        matched_paths: List[Path] = []
        if is_glob:
            try:
                matched_paths = [p for p in config.home.glob(rel_spec) if p.is_dir()]
            except OSError:
                matched_paths = []
        else:
            candidate = config.home / rel_spec
            if candidate.is_dir():
                matched_paths = [candidate]

        for target in matched_paths:
            wr = walk_disk_usage(
                target,
                max_entries=config.max_entries_per_root,
                max_seconds=config.max_seconds_per_root,
            )
            tcc_skipped += wr.tcc_skipped
            if wr.size_bytes < min_bytes and min_bytes > 0:
                continue

            age_secs = now - wr.latest_mtime if wr.latest_mtime > 0 else active_window_secs + 1
            if age_secs < active_window_secs:
                safety = SAFETY_PROTECTED
                reason = f"Modified < 24h ago (possible active session; {wr.file_count} files, {wr.dir_count} dirs)"
            else:
                safety = SAFETY_VERIFY
                reason = f"Agent scratch/cache ({wr.file_count} files, {wr.dir_count} dirs; review before removing)"

            findings.append(
                Finding(
                    category="scratch",
                    name=label,
                    path=_display_path(target, config),
                    size_bytes=wr.size_bytes,
                    safety=safety,
                    reason=reason,
                    partial=wr.partial,
                    mtime=wr.latest_mtime,
                    meta={"file_count": wr.file_count, "dir_count": wr.dir_count},
                )
            )

    findings.sort(key=lambda f: f.size_bytes, reverse=True)
    return findings, tcc_skipped, notes


# ---------------------------------------------------------------------------
# Orchestrator & Renderers
# ---------------------------------------------------------------------------

def run_sweep(config: SweepConfig) -> SweepReport:
    disk_target = config.home if config.home.exists() else Path("/")
    try:
        usage = shutil.disk_usage(disk_target)
        disk_total, disk_used, disk_free = usage.total, usage.used, usage.free
    except OSError:
        disk_total = disk_used = disk_free = 0

    cats = list(config.categories)
    installers_opted_in = "installers" in cats
    all_findings: List[Finding] = []
    all_notes: List[str] = []
    total_tcc_skipped = 0

    if not installers_opted_in:
        all_notes.append(
            "`installers` (~/Downloads .dmg/.pkg) skipped by default to avoid macOS Downloads TCC prompt; "
            "pass `--include-downloads` or `--categories all` to include."
        )

    registry: Optional[InstalledAppRegistry] = None
    if "apps" in cats:
        registry = discover_installed_apps(config)
        f, s, n = scan_apps(config, registry)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    if "steam" in cats:
        f, s, n = scan_steam(config)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    if "xcode" in cats:
        f, s, n = scan_xcode(config)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    if "mobile" in cats:
        f, s, n = scan_mobile(config)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    if "caches" in cats:
        f, s, n = scan_caches(config)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    if "scratch" in cats:
        f, s, n = scan_scratch(config)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    if "installers" in cats:
        f, s, n = scan_installers(config)
        all_findings.extend(f)
        total_tcc_skipped += s
        all_notes.extend(n)

    return SweepReport(
        disk_total_bytes=disk_total,
        disk_used_bytes=disk_used,
        disk_free_bytes=disk_free,
        categories_run=cats,
        installers_opted_in=installers_opted_in,
        tcc_skipped=total_tcc_skipped,
        notes=all_notes,
        findings=all_findings,
    )


def render_markdown(report: SweepReport) -> str:
    lines: List[str] = []
    lines.append("# macOS Disk Sweep Report (Read-Only)")
    lines.append("")

    # Disk context
    if report.disk_total_bytes > 0:
        pct_free = (report.disk_free_bytes / report.disk_total_bytes) * 100.0
        lines.append(
            f"- **Data Volume:** {format_bytes(report.disk_free_bytes)} free / "
            f"{format_bytes(report.disk_total_bytes)} total ({pct_free:.1f}% free)"
        )
    lines.append(f"- **Categories Scanned:** `{', '.join(report.categories_run)}`")
    lines.append(f"- **TCC / Permission Skipped:** {report.tcc_skipped}")

    # Totals by safety tier
    tier_totals = {tier: 0 for tier in SAFETY_ORDER}
    tier_counts = {tier: 0 for tier in SAFETY_ORDER}
    for f in report.findings:
        if f.safety in tier_totals:
            tier_totals[f.safety] += f.size_bytes
            tier_counts[f.safety] += 1

    lines.append(
        f"- **Totals by Safety Tier:** "
        f"`safe`: {format_bytes(tier_totals[SAFETY_SAFE])} ({tier_counts[SAFETY_SAFE]} items) | "
        f"`verify`: {format_bytes(tier_totals[SAFETY_VERIFY])} ({tier_counts[SAFETY_VERIFY]} items) | "
        f"`protected`: {format_bytes(tier_totals[SAFETY_PROTECTED])} ({tier_counts[SAFETY_PROTECTED]} items)"
    )
    lines.append("")

    if report.notes:
        lines.append("## Notes")
        for note in report.notes:
            lines.append(f"- {note}")
        lines.append("")

    # Category summary table
    cat_totals: Dict[str, int] = {}
    cat_counts: Dict[str, int] = {}
    for f in report.findings:
        cat_totals[f.category] = cat_totals.get(f.category, 0) + f.size_bytes
        cat_counts[f.category] = cat_counts.get(f.category, 0) + 1

    if report.findings:
        lines.append("## Summary by Category")
        lines.append("")
        lines.append("| Category | Items | Total Size |")
        lines.append("| --- | ---: | ---: |")
        for cat in report.categories_run:
            if cat in cat_counts:
                lines.append(f"| `{cat}` | {cat_counts[cat]} | {format_bytes(cat_totals[cat])} |")
        lines.append("")

        for cat in report.categories_run:
            cat_findings = [f for f in report.findings if f.category == cat]
            if not cat_findings:
                continue
            lines.append(f"## Category: `{cat}`")
            lines.append("")
            lines.append("| Safety | Size | Item | Path | Reason |")
            lines.append("| --- | ---: | --- | --- | --- |")
            for f in cat_findings:
                size_str = format_bytes(f.size_bytes) + ("*" if f.partial else "")
                safe_path = f.path.replace("|", "\\|")
                safe_name = f.name.replace("|", "\\|")
                safe_reason = f.reason.replace("|", "\\|")
                lines.append(f"| `{f.safety}` | {size_str} | {safe_name} | `{safe_path}` | {safe_reason} |")
            lines.append("")
    else:
        lines.append("_No findings exceeded the configured threshold._")
        lines.append("")

    return "\n".join(lines)


def render_json(report: SweepReport) -> str:
    payload = {
        "disk": {
            "total_bytes": report.disk_total_bytes,
            "used_bytes": report.disk_used_bytes,
            "free_bytes": report.disk_free_bytes,
        },
        "categories_run": report.categories_run,
        "installers_opted_in": report.installers_opted_in,
        "tcc_skipped": report.tcc_skipped,
        "notes": report.notes,
        "findings": [dataclasses.asdict(f) for f in report.findings],
    }
    return json.dumps(payload, indent=2)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def _parse_categories(raw_values: Optional[List[str]], include_downloads: bool) -> List[str]:
    if not raw_values:
        selected = list(DEFAULT_CATEGORIES)
    else:
        selected = []
        for item in raw_values:
            for part in item.split(","):
                token = part.strip().lower()
                if not token:
                    continue
                if token == "all":
                    selected = list(ALL_CATEGORIES)
                    break
                if token not in ALL_CATEGORIES:
                    raise ValueError(f"Unknown category '{token}'. Choose from: {', '.join(ALL_CATEGORIES)}, all")
                if token not in selected:
                    selected.append(token)
    if include_downloads and "installers" not in selected:
        selected.append("installers")
    return selected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sweep.py",
        description="Read-only macOS disk sweep for orphaned app/game/SDK/cache/scratch bloat.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--categories",
        action="append",
        help=(
            "Comma-separated or repeated categories: "
            + ", ".join(ALL_CATEGORIES)
            + ", all. Default excludes `installers` to avoid ~/Downloads TCC prompt."
        ),
    )
    parser.add_argument(
        "--include-downloads",
        action="store_true",
        help="Opt in to scanning ~/Downloads for .dmg/.pkg installers.",
    )
    parser.add_argument(
        "--min-mb",
        type=float,
        default=50.0,
        help="Minimum size threshold in MB for size-driven listings (default: 50; 0 for all).",
    )
    parser.add_argument(
        "--redact-home",
        action="store_true",
        help="Additionally redact /Users/<username>, brain/<uuid>, and $TMPDIR hash prefixes.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        categories = _parse_categories(args.categories, args.include_downloads)
    except ValueError as exc:
        parser.error(str(exc))
        return 2

    config = SweepConfig(
        categories=categories,
        min_mb=max(0.0, float(args.min_mb)),
        redact_home=bool(args.redact_home),
    )
    report = run_sweep(config)
    if args.format == "json":
        print(render_json(report))
    else:
        print(render_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
