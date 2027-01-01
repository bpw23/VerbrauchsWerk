import { useCallback, useEffect, useMemo, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import {
  CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api, dateTime } from "./api.js";
import { Modal, Notice } from "./Management.jsx";

function shortDateTime(value) {
  return new Date(value).toLocaleString("de-DE", {
    day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

export function MeterValuesModal({ meter, onClose }) {
  const [readings, setReadings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pointId, setPointId] = useState("");
  const [dateRange, setDateRange] = useState({ start: "", end: "" });

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    setReadings([]);
    setPointId("");
    api(`/meters/${meter.id}/values`).then((items) => {
      if (!active) return;
      setReadings(items);
      setPointId(items[0] ? String(items[0].point_id) : "");
    }).catch((reason) => {
      if (active) setError(reason.message);
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [meter.id]);

  const points = useMemo(() => {
    const result = new Map();
    for (const reading of readings) {
      const key = String(reading.point_id);
      if (!result.has(key)) result.set(key, { id: key, name: reading.point, unit: reading.unit });
    }
    return [...result.values()];
  }, [readings]);

  const chartData = useMemo(() => readings
    .filter((reading) => String(reading.point_id) === pointId)
    .slice()
    .sort((left, right) => new Date(left.timestamp) - new Date(right.timestamp))
    .map((reading) => ({
      timestamp: reading.timestamp,
      label: shortDateTime(reading.timestamp),
      fullLabel: dateTime(reading.timestamp),
      value: Number(reading.value),
    })), [readings, pointId]);

  const firstDay = chartData.length ? localDayKey(chartData[0].timestamp) : "";
  const lastDay = chartData.length ? localDayKey(chartData[chartData.length - 1].timestamp) : "";

  useEffect(() => {
    setDateRange({ start: firstDay, end: lastDay });
  }, [chartData]);

  const visibleData = chartData.filter((item) => {
    const day = localDayKey(item.timestamp);
    return (!dateRange.start || day >= dateRange.start)
      && (!dateRange.end || day <= dateRange.end);
  });

  function updateDateRange(field, value) {
    setDateRange((current) => {
      const next = { ...current, [field]: value };
      if (next.start && next.end && next.start > next.end) {
        if (field === "start") next.end = value;
        else next.start = value;
      }
      return next;
    });
  }

  function zoomDays(days) {
    if (!chartData.length) return;
    const latest = new Date(chartData[chartData.length - 1].timestamp);
    const cutoff = new Date(latest.getTime() - days * 24 * 60 * 60 * 1000);
    const start = localDayKey(cutoff);
    setDateRange({ start: start < firstDay ? firstDay : start, end: lastDay });
  }

  function showAll() {
    setDateRange({ start: firstDay, end: lastDay });
  }

  return <Modal title={`Zählerwerte · ${meter.name}`} description={`Zählernummer ${meter.meter_number || "—"} · gesamter Messzeitraum`} onClose={onClose} wide>
    {loading ? <div className="chart-placeholder">Messwerte werden geladen…</div> : error ? <Notice text={error} kind="error" /> : <div className="meter-values-content">
      {points.length > 1 && <label className="field-label meter-values-point">Messpunkt<select value={pointId} onChange={(event) => setPointId(event.target.value)}>
        {points.map((point) => <option value={point.id} key={point.id}>{point.name}{point.unit ? ` (${point.unit})` : ""}</option>)}
      </select></label>}
      {chartData.length ? <>
        <div className="meter-values-toolbar">
          <div className="tab-bar"><button type="button" onClick={() => zoomDays(7)}>7 Tage</button><button type="button" onClick={() => zoomDays(30)}>30 Tage</button><button type="button" onClick={showAll}>Alle</button></div>
          <span>{visibleData.length} von {chartData.length} Messwerten</span>
        </div>
        <div className="meter-values-date-range">
          <label className="field-label">Von<input aria-label="Startdatum" type="date" min={firstDay} max={lastDay} value={dateRange.start} onChange={(event) => updateDateRange("start", event.target.value)} /></label>
          <label className="field-label">Bis<input aria-label="Enddatum" type="date" min={firstDay} max={lastDay} value={dateRange.end} onChange={(event) => updateDateRange("end", event.target.value)} /></label>
        </div>
        {visibleData.length ? <div className="meter-values-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={visibleData} margin={{ top: 10, right: 12, bottom: 4, left: 0 }}>
          <CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="label" tick={{ fill: "#8995a8", fontSize: 12 }} tickLine={false} axisLine={false} minTickGap={35} /><YAxis domain={["auto", "auto"]} tick={{ fill: "#8995a8", fontSize: 12 }} tickLine={false} axisLine={false} width={60} />
          <Tooltip labelFormatter={(label, payload) => payload?.[0]?.payload.fullLabel || label} contentStyle={{ borderRadius: 12, border: "1px solid #e8edf3", boxShadow: "0 8px 24px #17243b12" }} />
          <Line type="monotone" dataKey="value" name={points.find((point) => point.id === pointId)?.name || "Messwert"} stroke="#187347" strokeWidth={2} dot={visibleData.length === 1} connectNulls />
        </LineChart></ResponsiveContainer></div> : <div className="chart-placeholder">Keine Messwerte im gewählten Zeitraum.</div>}
        {visibleData.length > 0 && <p className="field-help">Ausgewählter Zeitraum: {visibleData[0].fullLabel} – {visibleData[visibleData.length - 1].fullLabel}. Mit den Datumsfeldern kann der Messzeitraum eingegrenzt werden.</p>}
      </> : <div className="chart-placeholder">Für diesen Zähler sind noch keine Messwerte vorhanden.</div>}
    </div>}
  </Modal>;
}

function localDayKey(value) {
  const date = new Date(value);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function localInputValue(value) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function MeterReadingsAdminModal({ meter, onClose }) {
  const [readings, setReadings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [dateFilter, setDateFilter] = useState("");
  const [commentFilter, setCommentFilter] = useState("");
  const [editingId, setEditingId] = useState(null);
  const [editForm, setEditForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setReadings(await api(`/meters/${meter.id}/values`));
    } catch (reason) {
      setError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [meter.id]);

  useEffect(() => { load(); }, [load]);

  const filteredReadings = useMemo(() => readings
    .filter((reading) => !dateFilter || localDayKey(reading.timestamp) === dateFilter)
    .filter((reading) => !commentFilter || (reading.comment || "") === commentFilter)
    .slice()
    .sort((left, right) => new Date(right.timestamp) - new Date(left.timestamp)), [readings, dateFilter, commentFilter]);

  function startEdit(reading) {
    setEditingId(reading.id);
    setEditForm({
      timestamp: localInputValue(reading.timestamp),
      value: String(reading.value),
      comment: reading.comment || "",
    });
    setNotice("");
  }

  async function saveEdit(event) {
    event.preventDefault();
    const date = new Date(editForm.timestamp);
    const numericValue = Number(editForm.value);
    if (Number.isNaN(date.getTime()) || !Number.isFinite(numericValue)) {
      setNoticeKind("error");
      setNotice("Bitte einen gültigen Zeitpunkt und Messwert eingeben.");
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      const updated = await api(`/readings/${editingId}`, {
        method: "PUT",
        body: JSON.stringify({
          timestamp: date.toISOString(),
          value: numericValue,
          comment: editForm.comment,
        }),
      });
      setReadings((current) => current.map((reading) => reading.id === updated.id ? { ...reading, ...updated } : reading));
      setEditingId(null);
      setEditForm(null);
      setNoticeKind("success");
      setNotice("Der Messwert wurde aktualisiert.");
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeReading(reading) {
    if (!window.confirm("Diesen Messwert wirklich löschen?")) return;
    setBusy(true);
    setNotice("");
    try {
      await api(`/readings/${reading.id}`, { method: "DELETE" });
      setReadings((current) => current.filter((item) => item.id !== reading.id));
      if (editingId === reading.id) {
        setEditingId(null);
        setEditForm(null);
      }
      setNoticeKind("success");
      setNotice("Der Messwert wurde gelöscht.");
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return <Modal title={`Messwerte verwalten · ${meter.name}`} description={`Zählernummer ${meter.meter_number || "—"} · Bearbeiten und Löschen nur für Administratoren`} onClose={onClose} wide>
    <div className="reading-admin-controls">
      <label className="field-label">Ablesedatum (exakt ein Tag)<input type="date" value={dateFilter} onChange={(event) => setDateFilter(event.target.value)} /></label>
      <label className="field-label">Kommentar (exakt)<input type="text" value={commentFilter} placeholder="z. B. Mieterablesung" onChange={(event) => setCommentFilter(event.target.value)} /></label>
      {(dateFilter || commentFilter) && <button type="button" className="button button-secondary" onClick={() => { setDateFilter(""); setCommentFilter(""); }}>Filter zurücksetzen</button>}
    </div>
    <Notice text={notice} kind={noticeKind} />
    {editForm && <form className="reading-edit-form" onSubmit={saveEdit}>
      <h3>Messwert bearbeiten</h3>
      <div className="form-grid">
        <label className="field-label">Datum und Uhrzeit<input required type="datetime-local" value={editForm.timestamp} onChange={(event) => setEditForm((current) => ({ ...current, timestamp: event.target.value }))} /></label>
        <label className="field-label">Messwert<input required type="number" step="any" value={editForm.value} onChange={(event) => setEditForm((current) => ({ ...current, value: event.target.value }))} /></label>
        <label className="field-label form-span-2">Kommentar<input maxLength={1000} value={editForm.comment} onChange={(event) => setEditForm((current) => ({ ...current, comment: event.target.value }))} /></label>
      </div>
      <div className="form-actions"><button type="button" className="button button-secondary" disabled={busy} onClick={() => { setEditingId(null); setEditForm(null); }}>Abbrechen</button><button className="button button-primary" disabled={busy}>{busy ? "Wird gespeichert…" : "Änderungen speichern"}</button></div>
    </form>}
    {loading ? <div className="table-empty">Messwerte werden geladen…</div> : error ? <Notice text={error} kind="error" /> : <div className="table-scroll reading-admin-table">
      <table><thead><tr><th>Messpunkt</th><th>Datum und Uhrzeit</th><th>Messwert</th><th>Kommentar</th><th>Aktionen</th></tr></thead>
        <tbody>{filteredReadings.map((reading) => <tr key={reading.id}>
          <td>{reading.point}</td><td>{dateTime(reading.timestamp)}</td><td className="value-cell">{Number(reading.value).toLocaleString("de-DE")} {reading.unit}</td><td>{reading.comment || "—"}</td>
          <td><div className="row-actions"><button type="button" className="icon-button" aria-label="Messwert bearbeiten" title="Bearbeiten" disabled={busy} onClick={() => startEdit(reading)}><Pencil size={19} /></button><button type="button" className="icon-button danger-button" aria-label="Messwert löschen" title="Löschen" disabled={busy} onClick={() => removeReading(reading)}><Trash2 size={19} /></button></div></td>
        </tr>)}</tbody>
      </table>
      {!filteredReadings.length && <div className="table-empty">{dateFilter || commentFilter ? "Keine Messwerte für die gewählten Filter." : "Für diesen Zähler sind noch keine Messwerte vorhanden."}</div>}
    </div>}
  </Modal>;
}
