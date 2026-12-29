import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import appLogo from "./icon.png";
import {
  Activity, Building2, ChevronDown, ClipboardPlus, FileText, Gauge, LockOpen, LogOut, Pencil, Plus, RefreshCw,
  Trash2, Users, X, Settings2, Menu,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, dateTime, getToken, saveToken } from "./api.js";
import { RentalObjectManagement, RenterManagement } from "./Management.jsx";
import { MeterManagement } from "./Meters.jsx";
import { InvoiceManagement } from "./Invoices.jsx";
import { SettingsManagement } from "./Settings.jsx";
import { UserProfile } from "./UserProfile.jsx";
import { LoggingManagement } from "./Logging.jsx";
import { TenantReadingManagement } from "./TenantReadings.jsx";
import { useGlobalTooltips } from "./GlobalTooltips.jsx";

const colors = ["#187347", "#e7a14b", "#6687d8", "#c66d82", "#8d72bd", "#54a5a2"];
const monthNames = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
const githubProjectUrl = "https://github.com/bpw23/mieterstrom";
const pageTitles = {
  dashboard: "Verbrauchsdaten",
  invoices: "Abrechnungen",
  reading: "Ablesen",
  meters: "Zähler",
  "rental-objects": "Mietobjekte",
  renters: "Mieter",
  users: "Benutzer",
  settings: "Einstellungen",
  logging: "Logging",
  profile: "Mein Konto",
};

function loggingSeenKey(userId) {
  return `verbrauchswerk-logging-seen-${userId}`;
}

function Login({ onLogin, resetNotice }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirmation, setPasswordConfirmation] = useState("");
  const [setupRequired, setSetupRequired] = useState(false);
  const [statusLoading, setStatusLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api("/auth/status").then((result) => {
      if (active) setSetupRequired(result.setup_required);
    }).catch((reason) => {
      if (active) setError(reason.message);
    }).finally(() => {
      if (active) setStatusLoading(false);
    });
    return () => { active = false; };
  }, []);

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

  async function setupAdmin(event) {
    event.preventDefault();
    setError("");
    if (password !== passwordConfirmation) {
      setError("Die Passwörter stimmen nicht überein.");
      return;
    }
    setBusy(true);
    try {
      const result = await api("/auth/setup-admin", {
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
      <div className="login-brand">
        <img className="app-logo login-logo" src={appLogo} alt="VerbrauchsWerk Logo" />
        <span className="login-portal-title">VerbrauchsWerk Portal</span>
      </div>
      <h1>{setupRequired ? "Administrator einrichten." : "Schön, dass Sie da sind."}</h1>
      <p className="text-muted mt-2">{setupRequired
        ? "Die Datenbank ist leer. Legen Sie den ersten Administrator an, um VerbrauchsWerk zu verwenden."
        : "Melden Sie sich an, um Ihre Verbrauchsdaten aufzurufen."}</p>
      {resetNotice && <div className="notice notice-success mt-4">{resetNotice}</div>}
      {statusLoading ? <p className="text-muted mt-8">Status wird geladen…</p> : setupRequired ? <form className="mt-8 space-y-4" onSubmit={setupAdmin}>
        <label className="field-label">Admin-Benutzername<input autoComplete="username" required minLength={3} maxLength={64} pattern="[a-zA-Z0-9_.@-]+" value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label className="field-label">Passwort<input type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        <label className="field-label">Passwort wiederholen<input type="password" autoComplete="new-password" required minLength={12} value={passwordConfirmation} onChange={(event) => setPasswordConfirmation(event.target.value)} /></label>
        {error && <p className="notice notice-error">{error}</p>}
        <button className="button button-primary w-full" disabled={busy}>{busy ? "Administrator wird angelegt…" : "Administrator anlegen"}</button>
      </form> : <form className="mt-8 space-y-4" onSubmit={submit}>
        <label className="field-label">Benutzername<input autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <label className="field-label">Passwort<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        {error && <p className="notice notice-error">{error}</p>}
        <button className="button button-primary w-full" disabled={busy}>{busy ? "Anmeldung läuft…" : "Anmelden"}</button>
      </form>}
    </div>
    <footer className="login-footer"><a href={githubProjectUrl} target="_blank" rel="noreferrer">© 2026 by B. Prins-Wißgott</a></footer>
  </main>;
}

function App() {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(Boolean(getToken()));
  const [page, setPage] = useState("dashboard");
  const [menuOpen, setMenuOpen] = useState(false);
  const [error, setError] = useState("");
  const [resetNotice, setResetNotice] = useState("");
  const [unreadDataSourceErrors, setUnreadDataSourceErrors] = useState(0);
  useGlobalTooltips();

  useEffect(() => {
    if (!getToken()) return;
    api("/auth/me").then(setUser).catch(() => saveToken(null)).finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    if (!user || user.role !== "admin") {
      setUnreadDataSourceErrors(0);
      return;
    }
    const key = loggingSeenKey(user.id);
    if (page === "logging") {
      localStorage.setItem(key, new Date().toISOString());
      setUnreadDataSourceErrors(0);
      return;
    }
    let active = true;
    const checkUnread = async () => {
      const stored = localStorage.getItem(key);
      const since = stored || new Date().toISOString();
      if (!stored) localStorage.setItem(key, since);
      try {
        const result = await api(`/logs/unread-count?since=${encodeURIComponent(since)}`);
        if (active) setUnreadDataSourceErrors(result.count || 0);
      } catch {
        if (active) setUnreadDataSourceErrors(0);
      }
    };
    checkUnread();
    const interval = window.setInterval(checkUnread, 30000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [user?.id, user?.role, page]);

  const navigate = useCallback((nextPage) => {
    if (nextPage === "logging" && user?.role === "admin") {
      localStorage.setItem(loggingSeenKey(user.id), new Date().toISOString());
      setUnreadDataSourceErrors(0);
    }
    setPage(nextPage);
    setMenuOpen(false);
  }, [user?.id, user?.role]);

  const logout = useCallback(() => {
    saveToken(null);
    setUser(null);
    setError("");
    setPage("dashboard");
    setMenuOpen(false);
  }, []);

  if (checking) return <div className="loading-screen"><RefreshCw size={31} className="animate-spin" /> Laden…</div>;
  if (!user) return <Login resetNotice={resetNotice} onLogin={(loggedUser) => {
    setUser(loggedUser);
    setResetNotice("");
  }} />;

  return <div className="app-shell">
    <aside id="main-navigation" className={`sidebar ${menuOpen ? "sidebar-open" : ""}`}>
      <div className="sidebar-brand"><img className="app-logo sidebar-logo" src={appLogo} alt="" /><span>VerbrauchsWerk<span className="brand-dot">.</span></span>
        <button type="button" className="icon-button mobile-close" aria-label="Menü schließen" onClick={() => setMenuOpen(false)}><X size={21} /></button>
      </div>
      <div className="nav-caption">ÜBERSICHT</div>
      <button className={`nav-link ${page === "dashboard" ? "nav-active" : ""}`} onClick={() => navigate("dashboard")}><Activity size={23} /> Verbrauchsdaten</button>
      <button className={`nav-link ${page === "invoices" ? "nav-active" : ""}`} onClick={() => navigate("invoices")}><FileText size={23} /> Abrechnungen</button>
      {user.role !== "admin" && <button className={`nav-link ${page === "reading" ? "nav-active" : ""}`} onClick={() => navigate("reading")}><ClipboardPlus size={23} /> Ablesen</button>}
      {user.role === "admin" && <>
        <div className="nav-caption mt-8">VERWALTUNG</div>
        <button className={`nav-link ${page === "meters" ? "nav-active" : ""}`} onClick={() => navigate("meters")}><Gauge size={23} /> Zähler</button>
        <button className={`nav-link ${page === "rental-objects" ? "nav-active" : ""}`} onClick={() => navigate("rental-objects")}><Building2 size={23} /> Mietobjekte</button>
        <button className={`nav-link ${page === "renters" ? "nav-active" : ""}`} onClick={() => navigate("renters")}><Users size={23} /> Mieter</button>
        <button className={`nav-link ${page === "users" ? "nav-active" : ""}`} onClick={() => navigate("users")}><Users size={23} /> Benutzer</button>
        <button className={`nav-link ${page === "settings" ? "nav-active" : ""}`} onClick={() => navigate("settings")}><Settings2 size={23} /> Einstellungen</button>
        <button className={`nav-link ${page === "logging" ? "nav-active" : ""}`} onClick={() => navigate("logging")}><FileText size={23} /> Logging{unreadDataSourceErrors > 0 && <span className="nav-log-badge" title={`${unreadDataSourceErrors} neue Datenquellen-Fehler`}>{unreadDataSourceErrors > 99 ? "99+" : unreadDataSourceErrors}</span>}</button>
      </>}
      <div className="sidebar-bottom">
        <div className="copyright"><a href={githubProjectUrl} target="_blank" rel="noreferrer">© 2026 by B. Prins-Wißgott</a></div>
      </div>
    </aside>
    {menuOpen && <button type="button" className="nav-backdrop" aria-label="Menü schließen" onClick={() => setMenuOpen(false)} />}
    <main className="main-area">
      <header className="topbar">
        <button type="button" className="icon-button mobile-menu" aria-label="Menü öffnen" aria-controls="main-navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(true)}><Menu size={31} /></button>
        <div className="breadcrumb">VerbrauchsWerk <span>/</span> {pageTitles[page] || "Verbrauchsdaten"}</div>
        <div className="topbar-actions">
          <button type="button" className="topbar-user topbar-profile" onClick={() => navigate("profile")} title="Mein Konto">
            <span>{user.username}</span><div className="avatar">{user.username.slice(0, 1).toUpperCase()}</div>
          </button>
          <button type="button" className="icon-button topbar-logout" onClick={logout} title="Abmelden" aria-label="Abmelden"><LogOut size={20} /></button>
        </div>
      </header>
      <section className="page-content">
        {error && (error === "Anmeldung erforderlich"
          ? <div className="notice notice-error notice-auth-required mb-5" role="alert">
              <div className="notice-auth-content">
                <strong>Anmeldung erforderlich</strong>
                <span>Ihre Sitzung ist abgelaufen. Bitte melden Sie sich erneut an, um fortzufahren.</span>
              </div>
              <button type="button" className="button button-primary" onClick={logout}>Zum Login</button>
            </div>
          : <div className="notice notice-error mb-5">{error}<button onClick={() => setError("")}><X size={20} /></button></div>)}
        {page === "dashboard" && <Dashboard onError={setError} />}
        {page === "invoices" && <InvoiceManagement onError={setError} canCreate={user.role === "admin"} />}
        {page === "reading" && user.role !== "admin" && <TenantReadingManagement onError={setError} />}
        {page === "settings" && user.role === "admin" && <SettingsManagement onError={setError} onReset={(message) => {
          saveToken(null);
          setUser(null);
          setResetNotice(message);
          setPage("dashboard");
          setMenuOpen(false);
        }} />}
        {page === "logging" && user.role === "admin" && <LoggingManagement />}
        {page === "profile" && <UserProfile user={user} />}
        {page === "meters" && <MeterManagement onError={setError} />}
        {page === "rental-objects" && <RentalObjectManagement onError={setError} />}
        {page === "renters" && <RenterManagement onError={setError} />}
        {page === "users" && <UserManagement onError={setError} />}
      </section>
    </main>
  </div>;
}

function SearchableRenterSelect({ items, value, onChange }) {
  const selected = items.find((item) => item.key === value);
  const [query, setQuery] = useState(selected?.name || "");
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => { setQuery(selected?.name || ""); }, [selected?.name]);

  const normalizedQuery = query.trim().toLocaleLowerCase("de");
  const filtered = items.filter((item) => item.name.toLocaleLowerCase("de").includes(normalizedQuery));
  const current = filtered.filter((item) => !item.is_former);
  const former = filtered.filter((item) => item.is_former);

  function choose(item) {
    onChange(item.key);
    setQuery(item.name);
    setOpen(false);
  }

  function handleKeyDown(event) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((currentIndex) => {
        const direction = event.key === "ArrowDown" ? 1 : -1;
        return Math.max(0, Math.min(filtered.length - 1, currentIndex + direction));
      });
    } else if (event.key === "Enter" && open && filtered[activeIndex]) {
      event.preventDefault();
      choose(filtered[activeIndex]);
    } else if (event.key === "Escape") {
      setOpen(false);
      setQuery(selected?.name || "");
    }
  }

  function renderOption(item) {
    const active = filtered.indexOf(item) === activeIndex;
    return <button type="button" role="option" aria-selected={item.key === value} className={`searchable-option ${active ? "active" : ""}`} key={item.key} onClick={() => choose(item)}>
      <span>{item.name}</span><small>{item.is_former ? `Auszug: ${item.move_out_date || "nicht gesetzt"}` : `Einzug: ${item.move_in_date || "nicht gesetzt"}`}</small>
    </button>;
  }

  return <div className="field-label compact-label searchable-select">
    <span>Mieter</span>
    <div className="searchable-input-wrap">
      <input aria-label="Mieter nach Namen suchen" role="combobox" aria-autocomplete="list" aria-expanded={open} placeholder="Name suchen…" value={query}
        onFocus={() => { setOpen(true); setQuery(""); setActiveIndex(0); }}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); setActiveIndex(0); }}
        onBlur={() => { setOpen(false); setQuery(selected?.name || ""); }}
        onKeyDown={handleKeyDown} />
      <button type="button" className="searchable-select-toggle" tabIndex={-1} aria-label="Mieterauswahl öffnen" onMouseDown={(event) => event.preventDefault()} onClick={() => { setQuery(""); setOpen((current) => !current); setActiveIndex(0); }}><ChevronDown size={21} /></button>
    </div>
    {open && <div className="searchable-dropdown" role="listbox" onMouseDown={(event) => event.preventDefault()}>
      {current.length > 0 && <><div className="searchable-group-label">Mieter</div>{current.map(renderOption)}</>}
      {former.length > 0 && <><div className="searchable-group-label">Ältere Mieter</div>{former.map(renderOption)}</>}
      {!filtered.length && <div className="searchable-empty">Kein Mieter gefunden.</div>}
    </div>}
  </div>;
}

function formatShortDate(isoDate) {
  const [, month, day] = isoDate.split("-");
  return `${day}.${month}.`;
}

function buildDailyChart(points) {
  const pointNames = new Map();
  const rowsByDate = new Map();
  for (const point of points) {
    const key = String(point.point_id);
    pointNames.set(key, `${point.device} · ${point.point} (${point.unit || "Wert"})`);
    for (const entry of point.values || []) {
      if (!rowsByDate.has(entry.date)) {
        rowsByDate.set(entry.date, { date: entry.date, label: formatShortDate(entry.date) });
      }
      rowsByDate.get(entry.date)[key] = entry.value;
    }
  }
  const data = [...rowsByDate.values()].sort((left, right) => left.date.localeCompare(right.date));
  return { data, pointNames };
}

function buildMonthlyChart(points) {
  const pointNames = new Map();
  const data = monthNames.map((name) => ({ label: name }));
  for (const point of points) {
    const key = String(point.point_id);
    pointNames.set(key, `${point.device} · ${point.point} (${point.unit || "Wert"})`);
    data.forEach((row, index) => { row[key] = point.values[index]; });
  }
  return { data, pointNames };
}

function Dashboard({ onError }) {
  const [available, setAvailable] = useState([]);
  const [renterItems, setRenterItems] = useState([]);
  const [selectedRenterKey, setSelectedRenterKey] = useState("");
  const [selectedObjectKey, setSelectedObjectKey] = useState("all");
  const [readings, setReadings] = useState([]);
  const [readingCount, setReadingCount] = useState(0);
  const [meters, setMeters] = useState([]);
  const [daily, setDaily] = useState([]);
  const [monthly, setMonthly] = useState([]);
  const [chartMode, setChartMode] = useState("daily");
  const [selectedChartPointKey, setSelectedChartPointKey] = useState("");
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const numericYear = Number(year);
  const validYear = year.trim() !== "" && Number.isInteger(numericYear) && numericYear >= 2000 && numericYear <= 2100;
  const [meterFilter, setMeterFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const requestSequence = useRef(0);
  const selectedRenter = renterItems.find((item) => item.key === selectedRenterKey);
  const selectedObject = available.find((item) => item.key === selectedObjectKey);

  const loadObjects = useCallback(async () => {
    try {
      const [rentalObjects, consumptionRenters] = await Promise.all([
        api("/rental-objects"), api("/consumption/renters"),
      ]);
      const objectItems = rentalObjects.map((item) => ({
        ...item, key: `rental-object:${item.id}`, kind: "rental_object",
      }));
      const renterOptions = consumptionRenters.map((item) => ({
        ...item, key: `renter:${item.id}`, kind: "renter",
      }));
      setAvailable(objectItems);
      setRenterItems(renterOptions);
      setSelectedRenterKey((current) => renterOptions.some((item) => item.key === current)
        ? current
        : (renterOptions[0]?.key || ""));
      setSelectedObjectKey((current) => current === "all" || objectItems.some((item) => item.key === current) ? current : "all");
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { loadObjects(); }, [loadObjects]);
  useEffect(() => {
    setSelectedObjectKey("all");
    setMeterFilter("all");
  }, [selectedRenterKey]);

  const loadData = useCallback(async () => {
    let scope = null;
    if (selectedObject) {
      scope = { rental_object_id: String(selectedObject.id) };
    } else if (selectedRenter?.kind === "renter") {
      scope = { renter_id: String(selectedRenter.id) };
    }
    if (!scope) {
      setReadings([]);
      setReadingCount(0);
      setMeters([]);
      setDaily([]);
      setMonthly([]);
      setLoading(false);
      return;
    }
    const requestId = ++requestSequence.current;
    setLoading(true);
    try {
      const since = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString();
      const readingQuery = new URLSearchParams({ ...scope, since, limit: "3000" });
      const countQuery = new URLSearchParams({ ...scope, since });
      if (meterFilter !== "all") countQuery.set("device_id", meterFilter);
      const meterQuery = new URLSearchParams(scope);
      const dailyQuery = new URLSearchParams({ ...scope, days: "30" });
      const monthlyRequest = validYear
        ? api(`/consumption/monthly?${new URLSearchParams({ ...scope, year: String(numericYear) })}`)
        : Promise.resolve({ months: [] });
      const [nextReadings, countResult, nextMeters, dailyResult, monthlyResult] = await Promise.all([
        api(`/readings?${readingQuery}`),
        api(`/readings/count?${countQuery}`),
        api(`/meters?${meterQuery}`),
        api(`/consumption/daily?${dailyQuery}`),
        monthlyRequest,
      ]);
      if (requestId !== requestSequence.current) return;
      setReadings(nextReadings);
      setReadingCount(countResult.count || 0);
      setMeters(nextMeters);
      setDaily(dailyResult.points || []);
      setMonthly(monthlyResult.months || []);
    } catch (reason) {
      if (requestId === requestSequence.current) onError(reason.message);
    } finally {
      if (requestId === requestSequence.current) setLoading(false);
    }
  }, [available, selectedObject, selectedRenter, selectedObjectKey, selectedRenterKey, meterFilter, year, onError]);

  useEffect(() => { loadData(); }, [loadData]);
  useEffect(() => { setMeterFilter("all"); }, [selectedRenterKey, selectedObjectKey]);

  const filteredReadings = useMemo(() => meterFilter === "all" ? readings : readings.filter((reading) => String(reading.device_id) === meterFilter), [readings, meterFilter]);
  const latestByPoint = useMemo(() => {
    const latest = new Map();
    for (const reading of filteredReadings) if (!latest.has(reading.point_id)) latest.set(reading.point_id, reading);
    return [...latest.values()];
  }, [filteredReadings]);

  const filteredDailyPoints = useMemo(() => meterFilter === "all" ? daily : daily.filter((point) => String(point.device_id) === meterFilter), [daily, meterFilter]);
  const dailyChart = useMemo(() => buildDailyChart(filteredDailyPoints), [filteredDailyPoints]);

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
        if (["kwh", "kvarh"].includes((point.unit || "").trim().toLowerCase()) || /energie|verbrauch|energy/i.test(point.name)) ensure(point, meter);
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

  const monthlyChart = useMemo(() => buildMonthlyChart(monthlyPoints), [monthlyPoints]);
  const chart = chartMode === "monthly" ? monthlyChart : dailyChart;
  const chartPointEntries = useMemo(() => [...chart.pointNames.entries()], [chart.pointNames]);
  const firstEntryWithValues = useMemo(() => chartPointEntries.find(([key]) =>
    chart.data.some((row) => row[key] !== null && row[key] !== undefined)
  )?.[0] || "", [chart.data, chartPointEntries]);
  const activeChartPointKey = chart.pointNames.has(selectedChartPointKey)
    ? selectedChartPointKey
    : (firstEntryWithValues || chartPointEntries[0]?.[0] || "");
  const activeChartPointEntry = chartPointEntries.find(([key]) => key === activeChartPointKey) || null;
  const activeChartColor = activeChartPointEntry
    ? colors[chartPointEntries.indexOf(activeChartPointEntry) % colors.length]
    : colors[0];
  const chartHasValues = activeChartPointKey
    ? chart.data.some((row) => row[activeChartPointKey] !== null && row[activeChartPointKey] !== undefined)
    : false;

  useEffect(() => {
    if (activeChartPointKey !== selectedChartPointKey) {
      setSelectedChartPointKey(activeChartPointKey);
    }
  }, [activeChartPointKey, selectedChartPointKey]);

  const newest = filteredReadings[0];
  const rentalObjects = available.filter((item) => item.kind === "rental_object");
  const visibleObjects = rentalObjects.filter((item) =>
    !selectedRenter || !item.renter_id || String(item.renter_id) === String(selectedRenter.id)
  );
  const selectedMeter = meters.find((item) => String(item.id) === meterFilter);

  function changeRenter(key) {
    setSelectedRenterKey(key);
    setSelectedObjectKey("all");
    setMeterFilter("all");
  }

  function refresh() {
    loadObjects();
    loadData();
  }

  return <>
    <div className="page-heading"><div><p className="eyebrow">ENERGIE IM BLICK</p><h1>Verbrauchsdaten</h1><p className="text-muted">Messwerte und Monatsverbrauch des ausgewählten Mieters oder Mietobjekts.</p></div>
      <button className="button button-secondary" onClick={refresh} disabled={loading}><RefreshCw size={21} className={loading ? "animate-spin" : ""} /> Aktualisieren</button></div>
    {!available.length && !renterItems.length && !loading ? <div className="empty-state"><div className="empty-icon"><Building2 size={31} /></div><h2>Noch kein Mietobjekt oder Mieter zugeordnet</h2><p>Bitte wenden Sie sich an die Administration.</p></div> : <>
      <div className="dashboard-toolbar dashboard-filters">
        <SearchableRenterSelect items={renterItems} value={selectedRenterKey} onChange={changeRenter} />
        <label className="field-label compact-label">Mietobjekt<select value={selectedObjectKey} onChange={(event) => setSelectedObjectKey(event.target.value)}>
          <option value="all">Alle Mietobjekte</option>{visibleObjects.map((item) => <option value={item.key} key={item.key}>{item.name}{!item.renter_id ? " (ohne Mieter)" : ""}</option>)}
        </select></label>
        <label className="field-label year-field">Jahr<input type="number" min={2000} max={2100} required value={year} onChange={(event) => setYear(event.target.value)} /></label>
        <label className="field-label">Zähler<select value={meterFilter} onChange={(event) => setMeterFilter(event.target.value)}><option value="all">Alle Zähler</option>{meters.map((meter) => <option value={meter.id} key={meter.id}>{meter.name} · Nr. {meter.meter_number || "—"}</option>)}</select></label>
        <span className="refresh-note">{selectedMeter && selectedMeter.reading_mode !== "manual" ? `Abfrageintervall: alle ${selectedMeter.interval_minutes} Minuten` : ""}</span>
      </div>
      <div className="stats-grid dashboard-stats">
        <StatCard icon={<Gauge />} label="Zähler" value={meters.length} detail="im ausgewählten Filter" />
        <StatCard icon={<Activity />} label="Messwerte (30 Tage)" value={readingCount.toLocaleString("de-DE")} detail={meterFilter === "all" ? "alle Zähler" : "gefilterter Zähler"} />
        <StatCard icon={<RefreshCw />} label="Letzte Erfassung" value={newest ? dateTime(newest.timestamp) : "—"} detail={newest ? newest.site : "Noch keine Messwerte"} />
      </div>
      <div className="panel monthly-panel">
        <div className="panel-heading"><div><h2>Monatsverbrauch {validYear ? numericYear : "—"}</h2><p>Differenz aufeinanderfolgender Energie-Zählerstände je Zähler und Messpunkt.</p></div><span className="panel-badge"><span /> Jahresauswertung</span></div>
        {monthlyPoints.length ? <div className="table-scroll monthly-table"><table><thead><tr><th>Monat</th>{monthlyPoints.map((point) => <th key={point.point_id}>{point.device} · {point.point} ({point.unit})</th>)}</tr></thead>
          <tbody>{monthNames.map((name, index) => <tr key={name}><td>{name}</td>{monthlyPoints.map((point) => {
            const value = point.values[index];
            return <td className="value-cell" key={point.point_id}>{value === null ? "—" : `${Number(value).toLocaleString("de-DE", { maximumFractionDigits: 3 })} ${point.unit}`}{value === null ? "" : point.reset[index] ? " *" : point.complete[index] ? "" : " ~"}</td>;
          })}</tr>)}</tbody></table></div> : <div className="chart-placeholder"><Activity size={31} /><span>Keine Energie-Messpunkte (z. B. kWh) konfiguriert.</span></div>}
        <p className="field-help">— = kein ausreichender Vergleichsstand. ~ = unvollständiger Vergleich; bei jährlichen Ablesungen der Gesamtverbrauch seit dem letzten Stand. * = Zählerstand wurde zurückgesetzt.</p>
      </div>
      <div className="panel chart-panel">
        <div className="panel-heading"><div><h2>Messwertverlauf</h2><p>{chartMode === "daily" ? "Tageswerte aus den Zählerständen der letzten 30 Tage" : `Monatswerte des gewählten Jahres ${validYear ? numericYear : "—"}`}</p></div>
          <div className="tab-bar chart-mode-switch"><button type="button" className={chartMode === "daily" ? "tab-active" : ""} onClick={() => setChartMode("daily")}>Tageswerte</button><button type="button" className={chartMode === "monthly" ? "tab-active" : ""} onClick={() => setChartMode("monthly")}>Monatswerte</button></div></div>
        {loading ? <div className="chart-placeholder">Messwerte werden geladen…</div> : <>
          {chartHasValues && activeChartPointEntry ? <div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><BarChart data={chart.data} margin={{ top: 10, right: 12, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="label" tick={{ fill: "#8995a8", fontSize: 12 }} tickLine={false} axisLine={false} minTickGap={35} /><YAxis tick={{ fill: "#8995a8", fontSize: 12 }} tickLine={false} axisLine={false} width={48} />
            <Tooltip formatter={(value) => value === null || value === undefined ? "—" : Number(value).toLocaleString("de-DE", { maximumFractionDigits: 3 })} contentStyle={{ borderRadius: 12, border: "1px solid #e8edf3", boxShadow: "0 8px 24px #17243b12" }} />
            <Bar dataKey={activeChartPointEntry[0]} name={activeChartPointEntry[1]} fill={activeChartColor} radius={[3, 3, 0, 0]} maxBarSize={42} />
          </BarChart></ResponsiveContainer></div> : <div className="chart-placeholder"><Activity size={31} /><span>{chartMode === "monthly" ? "Keine Monatswerte für das gewählte Jahr." : "Noch keine Energie-Messwerte in diesem Zeitraum."}</span></div>}
          {chartPointEntries.length > 0 && <div className="chart-legend" role="tablist" aria-label="Messwert für das Diagramm auswählen">
            {chartPointEntries.map(([key, name], index) => {
              const active = key === activeChartPointKey;
              return <button type="button" role="tab" aria-selected={active} key={key}
                className={`chart-legend-item ${active ? "active" : ""}`}
                onClick={() => setSelectedChartPointKey(key)}>
                <span className="chart-legend-dot" style={{ backgroundColor: colors[index % colors.length] }} />
                <span>{name}</span>
              </button>;
            })}
          </div>}
        </>}
      </div>
      <div className="panel readings-panel">
        <div className="panel-heading"><div><h2>Letzte Messwerte</h2><p>Die zuletzt erfassten Werte je Zählerpunkt</p></div><span className="count-pill">{latestByPoint.length} Messpunkte</span></div>
        {!latestByPoint.length && !loading ? <div className="table-empty">Sobald Messwerte erfasst wurden, erscheinen sie hier.</div> : <div className="table-scroll"><table><thead><tr><th>Messpunkt</th><th>Messstelle</th><th>Zähler</th><th>Messwert</th><th>Zeitpunkt</th></tr></thead>
          <tbody>{latestByPoint.map((reading) => <tr key={reading.point_id}><td><span className="point-indicator" />{reading.point}</td><td>{reading.site}</td><td>{reading.device}</td><td className="value-cell">{Number(reading.value).toLocaleString("de-DE", { maximumFractionDigits: 3 })} <span>{reading.unit}</span></td><td className="time-cell">{dateTime(reading.timestamp)}</td></tr>)}</tbody></table></div>}
      </div>
    </>}
    <div className="page-footnote">Messwerte werden gemäß dem individuellen Zählerintervall erfasst.</div>
  </>;
}

function StatCard({ icon, label, value, detail }) {
  return <div className="stat-card"><div className="stat-top"><span className="stat-icon">{icon}</span><span className="stat-label">{label}</span></div><div className="stat-value">{value}</div><div className="stat-detail">{detail}</div></div>;
}

function UserManagement({ onError }) {
  const [users, setUsers] = useState([]);
  const [renters, setRenters] = useState([]);
  const [form, setForm] = useState({ username: "", password: "", is_admin: false, renter_id: "", is_active: true });
  const [editingId, setEditingId] = useState(null);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [userItems, renterItems] = await Promise.all([api("/users"), api("/renters")]);
      setUsers(userItems);
      setRenters(renterItems);
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);
  useEffect(() => { load(); }, [load]);

  function update(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function reset() {
    setEditingId(null);
    setForm({ username: "", password: "", is_admin: false, renter_id: "", is_active: true });
  }

  function edit(item) {
    setEditingId(item.id);
    setForm({
      username: item.username,
      password: "",
      is_admin: item.role === "admin",
      renter_id: item.renter_id ? String(item.renter_id) : "",
      is_active: item.is_active,
    });
    setNoticeKind("error");
    setNotice("");
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const payload = {
      username: form.username,
      is_admin: form.is_admin,
      renter_id: form.is_admin ? null : Number(form.renter_id),
      is_active: form.is_active,
    };
    if (!editingId || form.password) payload.password = form.password;
    try {
      if (editingId) {
        await api(`/users/${editingId}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await api("/users", { method: "POST", body: JSON.stringify(payload) });
      }
      setNoticeKind("success");
      setNotice(editingId ? "Benutzer wurde aktualisiert." : "Benutzer wurde angelegt.");
      reset();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function unlock(item) {
    setBusy(true);
    setNotice("");
    try {
      await api(`/users/${item.id}/unlock`, { method: "POST" });
      setNoticeKind("success");
      setNotice(`Benutzer ${item.username} wurde freigeschaltet.`);
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(item) {
    if (!window.confirm(`Benutzer „${item.username}“ wirklich löschen?`)) return;
    setBusy(true);
    setNotice("");
    try {
      await api(`/users/${item.id}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Benutzer wurde gelöscht.");
      if (editingId === item.id) reset();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  const adminCount = users.filter((item) => item.role === "admin").length;

  return <>
    <div className="page-heading"><div><p className="eyebrow">ZUGRIFFSVERWALTUNG</p><h1>Benutzer</h1><p className="text-muted">Lesezugänge werden einem Mieter zugeordnet. Administratoren haben keine Mieterzuordnung.</p></div></div>
    <div className="user-admin-grid">
      <form className="panel create-user-panel" onSubmit={submit}>
        <div className="panel-heading"><div><h2>{editingId ? "Benutzer bearbeiten" : "Neuen Benutzer anlegen"}</h2><p>Admin oder Lesezugang mit zugehörigem Mieter auswählen.</p></div><div className="panel-icon"><Plus size={23} /></div></div>
        <label className="field-label">Benutzername<input required minLength={3} maxLength={64} pattern="[a-zA-Z0-9_.@-]+" autoComplete="username" value={form.username} onChange={(event) => update("username", event.target.value)} /></label>
        <label className="field-label mt-4">Passwort<input required={!editingId} type="password" minLength={12} maxLength={1024} autoComplete="new-password" value={form.password} onChange={(event) => update("password", event.target.value)} /><span className="field-help">Mindestens 12 Zeichen{editingId ? "; leer lassen für unverändert" : ""}</span></label>
        <label className="checkbox-field mt-4"><input type="checkbox" checked={form.is_admin} onChange={(event) => setForm((current) => ({ ...current, is_admin: event.target.checked, renter_id: event.target.checked ? "" : current.renter_id }))} /> Administrator</label>
        <label className="field-label mt-4">Mieter<select required={!form.is_admin} disabled={form.is_admin} value={form.renter_id} onChange={(event) => update("renter_id", event.target.value)}>
          <option value="">{form.is_admin ? "Nicht zutreffend für Admins" : "Mieter auswählen"}</option>
          {renters.map((renter) => <option value={renter.id} key={renter.id}>{renter.first_name} {renter.last_name}</option>)}
        </select><span className="field-help">{form.is_admin ? "Administratoren sind keinem Mieter zugeordnet." : "Lesezugänge sehen nur die Messwerte dieses Mieters."}</span></label>
        <label className="checkbox-field mt-4"><input type="checkbox" checked={form.is_active} onChange={(event) => update("is_active", event.target.checked)} /> Konto aktiv</label>
        <div className="user-form-footer">
          {notice && <p className={`notice notice-${noticeKind}`}>{notice}</p>}
          <div className="form-actions">
            {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
            <button className="button button-primary" disabled={busy || (!form.is_admin && !form.renter_id)}><Plus size={21} /> {busy ? "Wird gespeichert…" : editingId ? "Änderungen speichern" : "Benutzer anlegen"}</button>
          </div>
        </div>
      </form>
      <div className="panel existing-users-panel">
        <div className="panel-heading"><div><h2>Vorhandene Zugänge</h2><p>Administratoren und Lesezugänge mit Mieterzuordnung</p></div><span className="count-pill">{users.length} Benutzer</span></div>
        {loading ? <div className="table-empty">Benutzer werden geladen…</div> : <div className="user-table">
          {users.map((item) => <div className="user-row" key={item.id}>
            <div className="avatar">{item.username.slice(0, 1).toUpperCase()}</div>
            <div className="user-row-name">{item.username}<span>{item.renter ? `Mieter: ${item.renter}` : item.role === "admin" ? "Kein Mieter (Admin)" : "Kein Mieter zugeordnet"} · {item.permanently_locked ? "Dauerhaft gesperrt" : item.is_locked ? `Temporär gesperrt bis ${dateTime(item.locked_until)}` : item.is_active ? "Aktiv" : "Deaktiviert"}</span></div>
            <span className={`role-tag ${item.role === "admin" ? "role-admin" : ""}`}>{item.role === "admin" ? "Admin" : "Lesezugang"}</span>
            <div className="row-actions">
              {(item.is_locked || item.permanently_locked) && <button type="button" className="icon-button" aria-label={`Benutzer ${item.username} freischalten`} title="Sperrung aufheben" disabled={busy} onClick={() => unlock(item)}><LockOpen size={21} /></button>}
              <button type="button" className="icon-button" aria-label={`Benutzer ${item.username} bearbeiten`} title="Bearbeiten" onClick={() => edit(item)}><Pencil size={21} /></button>
              <button type="button" className="icon-button danger-button" aria-label={`Benutzer ${item.username} löschen`} title={item.role === "admin" && adminCount <= 1 ? "Der letzte Admin kann nicht gelöscht werden" : "Löschen"} disabled={item.role === "admin" && adminCount <= 1} onClick={() => remove(item)}><Trash2 size={21} /></button>
            </div>
          </div>)}
          {!users.length && <div className="table-empty">Noch keine Benutzer angelegt.</div>}
        </div>}
        <p className="field-help mt-4">Admins können alle Daten sehen. Lesezugänge sehen nur die Messwerte des zugeordneten Mieters.</p>
      </div>
    </div>
  </>;
}

export default App;
