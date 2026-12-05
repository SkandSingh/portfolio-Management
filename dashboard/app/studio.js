"use client";

import { useEffect, useState } from "react";
import { assetNames } from "./trade-plan";

export async function apiRequest(api, path, options = {}) {
  const response = await fetch(api + path, options);
  const data = await response.json();
  if (!response.ok) throw Error(typeof data.detail === "string" ? data.detail : "Check the fields and try again.");
  return data;
}

export function Studio({ api, onRun, onClient, initialRun }) {
  const [drafts, setDrafts] = useState([]);
  const [allowed, setAllowed] = useState(Object.keys(assetNames));
  const [market, setMarket] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [job, setJob] = useState(null);
  const [saving, setSaving] = useState(false);
  const [starting, setStarting] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    apiRequest(api, "/studio/clients", { signal: controller.signal }).then(setDrafts).catch((failure) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, [api]);

  useEffect(() => {
    if (!job?.id || ["complete", "failed"].includes(job.status)) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const state = await apiRequest(api, "/studio/runs/" + job.id, { signal: controller.signal });
        setJob({ ...state, id: job.id });
        if (state.status === "complete") onRun(job.id);
        if (state.status === "failed") setError(state.error);
      } catch (failure) {
        if (!controller.signal.aborted) { setError(failure.message); setJob(null); }
      }
    }, 500);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [api, job, onRun]);

  async function add(event) {
    event.preventDefault();
    setError(""); setMessage(""); setSaving(true);
    const data = new FormData(event.currentTarget);
    const bp = (name) => Math.round(Number(data.get(name)) * 100);
    try {
      const draft = await apiRequest(api, "/studio/clients", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: String(data.get("id")).trim(), name: String(data.get("name")).trim(),
          initial_cash_cents: Math.round(Number(data.get("cash")) * 100), allowed,
          asset_cap_bp: bp("asset"), equity_cap_bp: bp("equity"), min_cash_bp: bp("reserve"),
        }),
      });
      setDrafts((current) => [...current, draft]);
      onClient(draft.id);
      setMessage(draft.name + " will be included in the next replay.");
      setShowForm(false);
    } catch (failure) {
      setError(failure.message);
    } finally { setSaving(false); }
  }

  async function upload(event) {
    const file = event.target.files[0];
    setMarket(null); setError(""); setMessage("");
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) { setError("Choose a CSV smaller than 2 MB."); return; }
    setUploading(true);
    try {
      const metadata = await apiRequest(api, "/studio/market", {
        method: "POST", headers: { "Content-Type": "text/csv" }, body: file,
      });
      setMarket({ ...metadata, name: file.name });
    } catch (failure) { setError(failure.message); }
    finally { setUploading(false); }
  }

  async function launch(marketId) {
    setError(""); setMessage(""); setStarting(true);
    try {
      const data = await apiRequest(api, "/studio/runs", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ market_id: marketId }),
      });
      setJob({ ...data, status: "queued", completed: 0 });
    } catch (failure) {
      setError(failure.message);
    } finally { setStarting(false); }
  }

  const busy = starting || (job && !["complete", "failed"].includes(job.status));
  return <section className="panel replay-studio" aria-label="Set up a replay">
    <div className="section-head"><h2>Set up a replay</h2>
      <button className="action secondary" aria-expanded={showForm} onClick={() => setShowForm(!showForm)}>
        {showForm ? "Close client form" : "Add client"}
      </button>
    </div>
    {showForm && <form className="client-form" onSubmit={add}>
      <div className="field-grid">
        <label>Client name<input name="name" required maxLength="80" /></label>
        <label>Client ID<input name="id" required pattern="[A-Za-z0-9\x2D]{1,24}" maxLength="24" placeholder="DEMO-01" /></label>
        <label>Starting cash ($)<input name="cash" type="number" min="0.01" step="0.01" required defaultValue="50000" /></label>
        <label>Max in one asset (%)<input name="asset" type="number" min="0" max="100" step="0.01" required defaultValue="30" /></label>
        <label>Max in stocks (%)<input name="equity" type="number" min="0" max="100" step="0.01" required defaultValue="50" /></label>
        <label>Minimum cash (%)<input name="reserve" type="number" min="0" max="100" step="0.01" required defaultValue="10" /></label>
      </div>
      <fieldset><legend>Assets this client can buy</legend>
        <div className="asset-picks">{Object.entries(assetNames).map(([ticker, name]) => <label key={ticker}>
          <input type="checkbox" checked={allowed.includes(ticker)} onChange={(event) =>
            setAllowed((current) => event.target.checked ? [...current, ticker] : current.filter((item) => item !== ticker))}
          />{name}</label>)}</div>
      </fieldset>
      <button className="action" disabled={saving || !allowed.length}>{saving ? "Saving…" : "Save client"}</button>
    </form>}
    {drafts.length > 0 && <p className="muted">{drafts.length} added {drafts.length === 1 ? "client" : "clients"} included in new replays.</p>}
    <div className="replay-options">
      <div><h3>Sample stress test</h3><p>Use the built-in market shock and 50 demo clients.</p>
        <button className="action" disabled={busy} onClick={() => launch(null)}>Run sample demo</button></div>
      <div><h3>Historical prices</h3><p>Upload a CSV of daily closing prices and share volumes.</p>
        <div className="sample-files" aria-label="Synthetic sample CSVs">
          <a href="/samples/synthetic-steady.csv" download>Download steady-market CSV</a>
          <a href="/samples/synthetic-stress.csv" download>Download stressed-market CSV</a>
        </div>
        <label>Market CSV<input aria-label="Market CSV" type="file" accept=".csv,text/csv" onChange={upload} disabled={uploading || busy} /></label>
        <details className="decision"><summary>CSV format</summary>
          <p><code>day,ticker,close_cents,volume,stale</code></p>
          <p>Supply one row per day for US, INTL, SMALL, GOVT, CREDIT, and GOLD. Include 63 warm-up sessions plus the days to replay. The stale column is optional.</p>
        </details>
        {uploading && <p role="status">Checking the file…</p>}
        {market && <p>{market.name} · {market.start} to {market.end} · {market.sessions} replay {market.sessions === 1 ? "session" : "sessions"} · {market.stale_marks} stale {market.stale_marks === 1 ? "price" : "prices"}</p>}
        <button className="action" disabled={!market || uploading || busy} onClick={() => launch(market.id)}>Run historical simulation</button>
      </div>
    </div>
    {busy && <div className="run-progress" role="status">
      <span>{job ? "Replayed " + job.completed + " of " + job.total + " sessions" : "Starting replay…"}</span>
      {job && <progress aria-label="Replay progress" value={job.completed} max={job.total} />}
    </div>}
    {job?.status === "complete" && <p role="status">Replay complete. Results are shown below.</p>}
    {message && <p role="status">{message}</p>}
    {error && <p className="warning" role="alert">{error}</p>}
    {initialRun && <button className="action secondary" onClick={() => { setJob(null); onRun(null); }}>Return to startup replay</button>}
  </section>;
}

export function MarketWatch({ api, anchor, money }) {
  const [enabled, setEnabled] = useState(false);
  const [feed, setFeed] = useState(null);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer;
    async function update() {
      try {
        const next = await apiRequest(api, "/market/quotes", { signal: controller.signal });
        if (controller.signal.aborted) return;
        setFeed(next);
        if (next.status !== "disabled") timer = setTimeout(update, next.refresh_seconds * 1000);
      } catch {
        if (!controller.signal.aborted) {
          setFeed({ status: "unavailable", quotes: [] });
          timer = setTimeout(update, 60_000);
        }
      }
    }
    update();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [api, enabled]);
  const latest = Object.fromEntries((feed?.quotes ?? []).map((quote) => [quote.ticker, quote]));
  const positions = Object.entries(anchor?.positions ?? {});
  const canMark = anchor && positions.length > 0 && positions.every(([ticker]) => latest[ticker] && !latest[ticker].stale);
  const marked = canMark && anchor.cash + positions.reduce((sum, [ticker, shares]) => sum + shares * latest[ticker].price_cents, 0);
  return <section className="panel" aria-label="Live market watch">
    <div className="section-head"><h2>Live market watch</h2>
      <button className="action secondary" aria-expanded={enabled} onClick={() => setEnabled(!enabled)}>{enabled ? "Close live watch" : "Show live quotes"}</button>
    </div>
    {enabled && <div>
      {!feed && <p role="status">Checking quotes…</p>}
      {feed?.status === "disabled" && <p>Live quotes need a Twelve Data API key configured on the server.</p>}
      {feed?.status === "unavailable" && <p role="status">The quote provider is unavailable. Any saved quotes are marked stale.</p>}
      {feed?.quotes.length > 0 && <>
        <p className="muted">Checks every {Math.round(feed.refresh_seconds / 60)} min while open. Quote timing depends on the data provider.</p>
        {marked && <p>Latest estimate for closing holdings <strong>{money(marked)}</strong></p>}
        <div className="scroll"><table><thead><tr><th>Market</th><th>Price</th><th>Quote time</th></tr></thead><tbody>
          {feed.quotes.map((quote) => <tr key={quote.ticker}><td>{assetNames[quote.ticker]} ({quote.symbol})</td>
            <td>{money(quote.price_cents)}</td><td>{new Date(quote.as_of).toLocaleString()}{quote.stale ? " · Stale" : ""}</td></tr>)}
        </tbody></table></div>
      </>}
    </div>}
  </section>;
}
