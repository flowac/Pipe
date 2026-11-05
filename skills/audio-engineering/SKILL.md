---
name: audio-engineering
description: >-
  End-to-end audio engineering, signal analysis, diagnostic-first audio repair & restoration,
  stem separation, vocal processing/de-reverberation, stereo rebalancing, mastering, seamless
  multi-track DJ mix assembly, and audio/video deliverable encoding (WAV/MP3/MP4). Use this
  skill for any audio-related work: analyzing, cleaning, restoring, de-clicking, de-clipping,
  de-noising, de-reverbing, separating stems, mixing, mastering, DJ mixing, or packaging audio.
---

# Audio Engineering, Restoration & Mixing Skill

Follow a **diagnostic-first, ear-verified, minimum-destructive-intervention** workflow for all audio work. Measure signal anatomy before processing, never apply uniform heavy restoration when characteristics vary by section/channel/stem, and always verify results by ear before delivery.

> **Model Selection Note:** **Gemini 4 Neon (High)** works well for clean stem assembly, sample alignment, custom DSP/C tooling, encoding, and global mastering chains. For severely or unevenly damaged recordings, subtle psychoacoustic vocal/vinyl restoration, or multi-track seamless DJ mix transitions, **Gemini 4 Carbon (High)** is strongly preferred for sharper multimodal ear-checking (`read_file` on MP3 clips), `.removed` residual discipline, and localized surgical fixes without regressions.

## 1. Mandatory Pre-Processing Triage (Measure Before Touching)

Before choosing any processing chain or mix cue points, run a fast Python/FFmpeg diagnostic on the source files and stems:

1. **Source Hierarchy Check (Rebuild > Restore):**
   - Check if an un-MC'd/clean base instrumental or lossless FLAC exists. Varispeed/pitch-locking a clean base track (separating clean vocal hooks first so zero bleed crosses stems) always beats denoising a degraded mix.
2. **Channel Asymmetry, Panning & Stereo Phase Audit:**
   - Measure L vs R sample lag, inter-channel correlation (`ICC`), `Side/Mid` ratio (`dB`), and per-channel clipping/noise.
   - *Extreme L/R vocal-vs-music separation:* On lossless stereo tracks where vocal and music sit heavily tilted to opposite sides without severe single-channel distortion, apply slow (`~8s` window) dynamic L/R RMS balancing + gentle Mid/Side centering (`Side * 0.55–0.65`) directly on the un-split stereo master before resorting to AI stem splitters.
   - *Single-channel overload shortcut:* If one channel has clean music while the other carries clipped mic/cord static, extract the instrumental exclusively from the clean channel and center it.
   - *Stereo reverb shortcut:* If a centered mono vocal (`L/R lag = 0`) sits inside stereo reverb, inspect `Side = 0.5 * (L - R)`. When `Side` contains pure wet reverb with zero dry voice, use `Side` as exact wet-reverb ground truth for Wiener subtraction before neural dereverb.
3. **Stem & Channel Attribution Before Spot-Edits:**
   - When fixing an isolated pop, click, or dropout heard in a mix, **never blindly mute or edit the vocal stem**. Measure every stem (`Vocals`, `Instrumental`, `Hooks`) and both `L` and `R` channels at `1 ms` resolution around that timestamp first.
4. **Structural & Damage Profiling Across Time Sections:**
   - Quantify EBU R128 integrated loudness (`LUFS`), true peak (`dBTP`), clipped sample count (`|x| >= 0.98 * peak`), `>1.4 kHz` 2nd-derivative click density, post-phrase reverb decay (`60–240 ms`), Presence-to-Mud ratio (`2.5–5.2 kHz` vs `350–800 Hz`), `<160 Hz` kick/beat drop & dropout boundaries, and `0.04s` vocal-pause windows.

---

## 2. Audio Engineering & Repair Matrix (Task / Damage × Strategy)

Select the lightest tier that solves the measured goal. For exact DSP equations, plugin settings, DJ transition choreography, and failure traps, load [audio-playbooks.md](./references/audio-playbooks.md).

| Domain | Mild / Standard | Moderate | Severe / Complex |
| :--- | :--- | :--- | :--- |
| **A. Clipping & Stereo Imbalance** | Leave `<50` clipped samples untouched, or peak-window `RX 11 De-clip [High]` (`-1.5 dB`). Center mild L/R tilt via `8s` sliding RMS + M/S `Side * 0.6`. | Pre-scale `-2 dB` → `RX 11 De-clip [High]` (`-2.2 dB`) *before* stem separation or EQ. | Exploit clean opposite L/R channel if asymmetric; otherwise `RX 11 De-clip [High]` + Cytomic ZDF Dynamic EQ (`2.9–3.1 kHz` bell + `5.1–5.5 kHz` shelf) on odd-harmonic grit. |
| **B. Clicks, Pops & Vinyl Crackle** | Vocals: `RX 11 Mouth De-click` (`sens 5.5–6.2`). Isolated `<8 ms` single-channel glitch: bidirectional Yule-Walker `AR(64–96)` prediction (never mute!). | `RX 11 Multi-band De-click` (`sens 5.2–5.8, skew +1.4, widening 0.6–0.8`) + `RX 11 De-crackle [High]` with **negative skew (`-2.2`)** to protect highs. | **`>1.4 kHz` 2nd-derivative (`d²x/dt²`) opposite-groove-wall healing** (works inside heavy bass drops) + section-split profiles + **mandatory bypass on fast 32nd/64th-note drum rolls**. |
| **C. Reverb & Metallic Echo** | Wide-Q mud cut (`-2.5 dB @ 360–750 Hz`); skip neural dereverb. | 14–16 tap complex STFT **WPE** (`11–105 ms` early reflections) + `RX 11 Dialogue Isolate` (`reverb -6..-10 dB, sens >= 6.5`). | **Side-channel Wiener cancellation** → WPE → **Lyrical-chunk split** (`<-80 dB` pauses, `300 ms` C2 quintic crossfades) + per-chunk `Dialogue Isolate` / light `RX 11 De-reverb`. **Bypass `tail_hold`, WPE, and `De-reverb` on continuous 32nd-note vocal runs!** |
| **D. Broadband Noise & Stem Bleed** | C2 quintic / C3 B-spline mutes on verified silent pauses (`>=120 ms` pre-consonant margin). | Intro/pad-only `RX 11 Spectral De-noise` + dynamic HF mic-static burst tamer (`>3.7 kHz`). | Clean isolated vocal source: `RX 11 Dialogue Isolate`. Dense mix `BS-RoFormer` vocal with pitched synth residue: `Resemble Enhance` (Denoiser-only, `0%` enhancer), or splice `BS-RoFormer` *only* during overlapping vocal breaks. |
| **E. Dynamics, Harshness & Mastering** | `RX 11 De-plosive` (`155 Hz`) + `120–155 Hz` HPF; `30 Hz` Bessel master HPF + `4x`-oversampled true-peak limiter (`<= -1.0 dBTP`). | Two-band zero-phase de-plosive (`65–250 Hz` + `250–430 Hz`) + **peak-only `2.1–4.8 kHz` shout softening** (top `5–10%` crests only, zero static muffling). | Vocal-sidechained `<410 Hz` instrumental ducking **strictly gated to drumless pads** (never high-passed drum rolls). Target `Presence − Mud` near `-1.0` to `+0.5 dB` for multi-headphone translation. |
| **F. Multi-Track DJ Mixing & Packaging** | Randomized **DFS backtracking solver** for unique `(A -> B)` transitions, repeat gaps, sparse-track caps, and net-trimmed duration budgeting (`>= 60:00`), plus per-track EBU R128 trim (`±0.1 LU`). | **Drop-locked active-beat cueing** (`t_in_B = t_drop_B - dur_ov * r_B`): cut fake-out intro beats, `30–55s` beatless monologues, and music-less vocal endings; ear-verify every cue is a **complete sentence**! | Lag-aligned (`+220 samp` limiter lookahead), handoff-EQ-matched (`0.00 dB`) **clean stem intro/outro beds** (de-popped on vinyl stems), cubic-spline varispeed + `190 Hz` LR8 bass-swap (`\|ΔBPM\| <= 14`), or complementary HPF/dub-wash + pre-vocal LPF-riser (`u_end < u_voc_b`) into Track B's drop. |

---

## 3. Execution, Ear-Check & Packaging Rules (Non-Negotiable)

1. **Zero-Sample Latency Compensation:**
   - Lookahead processors (`RX 11`, `Resemble Enhance`, `alimiter=attack=5` = `~220–221 samples` at `44.1 kHz`) shift audio in time. Wrap chunked plugin calls and separated stem beds in cross-correlation alignment (`scipy.signal.fftconvolve`) and verify `0–1 sample` sync across beginning, middle, and end.
2. **Audit `.removed` Residuals & Full-Sentence Boundaries:**
   - Subtract `processed` from `raw` on repaired music sections; if hi-hats, electro notes, or snare rolls appear in `.removed`, reduce sensitivity/widening or add a transient bypass window.
   - An RMS silence gap (`0.3–0.5s`) can be a mid-sentence breath! Before cutting or crossfading any vocal intro/outro, **listen to candidate windows with `read_file`** so vocals are never cut mid-sentence.
3. **Mandatory Ear-Check Before Delivery:**
   - Export `192 kbps` MP3 clips of every critical repair section, fast vocal marathon, drum-roll buildup, mix opener/closer, and DJ transition overlap (including `4+ seconds` past the drop!), inspect them directly with `read_file`, iterate on any flaw, and delete temporary scratch clips afterward.
4. **Deliverable Encoding & Metadata Discipline (`WAV` / `MP3` / `MP4` / `TXT`):**
   - **WAV & MP3:** Export masters at `24-bit / 44.1+ kHz` WAV (`<= -1.0 dBTP`) and `320 kbps` CBR MP3 (`libmp3lame -b:a 320k -q:a 0`, `-id3v2_version 3` attached cover).
   - **Slim Static-Cover `1080p` MP4:** Use clean text-free cover art (unless text is explicitly requested) and encode with `-loop 1 -framerate 1 -c:v libx264 -tune stillimage -preset medium -crf 20 -g 30 -pix_fmt yuv420p -movflags +faststart` + `320–384 kbps` AAC—keeping 1-hour `1080p` videos compact (`~200–330 MB`) rather than `1+ GB` of short-GOP keyframes.
   - **YouTube Descriptions & Chapter Tracklists:** Keep concise, format timestamps as `H:MM:SS` (`0:00:00` first line) whenever total duration `>= 1:00:00`, omit redundant single-artist prefixes on chapter lines, and include **zero `<` or `>` characters**.
