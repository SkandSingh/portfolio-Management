# PortfolioGuard AI

Synthetic portfolio management replay for Yubi PS5.

## Synthetic data

Each seed generates 50 client mandates and 567 weekday sessions from October 2, 2023. The first 63 sessions are warmup, followed by 504 evaluation sessions. The calendar omits weekends and retains weekday exchange holidays. The six synthetic assets represent US, international and small-cap equity, government bonds, credit and gold. Closing prices follow seeded log returns with a shared Gaussian factor and independent shocks. Prices and cash settle in integer cents. The model uses whole shares, no fees, no slippage, no leverage and no external data.

## Allocation and replay

The planning graph ranks allowed assets by trailing 62-session momentum. It allocates in rank order within the mandate, retaining 150 basis points of headroom for cash and equity limits and 100 basis points for per-asset caps. Targets round down to whole shares at the signal close. Unused weight remains in cash. With fewer than 63 observations, the planner holds. The next session's close is the fill price, and settlement checks the entire batch again before changing positions.

Signals start on the last warmup close, then recur every 21 sessions. The baseline holds each account's original cash throughout with zero interest. Risk metrics include daily sample volatility annualized over 252 sessions, Sharpe with zero risk-free rate, and maximum peak-to-trough drawdown.

Install locked dependencies with `uv sync --locked`. Run the complete replay offline with
`uv run --offline --locked python -m portfolioguard.replay`. Use `--seed` and `--output`
to compare runs. The default snapshot is `results/replay.sqlite` and is replaced only
after the new database closes successfully.

| Seed | Clients × sessions | Accepted | Rejected | Blocked | Drift account-days | Committed breaches | Return | Volatility | Sharpe | Drawdown | Wall time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | 50 × 504 | 1,200 | 0 | 0 | 757 | 0 | 4.99% | 6.81% | 0.391 | 6.79% | 2.38 s |
| 43 | 50 × 504 | 1,200 | 0 | 0 | 939 | 0 | 8.15% | 6.82% | 0.608 | 6.24% | 1.81 s |

Measured on macOS arm64 with Python 3.14.5. The second seed-42 run took 1.79 s
and produced the same SQLite SHA-256
`1c10aa7f3efb3ff8cab504e7332df5ef92064218ae974353dd2c6c273ee23f54`.
The baseline return, volatility and drawdown were zero, with undefined Sharpe.
The forced-price-shock test covers the rejection path.

## API and dashboard

Run the API from the project root after publishing a snapshot.

```sh
uv run --offline --locked uvicorn portfolioguard.api:app
```

In a second terminal, install the locked dashboard dependencies and start the dashboard.

```sh
npm --prefix dashboard ci
npm --prefix dashboard run dev
```

The dashboard runs at [localhost:3000](http://localhost:3000). The API documents its
read-only endpoints at [localhost:8000/docs](http://localhost:8000/docs).
Set `PORTFOLIO_DB` to use a different snapshot and
`NEXT_PUBLIC_PORTFOLIO_API` to use a different API URL.

```sh
uv run --offline --locked pytest -q
npm --prefix dashboard run build
```

## Optional Gemini commentary

The default replay uses deterministic notes. To enable Gemini, set
`PORTFOLIO_GEMINI=1`, `GEMINI_API_KEY`, and `GEMINI_MODEL`. Set
`GEMINI_RPM`, `GEMINI_RPD`, `GEMINI_TPM`, and `GEMINI_TPD` to the capacity
available to this run under the project's quotas. Defaults are 5 requests per
rolling minute, 40 per Pacific calendar day, 10,000 tokens per rolling minute
and 80,000 per Pacific calendar day. Run limits are 40 total attempts and
approximately 80,000 tokens. An estimate reserves capacity before every
attempt, including retries, and reported usage replaces it when supplied.
The budget is local to one replay process. Use the available project quota
when other processes share the same Gemini project.

## Architecture

The market generator supplies closes and client mandates to the replay.
The planning LangGraph runs market analysis, allocation, and risk review.
A separate fill-date graph runs compliance, execution, and reporting. Execution
rechecks the batch inside the account lock. Rejected batches preserve the
original ledger, and retrying the same batch ID returns its original result.
The replay records projected blocks, fill-time rejections, and closing drift
separately. It verifies committed breaches by comparing actual pre- and
post-trade account states at the same fill prices.

Shared commentary travels directly to the SQLite snapshot. The replay writes
a temporary database in the destination directory and atomically publishes it
on successful completion. FastAPI opens the published database read-only, and
Next.js displays its results.

## Verification

Eight Python tests passed, including API reads, fill-price rejection, idempotent
settlement, drift repair, seeded inputs, and mocked Gemini quotas. The locked
offline replay and production dashboard build both passed. In the production
browser session, switching clients refreshed NAV and holdings, and journal
filters showed filled batches and the empty policy-block view. Gemini was
verified with mocks. A live Gemini call and the original Yubi assignment
template were unavailable for verification.
