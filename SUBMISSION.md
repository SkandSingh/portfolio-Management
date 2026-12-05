# Problem 5 – Autonomous Portfolio Management System

| Submission field | Value |
| --- | --- |
| Candidate name | Skand Ashwani Singh |
| Institution and roll identifier | Vellore Institute of Technology / 23BAI11386 |
| GitHub repository | https://github.com/SkandSingh/portfolio-Management |
| Target commit hash | `42c833b338b460449f82d4a749ed74c133ee861c` |

The target hash identifies the verified implementation. This documentation-only update leaves the implementation unchanged. The coordinator handoff specifies the exact commit containing this completed write-up.

## 1. Problem Definition

Manage 50 distinct accounts across 504 evaluation sessions while preventing trades that create or worsen a compliance breach. Moving prices and changed mandates can leave existing holdings outside an account's limits. This drift is tracked separately and can trigger repairs.

## 2. Solution Approach with Use Case

1. Load seeded or historical prices and client mandates, and warm up with 63 sessions.
2. Each portfolio agent responds to an allocation, scheduled rebalance, active mandate change, or drift. It proposes orders from a model allocation or ranked momentum.
3. An independent risk agent approves, vetoes, or requests one sell-only revision. The execution agent receives approvals, settles on the next session, and sends back filled, partial, or rejected outcomes.
4. A volume squeeze in seed 42 lets PG-07 sell only part of its requested basket. Its next close triggers another review while the drift remains.

## 3. User Interface Design

The dashboard supports client creation, CSV upload, and daily playback. It shows client value against cash, risk metrics, and current mandates. The decision trail links the event, orders, risk review, quoted and executed shares, fees, resulting positions, and remaining drift.

## 4. System Architecture & Technical Approach

Deterministic agent messages keep historical replays reproducible. Policies constrain the asset universe, individual weights, equity exposure, and cash. Whole-share orders are limited by a shared volume budget. Settlement uses integer cents and exact rational exposure ratios. SQLite checkpoints one transaction per session, and FastAPI serves only published snapshots. Gemini commentary is optional and outside execution.

## 5. Invariants, Concurrency & Edge Conditions

Each ordinary fill and each synchronized repair basket is checked against the actual pre- and post-trade state at common marks. Trades that introduce or worsen a violation are vetoed. The active mandate supersedes prior approvals. Tests target insufficient cash, stale prices, partial liquidity, fees, and a crash after execution but before checkpoint commit. Restart produced the same trades and holdings without duplicate fills. One process owns each local output.

## 6. Empirical Benchmarks & Performance Metrics

| Seed | Clients | Filled | Partial | Rejected | Drift account-days | Committed breaches | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | 50 | 920 | 439 | 70 | 269 | 0 | 2.27 s |
| 43 | 50 | 864 | 536 | 82 | 321 | 0 | 2.28 s |
| 42 | 500 | 1,723 | 2,555 | 9,058 | 1,474 | 0 | 12.11 s |

Measured on macOS arm64 with Python 3.14.5 over 504 synthetic weekday sessions. One-command full-stack startup took 12 seconds with warm dependency caches and 127 seconds with empty caches, from fresh project directories. The zero-interest cash baseline was flat. Execution assumed 8 basis points of adverse slippage, 10 cents per fill, and 10% session volume across all accounts. Seed 42 returned 26.09% with a 0.768 Sharpe. The injected equity price shock makes this a stress-run result. Two included synthetic market CSVs each replayed 50 clients over 504 sessions with zero trade-induced breaches. The stressed CSV produced 449 partial batches and 65 execution rejections.

## 7. Trade-Off Analysis & Scalability Limits

Deterministic client rotation trades intraday fidelity for repeatable liquidity allocation. At 10× client load, shared liquidity constrained fills while one worker still serialized every session. Parallelize proposals over partitioned account state at higher throughput, keep one allocator per symbol, and batch writes at the session boundary. The current runner assumes a fixed six-asset universe and preprocessed historical data.

## 8. AI Assistance Audit Log

OpenAI Codex assisted with code, testing, and documentation. Gemini provider calls were mocked. An AI-assisted execution implementation blocked multi-asset drift repairs because fees on one sale raised the relative weights of other already-overweight holdings. A stress run exposed the repeated rejections. The fix adds volume-capped, synchronized sell baskets whose combined state must pass compliance before any leg settles.
