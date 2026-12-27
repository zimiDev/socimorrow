# SociMorrow v1.0 launch kit

**Review candidate — no social posts are authorized by this document.** Updated 2026-12-27.

## Positioning
SociMorrow is an open-source AI Decision Lab for comparing strategies with replicated multi-agent experiments on synthetic populations. The core is offline by default; no API keys are required. The browser demo is reduced and rule-based; the full local lab provides persistence, what-if sweeps, evidence-linked reports and optional LLM providers.

**Tagline:** Test strategies before making decisions.

- [Repository](https://github.com/zimiDev/socimorrow)
- [Try the browser demo](https://zimidev.github.io/socimorrow/)
- [v1.0.0 release](https://github.com/zimiDev/socimorrow/releases/tag/v1.0.0)
- [Methodology](../lab/methodology.md) · [Limitations](../limitations.md) · [Attribution](../../NOTICE)

## Demo proof
On 2026-12-27, the public browser demo completed the default fictional Focusly pricing experiment: 200 synthetic agents, seed 42, 48 ticks, 3 strategies × 5 replicates = 15 runs. Results and the Decision Tournament rendered. This establishes that this browser workflow works, not that a real pricing strategy succeeds. Run-specific intervals cover seed variability only.

## Architecture and claims
Vue 3 UI → Flask /api/lab → SQLite and run manager → native engine. Rule-based runs are repeatable with the same inputs, version and platform. The full local lab includes scenario branching, parameter sweeps, weighted sum/TOPSIS, bootstrap rank stability, confidence intervals, evidence links and exports. LLM adapters are opt-in; only the OpenAI-compatible adapter has had a limited real-server test. Other adapters are mock-tested. Single operator, not a production multi-tenant service.

SociMorrow began as a fork of MiroFish. The inherited document/knowledge-graph/OASIS/Zep workflow is optional and disabled by default; credit the MiroFish Team and CAMEL-AI OASIS. AGPL-3.0. Do not say the entire repository was written from scratch.

## Assets
- [Social preview source](../social-preview.svg) and [PNG](../social-preview.png): revised positioning. Verify GitHub's configured social image separately.
- [Video cut plan in English and Uzbek](video-storyboard-v1.md): use authentic v1 UI captures. Existing [walkthrough](walkthrough.mp4) is a historical v0.1 screenshot montage, not a v1 screen recording. Do not use it as v1 promotion.
- Existing README screenshots depict the optional legacy flow, not v1 Decision Lab.

## Release gate
- [x] v1.0.0 published; release workflow and demo deployment succeeded.
- [x] Latest audited main commit b1f9eeb: [CI](https://github.com/zimiDev/socimorrow/actions/runs/52079232503) and [CodeQL](https://github.com/zimiDev/socimorrow/actions/runs/52079232549) successful.
- [x] Public v1 demo: default experiment completed in browser.
- [x] Positioning, limitations, and attribution reviewed.
- [ ] Fresh v1 local/full-server installation independently exercised (CI container evidence exists).
- [ ] New v1 UI screenshots and EN/UZ video exports recorded and visually/audio reviewed.
- [ ] Actual social image setting and external channel accounts verified.
- [ ] Owner approves all final messages and assets; verify current community rules.
- [ ] Publish only after approval. Never solicit coordinated votes or fake engagement.

## Rollout
First LinkedIn, X and Uzbek Telegram; then a subreddit where project sharing is allowed, with engineering discussion. For Show HN, the maintainer should hand-write the text personally under HN rules, and be available for discussion. Product Hunt after corrected imagery and launch page are ready; ask for feedback, not votes.

Measure real stars, forks, demo visits (where analytics exist), issue quality, contributors and substantive comments. No guaranteed numbers.
