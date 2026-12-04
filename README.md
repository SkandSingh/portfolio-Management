# PortfolioGuard AI

Synthetic portfolio management replay for Yubi PS5.

## Synthetic data

Each seed generates 50 client mandates and 567 weekday sessions from October 2, 2023. The first 63 sessions are warmup, followed by 504 evaluation sessions. The calendar omits weekends and retains weekday exchange holidays. The six synthetic assets represent US, international and small-cap equity, government bonds, credit and gold. Closing prices follow seeded log returns with a shared Gaussian factor and independent shocks. Prices and cash settle in integer cents. The model uses whole shares, no fees, no slippage, no leverage and no external data.
