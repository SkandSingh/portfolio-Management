# PortfolioGuard AI

Autonomous portfolio replay for Yubi PS5.

## Start the complete project

With `uv`, Node.js 22 or newer, npm, make, Git, and curl installed, run:

```sh
make run
```

This installs locked dependencies, runs the 50-client stress sample, builds
the dashboard, and starts both servers on localhost. Open the URL printed in
the terminal (default `http://127.0.0.1:3000`). Press Ctrl+C to stop both.
A fresh checkout with warm dependency caches reached a ready API and browser
page in 12 seconds on macOS arm64. With empty Python and npm dependency caches, the same check took 127 seconds
on this machine and connection.
If the default ports are busy, set `PORTFOLIO_UI_PORT` and `PORTFOLIO_API_PORT`.
To open an existing snapshot, set `PORTFOLIO_DB` to its path before running.

### Use the dashboard

- **Choose a client** switches the recommendations and portfolio view.
- **Add client** saves the account’s rules for new runs. **Run sample demo**
  uses the built-in shock and adds saved clients to the 50 defaults.
- **Historical prices** previews a CSV’s date range, replay-session count,
  and stale marks before **Run historical simulation** starts. Progress is
  reported by the API and only a completed run replaces the displayed results.
- **Watch the replay** lets you play, pause, step, or scrub through each day.
  Completed trades only appear once the playback reaches their execution day.
- **Live market watch** optionally reads current ETF quotes and timestamps.
  Set the server environment variable `TWELVE_DATA_API_KEY` to enable it.
  Quotes are cached for `PORTFOLIO_QUOTE_REFRESH` seconds (default 900,
  minimum 60). Use an interval appropriate for your provider plan.
  The mappings are SPY, EFA, IWM, IEF, LQD, and GLD for US, INTL, SMALL, GOVT,
  CREDIT, and GOLD. The watch estimates the value of the selected replay’s
  final holdings when every held asset has a fresh quote. It never places orders
  or changes a replay. See the [Twelve Data API docs](https://twelvedata.com/docs).

Tests use a generated CSV and mocked quote responses. Live-provider verification
requires a key and access to the provider. Real historical replay requires a
historical CSV that meets the format below.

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
on successful completion. FastAPI opens published snapshots read-only, and Next.js displays their results.
The local setup API writes client drafts and uploads separately.

## Verification

Eight Python tests passed, including API reads, fill-price rejection, idempotent
settlement, drift repair, seeded inputs, and mocked Gemini quotas. The locked
offline replay and production dashboard build both passed. In the production
browser session, switching clients refreshed NAV and holdings, and journal
filters showed filled batches and the empty policy-block view. Gemini was
verified with mocks. A live Gemini call and the original Yubi assignment
template were unavailable for verification.

## Event-driven stress replay

Run the full stress demo from a checkout with `uv` installed. This command syncs the
locked runtime and runs the sample. Use `--offline` once the dependencies are cached.

```sh
uv run --locked --no-dev python -m portfolioguard.replay --scenario stress --output results/stress.sqlite
```

Start the API with `PORTFOLIO_DB=results/stress.sqlite uv run --offline --locked uvicorn portfolioguard.api:app`
and start the dashboard as above. In seed 42, select **PG-07**, filter for
**Partially filled**, and expand **risk drift** on the January 4, 2024 signal.
The equity shock triggered a sell proposal for 54 INTL, 45 SMALL, and 3 US
shares. Next-session liquidity allowed just 4 INTL, 3 SMALL, and 1 US.
The same row shows the risk approval, fill prices and fees, and the limits
that still need repair. **PG-01** shows a stale-price block, a superseded
proposal, and the later mandate-driven repair.

### Events, settlement, and restart

- Each portfolio agent owns its holdings, active mandate, and pending proposal.
  It responds to the initial allocation, scheduled rebalances, a mandate
  amendment, or risk drift detected at the close. A separate risk agent can
  approve, veto, or request one sell-only revision. A mandate change supersedes
  older orders before execution. Every execution outcome updates portfolio state
  and can trigger another proposal.
- Orders execute at the next session's close with adverse slippage, a fee per
  fill, and a shared volume budget. Defaults are 8 basis points of slippage,
  10 cents per fill, and 10% of quoted volume across all accounts. Rotation
  changes which client sees liquidity first each session. Unfilled quantities
  expire that session. Held stale prices are valid marks for display and block
  execution for the account until refreshed.
- The execution agent rechecks cash, inventory, and mandate gaps before each
  ordinary fill and may partially fill a proposal. If fees on an isolated sale
  would increase other existing violations, an all-sell repair can use a
  synchronized basket. Every tentative leg is volume-limited and the combined
  state must pass before any leg settles.
- The replay commits fills, holdings and pending proposals in a single SQLite
  transaction per session. Rerun the same command after interruption to resume.
  Changed market data, mandates or execution terms require a new output path
  while a checkpoint exists. The destination always contains the last complete
  run. The stress runner uses a local advisory lock on macOS and Linux.
- To preview via a different port, set `NEXT_PUBLIC_PORTFOLIO_API` before starting
  Next.js and set the API's `PORTFOLIO_UI_ORIGINS` to the comma-separated list of
  exact dashboard origins.

### Historical inputs

Download either example under **Historical prices** in the dashboard, upload
it under **Market CSV**, then click **Run historical simulation**. Both files
are synthetic and contain all six supported symbols over 63 warm-up and 504
evaluation sessions.

| Example | Market conditions | Filled batches | Partial batches | Execution rejections | Policy blocks | Trade-induced breaches |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Steady-market CSV](dashboard/public/samples/synthetic-steady.csv) | Seeded prices with normal volume | 1,436 | 8 | 0 | 0 | 0 |
| [Stressed-market CSV](dashboard/public/samples/synthetic-stress.csv) | Equity shock, reduced volume, and a stale quote | 921 | 449 | 65 | 13 | 0 |

Measured with the default 50 clients, seed 42 for client mandates, and no
added clients. The built-in **Run sample demo** additionally injects a
client mandate change. The uploaded CSV represents market inputs only.
To regenerate both fixtures, run `uv run --locked python scripts/generate_sample_csvs.py`.

Pass `--market-csv prices.csv --mandates-json mandates.json` to use the same agent
runner with external inputs. The CSV header is
`day,ticker,close_cents,volume,stale`. Supply an ISO date, positive close in USD
cents, nonnegative session share volume, and `0` or `1` for stale. The stale column
is optional. Provide one mark per supported symbol (US, INTL, SMALL, GOVT,
CREDIT, GOLD) per session, with at least 63 warmup sessions followed by the
evaluation window. Map historical series to those symbols and preprocess
corporate actions before import. The fixed universe and close-price execution
are simulator assumptions.

A complete example mandate file is below. Each amendment replaces the client's
full mandate on its effective evaluation session. `model_bp` is optional. An
empty model uses momentum allocation. Cash needs are modeled as a minimum
cash reserve.

```json
{
  "clients": [{
    "id": "A-01", "initial_cash_cents": 10000000,
    "allowed": ["US", "GOVT"], "asset_cap_bp": 4500, "equity_cap_bp": 4000,
    "min_cash_bp": 1000, "cash_reserve_cents": 1500000,
    "model_bp": {"US": 3500, "GOVT": 4500}
  }],
  "amendments": [{
    "client_id": "A-01", "effective_day": "2024-02-01",
    "allowed": ["GOVT"], "asset_cap_bp": 4500, "equity_cap_bp": 0,
    "min_cash_bp": 2500, "cash_reserve_cents": 3000000,
    "model_bp": {"GOVT": 4000}
  }]
}
```

### Stress verification

| Seed | Clients | Sessions | Full | Partial | Rejected | Policy blocks | Drift account-days | Committed breaches | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 42 | 50 | 504 | 920 | 439 | 70 | 13 | 269 | 0 | 2.27 s |
| 43 | 50 | 504 | 864 | 536 | 82 | 18 | 321 | 0 | 2.28 s |
| 42 | 500 | 504 | 1,723 | 2,555 | 9,058 | 13 | 1,474 | 0 | 12.11 s |

Measured on macOS arm64 with Python 3.14.5. The single-command stress run took
5.00 s in a fresh virtual environment with a warm dependency cache. The 10×
load run cloned the seed-42
mandates while sharing the same asset volume. Liquidity became the first modeled
constraint. The implementation scales through serial client dispatch and
per-session SQLite writes. At higher throughput, partition client state and
parallelize proposal generation while keeping per-symbol liquidity allocation
coordinated. Keep session writes batched and profile database time separately.

The regression suite checks historical input, restricted and stale assets, the
partial repair audit trail, fee accounting, and a crash between execution and
checkpoint commit. A resumed run matched the uninterrupted journal, holdings and
summary. The production dashboard build and the browser audit interaction passed.
