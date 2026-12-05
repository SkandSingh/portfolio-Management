export const assetNames = {
  US: "US stocks",
  INTL: "International stocks",
  SMALL: "Small-company stocks",
  GOVT: "Government bonds",
  CREDIT: "Credit bonds",
  GOLD: "Gold",
};

export const statuses = {
  pending: "Waiting for the next trading day",
  accepted: "Fully completed",
  partial: "Partly completed",
  rejected: "Could not trade",
  blocked_policy: "Blocked before trading",
  holds: "No trade needed",
  superseded: "Cancelled after a rule change",
  expired: "Replay ended before trading",
};

const triggers = {
  "initial allocation": "Investing the starting cash",
  "scheduled rebalance": "Routine portfolio review",
  "mandate change": "The account's investing rules changed",
  "risk drift": "Holdings moved outside an account limit",
  "post-fill review": "The account needed another check after trading",
};

export function triggerText(trigger) {
  return triggers[trigger] ?? trigger;
}

export function reasonText(reason) {
  const [code, ticker] = reason.split(":");
  const asset = assetNames[ticker] ?? ticker;
  const messages = {
    asset_cap: `${asset} would account for too much of the portfolio`,
    disallowed: `${asset} is restricted for this account`,
    liquidity: `There weren’t enough shares available to trade in ${asset}`,
    stale_price: `The price for ${asset ?? "a holding"} was out of date`,
    missing_price: `No price was available for ${asset}`,
    inventory: asset ? `The account owns too few shares in ${asset} to sell` : "The account owns too few shares to sell",
    equity_cap: "The account would hold too much in stocks",
    minimum_cash: "The account would keep too little cash",
    cash_reserve: "The account would fall below its required cash reserve",
    available_cash: "The account had too little cash for the order",
    no_executable_repair: "The system could not find a trade that repairs the limit safely",
    fill_not_after_signal: "The order was submitted before it could trade",
    invalid_orders: "The order quantities could not be used",
    empty_batch: "No orders were submitted",
    nonpositive_nav: "The trade would leave the account without positive value",
    mandate_changed: "The account's investing rules changed",
  };
  return messages[code] ?? reason.replaceAll("_", " ");
}

export function limitText(reason) {
  const [code, ticker] = reason.split(":");
  const asset = assetNames[ticker] ?? ticker;
  const messages = {
    asset_cap: `${asset} is above its account limit`,
    disallowed: `The account still holds restricted ${asset}`,
    equity_cap: "Stocks are above the account limit",
    minimum_cash: "Cash is below the account minimum",
    cash_reserve: "Cash is below the required reserve",
  };
  return messages[code] ?? reasonText(reason);
}

export function decisionReasons({ payload }) {
  return [...new Set([
    ...(payload.execution?.reasons || []),
    ...(payload.projected_reasons || []),
    ...(payload.risk?.filter(({ decision }) => decision === "revise").flatMap(({ reasons }) => reasons) || []),
    ...(payload.cancellation ? [payload.cancellation] : []),
  ])];
}

export function originalOrders(payload) {
  return payload.risk?.[0]?.orders ?? payload.orders ?? {};
}

export function TradePlan({ decision, decisions, onSelect, allowed }) {
  const restricted = Object.keys(assetNames).filter((ticker) => !allowed?.includes(ticker));
  const proposed = decision ? originalOrders(decision.payload) : {};
  const fills = decision?.payload.execution?.fills ?? [];
  const reasons = decision ? decisionReasons(decision) : [];
  const triggers = decision?.payload.trigger?.map(triggerText);
  const reviewed = decision?.payload.orders ?? {};
  const rows = Object.entries(proposed).filter(([, shares]) => shares !== 0);

  function renderOrders(direction) {
    const orders = rows.filter(([, shares]) => direction * shares > 0);
    if (!orders.length) return <p className="muted">No {direction > 0 ? "buys" : "sells"} suggested.</p>;
    return <ul>{orders.map(([ticker, shares]) => {
      const filled = fills.filter((fill) => fill.ticker === ticker && fill.shares * shares > 0)
        .reduce((sum, fill) => sum + Math.abs(fill.shares), 0);
      return <li key={ticker}>
        <div><strong>{assetNames[ticker] ?? ticker}</strong><small>{ticker}</small></div>
        <span>{Math.abs(shares)} shares proposed
          <small>{reviewed[ticker] === undefined ? "Removed at review" : `${filled} completed`}</small>
        </span>
      </li>;
    })}</ul>;
  }

  return <section className="panel trade-plan" id="trade-plan" aria-labelledby="trade-plan-title">
    <div className="section-head">
      <h2 id="trade-plan-title">What to buy or sell</h2>
      {decision && <label>Decision date <select value={decision.signal_day} onChange={(event) => onSelect(event.target.value)}>
        {decisions.map((item) => <option key={item.signal_day} value={item.signal_day}>{item.signal_day} · {statuses[item.status]}</option>)}
      </select></label>}
    </div>
    <p className="muted">Proposals from the selected client’s simulated trades.</p>
    {decision ? <>
      <div className="trade-outcome" aria-live="polite">
        <strong>{statuses[decision.status]}</strong>
        {triggers?.length > 0 && <span>{triggers.join(" · ")}</span>}
      </div>
      {reasons.length > 0 && <ul className="trade-reasons">{reasons.map((reason) => <li key={reason}>{reasonText(reason)}</li>)}</ul>}
      <div className="trade-actions">
        <div><h3 className="buy-label">Suggested buys</h3>{renderOrders(1)}</div>
        <div><h3 className="sell-label">Suggested sells</h3>{renderOrders(-1)}</div>
      </div>
    </> : <p className="muted">No trade decisions were recorded for this client.</p>}
    {allowed && <div className="trade-restrictions">
      <h3>What this client can’t buy at the end of the replay</h3>
      <p>{restricted.length ? restricted.map((ticker) => assetNames[ticker]).join(", ") : "All six assets are allowed, subject to the account’s limits."}</p>
    </div>}
  </section>;
}
