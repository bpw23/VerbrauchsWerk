import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, ArrowDownToLine, ArrowUpFromLine, Building2, CircleHelp, LogOut,
  Menu, Plus, RefreshCw, ShieldCheck, Users, X, Zap,
} from "lucide-react";
import {
  CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, dateTime, getToken, saveToken } from "./api.js";
import { MeterDefinitionManagement, RentalObjectManagement, RenterManagement } from "./Management.jsx";

const colors = ["#287d69", "#e7a14b", "#6687d8", "#c66d82", "#8d72bd", "#54a5a2"];
const pageTitles = {
  dashboard: "Verbrauchsdaten",
  settings: "Konfiguration",
  "rental-objects": "Mietobjekte",
  renters: "Mieter",
  "meter-definitions": "Geräteprofile",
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

  return (
    <main className="login-shell">
      <div className="login-card">
        <div className="brand-mark"><Zap size={24} fill="currentColor" /></div>
        <p className="eyebrow">MIETERSTROM PORTAL</p>
        <h1>Schön, dass Sie da sind.</h1>
        <p className="text-muted mt-2">Melden Sie sich an, um Ihre Verbrauchsdaten aufzurufen.</p>
        <form className="mt-8 space-y-4" onSubmit={submit}>
          <label className="field-label">Benutzername
            <input autoComplete="username" required value={username}
              onChange={(event) => setUsername(event.target.value)} />
          </label>
          <label className="field-label">Passwort
            <input type="password" autoComplete="current-password" required value={password}
              onChange={(event) => setPassword(event.target.value)} />
          </label>
          {error && <p className="notice notice-error">{error}</p>}
          <button className="button button-primary w-full" disabled={busy}>
            {busy ? "Anmeldung läuft…" : "Anmelden"}
          </button>
        </form>
      </div>
      <footer className="login-footer">Mieterstrom · Originalautor: BPW · © 2026</footer>
    </main>
  );
}

function App() {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(Boolean(getToken()));
  const [page, setPage] = useState("dashboard");
  const [mobileNav, setMobileNav] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!getToken()) return;
    api("/auth/me")
      .then(setUser)
      .catch(() => saveToken(null))
      .finally(() => setChecking(false));
  }, []);

  const logout = useCallback(() => {
    saveToken(null);
    setUser(null);
    setPage("dashboard");
  }, []);

  if (checking) return <div className="loading-screen"><RefreshCw className="animate-spin" /> Laden…</div>;
  if (!user) return <Login onLogin={setUser} />;

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark small"><Zap size={19} fill="currentColor" /></div>
          <span>Mieterstrom<span className="brand-dot">.</span></span>
          <button className="icon-button mobile-close" onClick={() => setMobileNav(false)} aria-label="Menü schließen"><X size={18} /></button>
        </div>
        <div className="nav-caption">ÜBERSICHT</div>
        <button className={`nav-link ${page === "dashboard" ? "nav-active" : ""}`}
          onClick={() => { setPage("dashboard"); setMobileNav(false); }}>
          <Activity size={18} /> Verbrauchsdaten
        </button>
        {user.role === "admin" && <>
          <div className="nav-caption mt-8">VERWALTUNG</div>
          <button className={`nav-link ${page === "settings" ? "nav-active" : ""}`}
            onClick={() => { setPage("settings"); setMobileNav(false); }}>
            <Building2 size={18} /> Konfiguration
          </button>
          <button className={`nav-link ${page === "rental-objects" ? "nav-active" : ""}`}
            onClick={() => { setPage("rental-objects"); setMobileNav(false); }}>
            <Building2 size={18} /> Mietobjekte
          </button>
          <button className={`nav-link ${page === "renters" ? "nav-active" : ""}`}
            onClick={() => { setPage("renters"); setMobileNav(false); }}>
            <Users size={18} /> Mieter
          </button>
          <button className={`nav-link ${page === "meter-definitions" ? "nav-active" : ""}`}
            onClick={() => { setPage("meter-definitions"); setMobileNav(false); }}>
            <ShieldCheck size={18} /> Geräteprofile
          </button>
          <button className={`nav-link ${page === "users" ? "nav-active" : ""}`}
            onClick={() => { setPage("users"); setMobileNav(false); }}>
            <Users size={18} /> Benutzer
          </button>
        </>}
        <div className="sidebar-bottom">
          <div className="help-card"><CircleHelp size={18} /><span>Ihre Daten werden regelmäßig von den konfigurierten Zählern abgefragt.</span></div>
          <button className="nav-link logout-link" onClick={logout}><LogOut size={18} /> Abmelden</button>
          <div className="profile-row">
            <div className="avatar">{user.username.slice(0, 1).toUpperCase()}</div>
            <div className="min-w-0"><div className="profile-name">{user.username}</div>
              <div className="profile-role">{user.role === "admin" ? "Administrator" : "Lesezugang"}</div></div>
            {user.role === "admin" && <ShieldCheck className="ml-auto text-brand" size={17} />}
          </div>
          <div className="copyright">Originalautor BPW · © 2026</div>
        </div>
      </aside>
      {mobileNav && <button className="nav-backdrop" onClick={() => setMobileNav(false)} aria-label="Menü schließen" />}
      <main className="main-area">
        <header className="topbar">
          <button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Menü öffnen"><Menu /></button>
          <div className="breadcrumb">Mieterstrom <span>/</span> {pageTitles[page] || "Verbrauchsdaten"}</div>
          <div className="topbar-user"><span>{user.username}</span><div className="avatar">{user.username.slice(0, 1).toUpperCase()}</div></div>
        </header>
        <section className="page-content">
          {error && <div className="notice notice-error mb-5">{error}<button onClick={() => setError("")}><X size={15} /></button></div>}
          {page === "dashboard" && <Dashboard user={user} onError={setError} />}
          {page === "settings" && <Configuration onError={setError} />}
          {page === "rental-objects" && <RentalObjectManagement onError={setError} />}
          {page === "renters" && <RenterManagement onError={setError} />}
          {page === "meter-definitions" && <MeterDefinitionManagement onError={setError} />}
          {page === "users" && <UserManagement onError={setError} />}
        </section>
      </main>
    </div>
  );
}

function Dashboard({ user, onError }) {
  const [tenants, setTenants] = useState([]);
  const [tenantId, setTenantId] = useState("");
  const [readings, setReadings] = useState([]);
  const [loading, setLoading] = useState(true);
  const requestSequence = useRef(0);
  const selectedKeyRef = useRef("");

  const load = useCallback(async () => {
    const requestId = ++requestSequence.current;
    setLoading(true);
    try {
      const [legacyTenants, rentalObjects] = await Promise.all([api("/tenants"), api("/rental-objects")]);
      if (requestId !== requestSequence.current) return;
      const available = [
        ...legacyTenants.map((item) => ({ ...item, key: `tenant:${item.id}`, kind: "tenant" })),
        ...rentalObjects.map((item) => ({ ...item, key: `rental-object:${item.id}`, kind: "rental_object" })),
      ];
      const chosen = selectedKeyRef.current && available.some((item) => item.key === selectedKeyRef.current)
        ? selectedKeyRef.current : (available[0]?.key || "");
      selectedKeyRef.current = chosen;
      setTenants(available);
      setTenantId(chosen);
      if (!chosen) {
        setReadings([]);
        return;
      }
      const selected = available.find((item) => item.key === chosen);
      const since = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString();
      const query = new URLSearchParams({ since, limit: "3000" });
      if (selected.kind === "tenant") query.set("tenant_id", String(selected.id));
      else query.set("rental_object_id", String(selected.id));
      const nextReadings = await api(`/readings?${query}`);
      if (requestId === requestSequence.current) setReadings(nextReadings);
    } catch (reason) {
      if (requestId === requestSequence.current) onError(reason.message);
    } finally {
      if (requestId === requestSequence.current) setLoading(false);
    }
  }, [onError]);

  useEffect(() => { load(); }, [load]);

  const latestByPoint = useMemo(() => {
    const latest = new Map();
    for (const reading of readings) if (!latest.has(reading.point_id)) latest.set(reading.point_id, reading);
    return [...latest.values()];
  }, [readings]);

  const chart = useMemo(() => {
    const grouped = new Map();
    const pointNames = new Map();
    for (const reading of [...readings].reverse()) {
      const time = new Date(reading.timestamp);
      const key = String(reading.point_id);
      pointNames.set(key, `${reading.point} (${reading.unit || "Wert"})`);
      const date = time.toISOString();
      if (!grouped.has(date)) grouped.set(date, { timestamp: time.getTime(), label: time.toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" }) });
      grouped.get(date)[key] = reading.value;
    }
    return { data: [...grouped.values()], pointNames };
  }, [readings]);

  const selectedTenant = tenants.find((tenant) => tenant.key === tenantId);
  const newest = readings[0];

  return (
    <>
      <div className="page-heading">
        <div><p className="eyebrow">ENERGIE IM BLICK</p><h1>Verbrauchsdaten</h1>
          <p className="text-muted">Aktuelle Messwerte und Verlauf Ihrer Messstellen.</p></div>
        <button className="button button-secondary" onClick={load} disabled={loading}><RefreshCw size={16} className={loading ? "animate-spin" : ""} /> Aktualisieren</button>
      </div>
      {!tenants.length && !loading ? (
        <div className="empty-state"><div className="empty-icon"><Building2 /></div><h2>Noch kein Mietobjekt oder Mieter zugeordnet</h2><p>Bitte wenden Sie sich an die Administration.</p></div>
      ) : <>
        <div className="dashboard-toolbar">
          <label className="field-label compact-label">Mieter / Mietobjekt
            <select value={tenantId} onChange={(event) => {
                const key = event.target.value;
                selectedKeyRef.current = key;
                setTenantId(key);
                load();
              }}>
              {tenants.map((tenant) => <option value={tenant.key} key={tenant.key}>{tenant.name}{tenant.kind === "rental_object" ? " (Mietobjekt)" : ""}</option>)}
            </select>
          </label>
          <span className="refresh-note">{selectedTenant ? `Abfrageintervall: alle ${selectedTenant.interval_minutes} Minuten` : ""}</span>
        </div>
        <div className="stats-grid">
          <StatCard icon={<Zap />} label="Messpunkte aktiv" value={latestByPoint.length} detail="mit aktuellem Messwert" />
          <StatCard icon={<Activity />} label="Messwerte im Zeitraum" value={readings.length.toLocaleString("de-DE")} detail="letzte 30 Tage" />
          <StatCard icon={<RefreshCw />} label="Letzte Erfassung" value={newest ? dateTime(newest.timestamp) : "—"} detail={newest ? newest.site : "Noch keine Messwerte"} />
        </div>
        <div className="panel chart-panel">
          <div className="panel-heading"><div><h2>Messwertverlauf</h2><p>Gespeicherte Messungen der letzten 30 Tage</p></div><span className="panel-badge"><span /> Live-Erfassung</span></div>
          {loading ? <div className="chart-placeholder">Messwerte werden geladen…</div> : chart.data.length ? (
            <div className="chart-wrap"><ResponsiveContainer width="100%" height="100%">
              <LineChart data={chart.data} margin={{ top: 10, right: 12, bottom: 4, left: 0 }}>
                <CartesianGrid stroke="#edf0f5" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: "#8995a8", fontSize: 11 }} tickLine={false} axisLine={false} minTickGap={35} />
                <YAxis tick={{ fill: "#8995a8", fontSize: 11 }} tickLine={false} axisLine={false} width={48} />
                <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e8edf3", boxShadow: "0 8px 24px #17243b12" }} />
                <Legend />
                {[...chart.pointNames].map(([key, name], index) =>
                  <Line key={key} type="monotone" dataKey={key} name={name} stroke={colors[index % colors.length]} dot={false} strokeWidth={2} connectNulls />)}
              </LineChart>
            </ResponsiveContainer></div>
          ) : <div className="chart-placeholder"><Activity size={24} /><span>Noch keine Messwerte in diesem Zeitraum.</span></div>}
        </div>
        <div className="panel readings-panel">
          <div className="panel-heading"><div><h2>Letzte Messwerte</h2><p>Die zuletzt erfassten Werte je Zählerpunkt</p></div><span className="count-pill">{latestByPoint.length} Messpunkte</span></div>
          {!latestByPoint.length && !loading ? <div className="table-empty">Sobald Messwerte erfasst wurden, erscheinen sie hier.</div> :
            <div className="table-scroll"><table><thead><tr><th>Messpunkt</th><th>Messstelle</th><th>Gerät</th><th>Messwert</th><th>Zeitpunkt</th></tr></thead>
              <tbody>{latestByPoint.map((reading) => <tr key={reading.point_id}>
                <td><span className="point-indicator" />{reading.point}</td><td>{reading.site}</td><td>{reading.device}</td>
                <td className="value-cell">{Number(reading.value).toLocaleString("de-DE", { maximumFractionDigits: 3 })} <span>{reading.unit}</span></td>
                <td className="time-cell">{dateTime(reading.timestamp)}</td>
              </tr>)}</tbody></table></div>}
        </div>
      </>}
      <div className="page-footnote">Angemeldet als {user.username} · Werte werden gemäß Mieterintervall abgefragt.</div>
    </>
  );
}

function StatCard({ icon, label, value, detail }) {
  return <div className="stat-card"><div className="stat-top"><span className="stat-icon">{icon}</span><span className="stat-label">{label}</span></div>
    <div className="stat-value">{value}</div><div className="stat-detail">{detail}</div></div>;
}

function Configuration({ onError }) {
  const [text, setText] = useState("");
  const [users, setUsers] = useState([]);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    try {
      const config = await api("/configuration");
      setText(JSON.stringify(config, null, 2));
      setLoaded(true);
    } catch (reason) { onError(reason.message); }
  }, [onError]);

  useEffect(() => {
    load();
    api("/users").then(setUsers).catch((reason) => onError(reason.message));
  }, [load, onError]);

  async function save() {
    setBusy(true);
    setNotice("");
    try {
      const result = await api("/configuration", { method: "PUT", body: text });
      setText(JSON.stringify(result.configuration, null, 2));
      setNotice("Konfiguration wurde gespeichert.");
    } catch (reason) { setNotice(reason.message); }
    finally { setBusy(false); }
  }

  function download() {
    const blob = new Blob([text || '{"tenants": []}'], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "mieterstrom-konfiguration.json";
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    try { setText(await file.text()); setNotice(`Datei ${file.name} geladen. Prüfen und anschließend speichern.`); }
    catch { setNotice("Datei konnte nicht gelesen werden."); }
    event.target.value = "";
  }

  const counts = useMemo(() => {
    try {
      const cfg = JSON.parse(text);
      const tenantSites = cfg.tenants?.flatMap((t) => t.sites || []) || [];
      const objectSites = cfg.rental_objects?.flatMap((object) => object.sites || []) || [];
      const sites = [...tenantSites, ...objectSites];
      const devices = sites.flatMap((site) => site.devices || []);
      return {
        tenants: cfg.tenants?.length || 0,
        rentalObjects: cfg.rental_objects?.length || 0,
        sites: sites.length,
        devices: devices.length,
        points: devices.flatMap((device) => device.points || []).length,
      };
    } catch { return null; }
  }, [text]);

  return <>
    <div className="page-heading"><div><p className="eyebrow">SYSTEMVERWALTUNG</p><h1>Konfiguration</h1>
      <p className="text-muted">Mieter, Messstellen, Modbus-Geräte und Registerpunkte als JSON verwalten.</p></div>
      <div className="heading-actions"><label className="button button-secondary upload-button"><ArrowUpFromLine size={16} /> JSON laden<input type="file" accept=".json,application/json" onChange={upload} /></label>
        <button className="button button-secondary" onClick={download}><ArrowDownToLine size={16} /> Export</button></div>
    </div>
    <div className="stats-grid compact-stats">
      {[["Mieter", counts?.tenants], ["Mietobjekte", counts?.rentalObjects], ["Geräte", counts?.devices], ["Messpunkte", counts?.points]].map(([label, value]) =>
        <div className="mini-stat" key={label}><span>{label}</span><strong>{value ?? "—"}</strong></div>)}
    </div>
    <div className="panel editor-panel">
      <div className="panel-heading"><div><h2>JSON-Konfiguration</h2><p>Änderungen werden erst nach dem Speichern übernommen.</p></div><span className="json-pill">JSON</span></div>
      {!loaded && !text ? <div className="chart-placeholder">Konfiguration wird geladen…</div> :
        <textarea className="json-editor" spellCheck="false" aria-label="JSON-Konfiguration" value={text} onChange={(event) => setText(event.target.value)} />}
      <div className="editor-footer">
        <div className="muted-hint">Import aktualisiert vorhandene Einträge und fügt neue hinzu. Nicht enthaltene Einträge werden nicht gelöscht.</div>
        <button className="button button-primary" onClick={save} disabled={busy || !text}><RefreshCw size={16} className={busy ? "animate-spin" : ""} /> {busy ? "Speichern…" : "Konfiguration speichern"}</button>
      </div>
      {notice && <p className={`notice ${notice.includes("gespeichert") || notice.includes("geladen") ? "notice-success" : "notice-error"} mt-4`}>{notice}</p>}
    </div>
    <div className="info-card"><CircleHelp size={19} /><div><strong>Registeradressen prüfen</strong><p>Die Beispielkonfiguration enthält Platzhalter. Registeradresse, Datentyp, Funktion und Skalierung müssen zum jeweiligen Zählerhandbuch passen. Mietobjekte und ihre Mieter werden unter „Mietobjekte“ und „Mieter“ verwaltet; Messstellen und Geräte werden hier als JSON zugeordnet.</p></div></div>
    <div className="panel user-list-panel"><div className="panel-heading"><div><h2>Bestehende Benutzer</h2><p>Benutzername im Feld <code>user</code> einem Mieter zuordnen.</p></div><span className="count-pill">{users.length}</span></div>
      <div className="user-chips">{users.map((item) => <span className="user-chip" key={item.id}><span className="user-chip-dot" />{item.username}</span>)}</div>
    </div>
  </>;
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
    <div className="page-heading"><div><p className="eyebrow">ZUGRIFFSVERWALTUNG</p><h1>Benutzer</h1>
      <p className="text-muted">Allgemeine Lesezugänge verwalten. Mieter mit eigenem Zugang werden unter „Mieter“ angelegt.</p></div>
      <span className="role-pill"><ShieldCheck size={15} /> Adminbereich</span></div>
    <div className="user-admin-grid">
      <form className="panel create-user-panel" onSubmit={create}>
        <div className="panel-heading"><div><h2>Neuen Lesezugang anlegen</h2><p>Für alte Mieter-Konfigurationen kann der Zugang über das Feld <code>user</code> zugeordnet werden.</p></div><div className="panel-icon"><Plus size={18} /></div></div>
        <label className="field-label">Benutzername<input required minLength={3} maxLength={64} pattern="[a-zA-Z0-9_.@-]+" value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label className="field-label mt-4">Passwort<input required type="password" minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} /><span className="field-help">Mindestens 12 Zeichen</span></label>
        <div className="user-form-footer">{notice && <p className={`notice ${notice.includes("angelegt") ? "notice-success" : "notice-error"}`}>{notice}</p>}
          <button className="button button-primary" disabled={busy}><Plus size={16} /> {busy ? "Wird angelegt…" : "Benutzer anlegen"}</button></div>
      </form>
      <div className="panel existing-users-panel">
        <div className="panel-heading"><div><h2>Vorhandene Zugänge</h2><p>Administratoren und Lesezugänge</p></div><span className="count-pill">{users.length} Benutzer</span></div>
        <div className="user-table">{users.map((item) => <div className="user-row" key={item.id}>
          <div className="avatar">{item.username.slice(0, 1).toUpperCase()}</div><div className="user-row-name">{item.username}<span>{item.is_active ? "Aktiv" : "Deaktiviert"}</span></div>
          <span className={`role-tag ${item.role === "admin" ? "role-admin" : ""}`}>{item.role === "admin" ? "Admin" : "Lesezugang"}</span>
        </div>)}</div>
        <p className="field-help mt-4">Admins können alle Daten sehen. Lesezugänge sehen nur ihre zugeordneten Mieter und Mietobjekte.</p>
      </div>
    </div>
  </>;
}

export default App;
