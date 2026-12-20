import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, Building2, CircleHelp, FileText, Gauge, LogOut, Plus, RefreshCw,
  ShieldCheck, Users, X, Zap,
} from "lucide-react";
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, dateTime, getToken, saveToken } from "./api.js";
import { RentalObjectManagement, RenterManagement } from "./Management.jsx";
import { MeterManagement } from "./Meters.jsx";

const colors = ["#287d69", "#e7a14b", "#6687d8", "#c66d82", "#8d72bd", "#54a5a2"];
const monthNames = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const pageTitles = {
  dashboard: "Verbrauchsdaten",
  invoices: "Abrechnungen",
  meters: "Zähler",
  "rental-objects": "Mietobjekte",
  renters: "Mieter",
  users: "Benutzer",
};

function Login({ onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const result = await api("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      saveToken(result.access_token);
      onLogin(result.user);
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return <main className="login-shell">
    <div className="login-card">
      <div className="brand-mark"><Zap size={24} fill="currentColor" /></div>
      <p className="eyebrow">MIETERSTROM PORTAL</p>
      <h1>Schön, dass Sie da sind.</h1>
      <p className="text-muted mt-2">Melden Sie sich an, um Ihre Verbrauchsdaten aufzurufen.</p>
      <form className="mt-8 space-y-4" onSubmit={submit}>
        <label className="field-label">Benutzername<input autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label className="field-label">Passwort<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        {error && <p className="notice notice-error">{error}</p>}
        <button className="button button-primary w-full" disabled={busy}>{busy ? "Anmeldung läuft…" : "Anmelden"}</button>
      </form>
    </div>
    <footer className="login-footer">Mieterstrom · Originalautor: BPW · © 2026</footer>
  </main>;
}

function App() {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(Boolean(getToken()));
  const [page, setPage] = useState("dashboard");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!getToken()) return;
    api("/auth/me").then(setUser).catch(() => saveToken(null)).finally(() => setChecking(false));
  }, []);

  const logout = useCallback(() => {
    saveToken(null);
    setUser(null);
    setPage("dashboard");
  }, []);

  if (checking) return <div className="loading-screen"><RefreshCw className="animate-spin" /> Laden…</div>;
  if (!user) return <Login onLogin={setUser} />;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="sidebar-brand"><div className="brand-mark small"><Zap size={19} fill="currentColor" /></div><span>Mieterstrom<span className="brand-dot">.</span></span></div>
      <div className="nav-caption">ÜBERSICHT</div>
      <button className={`nav-link ${page === "dashboard" ? "nav-active" : ""}`} onClick={() => setPage("dashboard")}><Activity size={18} /> Verbrauchsdaten</button>
      <button className={`nav-link ${page === "invoices" ? "nav-active" : ""}`} onClick={() => setPage("invoices")}><FileText size={18} /> Abrechnungen</button>
      {user.role === "admin" && <>
        <div className="nav-caption mt-8">VERWALTUNG</div>
        <button className={`nav-link ${page === "meters" ? "nav-active" : ""}`} onClick={() => setPage("meters")}><Gauge size={18} /> Zähler</button>
        <button className={`nav-link ${page === "rental-objects" ? "nav-active" : ""}`} onClick={() => setPage("rental-objects")}><Building2 size={18} /> Mietobjekte</button>
        <button className={`nav-link ${page === "renters" ? "nav-active" : ""}`} onClick={() => setPage("renters")}><Users size={18} /> Mieter</button>
        <button className={`nav-link ${page === "users" ? "nav-active" : ""}`} onClick={() => setPage("users")}><Users size={18} /> Benutzer</button>
      </>}
      <div className="sidebar-bottom">
        <div className="help-card"><CircleHelp size={18} /><span>Ihre Daten werden regelmäßig von den konfigurierten Zählern abgefragt.</span></div>
        <div className="copyright">Originalautor BPW · © 2026</div>
      </div>
    </aside>
    <main className="main-area">
      <header className="topbar">
        <div className="breadcrumb">Mieterstrom <span>/</span> {pageTitles[page] || "Verbrauchsdaten"}</div>
        <button type="button" className="topbar-user topbar-logout" onClick={logout} title="Abmelden">
          <span>{user.username}</span><div className="avatar">{user.username.slice(0, 1).toUpperCase()}</div><LogOut size={16} />
        </button>
      </header>
      <section className="page-content">
        {error && <div className="notice notice-error mb-5">{error}<button onClick={() => setError("")}><X size={15} /></button></div>}
        {page === "dashboard" && <Dashboard onError={setError} />}
        {page === "invoices" && <Invoices />}
        {page === "meters" && <MeterManagement onError={setError} />}
        {page === "rental-objects" && <RentalObjectManagement onError={setError} />}
        {page === "renters" && <RenterManagement onError={setError} />}
        {page === "users" && <UserManagement onError={setError} />}
      </section>
    </main>
  </div>;
}

function Invoices() {
  return <>
    <div className="page-heading"><div><p className="eyebrow">ÜBERSICHT</p><h1>Abrechnungen</h1><p className="text-muted">Der Bereich für spätere Abrechnungen.</p></div></div>
    <div className="empty-state"><div className="empty-icon"><FileText /></div><h2>Abrechnungen folgen</h2><p>Hier werden später die monatlichen Verbrauchsabrechnungen angezeigt.</p></div>
  </>;
}

function Dashboard({ onError }) {
  const [available, setAvailable] = useState([]);
  const [selectedKey, setSelectedKey] = useState("");
  const [readings, setReadings] = useState([]);
  const [meters, setMeters] = useState([]);
  const [monthly, setMonthly] = useState([]);
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const numericYear = Number(year);
  const validYear = year.trim() !== "" && Number.isInteger(numericYear) && numericYear >= 2000 && numericYear <= 2100;
  const [meterFilter, setMeterFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const requestSequence = useRef(0);

  const loadObjects = useCallback(async () => {
    try {
      const [legacyTenants, rentalObjects] = await Promise.all([api("/tenants"), api("/rental-objects")]);
      const items = [
        ...legacyTenants.map((item) => ({ ...item, key: `tenant:${item.id}`, kind: "tenant" })),
        ...rentalObjects.map((item) => ({ ...item, key: `rental-object:${item.id}`, kind: "rental_object" })),
      ];
      setAvailable(items);
      setSelectedKey((current) => items.some((item) => item.key === current) ? current : (items[0]?.key || ""));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { loadObjects(); }, [loadObjects]);

  const loadData = useCallback(async () => {
    if (!selectedKey) {
      setReadings([]);
      setMeters([]);
      setMonthly([]);
      setLoading(false);
      return;
    }
    const requestId = ++requestSequence.current;
    setLoading(true);
    try {
      const selected = available.find((item) => item.key === selectedKey);
      if (!selected) return;
      const scope = selected.kind === "tenant" ? { tenant_id: String(selected.id) } : { rental_object_id: String(selected.id) };
      const since = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString();
      const readingQuery = new URLSearchParams({ ...scope, since, limit: "3000" });
      const meterQuery = new URLSearchParams(scope);
      const monthlyRequest = validYear
        ? api(`/consumption/monthly?${new URLSearchParams({ ...scope, year: String(numericYear) })}`)
        : Promise.resolve({ months: [] });
      const [nextReadings, nextMeters, monthlyResult] = await Promise.all([
        api(`/readings?${readingQuery}`),
        api(`/meters?${meterQuery}`),
        monthlyRequest,
      ]);
      if (requestId !== requestSequence.current) return;
      setReadings(nextReadings);
      setMeters(nextMeters);
      setMonthly(monthlyResult.months || []);
    } catch (reason) {
      if (requestId === requestSequence.current) onError(reason.message);
    } finally {
      if (requestId === requestSequence.current) setLoading(false);
    }
  }, [available, selectedKey, year, onError]);

  useEffect(() => { loadData(); }, [loadData]);
  useEffect(() => { setMeterFilter("all"); }, [selectedKey]);

  const filteredReadings = useMemo(() => meterFilter === "all" ? readings : readings.filter((reading) => String(reading.device_id) === meterFilter), [readings, meterFilter]);
  const latestByPoint = useMemo(() => {
    const latest = new Map();
    for (const reading of filteredReadings) if (!latest.has(reading.point_id)) latest.set(reading.point_id, reading);
    return [...latest.values()];
  }, [filteredReadings]);

  const chart = useMemo(() => {
    const grouped = new Map();
    const pointNames = new Map();
    for (const reading of [...filteredReadings].reverse()) {
      const time = new Date(reading.timestamp);
      const key = String(reading.point_id);
      pointNames.set(key, `${reading.device} · ${reading.point} (${reading.unit || "Wert"})`);
      const date = time.toISOString();
      if (!grouped.has(date)) grouped.set(date, { timestamp: time.getTime(), label: time.toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) });
      grouped.get(date)[key] = reading.value;
    }
    return { data: [...grouped.values()], pointNames };
  }, [filteredReadings]);

  const monthlyPoints = useMemo(() => {
    const points = new Map();
    const ensure = (point, device) => {
      if (!points.has(point.id)) points.set(point.id, {
        point_id: point.id,
        device_id: device.id,
        device: device.name,
        point: point.name,
        unit: point.unit,
        values: Array(12).fill(null),
        complete: Array(12).fill(false),
        reset: Array(12).fill(false),
      });
      return points.get(point.id);
    };
    for (const meter of meters) {
      if (meterFilter !== "all" && String(meter.id) !== meterFilter) continue;
      for (const point of meter.points || []) {
        if (["kwh", "kvarh"].includes(point.unit?.toLowerCase()) || /energie|verbrauch/i.test(point.name)) ensure(point, meter);
      }
    }
    for (const row of monthly) {
      if (meterFilter !== "all" && String(row.device_id) !== meterFilter) continue;
      const entry = ensure({ id: row.point_id, name: row.point, unit: row.unit }, { id: row.device_id, name: row.device });
      entry.values[row.month - 1] = row.value;
      entry.complete[row.month - 1] = row.complete;
      entry.reset[row.month - 1] = row.reset;
    }
    return [...points.values()];
  }, [meters, monthly, meterFilter]);

  const selected = available.find((item) => item.key === selectedKey);
  const newest = filteredReadings[0];
  const rentalObjects = available.filter((item) => item.kind === "rental_object");
  const legacyTenants = available.filter((item) => item.kind === "tenant");

  function refresh() {
    loadObjects();
    loadData();
  }

  return <>
    <div className="page-heading"><div><p className="eyebrow">ENERGIE IM BLICK</p><h1>Verbrauchsdaten</h1><p className="text-muted">Messwerte und Monatsverbrauch des ausgewählten Mietobjekts.</p></div>
      <button className="button button-secondary" onClick={refresh} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> Aktualisieren</button></div>
    {!available.length && !loading ? <div className="empty-state"><div className="empty-icon"><Building2 /></div><h2>Noch kein Mietobjekt oder Mieter zugeordnet</h2><p>Bitte wenden Sie sich an die Administration.</p></div> : <>
      <div className="dashboard-toolbar dashboard-filters">
        <label className="field-label compact-label">Mietobjekt / Mieter<select value={selectedKey} onChange={(event) => setSelectedKey(event.target.value)}>
          {rentalObjects.length > 0 && <optgroup label="Mietobjekte">{rentalObjects.map((item) => <option value={item.key} key={item.key}>{item.name}</option>)}</optgroup>}
          {legacyTenants.length > 0 && <optgroup label="Ältere Mieter">{legacyTenants.map((item) => <option value={item.key} key={item.key}>{item.name}</option>)}</optgroup>}
        </select></label>
        <label className="field-label year-field">Jahr<input type="number" min={2000} max={2100} required value={year} onChange={(event) => setYear(event.target.value)} /></label>
        <label className="field-label">Zähler<select value={meterFilter} onChange={(event) => setMeterFilter(event.target.value)}><option value="all">Alle Zähler</option>{meters.map((meter) => <option value={meter.id} key={meter.id}>{meter.name}</option>)}</select></label>
        <span className="refresh-note">{selected ? `Abfrageintervall: alle ${selected.interval_minutes} Minuten` : ""}</span>
      </div>
      <div className="stats-grid">
        <StatCard icon={<Gauge />} label="Zähler" value={meters.length} detail="am ausgewählten Objekt" />
        <StatCard icon={<Activity />} label="Messwerte (30 Tage)" value={filteredReadings.length.toLocaleString("de-DE")} detail={meterFilter === "all" ? "alle Zähler" : "gefilterter Zähler"} />
        <StatCard icon={<RefreshCw />} label="Letzte Erfassung" value={newest ? dateTime(newest.timestamp) : "—"} detail={newest ? newest.site : "Noch keine Messwerte"} />
      </div>
      <div className="panel monthly-panel">
        <div className="panel-heading"><div><h2>Monatsverbrauch {validYear ? numericYear : "—"}</h2><p>Differenz aufeinanderfolgender Energie-Zählerstände je Zähler und Messpunkt.</p></div><span className="panel-badge"><span /> Jahresauswertung</span></div>
        {monthlyPoints.length ? <div className="table-scroll monthly-table"><table><thead><tr><th>Monat</th>{monthlyPoints.map((point) => <th key={point.point_id}>{point.device} · {point.point} ({point.unit})</th>)}</tr></thead>
          <tbody>{monthNames.map((name, index) => <tr key={name}><td>{name}</td>{monthlyPoints.map((point) => {
            const value = point.values[index];
            return <td className="value-cell" key={point.point_id}>{value === null ? "—" : `${Number(value).toLocaleString("de-DE", { maximumFractionDigits: 3 })} ${point.unit}`}{value === null ? "" : point.reset[index] ? " *" : point.complete[index] ? "" : " ~"}</td>;
          })}</tr>)}</tbody></table></div> : <div className="chart-placeholder"><Activity size={24} /><span>Keine Energie-Messpunkte (z. B. kWh) konfiguriert.</span></div>}
        <p className="field-help">— = kein ausreichender Vergleichsstand. ~ = unvollständiger Vergleich. * = Zählerstand wurde zurückgesetzt.</p>
      </div>
      <div className="panel chart-panel">
        <div className="panel-heading"><div><h2>Messwertverlauf</h2><p>Gespeicherte Messungen der letzten 30 Tage</p></div><span className="panel-badge"><span /> Live-Erfassung</span></div>
        {loading ? <div className="chart-placeholder">Messwerte werden geladen…</div> : chart.data.length ? <div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><LineChart data={chart.data} margin={{ top: 10, right: 12, bottom: 4, left: 0 }}>
          <CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="label" tick={{ fill: "#8995a8", fontSize: 11 }} tickLine={false} axisLine={false} minTickGap={35} /><YAxis tick={{ fill: "#8995a8", fontSize: 11 }} tickLine={false} axisLine={false} width={48} />
          <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e8edf3", boxShadow: "0 8px 24px #17243b12" }} /><Legend />
          {[...chart.pointNames].map(([key, name], index) => <Line key={key} type="monotone" dataKey={key} name={name} stroke={colors[index % colors.length]} dot={false} strokeWidth={2} connectNulls />)}
        </LineChart></ResponsiveContainer></div> : <div className="chart-placeholder"><Activity size={24} /><span>Noch keine Messwerte in diesem Zeitraum.</span></div>}
      </div>
      <div className="panel readings-panel">
        <div className="panel-heading"><div><h2>Letzte Messwerte</h2><p>Die zuletzt erfassten Werte je Zählerpunkt</p></div><span className="count-pill">{latestByPoint.length} Messpunkte</span></div>
        {!latestByPoint.length && !loading ? <div className="table-empty">Sobald Messwerte erfasst wurden, erscheinen sie hier.</div> : <div className="table-scroll"><table><thead><tr><th>Messpunkt</th><th>Messstelle</th><th>Zähler</th><th>Messwert</th><th>Zeitpunkt</th></tr></thead>
          <tbody>{latestByPoint.map((reading) => <tr key={reading.point_id}><td><span className="point-indicator" />{reading.point}</td><td>{reading.site}</td><td>{reading.device}</td><td className="value-cell">{Number(reading.value).toLocaleString("de-DE", { maximumFractionDigits: 3 })} <span>{reading.unit}</span></td><td className="time-cell">{dateTime(reading.timestamp)}</td></tr>)}</tbody></table></div>}
      </div>
    </>}
    <div className="page-footnote">Werte werden gemäß Objektintervall abgefragt.</div>
  </>;
}

function StatCard({ icon, label, value, detail }) {
  return <div className="stat-card"><div className="stat-top"><span className="stat-icon">{icon}</span><span className="stat-label">{label}</span></div><div className="stat-value">{value}</div><div className="stat-detail">{detail}</div></div>;
}

function UserManagement({ onError }) {
  const [users, setUsers] = useState([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api("/users").then(setUsers).catch((reason) => onError(reason.message)), [onError]);
  useEffect(() => { load(); }, [load]);

  async function create(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    try {
      await api("/users", { method: "POST", body: JSON.stringify({ username, password }) });
      setUsername("");
      setPassword("");
      setNotice("Lesezugang wurde angelegt.");
      await load();
    } catch (reason) { setNotice(reason.message); }
    finally { setBusy(false); }
  }

  return <>
    <div className="page-heading"><div><p className="eyebrow">ZUGRIFFSVERWALTUNG</p><h1>Benutzer</h1><p className="text-muted">Allgemeine Lesezugänge verwalten. Mieter mit eigenem Zugang werden unter „Mieter“ angelegt.</p></div><span className="role-pill"><ShieldCheck size={15} /> Adminbereich</span></div>
    <div className="user-admin-grid">
      <form className="panel create-user-panel" onSubmit={create}><div className="panel-heading"><div><h2>Neuen Lesezugang anlegen</h2><p>Für alte Mieter-Konfigurationen kann der Zugang über das Feld <code>user</code> zugeordnet werden.</p></div><div className="panel-icon"><Plus size={18} /></div></div>
        <label className="field-label">Benutzername<input required minLength={3} maxLength={64} pattern="[a-zA-Z0-9_.@-]+" value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label className="field-label mt-4">Passwort<input required type="password" minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} /><span className="field-help">Mindestens 12 Zeichen</span></label>
        <div className="user-form-footer">{notice && <p className={`notice ${notice.includes("angelegt") ? "notice-success" : "notice-error"}`}>{notice}</p>}<button className="button button-primary" disabled={busy}><Plus size={16} /> {busy ? "Wird angelegt…" : "Benutzer anlegen"}</button></div>
      </form>
      <div className="panel existing-users-panel"><div className="panel-heading"><div><h2>Vorhandene Zugänge</h2><p>Administratoren und Lesezugänge</p></div><span className="count-pill">{users.length} Benutzer</span></div>
        <div className="user-table">{users.map((item) => <div className="user-row" key={item.id}><div className="avatar">{item.username.slice(0, 1).toUpperCase()}</div><div className="user-row-name">{item.username}<span>{item.is_active ? "Aktiv" : "Deaktiviert"}</span></div><span className={`role-tag ${item.role === "admin" ? "role-admin" : ""}`}>{item.role === "admin" ? "Admin" : "Lesezugang"}</span></div>)}</div>
        <p className="field-help mt-4">Admins können alle Daten sehen. Lesezugänge sehen nur ihre zugeordneten Mieter und Mietobjekte.</p>
      </div>
    </div>
  </>;
}

export default App;
