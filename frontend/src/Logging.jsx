import { useCallback, useEffect, useState } from "react";
import { FileText, RefreshCw } from "lucide-react";
import { api, dateTime } from "./api.js";
import { Notice, PageHeading } from "./Management.jsx";

const categories = [
  { key: "all", label: "Alle Meldungen" },
  { key: "user", label: "Benutzer" },
  { key: "data_source", label: "Datenquellen" },
  { key: "meter", label: "Zähler & Mietobjekte" },
];

const emptyCounts = { user: 0, data_source: 0, meter: 0 };

function categoryLabel(category) {
  return categories.find((item) => item.key === category)?.label || category;
}

function levelLabel(level) {
  return { error: "Fehler", warning: "Warnung", info: "Information" }[level] || level;
}

function sourceLabel(source) {
  return source === "modbus" ? "Modbus / Datenquelle" : source;
}

export function LoggingManagement() {
  const [category, setCategory] = useState("all");
  const [entries, setEntries] = useState([]);
  const [counts, setCounts] = useState(emptyCounts);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const query = category === "all" ? "" : `?category=${encodeURIComponent(category)}`;
      const result = await api(`/logs${query}`);
      setEntries(result.entries || []);
      setCounts({ ...emptyCounts, ...(result.counts || {}) });
      setLoadError("");
    } catch (reason) {
      setLoadError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [category]);

  useEffect(() => { load(); }, [load]);

  const allCount = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
  const selectedLabel = categoryLabel(category);

  return <>
    <PageHeading eyebrow="VERWALTUNG" title="Logging"
      description="Benutzerereignisse, Datenquellen-Fehler und Änderungen an Zählern und Mietobjekten." />
    <div className="tab-bar logging-tabs" aria-label="Logging-Kategorie filtern">
      {categories.map((item) => {
        const count = item.key === "all" ? allCount : counts[item.key] || 0;
        return <button type="button" key={item.key} className={category === item.key ? "tab-active" : ""} onClick={() => setCategory(item.key)}>
          {item.label} <span className="logging-tab-count">{count}</span>
        </button>;
      })}
    </div>
    <section className="panel logging-panel">
      <div className="panel-heading"><div><h2>{selectedLabel}</h2><p>Neueste Einträge zuerst. Die Einträge werden in der Datenbank gespeichert.</p></div>
        <button type="button" className="button button-secondary" onClick={load} disabled={loading}><RefreshCw size={20} className={loading ? "animate-spin" : ""} /> Aktualisieren</button>
      </div>
      <Notice text={loadError} kind="error" />
      {loading ? <div className="table-empty">Meldungen werden geladen…</div> : <div className="log-list">
        {entries.map((item) => <article className={`log-entry log-entry-${item.level}`} key={item.id}>
          <div className="log-entry-meta">
            <span className="log-category">{categoryLabel(item.category)}</span>
            <span className={`log-level log-level-${item.level}`}>{levelLabel(item.level)}</span>
            <time>{dateTime(item.timestamp)}</time>
            {item.device_name && <span className="log-device">{item.device_name}</span>}
            <span className="log-source">{sourceLabel(item.source)}</span>
          </div>
          <p>{item.message}</p>
        </article>)}
        {!entries.length && !loadError && <div className="table-empty">Keine Meldungen in dieser Kategorie.</div>}
      </div>}
      <div className="logging-footer"><FileText size={18} /><span>Maximal 500 Einträge pro Ansicht; die Zähler zeigen alle gespeicherten Meldungen.</span></div>
    </section>
  </>;
}
