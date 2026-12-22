import { useCallback, useEffect, useState } from "react";
import { FileText, RefreshCw, Trash2 } from "lucide-react";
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
  const [messageOptions, setMessageOptions] = useState([]);
  const [counts, setCounts] = useState(emptyCounts);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [selectedMessage, setSelectedMessage] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteNotice, setDeleteNotice] = useState("");
  const [deleteNoticeKind, setDeleteNoticeKind] = useState("error");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const query = category === "all" ? "" : `?category=${encodeURIComponent(category)}`;
      const [result, messageResult] = await Promise.all([
        api(`/logs${query}`),
        api(`/logs/messages${query}`),
      ]);
      setEntries(result.entries || []);
      setMessageOptions(messageResult.messages || []);
      setCounts({ ...emptyCounts, ...(result.counts || {}) });
      setLoadError("");
    } catch (reason) {
      setLoadError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [category]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    setSelectedMessage("");
    setDeleteNotice("");
  }, [category]);

  const allCount = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
  const selectedLabel = categoryLabel(category);

  async function deleteSelectedMessage() {
    if (!selectedMessage) return;
    if (!window.confirm("Alle Einträge, die diesen Textbaustein enthalten, wirklich löschen?")) return;
    setDeleteBusy(true);
    setDeleteNotice("");
    try {
      const query = new URLSearchParams({ message: selectedMessage });
      if (category !== "all") query.set("category", category);
      const result = await api(`/logs?${query.toString()}`, { method: "DELETE" });
      setDeleteNoticeKind("success");
      setDeleteNotice(`${result.deleted} Einträge mit diesem Textbaustein wurden gelöscht.`);
      setSelectedMessage("");
      await load();
    } catch (reason) {
      setDeleteNoticeKind("error");
      setDeleteNotice(reason.message);
    } finally {
      setDeleteBusy(false);
    }
  }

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
      {!loading && entries.length > 0 && <div className="log-delete-controls">
        <label className="field-label">Meldung zum Löschen auswählen<select value={selectedMessage} onChange={(event) => setSelectedMessage(event.target.value)}>
          <option value="">Meldung auswählen</option>
          {messageOptions.map((message) => <option value={message} key={message}>{message}</option>)}
        </select></label>
        <label className="field-label">Textbaustein<input value={selectedMessage} onChange={(event) => setSelectedMessage(event.target.value)} placeholder="z. B. Modbus Error: [Input/Output]" /></label>
        <button type="button" className="button button-danger" disabled={!selectedMessage.trim() || deleteBusy} onClick={deleteSelectedMessage}><Trash2 size={19} />{deleteBusy ? "Wird gelöscht…" : "Passende Meldungen löschen"}</button>
      </div>}
      <Notice text={deleteNotice} kind={deleteNoticeKind} />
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
