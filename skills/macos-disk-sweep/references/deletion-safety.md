# macOS Deletion Safety Playbook

Reference guide for safely removing findings surfaced by [sweep.py](../scripts/sweep.py). Never execute any destructive command without explicit user confirmation on concrete paths.

## 1. Sandboxed Containers (`containermanagerd` Root Lock)

macOS protects `.com.apple.containermanagerd.metadata.plist` inside `~/Library/Containers/<bundle-id>/`. Running `rm -rf` on the container root fails with `Operation not permitted` (`EPERM`) even for uninstalled apps.

- **Safe approach:** Remove accessible subdirectories inside `Data/` (such as `Data/Library/Caches`, `Data/tmp`, or `Data/Documents`) rather than the container root:
  ```bash
  rm -rf ~/Library/Containers/<bundle-id>/Data/Library/Caches/*
  ```
- If macOS returns `Operation not permitted` on a TCC-protected container, skip it rather than weakening SIP/TCC protections.

## 2. Preferences Plists (`cfprefsd` Caching)

Deleting a `.plist` in `~/Library/Preferences/` with `rm` often fails to stick because `cfprefsd` keeps an in-memory cache and rewrites the file.

- **Preferred:** Use `defaults delete <domain>` for standard preference domains:
  ```bash
  defaults delete com.example.deletedapp
  ```
- **If removing a stale file manually:** Quit any related app/helper first, remove the `.plist`, and refresh the daemon:
  ```bash
  killall cfprefsd
  ```

## 3. Logic Pro & GarageBand Shared Audio Content

Logic Pro (`com.apple.logic10`) shares its sound library with GarageBand under `/Library/Application Support/GarageBand/Instrument Library`.

- **When Logic Pro is installed:** Treat `/Library/Application Support/GarageBand/Instrument Library` as **`protected`**—deleting it breaks Logic Pro instruments and triggers multi-gigabyte re-downloads.
- **When GarageBand is uninstalled:** Only GarageBand-exclusive lesson folders are **`safe`** to remove:
  - `/Library/Application Support/GarageBand/Learn to Play`
  - `/Library/Application Support/GarageBand/ChordTrainer`

## 4. Xcode Simulator Runtimes & Unavailable Devices

Never manually delete files inside `/Library/Developer/CoreSimulator/Volumes` or `/Library/Developer/CoreSimulator/Images`—those are mounted cryptex disk images managed by `simctl`.

- **Always pair runtime deletion with unavailable device cleanup** (avoid `simctl erase` on active devices):
  ```bash
  SIMCTL=/Applications/Xcode.app/Contents/Developer/usr/bin/simctl
  "$SIMCTL" runtime delete <UUID>
  "$SIMCTL" delete unavailable
  ```
  (Use `xcrun simctl` if `xcode-select -p` points to full Xcode rather than Command Line Tools.)
- **Post-update Xcode platform prompt:** Removing a runtime that matches Xcode's active SDK may cause Xcode to show its first-launch platform download dialog on next launch (tracked in `~/Library/Preferences/com.apple.dt.Xcode.plist` under keys like `IDEPlatformsFirstLaunchPresentedSDKVersions-iphoneos` and `IDEPlatformsFirstLaunchSelected-iphoneos`). Verify active project deployment targets before deleting `verify`-tier runtimes.

## 5. Steam Leftovers, Local Saves & Shared Runtimes

- **`steamapps/common/*`:** Directories with no matching `appmanifest_<appid>.acf` are generally `safe`, **except** shared runtimes (`Steamworks Shared`, `Proton*`, `SteamLinuxRuntime*`), which are `verify` because multiple games depend on them.
- **`userdata/<steam_id>/<appid>`:** Always **`verify`**. For games without Steam Cloud enabled, this folder can hold the **only local copy of save games**. Back up or move to Trash before deleting.
- **Unmounted external libraries:** Steam libraries on disconnected drives are skipped so their games are never misreported as orphans.

## 6. Moving `verify` Items to Trash & Handling TCC `EPERM`

- For any **`verify`** item (human-named `Application Support` folders, `~/Downloads` installers, Steam `userdata`, Xcode `Archives`, old agent scratch), prefer moving to Trash so the user can recover files easily:
  ```bash
  mv <target_path> ~/.Trash/
  ```
- **TCC `Operation not permitted` (`EPERM`):** Paths such as `~/.Trash` or protected app containers may raise `EPERM` from a terminal without Full Disk Access. Report the skipped count clearly and let the user clean those via Finder or macOS Storage Settings instead of bypassing TCC.

## 7. APFS Local Snapshots ("Deleted, but Free Space Didn't Increase")

On APFS volumes, Time Machine or macOS updates may hold local snapshots that pin deleted blocks until the snapshot expires or is thinned.

- Inspect local snapshots:
  ```bash
  tmutil listlocalsnapshots /
  ```
- Explain to the user that macOS reclaims purgeable/snapshot space automatically under disk pressure, or they can thin snapshots explicitly via `tmutil thinlocalsnapshots` if needed.
