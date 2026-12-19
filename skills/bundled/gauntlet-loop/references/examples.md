# Gauntlet Loop — Portable Examples

Four complete filled prompts demonstrating how the template adapts to greenfield visual UI, technical writing, code + benchmark, and MVP polish / v1 → v2 with brand constraints.

## 1. Greenfield Visual UI Goal

```
Build a landing page for a running brand. Athletic, peak performance, dark and green, energetic, aimed at young active runners. It needs to feel alive, responsive, and unmistakable.

The bar is Nike's current running campaign page. Pre-flight capture the real live page at identical desktop and mobile viewports before writing code; if anti-bot gates, login walls, or network errors block capture, stop and ask for another fetchable bar. Before Round 1, create a small reproducible screenshot harness so every round captures identical viewports.

Split this into the smallest independently judgeable pieces: hero, motion, typography, color system, imagery, interaction, and mobile layout. Run coupled pieces sequentially with a single owner; parallelize only independent pieces in isolated workspaces. For each piece, launch a Builder and a separate fresh-context Harsh Critic; keep the Critic at least as capable as the Builder. Stage desktop and mobile pairs together with blind_pair.py so the Critic only sees neutral option_A and option_B bundles. Require a binary A or B pick (no 1-10 scores) and the single biggest remaining gap, then record reveal with --gap.

On Round 2+, if the bar wins, stage Candidate(N) against Best_So_Far with --mode regression --round N and promote only if it wins blind. Stop each piece on a blind win, after 5 rounds, or after 2 identical gaps in a row, handing back the best candidate plus remaining gap for human sign-off. Finish with a full integration gate covering build, types, accessibility, and responsive layout, and generate blind_pair.py report.
```

## 2. Non-Visual Writing Goal

```
Write a 2000-word explainer on vector databases for curious readers who are smart but not software engineers.

The bar is Julia Evans' published technical writing. Pre-flight fetch three of her actual published posts before drafting a line; if fetching fails, stop and ask for an accessible substitute bar. Before Round 1, set up a quick word-count and excerpt-extraction check so every round produces comparable samples.

Split this into the smallest independently judgeable pieces: opening hook, core concept explanations, diagrams, analogies, and ending. For each piece, launch a Writer and a separate fresh-context Harsh Critic; keep the Critic at least as capable as the Writer. Strip bylines and stage both excerpts with blind_pair.py so the Critic only inspects neutral option_A and option_B markdown files. Require a binary A or B pick (no scores) and the single biggest remaining gap, then record reveal with --gap.

On Round 2+, if the bar wins, stage Candidate(N) against Best_So_Far with --mode regression --round N and promote only if it wins blind. Stop each piece on a blind win, after 4 rounds, or after 2 identical gaps in a row, handing back the best draft plus remaining gap for human sign-off. Finish with an integration gate verifying word count (~2000 words), flow, terminology consistency, and clarity, and generate blind_pair.py report.
```

## 3. Code + Benchmark Goal

```
Build a fast CLI tool that reads NDJSON structured logs from stdin or files and renders readable, color-coded output with graceful handling of malformed lines.

The bar is pino-pretty's actual output quality and its throughput benchmark on 100k log lines. Pre-flight fetch the real pino-pretty repository and capture sample rendered outputs plus baseline benchmark numbers before writing code; if blocked, stop and ask for another fetchable bar. Before Round 1, create a reproducible benchmark and sample-output harness running the exact same 100k-line input each round.

Split this into independently judgeable pieces: CLI ergonomics and flags, line formatting and timestamp/level alignment, malformed-line resilience, and streaming throughput. For each piece, launch a Builder and a separate fresh-context Harsh Critic; keep the Critic at least as capable as the Builder. Stage comparable output files with blind_pair.py so the Critic only sees neutral option_A and option_B files. Require a binary A or B pick (no scores) using both readability and benchmark numbers, plus the single biggest remaining gap, then record reveal with --gap.

On Round 2+, if the bar wins, stage Candidate(N) against Best_So_Far with --mode regression --round N and promote only if it wins blind. Stop each piece on a blind win matching or beating baseline throughput, after 5 rounds, or after 2 identical gaps in a row, handing back the best build plus remaining gap for human sign-off. Finish with an integration gate covering unit tests, edge cases, types, build, and end-to-end CLI benchmark, and generate blind_pair.py report.
```

## 4. MVP Polish / Overdrive Goal (v1 → v2 with Brand Constraints)

```
Polish and upgrade our existing SaaS pricing page in src/pages/Pricing.tsx while strictly preserving our approved brand palette, logo, typography family, tier structure, and legal billing copy.

The bar is Linear's live pricing page. Pre-flight capture Linear's real page at identical desktop and mobile viewports before touching code; if blocked, stop and ask for another fetchable bar. Before Round 1, create a reproducible screenshot script capturing both desktop and mobile views at matching dimensions.

Split the polish into independently judgeable pieces: hero and toggle hierarchy, tier comparison cards, feature matrix readability, FAQ clarity, and mobile spacing. Run coupled pieces sequentially with a single owner; parallelize only independent pieces in isolated workspaces. For each piece, launch a Builder and a separate fresh-context Harsh Critic; keep the Critic at least as capable as the Builder. Stage desktop and mobile pairs together using blind_pair.py so the Critic only sees neutral option_A and option_B bundles. Require a binary A or B pick (no 1-10 scores), automatic failure on any brand or copy violation, and the single biggest remaining gap, then record reveal with --gap.

On Round 2+, if the bar wins, stage Candidate(N) against Best_So_Far with --mode regression --round N and promote only if it wins blind. Stop each piece on a blind win, after 4 rounds, or after 2 identical gaps in a row, handing back the best candidate plus remaining gap for human sign-off. Finish with a full integration gate covering types, build, tests, accessibility, and cohesive full-page review, and generate blind_pair.py report.
```
