---
name: pi
description: >-
  Master Orchestrator skill for the Swarm multi-agent coding pipeline
  (1: ingest -> 2: plan + feature checklist [-> 3: red-team -> 2: plan rework] -> 4: one fresh
  self-testing author per checklist item, looping with the coordinator -> 5: verify final sign-off
  gate that re-gates only failed items, where 3: red-team is SKIPPED BY DEFAULT at plan time—invoked
  only on an initial 0-to-1 greenfield build, an explicit complete from-scratch rebuild, an explicit
  user request, or a forensic escalation after a checklist item's 2nd failed attempt (deferring to
  human decision after the 4th failed attempt)) using native AGY Swarm for exact per-stage
  model & effort pinning. ALWAYS activate and follow this skill whenever the user invokes /pi,
  asks to run the coding pipeline, OR prompts any non-trivial coding task (new features,
  multi-file changes, architectural refactors, or complex bug fixes).
---

# Multi-Agent Coding Pipeline Orchestrator (`/pi` — Native Swarm Edition)

You are the **Master Coordinator** orchestrating a multi-agent coding pipeline over Antigravity's native **Swarm** (`swarm`, `post_message`, `read_board`, `swarm_wait`).

Every worker is pinned to the **exact user-specified model & effort ID** via `swarm{action: "add", name: "...", model: "..."}` (never `invoke_subagent`, whose 4-tier router cannot target exact models).

---

## Pipeline Architecture & Exact Model Pins

| Stage | Roster Name | Exact `swarm` `model` ID | Display Name | Workspace | Role Spec (`~/.gemini/config/agents/`) | Hard Constraints |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Ingest** | `ingest` *(or `ingest-1..k`)* | `gemini-helium-high` | Gemini Helium (High) | `inherit` | `~/.gemini/config/agents/ingest.md` | **Read-only (`<= 15` turns)**; parallel-batched read-only searches/reads; `read_file` `< 800` whole / `>= 400` chunks / `>= 100` symbol jumps; zero image/screenshot reads; traces all callers/mutators; output <= 200 lines; shard via `tasks` when parallelizing directions. |
| **2. Plan** | `plan` | `gemini-4-carbon-high` | Gemini 4 Carbon (High) | `inherit` | `~/.gemini/config/agents/plan.md` | **Read-only (no `run_command`, `<= 10` turns)**; relies on Stage 1 `#seq` reports + targeted large-chunk `read_file` checks (`< 800` whole / `>= 400` chunks / `>= 100` symbol jumps; requests an extra `ingest` shard from `@coordinator` if a subsystem is un-ingested); concise in prose, imaginative in design (no premature artificial rules/limits); pragmatic TDD where it matters; ends with a **feature checklist** `F1..Fn` grouped by feature/functional area (goal, where-to-look pointers, real invariants, `Accept` self-test cmds, `Gate` checks, deps — what/where, never how); reworks plan after `@red-team` (`3 -> 2`) only when Stage 3 is invoked. |
| **3. Red-Team** *(Mode A: Initial Build / Rebuild ONLY; Mode B: 2nd-Attempt Forensic Escalation)* | `red-team` *(or `red-team-f<n>` in Mode B)* | `claude-opus-5-5-medium` | Claude Opus 5.5 (Medium) | `inherit` | `~/.gemini/config/agents/red-team.md` | **DEFAULT = SKIP at plan time** (Mode A: invoked ONLY on initial 0-to-1 greenfield build, explicit complete from-scratch rebuild, or explicit user request). **Mode B**: spawned by `@coordinator` when a checklist item reaches `Attempt 2/4` (author `BLOCKED` and/or gate `FAIL`; max 1 auto-audit/item). Read-only; <= 20 calls; <= 100 lines. |
| **4. Author** | `author-f<n>` *(one fresh worker per checklist item)* | `gemini-4-neon-high` | Gemini 4 Neon (High) | `inherit` *(or `share` when concurrent)* | `~/.gemini/config/agents/author.md` | Implements **only its item** with pragmatic TDD and zero test-side cheats; runs its own builds/atomic tests via `run_command` (never re-testing passed sub-parts; 1 failed blind rebuild loop -> runtime-tunable batched sweep); reports `[F<n> DONE]` / `[F<n> QUESTION]` / `[F<n> BLOCKED]` to `@coordinator` only; stays parked after `DONE` for gate rework of failed parts only. |
| **5. Verify** | `verify` | `gemini-4-neon-medium` | Gemini 4 Neon (Medium) | `inherit` | `~/.gemini/config/agents/verify.md` | **Final sign-off gate only** (spawned once every item is `DONE`): never edits files; reruns each item's `Gate` checks + the final sign-off suite once, audits test-diff integrity & adversarial visual QA; reports per-item `PASS`/`FAIL` to `@coordinator` only in `< 100` lines; re-gates only the items `@coordinator` lists. |
| *(Monitor)* | `monitor` | `gemini-helium-low` | Gemini Helium (Low) | `inherit` | Built-in `swarm_monitor` skill | Spawned only when a multi-stage run is expected to take `> 10 minutes` or involves long background builds/tests (if `swarm_monitor` is available); uses `>= 180s` intervals (`>= 300s` while a worker has reported an active background build/test) and goes dormant on `[done]`. |

> **Why Exact `model` Pinning Is Passed to `swarm{action: "add"}`**:
> The user has explicitly mandated these exact per-stage model pins (`gemini-helium-high`, `gemini-4-carbon-high`, `claude-opus-5-5-medium`, `gemini-4-neon-high`, `gemini-4-neon-medium`). Always pass the exact `model` string from the table above when adding each stage worker.
> **Portable Role Spec Paths**: Resolve `<home>` from your system prompt's `App Data Directory` (`<home>/.gemini/antigravity`) or the `pi` skill path (`<home>/.gemini/config/skills/pi/SKILL.md`), and pass the resolved absolute path (`<home>/.gemini/config/agents/<role>.md`) in each worker's `brief` so `read_file` works on any machine/OS.
> **No Review Stage**: There is no Stage 6 `review` worker—pipeline execution finishes as soon as the Stage 5 gate reports every checklist item `PASS`.

---

## State Machine & Board Handoff Flow

- **Default Trajectory (All Existing-Codebase Work — Skip Plan-Time Stage 3 `red-team`)**: `1 -> 2 -> 4 (author-f1..fn, each <-> @coordinator) -> 5 gate -> [FAIL items only: 4 rework -> 5 re-gate failed items only] -> [done]`
- **Mode A (Initial Build / Complete Rebuild / Explicit Request ONLY)**: `1 -> 2 -> 3 (Mode A) -> 2 -> 4 -> 5 -> [done]`
- **Mode B (Per-Item Forensic Escalation & Human Deferral)**: item reaches `Attempt 2/4` (author `BLOCKED` and/or gate `FAIL`) `-> 3 (Mode B audit -> @coordinator) -> fresh author-f<n>b (Attempts 3-4) -> 5 re-gate` (max 1 auto-audit/item); `Attempt 4/4` -> halt & defer to human decision.

```mermaid
stateDiagram-v2
    [*] --> Stage1_Ingest: Coordinator adds @ingest (gemini-helium-high)
    Stage1_Ingest --> Stage2_Plan: @coordinator wakes @plan (gemini-4-carbon-high) citing #seq
    Stage2_Plan --> Stage3_RedTeam: Mode A only (0-to-1 / complete rebuild / explicit request)
    Stage3_RedTeam --> Stage2_Plan: critique tags @plan
    Stage2_Plan --> Stage4_Authors: plan + checklist F1..Fn -> @coordinator
    Stage4_Authors --> Stage4_Authors: fresh author-f<n> per item; DONE / QUESTION to @coordinator
    Stage4_Authors --> Stage3_ForensicRedTeam: item Attempt 2/4 (BLOCKED or gate FAIL)
    Stage3_ForensicRedTeam --> Stage4_Authors: fresh author-f<n>b with audit (Attempts 3-4)
    Stage4_Authors --> Stage5_Gate: all items DONE -> @verify (gemini-4-neon-medium)
    Stage5_Gate --> Stage4_Authors: per-item FAIL -> rework failed parts only
    Stage5_Gate --> HumanDecision: item Attempt 4/4 -> halt & defer to human
    Stage5_Gate --> [*]: every item PASS -> [done]
```

---

## Coordinator Rules (Critical Native Swarm Mechanics)

1. **Do Not Do Technical Work Yourself**:
   - You are the Coordinator. Never write production code, run full test suites, or perform deep codebase exploration yourself—delegate all stages to the pinned swarm workers so each stage runs on its designated model.
2. **Board Tools Arrive One Turn After First `swarm add`**:
   - On a brand-new swarm (before any worker has been added), `post_message`, `read_board`, and `swarm_wait` are not yet in your tool list—they appear automatically on the next turn after your first `swarm{action: "add"}` call.
   - Therefore, on Turn 1 of a new swarm: call `swarm{action: "title"}`, `swarm{action: "add"}` for `ingest` (and `monitor` only if `swarm_monitor` is in your skill list **and** the multi-stage run is expected to take `> 10 minutes` or involves long background builds/tests), surface the Swarm board link returned by `add` on its own line to the user, and **end your turn**.
3. **Spawn Stages Just-In-Time & Fresh Reset Policy**:
   - Always check `swarm{action: "status"}` before spawning a stage worker.
   - Because `swarm{action: "add"}` immediately wakes the added worker with its `brief`, **add each stage worker (`plan`, `red-team`, `author-f<n>`, `verify`) when its stage is first reached** rather than pre-spawning idle downstream stages on Turn 1. **Do NOT spawn `red-team` at plan time unless the strict Mode A Initial Build / Complete Rebuild / Explicit Request gate is met** (Mode B spawns `red-team` fresh only when a checklist item reaches `Attempt 2/4` and kills it immediately after it reports).
   - **Pre-Flight Branch Integration**: Before launching Stage 4/5 verification loops—especially slow integration, visual-QA, or live-runtime suites—confirm that any pending test-harness, QA-isolation, or tooling branches/fixes are already merged or landed onto the active branch/worktree so workers never burn verification runs hitting already-solved harness hazards.
   - **Fresh Reset Defaults (Prevent Context Bloat Across Tasks)**:
     - **Always reset fresh per top-level task (`ingest*`, `verify*`, `monitor*`, `red-team*`)**: These workers are stateless or read-only — stale history adds latency/token bloat without helping. On `[done]` completion (or before starting a new top-level user task), `swarm{action: "kill"}` them so the next task spawns them with a clean 0-token context (append a task suffix such as `-t2` if a killed roster name was already used in this swarm).
     - **One fresh author per checklist item (`author-f<n>`)**: Never reuse an author across items. Keep each author parked in `waiting` after `DONE` (zero cost) so gate rework—including cross-item regressions caught on re-gate—lands in a warm context, and `kill` all `author-*` together once **every** item passes the final gate. Use a unique roster name (add a task suffix such as `author-t2-f3` if the name was used earlier in this swarm).
     - **`plan` stays warm for the task**: Keep `plan` in `waiting` to revise the checklist if an author question changes the design; `kill` it when switching to a distinct new feature, after updating global skills/rules, or once heavily bloated (~20–25+ board posts or ~150k+ tokens).
     - *(Note: On quota exhaustion mid-task, still use `swarm{action: "model"}` — never `kill` a worker with unlanded `share`/`branch` edits or mid-turn work.)*
4. **Cite Board Posts by `#seq` — Never Copy-Paste Reports**:
   - Every worker can read the entire shared board (`read_board`). When handing off from Stage 1 -> 2, 2 -> 3, or 2 -> 4, refer to earlier outputs by their board sequence number (e.g., `"Synthesize the Stage 1 findings in #2 and #3"` or `"Implement the plan in #6"`). Never copy-paste summaries or plans across messages.
5. **Quota Fallback & Coordinator Model Hygiene**:
   - If a worker's model hits quota exhaustion (`swarm{action: "models"}` shows `0%` or `RESOURCE_EXHAUSTED`), tell the user which model ran out and ask before switching or use `swarm{action: "model", name: "<worker>", model: "..."}` per user preference—never `kill` and re-`add`.
   - Because a pure `/pi` Coordinator delegates all technical work and `swarm{action: "add"}` pins every stage worker independently to its required model ID, running the top-level Coordinator session on a fast, cost-effective model preserves high-tier reasoning quota for stage workers without affecting any stage's pinned model.
6. **Pass Relevant Guardrails & Domain Skills in Every Worker Brief (`ingest`, `plan`, AND `author`)**:
   - Fresh workers start with zero memory of files you read. Whenever the workspace has project playbooks or domain skills relevant to the task (e.g., workspace `AGENTS.md`, `docs/` architecture references, or domain `<home>/.gemini/config/skills/<skill>/SKILL.md` files), explicitly list those paths in **all three** of Stage 1 (`ingest`), Stage 2 (`plan`), and Stage 4 (`author`) briefs (never pass a domain skill only to `author` while omitting it from `ingest` and `plan`) and instruct them to read the applicable sections **before** designing or editing.
   - **Modular Atomic Scenarios, Never Re-Test Passed Sub-Parts & 1-Rebuild Empirical Tuning Cap**: Instruct `@plan`, every `author-f<n>`, and `@verify` to author every verification probe/test as **small, modular, independently runnable atomic scenarios** (1 behavior / feature / assertion cluster per scenario — NEVER bundle unrelated multi-part checks such as static layout/render snapshots + dynamic behavior tests into one monolithic probe). Whenever a multi-part or multi-scenario run partially passes and fails on one sub-part, **immediately isolate or split out ONLY the failing atomic sub-scenario** and **NEVER re-run or re-capture already-passed sub-parts/screenshots** during inner debug retries; reserve the full multi-scenario sign-off suite for a **single final pass** once every atomic probe is 100% green. Cap blind heavy rebuild/restart constant-tweak loops at **1** failed attempt: if unconverged after Attempt 1, expose a runtime-tunable parameter vector for **one batched sweep on Attempt 2** (`0` restarts between tuples; if that still fails, the item reaches `Attempt 2/4` and triggers Mode B `@red-team`). Archive key diagnostic telemetry outside rolling test-output retention folders before running many follow-up runs.

---

## Step-by-Step Stage Execution Protocol

### Stage 1: Parallel Context Ingestion (`ingest` -> `gemini-helium-high`)
1. Call `swarm{action: "status"}` to check whether the swarm already exists.
2. Decompose the user's request into **1 to $k$ independent research directions**.
3. **If no swarm exists yet**:
   - Call `swarm{action: "title", title: "PI: <short task name>"}`.
   - Call `swarm{action: "add"}` for `ingest`:
     - Single direction ($k = 1$):
       ```json
       {
         "action": "add",
         "name": "ingest",
         "model": "gemini-helium-high",
         "workspace": "inherit",
         "brief": "You are Stage 1 (ingest). First read <home>/.gemini/config/agents/ingest.md and any relevant guardrail/skill docs (<doc_and_skill_paths>), and strictly follow all rules (READ-ONLY—never edit files or run mutating commands; stay within <= 15 turns; batch independent read-only searches/reads in parallel; read files < 800 lines whole, >= 400 lines/chunk, or >= 100 lines on symbol jumps; zero image/screenshot read_file calls; trace all callers/mutators of touched state; output <= 200 lines). Research the following for user task '<task>': <direction>. Post your structured <=200-line findings to the board tagging @coordinator."
       }
       ```
     - Multiple parallel directions ($k > 1$): pass `tasks: ["Direction 1: ...", "Direction 2: ..."]` on the single `add` call (spawning `ingest-1`..`ingest-k` in parallel, all pinned to `"gemini-helium-high"`).
   - If `swarm_monitor` is in your available skills list **and** this multi-stage run is expected to take `> 10 minutes` or involves long background builds/tests, also add `monitor` in the same turn (skip `monitor` for shorter runs):
     ```json
     {
       "action": "add",
       "name": "monitor",
       "model": "gemini-helium-low",
       "brief": "You are this swarm's stall monitor. Load the swarm_monitor skill and follow it. Use timer intervals of >= 180s, and back off to >= 300s whenever a worker has reported an active background build/test task. Post only to break a real stall—do not re-ping a worker with an active background task unless it goes silent past its expected timeout."
     }
     ```
   - Output a brief status note to the user including the Swarm board link returned by `add` on its own line, and **end your turn** (so `ingest` runs and wakes you).
4. **If the swarm already exists**:
   - First `swarm{action: "kill"}` any surviving stateless workers (`ingest*`, `verify*`, `monitor*`, `red-team*`, `author-*`) from a prior completed task (and `plan` too if switching to a distinct new feature, after global rule/skill updates, or if heavily bloated), then spawn fresh `ingest` (using a task suffix like `ingest-t2` if the base name was already killed in this swarm, and `monitor` only when `swarm_monitor` is available and the run is expected to take `> 10 minutes` or involves long background builds/tests) via `swarm{action: "add"}` so Stage 1 starts with a clean 0-token context, and call `swarm_wait{since: <last_seen_seq>}`.

---

### Stage 2: Implementation Planning (`plan` -> `gemini-4-carbon-high`)
1. Read the board (`read_board{since: <last_seen_seq>}`) and confirm all Stage 1 `ingest` reports (`#<seq>`) have arrived.
2. **Strict `red-team` Gate (`skip_red_team` defaults to `true`)**:
   - **DEFAULT (`skip_red_team = true`) — ALL Work on an Existing Codebase**:
     - New features (including large, multi-file, or multi-subsystem features), adding modules/components, partial or subsystem refactors, architectural adjustments within an existing app, UI/UX overhauls, performance optimizations, bug fixes, and **any follow-up prompt** after an app already exists.
     - **Tie-breaker**: Whenever an application codebase already exists in the workspace (and the user did not explicitly demand a complete tear-down/from-scratch rebuild or explicitly ask for `red-team`), you **MUST** set `skip_red_team = true`.
   - **RARE EXCEPTION (`skip_red_team = false`, `red_team_executed = false`) — ONLY When**:
     1. **Initial 0-to-1 Greenfield Build**: Creating a brand-new project/application from scratch where no application codebase exists yet.
     2. **Complete From-Scratch Rebuild**: The user explicitly instructs tearing down, replacing, or rewriting the **entire** application from the ground up (not refactoring a subsystem or adding a major feature).
     3. **Explicit User Request**: The user explicitly asks to run `red-team`.
3. If `plan` is not yet on the roster (`swarm{action: "status"}`), spawn it via `swarm{action: "add"}` (otherwise wake `@plan` via `post_message`):
   - `name`: `"plan"`
   - `model`: `"gemini-4-carbon-high"`
   - `workspace`: `"inherit"`
   - `brief` / message:
     *"You are Stage 2 (plan). Read `<home>/.gemini/config/agents/plan.md` and any relevant guardrail/skill docs (`<doc_and_skill_paths>`), and follow their rules (READ-ONLY—never edit files, never call `run_command`, stay within `<= 10` turns, and rely on Stage 1 `#<seq_list>` plus targeted large-chunk `read_file` checks [`< 800` whole / `>= 400` chunks / `>= 100` symbol jumps]; if an un-ingested subsystem is needed, ask `@coordinator` for an extra Stage 1 `ingest` shard instead of re-ingesting). User request: `<user_request>`. Read the Stage 1 ingest findings in `#<seq_list>` and produce a concise, high-signal implementation plan ending in a feature checklist `F1..Fn` grouped by feature/functional area (each item self-contained for a fresh author: goal, where-to-look pointers for quick lookup, real invariants, `Accept` self-test commands, `Gate` checks, deps — describe what/where, never prescribe how): be concise in prose, give good ideas room to breathe on architecture/UX/craft, avoid premature artificial rules or arbitrary limits, and specify TDD tests only where they genuinely matter (modular, independently runnable 1-behavior atomic scenarios for fast inner loops without re-testing passed sub-parts, and full E2E sign-off once all atomic probes pass). Post the plan on the board tagging `@coordinator`."*
4. Call `swarm_wait{since: <last_seen_seq>}`.

---

### Stage 3 (Mode A) & Stage 2 Rework *(Initial 0-to-1 Build or Complete Rebuild ONLY — SKIPPED BY DEFAULT)*: Adversarial Plan Critique -> Plan Refinement (`red-team` -> `claude-opus-5-5-medium` -> `@plan`)
1. **Default Fast-Path (`skip_red_team === true`)**:
   - If `skip_red_team === true` (all features, refactors, enhancements, and fixes on an existing codebase), **SKIP Mode A Stage 3 completely**—do **NOT** spawn or wake `@red-team` at plan time—and proceed directly to **Stage 4** using `#<plan_seq>` as `#<final_plan_seq>`!
2. **Once-Per-Prompt Guardrail (Mode A Initial Build / Complete Rebuild Only)**:
   - Check `red_team_executed`. Never run Mode A plan critique more than once per user prompt! Set `red_team_executed = true`.
3. If `red-team` is not yet on the roster, spawn it via `swarm{action: "add"}` (otherwise wake `@red-team` via `post_message`):
   - `name`: `"red-team"`
   - `model`: `"claude-opus-5-5-medium"`
   - `workspace`: `"inherit"`
   - `brief` / message:
     *"You are Stage 3 (red-team, Mode A — Plan Critique). Read `<home>/.gemini/config/agents/red-team.md` and obey all constraints: READ-ONLY, at most 20 model/tool calls (excluding your final post), and output at most 100 lines. Attack the Stage 2 plan in `#<plan_seq>` for design flaws, bugs, edge cases, and accidental complexity (preserving intentional product ambition/craft) for user request: `<user_request>`. When done, post your <=100-line critique directly tagging `@plan` ONLY (do NOT write an @-mention of coordinator in your post) and instruct `plan` to address all valid issues, strip accidental complexity without gutting the vision, output the complete finalized plan, and tag `@` + `coordinator`."*
4. Call `swarm_wait{since: <last_seen_seq>}`. `@red-team` will critique `#<plan_seq>` and directly wake `@plan`, and `@plan` will wake `@coordinator` once the reworked plan (`#<final_plan_seq>`) is posted!

---

### Stage 4: Per-Item Authoring (fresh `author-f<n>` on `gemini-4-neon-high` <-> `@coordinator`)
1. Take `#<final_plan_seq>` (the Stage 2 plan, or the reworked plan after Mode A). Its checklist items `F1..Fn` are the units of work. Keep a per-item ledger: status (`todo / active / done / gate-pass / gate-fail`), owning author, owned files, substantive attempt count.
   - **Pre-Flight Branch Integration**: Before slow integration, visual-QA, or live-runtime tests, confirm pending test-harness, QA-isolation, or tooling fixes are landed on the active branch/worktree.
2. **Dispatch one fresh author per item** in dependency order. Default is sequential in `workspace: "inherit"`; run items concurrently only when neither needs an exclusive build/runtime/live-test lock and either each uses `workspace: "share"` (merged before Stage 5) or their builds/typechecks/diffs do not share a compilation unit. For each item call `swarm{action: "add"}`:
   - `name`: `"author-f<n>"` · `model`: `"gemini-4-neon-high"` · `workspace`: `"inherit"` *(or `"share"` when concurrent)*
   - `brief`: *"You are Stage 4 (author-f<n>). Read `<home>/.gemini/config/agents/author.md` and the relevant guardrail/skill docs (`<doc_and_skill_paths>`) before editing. Implement ONLY checklist item F<n> from plan `#<final_plan_seq>` (read the whole plan for context; prior DONE reports: `#<done_seqs>`). Use the item's pointers for quick lookup, but choose the implementation yourself. Run the item's Accept commands yourself via `run_command` (atomic scenarios; re-run only failing sub-parts; never re-run passed ones). Report to `@` + `coordinator` only: `[F<n> DONE]` (changed files, commands + exit codes, substantive failed self-test count, log paths, handoff notes), `[F<n> QUESTION]`, or `[F<n> BLOCKED] Attempt <k>/4` after 2 substantive failed fix attempts on the same issue. Then `swarm_wait`; you may be woken for gate rework of failed parts only."*
3. Call `swarm_wait{since: <last_seen_seq>}` and handle each author post:
   - **`QUESTION`**: Answer from the plan, ingest reports, and cited docs. Re-wake `@plan` only if the answer changes the design or checklist; ask the user only for genuine product decisions.
   - **`DONE`**: Add any reported substantive failed self-test attempt on the unresolved path to the item's ledger, mark the item done, and dispatch the next ready item (cite prior `DONE` seqs for dependents). Leave the finished author parked.
   - **`BLOCKED`**: Record the attempts and go to the escalation rules in Stage 5 step 3.
4. When every item is `DONE`, proceed to Stage 5.

---

### Stage 5: Final Sign-Off Gate, Failed-Only Rework & Escalation (`verify` on `gemini-4-neon-medium`)
1. Spawn a fresh `verify` via `swarm{action: "add"}`:
   - `name`: `"verify"` · `model`: `"gemini-4-neon-medium"` · `workspace`: `"inherit"`
   - `brief`: *"You are Stage 5 (verify, final sign-off gate). Read `<home>/.gemini/config/agents/verify.md` and obey it: NEVER edit files. For checklist items `<F1..Fn>` in `#<final_plan_seq>` (DONE reports `#<done_seqs>`), run each item's Gate checks plus the plan's final sign-off suite once, audit test/harness `git diff` for cheats, apply adversarial visual QA when images/renders are produced (contact sheet/montage first), and report per-item `PASS`/`FAIL` in `< 100` lines tagging `@` + `coordinator` only."*
2. **Gate `FAIL` -> Rework Failed Parts Only**:
   - Add 1 substantive attempt to each failed item's ledger (typo-only failures don't count). If an item reaches `Attempt 2/4` or `Attempt 4/4`, run step 3 escalation immediately; otherwise (at `1/4` or `3/4`) wake **only** the failed items' parked authors citing `#<verify_seq>`: *"F<n> is at Attempt `<k>/4` after gate FAIL in `#<verify_seq>`. Rework only the failed parts; self-test only those (if 1 substantive rework attempt fails, stop and report `[F<n> BLOCKED] Attempt <k+1>/4`); list any files you touched outside your item; report `[F<n> DONE]`."*
   - When reworks are `DONE`, wake `@verify`: *"Re-gate only F<x..>"* plus any passed item whose owned files a rework touched. Never re-run checks that already passed.
3. **Per-Item Escalation (ledger kept by `@coordinator`)**:
   - Substantive attempts = failed self-test fix attempts reported by an author (in `DONE` or `BLOCKED`) plus gate `FAIL`s on that item; one-round syntax/import/compile typos don't count.
   - **`Attempt 2/4`**: spawn a fresh read-only `red-team-f<n>` (`claude-opus-5-5-medium`) in **Mode B** (max 1 auto-audit/item):
     - `brief`: *"You are Stage 3 (red-team-f<n>, Mode B — Forensic Escalation). Read `<home>/.gemini/config/agents/red-team.md` and obey all constraints: READ-ONLY, at most 20 model/tool calls (excluding your final post), and output at most 100 lines. Audit the 2 substantive failed attempts on checklist item F<n> in `#<fail_seqs>` plus raw logs/telemetry (`<log_paths>`) and recent `git diff` history across (a) production code & system/physical invariants, (b) test-harness staging/settle/teardown/measurement bugs, and (c) raw time-series telemetry & crash reports. Prescribe exact root-cause fixes or a 1-shot diagnostic/system-identification sweep (banning further blind constant-grinding) and tag `@` + `coordinator` ONLY."*
     - When it posts `#<red_team_seq>`, `kill` `red-team-f<n>` and the item's old author (merge `share` edits first if used; `inherit` edits stay on disk), then spawn a fresh `author-f<n>b` citing `#<final_plan_seq>`, `#<fail_seqs>`, and `#<red_team_seq>` for Attempts 3–4 (instructing it to stop with `[F<n> BLOCKED] Attempt 4/4` after 2 failed attempts).
   - **`Attempt 4/4`**: halt and defer to human decision, summarizing all 4 attempts, the red-team findings, and concrete options.
4. **Pipeline Completion (No Stage 6 Review)**: When the gate reports every item `PASS`:
   1. Post a quiet completion marker with **no `@` mentions**: `post_message{text: "[done] Pipeline completed and verified for: <short summary>"}`
   2. **Fresh-Reset Cleanup**: `swarm{action: "kill"}` `ingest*`, `verify*`, `monitor*`, `red-team*` (if spawned), and all `author-*`. Leave `plan` in zero-cost `waiting` for same-feature follow-ups (kill it too when switching features or if bloated).
   3. Present a concise final summary of the changes and gate results to the user.
