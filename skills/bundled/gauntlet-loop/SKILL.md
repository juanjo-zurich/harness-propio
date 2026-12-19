---
name: gauntlet-loop
description: >-
  Turns any goal into a short, paste-ready Antigravity "gauntlet loop" prompt
  supporting both greenfield builds and MVP/v1 polish with non-negotiable brief
  constraints, a real fetchable bar, an evidence harness, fresh-context harsh
  critic subagents, sequential single-owner or isolated-workspace execution,
  truly blind single- or multi-view A/B staging, a blind regression guard,
  configurable round caps, human hand-off, an integration gate, and a
  post-reveal HTML report. Triggers on "/gauntlet-loop", "gauntlet loop",
  "gauntlet this", "make a gauntlet prompt", "loop until it beats X", or
  "bucle gauntlet".
license: CC-BY-4.0
compatibility: Requires Python 3.9+ (stdlib only) for blind_pair.py; designed for Google Antigravity and compatible Agent Skills clients.
metadata:
  author: harness-propio
  version: "2.1.0"
  upstream: robonuggets/gauntlet-loop
---

# Gauntlet Loop (Multi-Agent Portable Edition)

You receive a goal. You return **one short prompt** ready to paste into a fresh agent session. You do not do the build work during the prompt-generation step unless the user tells you to run it here.

## Flow

1. **Read the goal and pick the mode.** Identify whether this is **Greenfield** (`Build ...`) or **MVP Polish / Overdrive** (`Polish/Upgrade existing v1 ...`, recommended for client or brand work so the loop refines an approved foundation instead of drifting). Capture any non-negotiable brand/brief constraints, measurable metrics, or custom round cap (default is 5 rounds per piece).
2. **Set the bar.** If the user already supplied a concrete reference (URL, repo, or local multi-file reference set such as photos + floorplans), keep it. Otherwise, offer **2 or 3 candidate bars**, one line each (include a measurable half when applicable), and **stop** until the user picks one. Do not write the prompt yet.
3. **Write the prompt.** Emit one paste-ready block (140–210 words, plain paragraphs, no internal headings or bullet lists) with no preamble and no trailing commentary. Reference `skills/gauntlet-loop/scripts/blind_pair.py` (relative to the installed skills directory, e.g. `~/.gemini/config/skills/gauntlet-loop/scripts/blind_pair.py`, `~/.claude/skills/gauntlet-loop/scripts/blind_pair.py`, or `<workspace>/.agents/skills/gauntlet-loop/scripts/blind_pair.py`).
4. **Offer to run it.** Append one flat line right under the prompt: `I can run this here.` (For long unattended runs in a fresh session, the user can combine the prompt with `/goal`.)

If the user asks you to run it here, become the lead orchestrator and execute the prompt you wrote using the safeguards below.

## The Bar, Pre-Flight Fetch & Evidence Harness

Every bar must pass three tests:

- **Named.** A specific shipped product, page, repo, published piece, or local reference set — never a category such as "award-winning design".
- **Fetchable.** The agent can actually capture, read, open, or execute it.
- **Comparable.** Both artifacts can sit side by side so a blind judge can pick one.

**Mandatory pre-flight fetch:** before decomposing or launching any builder, fetch or capture the real bar artifact(s). If access is blocked by login, CAPTCHA/anti-bot protection, paywall, or network failure, **stop immediately** and ask the user for another fetchable bar. Never hallucinate a comparison against a description.

**Evidence harness first:** for UI, 3D, interactive, or benchmark goals, build and verify a minimal reproducible capture or benchmark script before Round 1 so every round generates identical, comparable evidence (same viewports, camera angles, inputs, or dataset).

**MVP / brand brief guardrail:** pass non-negotiable brand, design-system, and brief constraints to both Builder and Critic. Visually flashy outputs that drift off-brief fail automatically.

**Sequential single-owner vs isolated workspace:** run pieces **sequentially** with a single owner whenever they touch shared files, styles, or state. Fan out in parallel only for genuinely independent pieces using isolated working copies.

## Blind Staging Helper

When executing the loop, stage every critic comparison with [scripts/blind_pair.py](./scripts/blind_pair.py):

1. **Stage single artifact:**
   `python3 <skill-dir>/scripts/blind_pair.py stage --bar <ref_file> --candidate <our_file> --out-dir .blind-staging --label <piece> --round <n>`
2. **Stage multi-view bundle** (repeat `--bar` and `--candidate` in matching order):
   `python3 <skill-dir>/scripts/blind_pair.py stage --bar ref-desktop.png --bar ref-mobile.png --candidate our-desktop.png --candidate our-mobile.png --out-dir .blind-staging --label <piece> --round <n>`
3. **Blind hand-off:** pass **only** `option_a` / `option_b` (or `option_a_files` / `option_b_files`) from stdout to the fresh-context Critic subagent. Do **not** share the manifest path, `localhost` URLs, source paths, round count, or builder effort.
4. **Reveal & persist gap:**
   `python3 <skill-dir>/scripts/blind_pair.py reveal --manifest <manifest> --winner <A|B> --gap "<single biggest gap>"`
5. **Blind regression guard** (Round 2+, whenever the bar wins): compare the new round against the previous best candidate using `--mode regression` (`--bar` = `best_so_far`, `--candidate` = `round_N`). Promote `round_N` to `best_so_far` **only** if it wins blind:
   `python3 <skill-dir>/scripts/blind_pair.py stage --bar <best_so_far> --candidate <round_N> --mode regression --round <n> --out-dir .blind-staging --label <piece>`
6. **Post-reveal HTML report:**
   `python3 <skill-dir>/scripts/blind_pair.py report --out-dir .blind-staging`
7. **Cleanup** (add `--keep-report` to retain `report.html` for human review):
   `python3 <skill-dir>/scripts/blind_pair.py clean --out-dir .blind-staging --keep-report`

## What Breaks a Gauntlet Loop

- **Vague or unfetchable bar.** Pre-flight fetch real artifacts before Round 1.
- **Off-brief greenfield drift.** Pass non-negotiable constraints to both Builder and Critic.
- **Parallel shared-state collisions.** Use sequential single-owner passes or isolated workspaces.
- **Self-judging builder or weakened critic.** Always use a fresh-context Critic at least as capable as the Builder.
- **Leaky A/B labels.** Always stage through `blind_pair.py`.
- **Silent round-over-round regressions.** Use `--mode regression` before promoting Round 2+ candidates.
- **Numeric scores.** Force a binary A/B pick plus the single biggest gap.
- **Missing round cap, stall check, or integration gate.** Cap at 5 rounds, stop on 2 identical gaps, and finish with an integration gate plus `blind_pair.py report`.

## References & Attribution

- See [references/examples.md](./references/examples.md) for four filled examples.
- Licensed under **CC BY 4.0**. Original Gauntlet Loop technique by [Matt Shumer](https://github.com/mshumer) ([Claude of Duty](https://github.com/mshumer/Claude-of-Duty)). Original Claude Code skill packaging by Jay E at [RoboNuggets](https://robonuggets.com) (`robonuggets/gauntlet-loop`).
