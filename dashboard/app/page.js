"use client";

import { useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_PORTFOLIO_API || "http://127.0.0.1:8000";
const statuses = {
  accepted: "Filled", partial: "Partially filled", rejected: "Rejected at execution",
  blocked_policy: "Blocked in risk review", holds: "No orders",
  superseded: "Superseded by mandate", expired: "Evaluation ended",
};
const money = (cents) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
const percent = (value) => `${(value * 100).toFixed(2)}%`;

async function get(path, signal) {
  const response = await fetch(API + path, { signal });
  if (!response.ok) throw Error(response.status === 503 ? "The replay snapshot is unavailable. Run the offline replay." : "Could not load the replay. Check that the API is running.");
  return response.json();
}

function Stat({ label, value }) {
  return <div className="stat"><span>{label}</span><strong>{value}</strong></div>;
}

function Chart({ history }) {
  const baseline = history[0].baseline;
  const min = Math.min(baseline, ...history.map(({ nav }) => nav));
  const max = Math.max(baseline, ...history.map(({ nav }) => nav));
  const y = (value) => 205 - (value - min) / Math.max(max - min, 1) * 175;
  const points = history.map(({ nav }, i) => `${105 + i / Math.max(history.length - 1, 1) * 790},${y(nav)}`).join(" ");
  return <>
    <svg viewBox="0 0 920 225" role="img" aria-label="Daily NAV line and flat cash baseline">
      {[0, 0.5, 1].map((part) => {
        const amount = min + (max - min) * part;
        return <g key={part}><line x1="105" x2="895" y1={y(amount)} y2={y(amount)} className="gridline" />
          <text x="5" y={y(amount) + 4}>{money(amount)}</text></g>;
      })}
      <line x1="105" x2="895" y1={y(baseline)} y2={y(baseline)} className="baseline" />
      <polyline points={points} className="navline" />
    </svg>
    <div className="chart-meta"><span>{history[0].day}</span><span><b>● NAV</b> · Cash baseline</span><span>{history.at(-1).day}</span></div>
  </>;
}

function ordersText(orders) {
  return Object.entries(orders || {}).map(([ticker, shares]) =>
    `${shares > 0 ? "Buy" : "Sell"} ${Math.abs(shares)} ${ticker}`).join(", ") || "No orders";
}

function DecisionAudit({ payload }) {
  const result = payload.execution;
  return <details className="decision">
    <summary>{payload.trigger.join(" · ")}</summary>
    <dl>
      <dt>Proposal</dt><dd>{ordersText(payload.risk[0].orders)}</dd>
      {payload.risk.map(({ decision, reasons, orders }, index) => <div key={index}>
        <dt>Risk decision {index + 1}</dt>
        <dd>{decision}{reasons.length ? ` · ${reasons.join(", ")}` : ""}
          {index > 0 && <small>{ordersText(orders)}</small>}
        </dd>
      </div>)}
      {payload.cancellation && <><dt>Cancelled</dt><dd>{payload.cancellation.replaceAll("_", " ")}</dd></>}
      {result && <>
        <dt>Execution</dt><dd>{result.mode}</dd>
        {result.attempted.map((attempt) => <div key={attempt.ticker}>
          <dt>{attempt.ticker}</dt><dd>
            {attempt.requested > 0 ? "Buy" : "Sell"} {Math.abs(attempt.requested)} requested
            {attempt.price !== undefined && ` · ${Math.abs(attempt.shares)} quoted at ${money(attempt.price)}`}
            {attempt.reasons.length > 0 && ` · ${attempt.reasons.join(", ")}`}
          </dd>
        </div>)}
        <dt>Fees charged</dt><dd>{money(result.fills.reduce((total, fill) => total + fill.fee_cents, 0))}</dd>
        <dt>Resulting cash</dt><dd>{money(result.after.cash)}</dd>
        <dt>Resulting positions</dt><dd>{result.after.positions.map(([ticker, shares]) => `${ticker} ${shares}`).join(", ") || "None"}</dd>
        <dt>Remaining drift</dt><dd>{result.remaining_drift.join(", ") || "None"}</dd>
        {result.repair && <><dt>Repair</dt><dd>{result.repair}</dd></>}
      </>}
    </dl>
  </details>;
}

export default function Dashboard() {
  const [run, setRun] = useState(null);
  const [clients, setClients] = useState([]);
  const [selected, setSelected] = useState("");
  const [detail, setDetail] = useState(null);
  const [notes, setNotes] = useState([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    Promise.all(["/run", "/clients", "/commentary"].map((path) => get(path, controller.signal)))
      .then(([summary, list, commentary]) => {
        setRun(summary);
        setClients(list);
        setSelected(list[0].id);
        setNotes(commentary);
      })
      .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    const root = `/clients/${selected}`;
    Promise.all([get(root + "/history", controller.signal), get(root + "/journal", controller.signal)])
      .then(([history, journal]) => setDetail({ client: selected, history, journal }))
      .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [selected]);

  const client = clients.find(({ id }) => id === selected);
  const current = detail?.client === selected ? detail : null;
  const history = current?.history;
  const latest = history?.at(-1);
  const latestDecision = current?.journal[0]?.payload;
  const journal = current?.journal.filter((item) => !status || item.status === status) || [];
  return <main>
    <header><div><p className="eyebrow">PORTFOLIO REPLAY</p><h1>PortfolioGuard AI</h1></div>
      {run && <span className="seed">{run.scenario || "Synthetic baseline"} · Seed {run.seed} · {run.sessions} sessions</span>}</header>
    {error && <p role="alert" className="warning">{error}</p>}
    {!run && !error && <p role="status">Loading replay…</p>}
    {run && <>
      <section aria-label="Run totals" className="metrics">
        <Stat label="Clients" value={run.clients} /><Stat label="Filled batches" value={run.accepted} />
        <Stat label="Execution rejections" value={run.rejected} /><Stat label="Policy blocks" value={run.blocked_policy} />
        <Stat label="Drift account-days" value={run.drift_account_days} /><Stat label="Committed breaches" value={run.committed_breaches} />
        {run.scenario && <>
          <Stat label="Partially filled batches" value={run.partial} />
          <Stat label="Execution costs" value={money(run.execution_cost_cents)} />
        </>}
      </section>
      <section className="panel">
        <div className="section-head"><h2>Portfolio performance</h2>
          <label>Client <select value={selected} onChange={(event) => { setError(""); setSelected(event.target.value); }}>
            {clients.map(({ id }) => <option key={id}>{id}</option>)}
          </select></label>
        </div>
        {latest ? <>
          <div className="metrics risk">
            <Stat label="Closing NAV" value={money(latest.nav)} />
            <Stat label="Return" value={percent(client.payload.metrics.total_return)} />
            <Stat label="Annual volatility" value={percent(client.payload.metrics.annual_volatility)} />
            <Stat label="Sharpe" value={client.payload.metrics.sharpe?.toFixed(2) ?? "—"} />
            <Stat label="Max drawdown" value={percent(client.payload.metrics.max_drawdown)} />
          </div>
          <Chart history={history} />
        </> : <p role="status">Loading portfolio…</p>}
      </section>
      {latest && <>
        <div className="split">
          <section className="panel"><h2>Latest allocation</h2>
            <p className="muted">Closing cash {money(latest.cash)} · {latest.day}</p>
            <div className="scroll"><table><thead><tr><th>Asset</th><th>Held shares</th><th>Latest target</th></tr></thead>
              <tbody>{[...new Set([...Object.keys(latest.positions), ...Object.keys(latestDecision?.targets_bp || {})])].sort().map((ticker) =>
              <tr key={ticker}><td>{ticker}</td><td>{latest.positions[ticker] || 0}</td><td>{percent((latestDecision?.targets_bp[ticker] || 0) / 10000)}</td></tr>)}</tbody></table></div>
            <p className="muted">Closing drift · {latest.drift.join(", ") || "None"}</p>
            {run.scenario && <details className="decision">
              <summary>Current mandate</summary>
              <dl>
                <dt>Allowed assets</dt><dd>{client.payload.policy.allowed.join(", ") || "Cash only"}</dd>
                <dt>Equity cap</dt><dd>{percent(client.payload.policy.equity_cap_bp / 10000)}</dd>
                <dt>Per-asset cap</dt><dd>{percent(client.payload.policy.asset_cap_bp / 10000)}</dd>
                <dt>Minimum cash</dt><dd>{percent(client.payload.policy.min_cash_bp / 10000)}</dd>
                <dt>Cash reserve</dt><dd>{money(client.payload.cash_reserve)}</dd>
              </dl>
            </details>}
          </section>
          <section className="panel"><h2>Market commentary</h2>
            {notes[0] && <><p className="muted">{notes[0].day} · {notes[0].payload.source}</p><p>{notes[0].payload.text}</p></>}
          </section>
        </div>
        <section className="panel">
          <div className="section-head"><h2>Execution journal</h2>
            <label>Status <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">All outcomes</option>{Object.entries(statuses).filter(([key]) => run.scenario || !["partial", "superseded", "expired"].includes(key)).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select></label>
          </div>
          <div className="scroll"><table><thead><tr><th>Signal</th><th>Fill session</th><th>Outcome</th><th>Block or rejection reason</th><th>Existing drift at fill</th><th>Fills</th>{run.scenario && <th>Decision trail</th>}</tr></thead>
            <tbody>{journal.map(({ signal_day, fill_day, status: outcome, payload }) => <tr key={signal_day}>
              <td>{signal_day}</td><td>{fill_day || "—"}</td><td>{statuses[outcome]}</td>
              <td>{(payload.execution?.reasons || payload.projected_reasons).join(", ") || "—"}</td>
              <td>{payload.execution?.drift.join(", ") || "—"}</td>
              <td>{payload.execution?.fills.map((fill) => `${fill.ticker} ${fill.shares > 0 ? "+" : ""}${fill.shares} @ ${money(fill.price)}`).join(", ") || "—"}</td>
              {run.scenario && <td><DecisionAudit payload={payload} /></td>}
            </tr>)}</tbody></table></div>
          {!journal.length && <p role="status" className="muted">No batches match this filter.</p>}
        </section>
      </>}
    </>}
  </main>;
}
