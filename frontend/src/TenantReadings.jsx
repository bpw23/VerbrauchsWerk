import { useCallback, useEffect, useState } from "react";
import { ClipboardPlus, Info, RefreshCw } from "lucide-react";
import { api, dateTime } from "./api.js";
import { Modal, Notice, PageHeading } from "./Management.jsx";

const readingWarning = "Bitte Zählernummer und Messwert erneut überprüfen. Einmal eingetragene Messwerte können vom Mieter nicht mehr geändert werden.";

function localDateTimeInputValue() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function TenantReadingModal({ meter, onClose, onSaved }) {
  const [points, setPoints] = useState(() => (meter.points || []).filter((point) => point.id));
  const [pointId, setPointId] = useState(() => String(points[0]?.id || ""));
  const [timestamp, setTimestamp] = useState(localDateTimeInputValue);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [awaitingConfirmation, setAwaitingConfirmation] = useState(false);
  const [lastReadingsLoading, setLastReadingsLoading] = useState(true);
  const [lastReadingsError, setLastReadingsError] = useState("");
  const selectedPoint = points.find((point) => String(point.id) === String(pointId));

  useEffect(() => {
    let active = true;
    setLastReadingsLoading(true);
    setLastReadingsError("");
    api(`/tenant/meters/${meter.id}`).then((details) => {
      if (!active) return;
      const nextPoints = (details.points || []).filter((point) => point.id);
      setPoints(nextPoints);
      setPointId((current) => nextPoints.some((point) => String(point.id) === String(current))
        ? current : String(nextPoints[0]?.id || ""));
    }).catch((reason) => {
      if (!active) return;
      setLastReadingsError(reason.message);
      setNotice(reason.message);
    }).finally(() => {
      if (active) setLastReadingsLoading(false);
    });
    return () => { active = false; };
  }, [meter.id]);

  function updateField(setter, nextValue) {
    setter(nextValue);
    setAwaitingConfirmation(false);
    setNotice("");
  }

  async function save(event) {
    event.preventDefault();
    const date = new Date(timestamp);
    const numericValue = Number(value);
    if (!pointId || !timestamp || value === "" || Number.isNaN(date.getTime()) || !Number.isFinite(numericValue)) {
      setNotice("Messpunkt, Ablesezeitpunkt und ein gültiger Messwert sind erforderlich.");
      return;
    }
    if (!awaitingConfirmation) {
      setAwaitingConfirmation(true);
      setNotice("");
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      await api(`/tenant/meters/${meter.id}/readings`, {
        method: "POST",
        body: JSON.stringify({
          point_id: Number(pointId),
          timestamp: date.toISOString(),
          value: numericValue,
        }),
      });
      onSaved();
      onClose();
    } catch (reason) {
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return <Modal title={`Ablesen · ${meter.name}`} onClose={onClose}>
    {points.length ? <form className="management-form" onSubmit={save}>
      <div className="info-card tenant-last-reading">
        <Info size={20} />
        <div><strong>Letzter Messwert · {selectedPoint?.name}</strong>
          <p>{lastReadingsLoading
            ? "Letzte Messwerte werden geladen…"
            : lastReadingsError
              ? "Letzte Messwerte konnten nicht geladen werden."
              : selectedPoint?.last_reading
                ? <>{Number(selectedPoint.last_reading.value).toLocaleString("de-DE", { maximumFractionDigits: 6 })} {selectedPoint.unit} am {dateTime(selectedPoint.last_reading.timestamp)}</>
                : "Für diesen Messpunkt sind noch keine Messwerte vorhanden."}</p>
        </div>
      </div>
      <div className="form-grid">
        <label className="field-label">Zählernummer<input readOnly value={meter.meter_number || ""} /></label>
        <label className="field-label">Messpunkt<select required autoFocus value={pointId} onChange={(event) => updateField(setPointId, event.target.value)}>
          <option value="">Messpunkt auswählen</option>{points.map((point) => <option value={point.id} key={point.id}>{point.name}{point.unit ? ` (${point.unit})` : ""}</option>)}
        </select></label>
        <label className="field-label">Ablesezeitpunkt<input required type="datetime-local" value={timestamp} onChange={(event) => updateField(setTimestamp, event.target.value)} /></label>
        <label className="field-label">Messwert<div className="tenant-value-input"><input required type="number" step="any" value={value} onChange={(event) => updateField(setValue, event.target.value)} /><span>{selectedPoint?.unit || ""}</span></div></label>
      </div>
      {awaitingConfirmation && <div className="notice notice-error tenant-reading-warning"><strong>Wichtig:</strong> {readingWarning}</div>}
      <Notice text={notice} kind="error" />
      <div className="form-actions">
        <button type="button" className="button button-secondary" onClick={onClose}>Abbrechen</button>
        <button className="button button-primary" disabled={busy}><ClipboardPlus size={19} />{busy ? "Wird übermittelt…" : awaitingConfirmation ? "Geprüfte Messwerte übermitteln" : "Messwert übermitteln"}</button>
      </div>
    </form> : <>
      <p className="field-help">Für diesen Zähler sind keine aktiven Messpunkte konfiguriert.</p>
      <div className="form-actions"><button type="button" className="button button-secondary" onClick={onClose}>Schließen</button></div>
    </>}
  </Modal>;
}

export function TenantReadingManagement({ onError }) {
  const [meters, setMeters] = useState([]);
  const [selectedMeter, setSelectedMeter] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    try {
      setMeters(await api("/tenant/meters"));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { load(); }, [load]);

  return <>
    <PageHeading eyebrow="MIETERABLESUNG" title="Zähler ablesen" description="Freigegebene Ablesezähler und Ihre Messwerte." />
    <Notice text={notice} kind="success" />
    <div className="panel management-list-panel">
      <div className="panel-heading"><div><h2>Ihre Zähler</h2><p>Wählen Sie einen Zähler aus, um einen Messwert zu erfassen.</p></div><span className="count-pill">{meters.length}</span></div>
      {loading ? <div className="table-empty">Zähler werden geladen…</div> : <div className="management-list">
        {meters.map((item) => <div className="management-row tenant-meter-row" key={item.id}>
          <div><strong>{item.name}</strong><span>Zählernummer: {item.meter_number || "—"}</span><span>Mietobjekt: {item.rental_object || item.site || "—"}</span></div>
          <button type="button" className="button button-primary" onClick={() => setSelectedMeter(item)}><ClipboardPlus size={19} />Ablesen</button>
        </div>)}
        {!meters.length && <div className="table-empty">Derzeit sind keine Zähler zur Mieterablesung freigegeben.</div>}
      </div>}
      <div className="form-actions"><button type="button" className="button button-secondary" onClick={load}><RefreshCw size={18} />Aktualisieren</button></div>
    </div>
    {selectedMeter && <TenantReadingModal key={selectedMeter.id} meter={selectedMeter} onClose={() => setSelectedMeter(null)} onSaved={() => {
      setNotice("Der Messwert wurde erfolgreich übermittelt.");
    }} />}
  </>;
}
