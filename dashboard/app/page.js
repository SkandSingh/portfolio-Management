"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Studio, MarketWatch } from "./studio";
import { assetNames, decisionReasons, limitText, reasonText, statuses, TradePlan, triggerText } from "./trade-plan";

const API = process.env.NEXT_PUBLIC_PORTFOLIO_API || "http://127.0.0.1:8000";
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
    <svg viewBox="0 0 920 225" role="img" aria-label="Account value compared with keeping the starting cash">
      {[0, 0.5, 1].map((part) => {
        const amount = min + (max - min) * part;
        return <g key={part}><line x1="105" x2="895" y1={y(amount)} y2={y(amount)} className="gridline" />
          <text x="5" y={y(amount) + 4}>{money(amount)}</text></g>;
      })}
      <line x1="105" x2="895" y1={y(baseline)} y2={y(baseline)} className="baseline" />
      <polyline points={points} className="navline" />
    </svg>
    <div className="chart-meta"><span>{history[0].day}</span><span><b>● Account value</b> · Starting cash</span><span>{history.at(-1).day}</span></div>
  </>;
}

function ordersText(orders) {
  return Object.entries(orders || {}).map(([ticker, shares]) =>
    `${shares > 0 ? "Buy" : "Sell"} ${Math.abs(shares)} ${ticker}`).join(", ") || "No orders";
}

function DecisionAudit({ payload }) {
  const result = payload.execution;
  return <details className="decision">
    <summary>{payload.trigger?.map(triggerText).join(" · ") || "Trade details"}</summary>
    <dl>
      <dt>Proposal</dt><dd>{ordersText(payload.risk?.[0]?.orders ?? payload.orders)}</dd>
      {payload.risk?.map(({ decision, reasons, orders }, index) => <div key={index}>
        <dt>Rule check {index + 1}</dt>
        <dd>{{approve: "Approved", revise: "Changes requested", veto: "Blocked", hold: "No trade needed"}[decision] ?? decision}{reasons.length ? ` · ${reasons.map(reasonText).join(". ")}` : ""}
          {index > 0 && <small>{ordersText(orders)}</small>}
        </dd>
      </div>)}
      {payload.cancellation && <><dt>Cancelled</dt><dd>{reasonText(payload.cancellation)}</dd></>}
      {result && <>
        {result.mode && <><dt>How trades were checked</dt><dd>{result.mode === "synchronized sale" ? "Sales checked and settled together" : "Each trade checked separately"}</dd></>}
        {result.drift?.length > 0 && <><dt>Limits already exceeded</dt><dd>{result.drift.map(limitText).join(". ")}</dd></>}
        {result.mode && result.attempted.map((attempt) => <div key={attempt.ticker}>
          <dt>{attempt.ticker}</dt><dd>
            {attempt.requested > 0 ? "Buy" : "Sell"} {Math.abs(attempt.requested)} requested
            {attempt.price !== undefined && ` · ${Math.abs(attempt.shares)} quoted at ${money(attempt.price)}`}
            {attempt.reasons.length > 0 && ` · ${attempt.reasons.map(reasonText).join(". ")}`}
          </dd>
        </div>)}
        {result.fills.length > 0 && <><dt>Actual trade prices</dt><dd>{result.fills.map((fill) =>
          `${fill.shares > 0 ? "Bought" : "Sold"} ${Math.abs(fill.shares)} ${fill.ticker} at ${money(fill.price)}`).join(", ")}</dd></>}
        {result.mode && <><dt>Fees charged</dt><dd>{money(result.fills.reduce((total, fill) => total + fill.fee_cents, 0))}</dd></>}
        <dt>Resulting cash</dt><dd>{money(result.after.cash)}</dd>
        <dt>Resulting positions</dt><dd>{result.after.positions.map(([ticker, shares]) => `${ticker} ${shares}`).join(", ") || "None"}</dd>
        {result.remaining_drift && <><dt>Limits still outside range</dt><dd>{result.remaining_drift.map(limitText).join(". ") || "None"}</dd></>}
        {result.repair && <><dt>Repair</dt><dd>{{repaired: "Back within limits", partial: "Improved, with limits still outstanding", unresolved: "Still outside limits"}[result.repair]}</dd></>}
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
  const [decisionDay, setDecisionDay] = useState("");
  const [error, setError] = useState("");
  const [runId, setRunId] = useState(null);
  const preferredClient = useRef(null);
  const [cursor, setCursor] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);
  const changeRun = useCallback((id) => {
    setRunId(id);
    setRun(null);
    setDetail(null);
    setCursor(null);
    setPlaying(false);
    setDecisionDay("");
    setStatus("");
    setError("");
  }, []);
  const suffix = runId ? "?run_id=" + encodeURIComponent(runId) : "";

  useEffect(() => {
    const controller = new AbortController();
    Promise.all(["/run", "/clients", "/commentary"].map((path) => get(path + suffix, controller.signal)))
      .then(([summary, list, commentary]) => {
        setRun(summary);
        setClients(list);
        setSelected(list.some(({ id }) => id === preferredClient.current) ? preferredClient.current : list[0].id);
        setNotes(commentary);
      })
      .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [suffix]);

  useEffect(() => {
    if (!selected || !run) return;
    const controller = new AbortController();
    const root = `/clients/${selected}`;
    Promise.all([get(root + "/history" + suffix, controller.signal), get(root + "/journal" + suffix, controller.signal)])
      .then(([history, journal]) => setDetail({ client: selected, history, journal }))
      .catch((failure) => { if (!controller.signal.aborted) setError(failure.message); });
    return () => controller.abort();
  }, [selected, suffix, run]);

  const client = clients.find(({ id }) => id === selected);
  const current = detail?.client === selected ? detail : null;
  const history = current?.history;
  const dayIndex = Math.min(cursor ?? (history?.length ?? 1) - 1, (history?.length ?? 1) - 1);
  const latest = history?.[dayIndex];
  const finalDay = history?.at(-1);
  const atEnd = cursor === null || dayIndex === (history?.length ?? 1) - 1;
  const visibleHistory = history?.slice(0, dayIndex + 1);
  const decisions = (current?.journal ?? []).filter((item) => !latest || item.signal_day <= latest.day);
  const decision = decisions.find((item) => item.signal_day === decisionDay)
    ?? decisions.find((item) => item.status !== "expired") ?? decisions[0];
  function asOf(item) {
    if (!item || atEnd || !item.fill_day || item.fill_day <= latest.day) return item;
    return { ...item, fill_day: null, status: "pending", payload: { ...item.payload, execution: undefined, cancellation: undefined } };
  }
  const latestDecision = decisions[0]?.payload;
  const journal = decisions.map(asOf).filter((item) => !status || item.status === status);
  useEffect(() => {
    if (!playing || !history?.length) return;
    const timer = setTimeout(() => {
      if (dayIndex + 1 >= history.length - 1) setPlaying(false);
      setCursor(Math.min(dayIndex + 1, history.length - 1));
    }, 1000 / speed);
    return () => clearTimeout(timer);
  }, [dayIndex, history, playing, speed]);

  return <main>
    <header><div><p className="eyebrow">PORTFOLIO REPLAY</p><h1>PortfolioGuard AI</h1></div>
      {run && <span className="seed">{run.scenario || "Synthetic baseline"} · Seed {run.seed} · {run.sessions} sessions</span>}</header>
    {error && <p role="alert" className="warning">{error}</p>}
    {!run && !error && <p role="status">Loading replay…</p>}
    <Studio api={API} onRun={changeRun} onClient={(id) => { preferredClient.current = id; }} initialRun={runId} />
    {run && <>
      <nav className="section-head portfolio-nav" aria-label="Dashboard sections">
        <label>Choose a client <select value={selected} onChange={(event) => {
          setError("");
          setDecisionDay("");
          setStatus("");
          setSelected(event.target.value);
        }}>
          {clients.map(({ id, payload }) => <option key={id} value={id}>{payload.name ? payload.name + " · " + id : id}</option>)}
        </select></label>
        <div><a href="#trade-plan">Buy &amp; sell</a><a href="#performance">Performance</a><a href="#trade-history">Trade history</a></div>
      </nav>
      {latest && <>
        <section className="panel playback" aria-label="Replay controls">
          <div className="section-head"><h2>Watch the replay</h2><span>{latest.day} · Day {dayIndex + 1} of {history.length}</span></div>
          <div className="playback-actions">
            <button className="action" onClick={() => {
              if (playing) { setPlaying(false); return; }
              setDecisionDay("");
              setCursor(atEnd ? 0 : dayIndex);
              setPlaying(true);
            }}>{playing ? "Pause" : atEnd ? "Play from start" : "Play"}</button>
            <button className="action secondary" onClick={() => {
              setPlaying(false); setDecisionDay(""); setCursor(cursor === null ? 0 : Math.min(dayIndex + 1, history.length - 1));
            }} disabled={cursor !== null && atEnd}>Step one day</button>
            <button className="action secondary" onClick={() => {
              setPlaying(false); setDecisionDay(""); setCursor(null);
            }} disabled={atEnd && !playing}>Show final results</button>
            <label>Days per second <select value={speed} onChange={(event) => setSpeed(Number(event.target.value))}>
              {[1, 4, 12, 30].map((rate) => <option key={rate}>{rate}</option>)}
            </select></label>
          </div>
          <label className="replay-scrub">Replay day<input type="range" min="0" max={history.length - 1} value={dayIndex}
            onChange={(event) => { setPlaying(false); setDecisionDay(""); setCursor(Number(event.target.value)); }} /></label>
        </section>
        <TradePlan decision={asOf(decision)} decisions={decisions.map(asOf)} onSelect={setDecisionDay}
          allowed={atEnd ? client.payload.policy.allowed : null} />
      </>}
      <section className="panel" id="performance">
        <h2>How this account performed</h2>
        {latest ? <>
          <div className="metrics risk">
            <Stat label={atEnd ? "Final account value" : "Account value on this day"} value={money(latest.nav)} />
            <Stat label="Overall gain or loss" value={percent(latest.nav / latest.baseline - 1)} />
          </div>
          <Chart history={visibleHistory} />
          {atEnd && <details className="decision secondary-details">
            <summary>More about risk</summary>
            <div className="metrics risk">
              <Stat label="Typical return swings (annual volatility)" value={percent(client.payload.metrics.annual_volatility)} />
              <Stat label="Return for the risk taken (Sharpe)" value={client.payload.metrics.sharpe?.toFixed(2) ?? "—"} />
              <Stat label="Largest drop from a peak" value={percent(client.payload.metrics.max_drawdown)} />
            </div>
          </details>}
        </> : <p role="status">Loading portfolio…</p>}
      </section>
      {latest && <>
        <div className="split">
          <section className="panel"><h2>What this client owns</h2>
            <p className="muted">Cash remaining {money(latest.cash)} · {latest.day}</p>
            <div className="scroll"><table><thead><tr><th>Asset</th><th>Held shares</th><th>Target share of account</th></tr></thead>
              <tbody>{[...new Set([...Object.keys(latest.positions), ...Object.keys(latestDecision?.targets_bp || {})])].sort().map((ticker) =>
              <tr key={ticker}><td>{assetNames[ticker] ?? ticker}</td><td>{latest.positions[ticker] || 0}</td><td>{percent((latestDecision?.targets_bp[ticker] || 0) / 10000)}</td></tr>)}</tbody></table></div>
            <p className="muted">{latest.drift.length ? latest.drift.map(limitText).join(". ") : "The account was within its investing limits."}</p>
            {atEnd && <details className="decision">
              <summary>See account rules</summary>
              <dl>
                <dt>Allowed assets</dt><dd>{client.payload.policy.allowed.map((ticker) => assetNames[ticker] ?? ticker).join(", ") || "Cash only"}</dd>
                <dt>Maximum in stocks</dt><dd>{percent(client.payload.policy.equity_cap_bp / 10000)}</dd>
                <dt>Maximum in one asset</dt><dd>{percent(client.payload.policy.asset_cap_bp / 10000)}</dd>
                <dt>Minimum cash</dt><dd>{percent(client.payload.policy.min_cash_bp / 10000)}</dd>
                {client.payload.cash_reserve !== undefined && <><dt>Cash reserve</dt><dd>{money(client.payload.cash_reserve)}</dd></>}
              </dl>
            </details>}
          </section>
          <section className="panel"><h2>Market notes</h2>
            {notes.filter((note) => note.day <= latest.day).slice(0, 1).map((note) =>
              <div key={note.day}><p className="muted">{note.day}</p><p>{note.payload.text}</p></div>)}
          </section>
        </div>
        <section className="panel" id="trade-history">
          <div className="section-head"><h2>Trade history</h2>
            <label>Status <select value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">All outcomes</option>{Object.entries(statuses).filter(([key]) => (key !== "pending" || !atEnd) && (run.scenario || !["partial", "superseded", "expired"].includes(key))).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select></label>
          </div>
          <div className="scroll"><table><thead><tr><th>Proposed on</th><th>Trade checked on</th><th>What happened</th><th>Completed trades</th><th>Why</th></tr></thead>
            <tbody>{journal.map(({ signal_day, fill_day, status: outcome, payload }) => <tr key={signal_day}>
              <td>{signal_day}</td><td>{fill_day || "—"}</td><td>{statuses[outcome]}</td>
              <td>{payload.execution?.fills.map((fill) => `${fill.shares > 0 ? "Bought" : "Sold"} ${Math.abs(fill.shares)} ${fill.ticker}`).join(", ") || "None"}</td>
              <td>{decisionReasons({ payload }).map(reasonText).join(". ") || "—"}
                {(payload.trigger || payload.execution) && <DecisionAudit payload={payload} />}
                <a className="view-plan" href="#trade-plan" onClick={() => setDecisionDay(signal_day)}>View proposal</a>
              </td>
            </tr>)}</tbody></table></div>
          {!journal.length && <p role="status" className="muted">No batches match this filter.</p>}
        </section>
      </>}
      <MarketWatch api={API} anchor={finalDay} money={money} />
      {atEnd && <details className="panel decision">
        <summary>Results across all clients</summary>
        <section aria-label="Results across all clients" className="metrics risk results-grid">
          <Stat label="Clients" value={run.clients} />
          <Stat label="Fully completed trade batches" value={run.accepted} />
          <Stat label="Blocked before trading" value={run.blocked_policy} />
          <Stat label="Rejected when trading" value={run.rejected} />
          <Stat label="Days outside a limit, summed across clients" value={run.drift_account_days} />
          <Stat label="Trades that caused or worsened a violation" value={run.committed_breaches} />
          {run.scenario && <>
            <Stat label="Partly completed batches" value={run.partial} />
            <Stat label="Total trading costs" value={money(run.execution_cost_cents)} />
          </>}
        </section>
      </details>}
    </>}
  </main>;
}
