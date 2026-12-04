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
