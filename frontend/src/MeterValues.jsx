import { useEffect, useMemo, useState } from "react";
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
  const [range, setRange] = useState({ start: 0, end: 0 });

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

  useEffect(() => {
    setRange({ start: 0, end: Math.max(chartData.length - 1, 0) });
  }, [chartData]);

  const maxIndex = Math.max(chartData.length - 1, 0);
  const visibleData = chartData.slice(range.start, range.end + 1);

  function zoomDays(days) {
    if (!chartData.length) return;
    const latest = new Date(chartData[chartData.length - 1].timestamp).getTime();
    const cutoff = latest - days * 24 * 60 * 60 * 1000;
    const index = chartData.findIndex((item) => new Date(item.timestamp).getTime() >= cutoff);
    setRange({ start: index < 0 ? 0 : index, end: chartData.length - 1 });
  }

  function showAll() {
    setRange({ start: 0, end: Math.max(chartData.length - 1, 0) });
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
        <div className="meter-values-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={visibleData} margin={{ top: 10, right: 12, bottom: 4, left: 0 }}>
          <CartesianGrid stroke="#edf0f5" vertical={false} /><XAxis dataKey="label" tick={{ fill: "#8995a8", fontSize: 12 }} tickLine={false} axisLine={false} minTickGap={35} /><YAxis domain={["auto", "auto"]} tick={{ fill: "#8995a8", fontSize: 12 }} tickLine={false} axisLine={false} width={60} />
          <Tooltip labelFormatter={(label, payload) => payload?.[0]?.payload.fullLabel || label} contentStyle={{ borderRadius: 12, border: "1px solid #e8edf3", boxShadow: "0 8px 24px #17243b12" }} />
          <Line type="monotone" dataKey="value" name={points.find((point) => point.id === pointId)?.name || "Messwert"} stroke="#287d69" strokeWidth={2} dot={visibleData.length === 1} connectNulls />
        </LineChart></ResponsiveContainer></div>
        <div className="meter-values-zoom">
          <label>Von<input aria-label="Zoom Anfang" type="range" min={0} max={maxIndex} value={range.start} disabled={maxIndex < 1} onChange={(event) => {
            const value = Number(event.target.value);
            setRange((current) => ({ ...current, start: Math.min(value, current.end) }));
          }} /></label>
          <label>Bis<input aria-label="Zoom Ende" type="range" min={0} max={maxIndex} value={range.end} disabled={maxIndex < 1} onChange={(event) => {
            const value = Number(event.target.value);
            setRange((current) => ({ ...current, end: Math.max(value, current.start) }));
          }} /></label>
        </div>
        <p className="field-help">Ausgewählter Zeitraum: {chartData[range.start]?.fullLabel} – {chartData[range.end]?.fullLabel}. Mit den Reglern kann in den Messzeitraum hineingezoomt werden.</p>
      </> : <div className="chart-placeholder">Für diesen Zähler sind noch keine Messwerte vorhanden.</div>}
    </div>}
  </Modal>;
}
