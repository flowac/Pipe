# Audio Engineering, Restoration & DJ Mixing Playbooks

Detailed DSP formulations, module settings, multi-track DJ mixing choreography, encoding rules, and known failure traps for [SKILL.md](../SKILL.md).

---

## Playbook A: Clipping, Overloaded Capsules & Stereo Channel Imbalance

### 1. Pre-Separation De-Clipping Order
- Always run `RX 11 De-clip` (`quality="High"`, `clipping_threshold=-2.2`, `post_limiter=False`) with `-1.0` to `-3.0 dBFS` input headroom **before** running `BS-RoFormer`, `WPE`, or EQ.
- Filtering a hard-clipped square flat-top rotates phase and disguises the flat-top geometry, preventing `De-clip` from reconstructing peaks accurately.

### 2. Asymmetric L/R Live Mixer Recordings
- Live DJ/MC recordings often record the MC microphone hotter on one channel (e.g., `80,000+` clipped samples + cord static on Left) while the opposite channel carries clean music.
- **Fix:** Extract the instrumental exclusively from the clean channel (via `Logic Pro AI Stem Splitter` or `BS-RoFormer`), center it to `0.0 dB` L/R, and extract the vocal from the hot channel after `RX 11 De-clip [High]`.

### 3. Extreme L/R Vocal-vs-Music Separation Without Stem Splitters
- Some lossless stereo transfers have strong L/R separation (vocal leaning left, accompaniment leaning right, or drifting channel gain) without catastrophic single-channel clipping.
- **Fix (Preserve 100% Un-Split Transients):**
  1. Compute slow (`8.0s` sliding uniform window) RMS envelopes `R_L(t)` and `R_R(t)` and normalize both channels smoothly to `sqrt(R_L * R_R)` so L/R tilt stays within `±0.1 dB` without pumping.
  2. Convert to Mid/Side (`M = 0.5*(L+R)`, `S = 0.5*(L-R)`), apply a subtle `+1.0 dB` Mid presence bell (`~1.8 kHz`) if needed, and scale `Side` by `0.55–0.65` (`L' = M + 0.58*S`, `R' = M - 0.58*S`). This pulls both vocal and beat into natural headphone focus with zero AI stem-splitter phase or percussion artifacts.

### 4. Peak-Only Narrowband Shout Softening (Without Muffling Normal Speech)
- Overdriven PA capsules retain piercing `2.1–5.2 kHz` odd-harmonic bursts on loud shouts even after de-clipping.
- **Trap:** Applying static high-mid cuts, heavy de-essing, or broad extra dereverb to "soften" harsh shouts drops average `Presence − Mud` clarity below `-3 dB` (muffling normal speech) and can duck quiet words immediately following a loud peak.
- **Fix:** Keep average `Presence − Mud` open (`-1.5` to `+0.5 dB`) and apply **zero-delay-feedback (Cytomic ZDF) dynamic EQ or fast narrowband peak compression strictly on top `5–10%` shout crests** (`2.1–3.4 kHz` formant bell + `4.8–5.5 kHz` dynamic shelf, `1–2 ms` attack, `25–60 ms` release, `-1.2` to `-3.8 dB` max cut). Quiet words immediately after shouts stay at `0.0 dB` gain reduction.

---

## Playbook B: Vinyl Clicks, Groove-Wall Pops, `AR(p)` Glitch Repair & Drum-Roll Protection

### 1. Second-Derivative (`d²x/dt²`) Opposite-Groove-Wall Pop Healing (Works Inside Heavy Bass Drops)
- Physical dust or scratches on one wall of a `45/45` stereo vinyl groove produce a `1–6 ms` impulse on `L` while `R` remains intact (or vice versa). Simple `500 Hz` amplitude ratios miss pops buried inside loud `170–196 BPM` bass/supersaw drops.
- **Algorithm (`>1.4 kHz` 2nd-Derivative Innovation):**
  1. Split each channel at `f_xover = 240–260 Hz` (`4th-order zero-phase Butterworth`) into untouched sub/bass (`L_lo, R_lo`) and upper band (`L_hi, R_hi`).
  2. High-pass a detection copy above `1.4 kHz` and take the **2nd discrete derivative** `d2L = diff(L_det, n=2)`, `d2R = diff(R_det, n=2)`, `d2S = 0.5*(d2L - d2R)`. This attenuates low/mid bass and synth fundamentals by `35–50 dB` while sharpening `<5 ms` vinyl ticks.
  3. Compare `1.2 ms` short-term energy `eS` against a `40 ms` local median `medS`. Trigger when `10*log10(eS / medS) > 6.5–6.8 dB` and `eL > 1.45–1.50 * eR` (or vice versa) over an isolated `<6.5 ms` cluster (ignoring simultaneous L+R snare/clap hits).
  4. Crossfade (`1.0 ms` raised-cosine) the damaged channel's `>240 Hz` band from the intact opposite groove wall (`0.000 dB` `115–410 Hz` drum loss).

### 2. Stem Attribution & Bidirectional Yule-Walker `AR(64–96)` Single-Pop Reconstruction
- **Trap:** Muting a vocal stem at a reported pop timestamp can miss the pop completely (if it lives on one channel of the instrumental stem) while accidentally chopping or quieting the following vocal syllable.
- **Mandatory Procedure:**
  1. Inspect `|L|`, `|R|`, and `|L - R|` at `1 ms` resolution across **every individual stem** in a `±1.5s` window around the timestamp to pinpoint the exact sample range `[s0 : s1]` (`30–300 samples`, `1–7 ms`), stem, and channel(s).
  2. Never mute a waveform to fix a `<8 ms` pop. Reconstruct `[s0 : s1]` using **bidirectional Yule-Walker Autoregressive (`AR(64–96)`) linear prediction**:
     - Fit forward `AR(p)` (`p = 64..96`, autocorrelation with `1e-7` ridge regularization) on `~2048` clean samples preceding `s0` and predict forward across `[s0 : s1]`.
     - Fit backward `AR(p)` on `~2048` clean samples following `s1` and predict backward across `[s0 : s1]`.
     - Crossfade forward and backward predictions with `w(u) = 0.5*(1 - cos(pi*u))` across `[s0 : s1]` (`15+ dB` glitch drop, zero dropout).

### 3. RX 11 Music De-Click & Negative-Skew De-Crackle
- **Safe Music Baseline:**
  - `RX 11 De-click`: `algorithm="Multi-band (random clicks)"`, `sensitivity=5.2–5.8`, `frequency_skew=+1.2..+1.6` (protects `<300 Hz` kick transients), `click_widening=0.6–0.8`.
  - `RX 11 De-crackle`: `quality="High"`, `strength=5.8–6.2`, `amplitude_skew=-2.0..-2.4` (protects sustained high-frequency synth/hi-hat air while removing low-level inter-transient crackle).

### 4. CRITICAL TRAP: Fast 32nd/64th-Note Drum-Roll Buildups
- High-tempo electronic buildups (`170–196 BPM`) feature `15–25 ms` machine-gun snare/kick rolls where `<95 Hz` sub-bass drops out under a DJ high-pass sweep.
- **Two Failure Modes to Avoid:**
  1. `De-click` with `click_widening >= 1.5` interpolates right across rapid drum-roll hits (`-3` to `-4 dB` hollowing in `115–410 Hz`). **Fix:** Bypass `De-click` across detected machine-gun drum-roll buildup windows.
  2. Sub-bass-gated vocal-sidechain ducking (`115–410 Hz`) mistakes a high-passed drum-roll buildup for a "drumless pad" and ducks the snare roll whenever the MC speaks. **Fix:** Gate vocal-sidechain low-mid ducking strictly by an explicit `w_drumless` pad mask, never by sub-bass absence alone.

---

## Playbook C: Vocal De-Reverberation, Side-Channel Cancellation & Fast-Syllable Protection

### 1. Side-Channel-Guided Stereo Plate Reverb Cancellation
- When an isolated vocal stem is a centered mono voice (`L/R lag = 0`) processed through stereo reverb (`ICC ~ 0.80–0.90`, `Side/Mid ~ -10 to -14 dB`), `Side = 0.5 * (L - R)` contains **100% pure wet reverb** and **0% dry voice**.
- **STFT Wiener Cancellation (`n_fft=2048, hop=256`):**
  1. Compute `PM = |STFT(M)|^2` and smoothed `PS_sm = uniform_filter(|STFT(S)|^2, size=(5, 5))`.
  2. On standard/moderate-paced phrasing, apply a short causal decay hold on `PS_sm` (`tail_hold = True`: `max(PS_sm[t], 0.65 * PS_sm[t-2], 0.42 * PS_sm[t-4])`) so brief Side phase nulls during diffuse decay don't let Mid reflections poke back through.
  3. Compute `SNR_dry = max(PM - alpha * PS_sm, 0) / (alpha * PS_sm + 1e-12)` (`alpha = 1.6–1.8` gentle, `3.0–3.5` heavy plate echo) and `G = clip(SNR_dry / (1 + SNR_dry), floor_lin, 1.0)` smoothed in time-frequency (`sigma=(1.0, 0.8)`).

### 2. Multi-Tap Complex WPE Deconvolution (Early Metallic Reflections)
- Stereo Side cancellation removes diffuse stereo tails, while **Weighted Prediction Error (WPE)** (`n_fft=1024, hop=256, taps=14–16, prediction_delay=2, iterations=3`) deconvolves in-phase early metallic comb reflections (`11–105 ms`).

### 3. Lyrical-Chunk Per-Section RX 11 Fine-Tuning
- Split tracks **only inside verified `<-80 dB` silent pauses** (`margin = 0.35s` overlap, `0.30s` C2 quintic crossfades `6u^5 - 15u^4 + 10u^3`).
- Tune each lyrical chunk independently:
  - `RX 11 Dialogue Isolate`: `sensitivity = 6.3–6.9` (**never drop below `6.0`** or quiet off-mic words dip!), `reverb_gain_db = -6.0` to `-12.0 dB`, `noise_gain_db = -9.0` to `-12.5 dB`.
  - `RX 11 De-reverb` (only on moderate-tempo sections with lingering tail): `tail_length = 0.6–0.85`, `reduction = 2.5–3.2`, `artifact_smoothing = 9.7–9.8`, `enhance_dry_signal = False`.
  - Apply C2 quintic phrase level lifts (`+1.5` to `+3.0 dB`) on unexpectedly quiet verses without flattening live dynamics.

### 4. CRITICAL TRAP: Continuous Ultra-Fast 32nd-Note Vocal Runs
- On breathless double-time/triple-time MC syllable marathons (`10–16 syllables/sec` with zero inter-syllable silence), `tail_hold = True` + high `alpha >= 3.2` + `WPE` + neural `RX 11 De-reverb` misclassify continuous rapid formants as diffuse reverb tail—causing warbly phase garbling, muffling, or sudden post-phrase volume ducking.
- **Fix:** Isolate ultra-fast continuous syllable runs into their own lyrical sub-chunk with **`tail_hold = False`, mild `alpha = 1.7–2.0`, and bypass both `WPE` and `RX 11 De-reverb`**.

---

## Playbook D: Stem-Separation Bleed vs. Clean Vocal Denoising

- **Isolated vocal recording (zero synth mix bleed):** Use **Side-Cancel + WPE + RX 11 Dialogue Isolate**; do **not** replace long sections with `BS-RoFormer` pulled from a brickwalled rave mix (pitched supersaw-reverb residue passes through `Dialogue Isolate` as warbly echo).
- **Overlapping sung chorus breaks:** Splice `BS-RoFormer` **strictly for short `1–2s` hype shouts** during the sung hook, mute silent gaps (`-inf dB`) between shouts, and return immediately to the zero-bleed vocal stem afterward.
- **Dense full-mix-only sources:** Use **Resemble Enhance (Denoiser-only mode, `lambd=0.0` enhancer disabled)** with exact cross-correlation latency compensation.

---

## Playbook E: Multi-Headphone Psychoacoustic Translation & Mastering

- Closed-back dynamic headphones often exhibit a `250–700 Hz` lower-mid warmth hump and recessed `2.5–5 kHz` presence, while planar magnetics expose every `>6 kHz` hiss, click, or harsh `3–5 kHz` spike.
- **Target Vocal Spectral Balance (Active Frames):**
  - Cut sub/plosive rumble (`<150 Hz`) by `-15` to `-20 dB`; carve `-2.5` to `-3.5 dB` out of `350–800 Hz` boxy mud.
  - Keep **Presence-to-Mud Ratio (`2.5–5.2 kHz` RMS minus `350–800 Hz` RMS) around `-1.2` to `+0.5 dB`**, clamp `P99.5` shout crests via peak-only dynamic EQ, and gently low-pass `7.5–7.8 kHz` when source vocals carry `>8.5 kHz` aliasing/static.
- **Master Chain:** 2nd-order `30 Hz` phase-normalized Bessel HPF → `0.0 dB` L/R balance → single-stage `4x`-oversampled (`176.4 kHz` `soxr`) true-peak limiter (`<= -1.0 to -1.1 dBTP`).

---

## Playbook F: Seamless Multi-Track DJ Mixing & Long-Form Packaging

### 1. Playlist Solving & Duration Budgeting (Randomized DFS Backtracking)
- **Duration Budgeting:** Trimming beatless intro monologues (`30–50s`) and music-less vocal endings (`15–25s`) reduces each song's active play window by `~35–60s`. Calculate total required track plays from **net active play time** (`t_out_start - t_in`), not raw file length, so a target 1-hour mix still lands `>= 60:00` (`~61–63 min`).
- **Graph Solver (Never Brute-Force Shuffle):** When sequencing `15–20` plays from a small catalog with weighted play counts (e.g., capping a rougher-vocal track at `2` plays while cleaner tracks play `3–4` times), minimum repeat spacing (`gap >= 3`), opener/closer rules, and **100% unique directed `(A -> B)` transitions**, high-degree nodes constrain valid Eulerian subpaths to `< 1e-7` of random permutations. Use a **randomized Depth-First Search (DFS) backtracker** tracking `remaining_counts`, `used_edges`, and position spacing (solves deterministically in `< 1 ms`).

### 2. Drop-Locked Active-Beat Cueing & Full-Sentence Verification
- **Cut Fake-Out Intro Beats & Long Beatless Intro Monologues:** Rave/live-MC tracks frequently start with `10s` fake-out intro beats that drop dead into `30–40s` of beatless talking (or `45–55s` beatless ambient intros) before the real beat drops. Never mix into `0:00` mid-set:
  - Identify Track B's **main beat drop timestamp `t_drop_B`** (via `2s` `<160 Hz` kick-band RMS jumps) and back-calculate entry `t_in_B = t_drop_B - dur_overlap * r_B` so Track B enters on its `~14s` rising buildup and **slams straight into its main 4x4 beat drop right at `u = 1.00`** as Track A exits.
  - On **Track #1 (`0:00:00`)**, also skip long dead intros—open cleanly on a `6–15s` pre-drop hype phrase so the mix drops into full energy right away.
- **Cut Music-Less / Beatless Vocal Endings:** Many tracks cut the music/drums in the final `15–25s` leaving bare acapella shoutouts or a lone run-out kick. Always begin Track A's `~14s` exit overlap **while Track A's full beat and melody are still pumping**, ending Track A right before its beat drops out (and for the final track of the mix, choose a natural spoken sign-off line followed by a clean `2s` beat fade-out).
- **Mandatory Full-Sentence Ear-Check (`read_file`):** MCs take `0.3–0.5s` breaths *mid-sentence*. Never trust RMS silence bins alone—extract `15–25s` candidate intro/outro MP3s and **listen with `read_file`** to verify `t_voc_out` follows a complete closing sentence/exclamation and `t_voc_in` precedes a clean pre-drop hype callout with zero mid-sentence cuts.

### 3. Clean Stem Intro/Outro Handoff Beds & Vinyl Run-Out Protection
- **Trap:** Subtracting a vocal stem from a mastered full mix with a conservative Wiener floor (`G >= 0.14`, `-17 dB`) leaves loud MC shouts clearly audible over quiet `-24 dBFS` intro pads, creating double-vocal clashes during transitions.
- **Fix:**
  1. Size `inst_in` (`0..58s`) and `inst_out` (`N-50s..N`) generously to cover late `45–53s` drops and early `35–45s`-from-end active-beat exits, building them directly from **100% vocal-free separated or studio instrumental stems** (+ clean sung chorus hook stems at exact mix gain).
  2. Pre-shift unmastered stems by the mastering limiter's exact lookahead (`+220 samples` = `5.0 ms` at `44.1 kHz` for `alimiter=attack=5`), fine-align (`±32 samples`), and spectrally/RMS-match (`0.00 dB` per channel) `inst_in` and `inst_out` strictly inside verified `<-45..-80 dB` vocal-silent windows where the `0.30s` C2 quintic handoff to/from `FULL_MIX` occurs.
  3. **Vinyl Stem & Run-Out De-Popping:** Raw vinyl instrumental stems expose audible ticks/crackle when layered solo under quiet incoming intros. Apply `>1.4 kHz` 2nd-derivative opposite-wall pop healing to vinyl stems (and if an outgoing overlap ever uses a bare vinyl kick run-out, collapse it to mono and low-pass above `850 Hz` *after* handoff EQ matching).

### 4. Dual-Mode Tempo/Phase Lock, Un-Muffled Pre-Drop Riser & Loudness Continuity
- Pre-trim all source masters to uniform EBU R128 active-body loudness (`±0.1 LU`, optionally tucking harsher-vocal tracks `0.3–0.4 LU` gentler), keeping `85%+` of every song at bit-pure `1.0000x` native playback speed.
- **Mode 1 — Drop-Locked Beat-Match (`|BPM_A - BPM_B| <= 14 BPM`):**
  - Glide Track A (`4.0s` pre-overlap) and Track B (`4.5s` post-drop) smoothly to `BPM_mid = 0.5*(BPM_A + BPM_B)` via continuous cubic-spline varispeed integration `tau[k] = sum_{j<k} r[j]` (zero phase-vocoder transient smear), and phase-align pulses via circular beat-interval cross-correlation (`[-0.5*T_beat, +0.5*T_beat]`).
  - Split at `190 Hz` (8th-order zero-phase Linkwitz-Riley) and drive Track A's 4x4 kick across the first `55–75%` of Track B's buildup before sweeping Track A out through a DJM high-pass + tempo-synced stereo dub-echo wash (`u = 0.54..0.84`), creating classic pre-drop tension so Track B's `u = 1.00` main kick drop hits at full sub-bass impact.
- **Mode 2 — Complementary Cross-Filter -> Drop (`|BPM_A - BPM_B| > 14 BPM` or harmonic key mismatch):**
  - Sweep Track A out earlier (`u = 0.24..0.78`) through a multi-octave zero-phase DJM high-pass (`45 -> 175 -> 430 -> 980 Hz`) + stereo dub wash while opening Track B through a Moog-style low-pass riser (`420 -> 1400 -> 4100 -> 22000 Hz`).
  - **CRITICAL PRE-VOCAL RISER RULE:** Cap Track B's low-pass riser completion at `u_end <= u_voc_b - 0.04` (where `u_voc_b` is the normalized overlap position of Track B's pre-drop hype vocal entrance) so incoming spoken hype callouts are **100% open and un-muffled**.
- Normalize overlap mid/high curves for constant short-term power (`1s_RMS` floor never dipping below `-25 dB`) and guard overlap blocks with a `4x`-oversampled true-peak ceiling (`-1.15 dBTP`).

### 5. Long-Form Audio, Slim `1080p` MP4 & Chapter Tracklist Packaging
- **320 kbps CBR MP3:** Encode via `libmp3lame -b:a 320k -q:a 0`, then mux cover artwork losslessly (`-c copy -id3v2_version 3`).
- **Slim Static-Cover `1080p` MP4 (Avoid `1+ GB` Short-GOP Bloat):**
  - Do **not** put text/words on generated album covers unless explicitly requested.
  - Never use short keyframe intervals (`-g 8` at `2 fps` writes `~950` full `1080p` keyframes = `~900 MB` of redundant static video!). Encode static covers with `-loop 1 -framerate 1 -vf "scale=1920:1080:flags=lanczos" -c:v libx264 -tune stillimage -preset medium -crf 20 -g 30 -pix_fmt yuv420p -movflags +faststart` + `320–384 kbps` AAC (`~200–320 MB` for 1 hour with identical `1080p` sharpness and instant scrubbing).
- **Chapter Tracklist `.txt`:** When total duration `>= 1:00:00`, format all chapter timestamps as `H:MM:SS` starting with `0:00:00`, place chapter marks at `~65%` of each overlap (right on the pre-drop handoff), omit redundant artist prefixes on single-artist mixes, and ensure **zero `<` or `>` characters**.
