# Yubi PS5 · PortfolioGuard AI

| Submission field | Value |
| --- | --- |
| Candidate | Pending |
| Institution | Pending |
| Repository URL | https://github.com/SkandSingh/portfolio-Management |
| Frozen commit SHA | Pending |

## Problem and approach

PortfolioGuard AI simulates continuous management of 50 distinct client portfolios across 504 evaluation sessions. Each client has an asset universe, per-asset cap, equity exposure cap, and minimum cash. The experiment uses synthetic assets and 63 preceding warmup sessions.

LangGraph coordinates market analysis, allocation, and risk review at the signal close. The allocator ranks eligible assets by trailing momentum, applies mandate limits with headroom, and rounds positions down to whole shares. The following session's simulated close drives compliance and atomic execution. The replay checks fill-date exposure changes, audits the resulting account states, and publishes a complete SQLite snapshot. FastAPI serves the data read-only. The Next.js dashboard shows run totals, client NAV versus the cash baseline, risk metrics, holdings and targets, and a filterable execution journal.

## Invariants

Settlement uses integer cents. The same fill prices mark the original and projected holdings. A batch introducing or worsening a policy breach is rejected atomically. Existing market drift is recorded separately and can be partially repaired. Insufficient cash and inventory also reject the entire batch. Replaying an identical batch ID returns the recorded result. Gemini is opt-in and supplies commentary only.

## Results

| Seed | Filled | Execution rejections | Policy blocks | Drift account-days | Verified committed breaches | Return | Volatility | Sharpe | Max drawdown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | 1,200 | 0 | 0 | 757 | 0 | 4.99% | 6.81% | 0.391 | 6.79% |
| 43 | 1,200 | 0 | 0 | 939 | 0 | 8.15% | 6.82% | 0.608 | 6.24% |

The zero-interest cash baseline was flat. The first seed-42 command took 2.38 seconds on macOS arm64 with Python 3.14.5. The second seed-42 replay produced a byte-identical SQLite file. A forced fill-price shock exercised atomic rejection. The synthetic weekday calendar, whole-share settlement, zero fees, and absence of slippage simplify the simulation and limit investment conclusions.

## AI assistance audit

OpenAI Codex assisted with implementation, testing, and documentation. Gemini provider responses were mocked during tests. Comparing the initial commentary limiter to the provider's quota rules revealed that it reset daily limits at midnight UTC. The new regression test crossed UTC midnight and reproduced an early provider attempt. The fix uses the America/Los_Angeles calendar, and the regression test verifies both sides of the Pacific midnight reset.

The eight-test Python suite, offline replay, and production Next.js build passed.
The production browser check verified client switching and journal filtering.
The original Yubi assignment template was unavailable, so this write-up follows
the supplied brief. Live Gemini behavior remains unverified.
