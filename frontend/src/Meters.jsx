import { useCallback, useEffect, useState } from "react";
import {
  Archive, ArchiveRestore, CalendarClock, ChevronDown, CircleAlert, ClipboardPlus,
  Copy, ExternalLink, LineChart, List, Pencil, Plus, RefreshCw, Trash2, X,
} from "lucide-react";
import { api, dateTime } from "./api.js";
import { MeterNumberField } from "./BarcodeScanner.jsx";
import { Modal, Notice, PageHeading } from "./Management.jsx";
import { MeterKindIcon, meterKinds } from "./MeterKind.jsx";
import { MeterReadingsAdminModal, MeterValuesModal } from "./MeterValues.jsx";

const dataTypes = ["uint16", "int16", "uint32", "int32", "uint64", "int64", "float32", "float64"];

function replacementDate(installationDate, calibrationYears) {
  if (!installationDate || !calibrationYears) return "";
  const [year, month, day] = installationDate.split("-").map(Number);
  const targetYear = year + Number(calibrationYears);
  const lastDay = new Date(Date.UTC(targetYear, month, 0)).getUTCDate();
  const targetDay = Math.min(day, lastDay);
  return `${targetYear}-${String(month).padStart(2, "0")}-${String(targetDay).padStart(2, "0")}`;
}

function localDateTimeInputValue() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function copyPoints(points = []) {
  return points.map((point) => ({
    ...point,
    register: point.register ? { ...point.register } : null,
  }));
}

function pointsWithoutIds(points = []) {
  return copyPoints(points).map((point) => {
    const copy = { ...point };
    delete copy.id;
    return copy;
  });
}

function emptyJsonConfig() {
  return { json_path: "", scale: 1, offset: 0 };
}

function pointForPayload(point, readingMode) {
  if (readingMode === "manual") return { ...point, register: null };
  if (readingMode === "web_api") {
    const config = point.register || emptyJsonConfig();
    return {
      ...point,
      register: {
        json_path: (config.json_path || "").trim(),
        scale: Number(config.scale ?? 1),
        offset: Number(config.offset ?? 0),
      },
    };
  }
  const register = point.register || emptyPoint().register;
  return {
    ...point,
    register: {
      ...register,
      address: Number(register.address),
      scale: Number(register.scale),
      offset: Number(register.offset),
    },
  };
}

function emptyPoint() {
  return {
    name: "",
    register: {
      address: 0,
      function: "input",
      data_type: "float32",
      endian: "big",
      word_order: "big",
      scale: 1,
      offset: 0,
    },
    unit: "",
    comment: "",
    enabled: true,
  };
}

function emptyMeter() {
  return {
    name: "",
    meter_number: "",
    kind: "strom",
    reading_mode: "modbus",
    tenant_reading_enabled: false,
    interval_minutes: 15,
    installation_date: "",
    calibration_years: 5,
    host: "",
    port: 502,
    unit_id: 1,
    meter_definition: "",
    rental_object_id: "",
    enabled: true,
    comment: "",
    points: [],
  };
}

function meterPayload(form) {
  return {
    name: form.name,
    meter_number: form.meter_number.trim(),
    kind: form.kind,
    reading_mode: form.reading_mode,
    tenant_reading_enabled: form.reading_mode === "manual" && Boolean(form.tenant_reading_enabled),
    interval_minutes: Number(form.interval_minutes),
    installation_date: form.installation_date || null,
    calibration_years: form.calibration_years ? Number(form.calibration_years) : null,
    host: form.host.trim(),
    port: Number(form.port),
    unit_id: Number(form.unit_id),
    meter_definition: form.meter_definition || null,
    rental_object_id: form.rental_object_id ? Number(form.rental_object_id) : null,
    enabled: form.enabled,
    comment: form.comment,
    points: form.points.map((point) => pointForPayload(point, form.reading_mode)),
  };
}

function readingModeForProtocol(protocol) {
  return protocol === "manual" || protocol === "web_api" ? protocol : "modbus";
}

function protocolForReadingMode(readingMode) {
  return readingMode === "manual" || readingMode === "web_api" ? readingMode : "modbus_tcp";
}

function pointsForReadingMode(points, readingMode) {
  return points.map((point) => ({
    ...point,
    register: readingMode === "modbus"
      ? (point.register && "address" in point.register ? point.register : emptyPoint().register)
      : readingMode === "web_api"
        ? (point.register && "json_path" in point.register ? point.register : emptyJsonConfig())
        : null,
  }));
}

function emptyProfile() {
  return {
    key: "neues_profil",
    name: "Neues Profil",
    kind: "strom",
    reading_mode: "modbus",
    manufacturer: "",
    model: "",
    description: "",
    documentation_url: "",
    port: 502,
    unit_id: 1,
    points: [],
  };
}

function profileForm(item) {
  return {
    key: item.key,
    name: item.name,
    kind: item.config?.kind || item.kind || "strom",
    reading_mode: readingModeForProtocol(item.config?.protocol),
    manufacturer: item.manufacturer || "",
    model: item.model || "",
    description: item.config?.description || "",
    documentation_url: item.config?.documentation_url || "",
    port: item.config?.defaults?.port || 502,
    unit_id: item.config?.defaults?.unit_id ?? 1,
    points: copyPoints(item.config?.points || []),
  };
}

function PointEditor({ points, onChange, readingMode = "modbus" }) {
  const [sectionOpen, setSectionOpen] = useState(false);
  const [openPoints, setOpenPoints] = useState(() => new Set());
  const isModbus = readingMode === "modbus";
  const isWebApi = readingMode === "web_api";

  function togglePoint(key) {
    setOpenPoints((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function addPoint() {
    const point = emptyPoint();
    const register = isModbus ? point.register : isWebApi ? emptyJsonConfig() : null;
    onChange([...points, { ...point, register }]);
    setSectionOpen(true);
    setOpenPoints((current) => new Set(current).add(points.length));
  }

  function updatePoint(index, field, value) {
    onChange(points.map((point, current) => current === index ? { ...point, [field]: value } : point));
  }

  function updateRegister(index, field, value) {
    const fallback = isWebApi ? emptyJsonConfig() : emptyPoint().register;
    onChange(points.map((point, current) => current === index ? {
      ...point,
      register: { ...(point.register || fallback), [field]: value },
    } : point));
  }

  return <div className="point-editor">
    <div className="panel-heading point-editor-heading"><div><h3>Messpunkte</h3>
      <p>{isModbus ? "Modbus-Register und Skalierung je Messpunkt." : isWebApi ? "JSON-Pfad und Skalierung je Messpunkt." : "Nur Name und Einheit je Messpunkt."}</p></div>
      <div className="point-editor-actions"><span className="count-pill">{points.length}</span>
        <button type="button" className="button button-secondary" aria-expanded={sectionOpen} onClick={() => setSectionOpen((current) => !current)}>
          {sectionOpen ? "Einklappen" : "Aufklappen"}<ChevronDown size={20} className={sectionOpen ? "rotate-180" : ""} />
        </button></div></div>
    {sectionOpen && <>
      <div className="point-editor-add"><button type="button" className="button button-secondary" onClick={addPoint}><Plus size={20} /> Punkt hinzufügen</button></div>
      {points.map((point, index) => {
        const pointKey = point.id ?? index;
        const isOpen = openPoints.has(pointKey);
        const register = point.register || emptyPoint().register;
        return <div className="point-card" key={pointKey}>
          <div className="point-card-heading">
            <button type="button" className="point-card-toggle" aria-expanded={isOpen} onClick={() => togglePoint(pointKey)}>
              <ChevronDown size={20} className={isOpen ? "rotate-180" : ""} /><strong>{point.name || `Messpunkt ${index + 1}`}</strong>
            </button>
            <button type="button" className="icon-button danger-button" aria-label="Messpunkt entfernen" title="Löschen" onClick={() => onChange(points.filter((_item, current) => current !== index))}><Trash2 size={21} /></button>
          </div>
          {isOpen && <div className="form-grid">
            <label className="field-label">Name<input required maxLength={160} value={point.name} onChange={(event) => updatePoint(index, "name", event.target.value)} /></label>
            <label className="field-label">Einheit<input maxLength={32} value={point.unit} onChange={(event) => updatePoint(index, "unit", event.target.value)} /></label>
            {isModbus ? <>
              <label className="field-label">Registeradresse<input required type="number" min={0} max={65535} value={register.address} onChange={(event) => updateRegister(index, "address", Number(event.target.value))} /></label>
              <label className="field-label">Funktion<select value={register.function} onChange={(event) => updateRegister(index, "function", event.target.value)}>
                <option value="input">Input Register (FC04)</option><option value="holding">Holding Register (FC03)</option>
              </select></label>
              <label className="field-label">Datentyp<select value={register.data_type} onChange={(event) => updateRegister(index, "data_type", event.target.value)}>
                {dataTypes.map((type) => <option value={type} key={type}>{type}</option>)}
              </select></label>
              <label className="field-label">Byte-Reihenfolge<select value={register.endian} onChange={(event) => updateRegister(index, "endian", event.target.value)}>
                <option value="big">Big Endian</option><option value="little">Little Endian</option>
              </select></label>
              <label className="field-label">Wortreihenfolge<select value={register.word_order} onChange={(event) => updateRegister(index, "word_order", event.target.value)}>
                <option value="big">High word first</option><option value="little">Low word first</option>
              </select></label>
              <label className="field-label">Skalierung<input required type="number" step="any" value={register.scale} onChange={(event) => updateRegister(index, "scale", Number(event.target.value))} /></label>
              <label className="field-label">Offset<input required type="number" step="any" value={register.offset} onChange={(event) => updateRegister(index, "offset", Number(event.target.value))} /></label>
              <label className="field-label form-span-2">Kommentar<input maxLength={1000} value={point.comment || ""} onChange={(event) => updatePoint(index, "comment", event.target.value)} /></label>
              <label className="checkbox-field form-span-2"><input type="checkbox" checked={point.enabled} onChange={(event) => updatePoint(index, "enabled", event.target.checked)} /> Messpunkt aktiv</label>
            </> : isWebApi ? <>
              <label className="field-label form-span-2">JSON-Pfad<input required maxLength={255} placeholder="z. B. StatusSNS.WAERME.Energie" value={point.register?.json_path || ""} onChange={(event) => updateRegister(index, "json_path", event.target.value)} /></label>
              <label className="field-label">Skalierung<input required type="number" step="any" value={point.register?.scale ?? 1} onChange={(event) => updateRegister(index, "scale", Number(event.target.value))} /></label>
              <label className="field-label">Offset<input required type="number" step="any" value={point.register?.offset ?? 0} onChange={(event) => updateRegister(index, "offset", Number(event.target.value))} /></label>
              <label className="field-label form-span-2">Kommentar<input maxLength={1000} value={point.comment || ""} onChange={(event) => updatePoint(index, "comment", event.target.value)} /></label>
              <label className="checkbox-field form-span-2"><input type="checkbox" checked={point.enabled} onChange={(event) => updatePoint(index, "enabled", event.target.checked)} /> Messpunkt aktiv</label>
            </> : <p className="field-help form-span-2">Für Ablesezähler werden nur Name und Einheit benötigt.</p>}
          </div>}
        </div>;
      })}
      {!points.length && <p className="field-help">Noch keine Messpunkte. Ein Profil kann beim Anlegen eines Zählers automatisch Punkte übernehmen.</p>}
    </>}
  </div>;
}

function ProfileManager({ onError }) {
  const [definitions, setDefinitions] = useState([]);
  const [selectedKey, setSelectedKey] = useState("");
  const [form, setForm] = useState(emptyProfile);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async (preferredKey) => {
    try {
      const result = await api("/meter-definitions");
      const available = result.definitions || [];
      setDefinitions(available);
      const chosen = available.find((item) => item.key === preferredKey) || available[0];
      setSelectedKey(chosen?.key || "");
      setForm(chosen ? profileForm(chosen) : emptyProfile());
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

  function selectProfileReadingMode(readingMode) {
    setForm((current) => ({
      ...current,
      reading_mode: readingMode,
      points: pointsForReadingMode(current.points, readingMode),
    }));
  }

  function selectProfile(key) {
    const item = definitions.find((definition) => definition.key === key);
    setSelectedKey(key);
    setForm(item ? profileForm(item) : emptyProfile());
    setNotice("");
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const profileKey = selectedKey || form.key;
    const payload = {
      key: profileKey,
      name: form.name,
      manufacturer: form.manufacturer,
      model: form.model,
      config: {
        schema_version: 1,
        protocol: protocolForReadingMode(form.reading_mode),
        kind: form.kind,
        description: form.description,
        documentation_url: form.documentation_url,
        defaults: { port: Number(form.port), unit_id: Number(form.unit_id) },
        points: form.points,
      },
    };
    try {
      await api(`/meter-definitions/${encodeURIComponent(profileKey)}`, { method: "PUT", body: JSON.stringify(payload) });
      setNoticeKind("success");
      setNotice("Zählerprofil wurde gespeichert.");
      await load(profileKey);
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!selectedKey || !window.confirm(`Profil „${selectedKey}“ wirklich löschen?`)) return;
    setBusy(true);
    try {
      await api(`/meter-definitions/${encodeURIComponent(selectedKey)}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Profil wurde gelöscht.");
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="management-layout profile-layout">
    <div className="panel profile-list-panel">
      <div className="panel-heading"><div><h2>Verfügbare Profile</h2><p>Profile liefern Messpunkte und Standardwerte für Zähler.</p></div><span className="count-pill">{definitions.length}</span></div>
      {loading ? <div className="table-empty">Profile werden geladen…</div> : <div className="profile-list">
        {definitions.map((item) => <button type="button" key={item.key} className={`profile-list-item ${selectedKey === item.key ? "profile-list-active" : ""}`} onClick={() => selectProfile(item.key)}>
          <strong>{item.name}</strong><span className="meter-kind-label"><MeterKindIcon kind={item.config?.kind || item.kind} />{item.config?.kind || item.kind || "strom"} · {readingModeForProtocol(item.config?.protocol) === "manual" ? "Ablesezähler" : readingModeForProtocol(item.config?.protocol) === "web_api" ? "Web API" : "Modbus"} · {[item.manufacturer, item.model].filter(Boolean).join(" ") || item.key}</span><code>{item.key}</code>
        </button>)}
        {!definitions.length && <div className="table-empty">Noch keine Profile vorhanden.</div>}
      </div>}
      <button type="button" className="button button-secondary w-full mt-4" onClick={() => { setSelectedKey(""); setForm(emptyProfile()); }}><Plus size={20} /> Neues Profil</button>
    </div>
    <form className="panel management-form" onSubmit={save}>
      <div className="panel-heading"><div><h2>{selectedKey ? "Profil bearbeiten" : "Neues Profil"}</h2><p>Stammdaten, Netzwerkstandards und Messpunkte.</p></div></div>
      <div className="form-grid">
        <label className="field-label">Schlüssel<input required pattern="[a-zA-Z0-9_.-]+" maxLength={100} readOnly={Boolean(selectedKey)} value={form.key} onChange={(event) => update("key", event.target.value)} />{selectedKey && <span className="field-help">Der Schlüssel kann nach dem Anlegen nicht geändert werden.</span>}</label>
        <label className="field-label">Name<input required maxLength={160} value={form.name} onChange={(event) => update("name", event.target.value)} /></label>
        <label className="field-label">Hersteller<input maxLength={120} value={form.manufacturer} onChange={(event) => update("manufacturer", event.target.value)} /></label>
        <label className="field-label">Modell<input maxLength={120} value={form.model} onChange={(event) => update("model", event.target.value)} /></label>
        <label className="field-label"><span className="meter-kind-label"><MeterKindIcon kind={form.kind} />Zählerart</span><select required value={form.kind} onChange={(event) => update("kind", event.target.value)}>
          {meterKinds.map((kind) => <option value={kind.value} key={kind.value}>{kind.label}</option>)}
        </select></label>
        <label className="field-label">Erfassungsart<select value={form.reading_mode} onChange={(event) => selectProfileReadingMode(event.target.value)}>
          <option value="modbus">Modbus</option>
          <option value="web_api">Web API</option>
          <option value="manual">Ablesezähler</option>
        </select></label>
        <label className="field-label form-span-2">Beschreibung<textarea value={form.description} onChange={(event) => update("description", event.target.value)} /></label>
        <label className="field-label form-span-2">Dokumentations-URL
          <div className="meter-documentation-field"><input type="url" value={form.documentation_url} onChange={(event) => update("documentation_url", event.target.value)} />
            {selectedKey && form.documentation_url?.trim() && <a className="icon-button meter-documentation-link" href={form.documentation_url} target="_blank" rel="noreferrer" aria-label="Dokumentation öffnen" title="Dokumentation öffnen"><ExternalLink size={21} /></a>}
          </div>
        </label>
        {form.reading_mode === "modbus" && <>
          <label className="field-label">Standard-Port<input required type="number" min={1} max={65535} value={form.port} onChange={(event) => update("port", event.target.value)} /></label>
          <label className="field-label">Standard-Zähleradresse<input required type="number" min={0} max={255} value={form.unit_id} onChange={(event) => update("unit_id", event.target.value)} /></label>
        </>}
      </div>
      <PointEditor points={form.points} onChange={(points) => update("points", points)} readingMode={form.reading_mode} />
      <div className="form-actions">
        {selectedKey && <button type="button" className="icon-button danger-button" aria-label="Profil löschen" title="Löschen" onClick={remove} disabled={busy}><Trash2 size={21} /></button>}
        <button className="button button-primary" disabled={busy}><RefreshCw size={20} className={busy ? "animate-spin" : ""} />{busy ? "Speichern…" : "Profil speichern"}</button>
      </div>
      <Notice text={notice} kind={noticeKind} />
    </form>
  </div>;
}

function ManualReadingModal({ meter, onClose, onSaved }) {
  const points = (meter.points || []).filter((point) => point.id);
  const [pointId, setPointId] = useState(() => String(points[0]?.id || ""));
  const [timestamp, setTimestamp] = useState(localDateTimeInputValue);
  const [value, setValue] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");
  const selectedPoint = points.find((point) => String(point.id) === String(pointId));

  async function save(event) {
    event.preventDefault();
    if (!pointId || !timestamp || value === "") {
      setNoticeKind("error");
      setNotice("Messpunkt, Datum und Messwert sind erforderlich.");
      return;
    }
    const date = new Date(timestamp);
    const numericValue = Number(value);
    if (Number.isNaN(date.getTime()) || !Number.isFinite(numericValue)) {
      setNoticeKind("error");
      setNotice("Bitte einen gültigen Zeitpunkt und Messwert eingeben.");
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      await api(`/meters/${meter.id}/readings`, {
        method: "POST",
        body: JSON.stringify({
          point_id: Number(pointId),
          timestamp: date.toISOString(),
          value: numericValue,
          comment,
        }),
      });
      onSaved();
      onClose();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return <div className="modal-backdrop" onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="manual-reading-title">
      <div className="panel-heading"><div><h2 id="manual-reading-title">Manuellen Messwert erfassen</h2>
        <p>{meter.name} · Zählernummer {meter.meter_number}</p></div>
        <button type="button" className="icon-button" aria-label="Dialog schließen" onClick={onClose}><X size={23} /></button></div>
      {points.length ? <form onSubmit={save}>
        <div className="form-grid">
          <label className="field-label">Messpunkt<select required autoFocus value={pointId} onChange={(event) => setPointId(event.target.value)}>
            <option value="">Messpunkt auswählen</option>{points.map((point) => <option value={point.id} key={point.id}>{point.name}{point.unit ? ` (${point.unit})` : ""}</option>)}
          </select></label>
          <label className="field-label">Datum und Uhrzeit<input required type="datetime-local" value={timestamp} onChange={(event) => setTimestamp(event.target.value)} /></label>
          <label className="field-label">Messwert<input required type="number" step="any" value={value} onChange={(event) => setValue(event.target.value)} /></label>
          <label className="field-label">Einheit<input readOnly value={selectedPoint?.unit || ""} placeholder="Aus Messpunkt" /></label>
          <label className="field-label form-span-2">Kommentar<input maxLength={1000} value={comment} onChange={(event) => setComment(event.target.value)} /></label>
        </div>
        <Notice text={notice} kind={noticeKind} />
        <div className="form-actions"><button type="button" className="button button-secondary" onClick={onClose}>Abbrechen</button>
          <button className="button button-primary" disabled={busy}><ClipboardPlus size={20} />{busy ? "Wird gespeichert…" : "Messwert speichern"}</button></div>
      </form> : <>
        <p className="field-help">Dieser Zähler hat keine gespeicherten Messpunkte. Bearbeite den Zähler und füge zuerst einen Messpunkt hinzu.</p>
        <div className="form-actions"><button type="button" className="button button-secondary" onClick={onClose}>Schließen</button></div>
      </>}
    </div>
  </div>;
}

function MeterFilter({ meters, value, onChange, decommissioned = false }) {
  const options = [
    { key: "all", label: decommissioned ? "Alle ausgebauten Zähler" : "Alle aktiven Zähler" },
    ...meters.map((item) => ({ key: String(item.id), label: `${item.meter_number} · ${item.name}` })),
  ];
  const selected = options.find((option) => option.key === value) || options[0];
  const [query, setQuery] = useState(selected.label);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => { setQuery(selected.label); }, [selected.label]);

  const normalizedQuery = query.trim().toLocaleLowerCase("de");
  const filtered = options.filter((option) => option.label.toLocaleLowerCase("de").includes(normalizedQuery));

  function choose(option) {
    onChange(option.key);
    setQuery(option.label);
    setOpen(false);
  }

  function handleKeyDown(event) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((current) => Math.max(0, Math.min(filtered.length - 1, current + (event.key === "ArrowDown" ? 1 : -1))));
    } else if (event.key === "Enter" && open && filtered[activeIndex]) {
      event.preventDefault();
      choose(filtered[activeIndex]);
    } else if (event.key === "Escape") {
      setOpen(false);
      setQuery(selected.label);
    }
  }

  return <div className="field-label compact-label searchable-select meter-filter">
    <span>Zähler filtern</span>
    <div className="searchable-input-wrap">
      <input aria-label="Zählernummer suchen" role="combobox" aria-autocomplete="list" aria-expanded={open} placeholder="Zählernummer suchen…" value={query}
        onFocus={() => { setOpen(true); setQuery(""); setActiveIndex(0); }}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); setActiveIndex(0); }}
        onBlur={() => { setOpen(false); setQuery(selected.label); }}
        onKeyDown={handleKeyDown} />
      <button type="button" className="searchable-select-toggle" tabIndex={-1} aria-label="Zählerfilter öffnen" onMouseDown={(event) => event.preventDefault()} onClick={() => { setQuery(""); setOpen((current) => !current); setActiveIndex(0); }}><ChevronDown size={21} /></button>
    </div>
    {open && <div className="searchable-dropdown" role="listbox" onMouseDown={(event) => event.preventDefault()}>
      {filtered.map((option, index) => <button type="button" role="option" aria-selected={option.key === value} className={`searchable-option ${index === activeIndex ? "active" : ""}`} key={option.key} onClick={() => choose(option)}>{option.label}</button>)}
      {!filtered.length && <div className="searchable-empty">Kein Zähler gefunden.</div>}
    </div>}
  </div>;
}

function MeterManager({ onError }) {
  const [meters, setMeters] = useState([]);
  const [objects, setObjects] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [form, setForm] = useState(emptyMeter);
  const [editingId, setEditingId] = useState(null);
  const [formOpen, setFormOpen] = useState(false);
  const [meterFilter, setMeterFilter] = useState("all");
  const [meterStatus, setMeterStatus] = useState("active");
  const [statusBusyId, setStatusBusyId] = useState(null);
  const [readingMeter, setReadingMeter] = useState(null);
  const [valuesMeter, setValuesMeter] = useState(null);
  const [adminValuesMeter, setAdminValuesMeter] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [testBusy, setTestBusy] = useState(false);
  const [testResults, setTestResults] = useState(null);
  const [testError, setTestError] = useState("");
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const [meterItems, objectItems, profileResult] = await Promise.all([
        api("/meters?include_decommissioned=true"), api("/rental-objects"), api("/meter-definitions"),
      ]);
      setMeters(meterItems);
      setObjects(objectItems);
      setProfiles(profileResult.definitions || []);
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { setTestResults(null); setTestError(""); }, [form]);

  const activeMeters = meters.filter((item) => !item.is_decommissioned);
  const decommissionedMeters = meters.filter((item) => item.is_decommissioned);
  const statusMeters = meterStatus === "active" ? activeMeters : decommissionedMeters;
  const visibleMeters = meterFilter === "all"
    ? statusMeters
    : statusMeters.filter((item) => String(item.id) === meterFilter);

  function update(field, value) {
    setForm((current) => ({ ...current, [field]: value }));
  }

  function changeMeterStatus(status) {
    setMeterStatus(status);
    setMeterFilter("all");
  }

  function reset() {
    setEditingId(null);
    setForm(emptyMeter());
    setFormOpen(false);
  }

  function openCreate() {
    setEditingId(null);
    setForm(emptyMeter());
    setNotice("");
    setFormOpen(true);
  }

  function kindForProfile(key, fallback) {
    const profile = profiles.find((item) => item.key === key);
    return profile?.config?.kind || profile?.kind || fallback || "strom";
  }

  function edit(item) {
    setEditingId(item.id);
    setForm({
      ...item,
      meter_number: item.meter_number || "",
      kind: item.meter_definition ? kindForProfile(item.meter_definition, item.kind) : item.kind || "strom",
      reading_mode: item.reading_mode || "modbus",
      interval_minutes: item.interval_minutes || 15,
      installation_date: item.installation_date || "",
      calibration_years: item.calibration_years || 5,
      host: item.host || "",
      rental_object_id: item.rental_object_id ? String(item.rental_object_id) : "",
      meter_definition: item.meter_definition || "",
      points: copyPoints(item.points),
    });
    setNotice("");
    setFormOpen(true);
  }

  function copyMeter(item) {
    setEditingId(null);
    setForm({
      ...emptyMeter(),
      name: `${item.name} (Kopie)`,
      meter_number: "",
      kind: item.meter_definition ? kindForProfile(item.meter_definition, item.kind) : item.kind || "strom",
      reading_mode: item.reading_mode || "modbus",
      interval_minutes: item.interval_minutes || 15,
      installation_date: "",
      calibration_years: item.calibration_years || 5,
      host: item.host || "",
      port: item.port,
      unit_id: item.unit_id,
      meter_definition: item.meter_definition || "",
      rental_object_id: item.rental_object_id ? String(item.rental_object_id) : "",
      enabled: item.enabled,
      tenant_reading_enabled: item.tenant_reading_enabled,
      comment: item.comment || "",
      points: pointsWithoutIds(item.points),
    });
    setNoticeKind("success");
    setNotice("Konfiguration kopiert. Bitte Zählernummer eintragen und die Kopie speichern.");
    setFormOpen(true);
  }

  function selectReadingMode(mode) {
    setForm((current) => {
      const profile = profiles.find((item) => item.key === current.meter_definition);
      const keepProfile = profile && readingModeForProtocol(profile.config?.protocol) === mode;
      return {
        ...current,
        reading_mode: mode,
        tenant_reading_enabled: mode === "manual" ? current.tenant_reading_enabled : false,
        host: mode === "manual" ? "" : current.host,
        meter_definition: keepProfile ? current.meter_definition : "",
        points: pointsForReadingMode(current.points, mode),
      };
    });
  }

  function selectProfile(key) {
    const profile = profiles.find((item) => item.key === key);
    setForm((current) => {
      const readingMode = profile ? readingModeForProtocol(profile.config?.protocol) : current.reading_mode;
      return {
        ...current,
        meter_definition: key,
        reading_mode: readingMode,
        tenant_reading_enabled: readingMode === "manual" ? current.tenant_reading_enabled : false,
        host: readingMode === "manual" ? "" : current.host,
        kind: key ? kindForProfile(key, current.kind) : current.kind,
        port: profile?.config?.defaults?.port || current.port,
        unit_id: profile?.config?.defaults?.unit_id ?? current.unit_id,
        points: profile
          ? pointsForReadingMode(pointsWithoutIds(profile.config?.points || []), readingMode)
          : current.points,
      };
    });
  }

  async function testConnection() {
    setTestBusy(true);
    setTestResults(null);
    setTestError("");
    try {
      const response = await api("/meters/test-connection", {
        method: "POST",
        body: JSON.stringify(meterPayload(form)),
      });
      setTestResults(response.results || []);
    } catch (reason) {
      setTestError(reason.message);
    } finally {
      setTestBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const payload = meterPayload(form);
    try {
      if (editingId) await api(`/meters/${editingId}`, { method: "PUT", body: JSON.stringify(payload) });
      else await api("/meters", { method: "POST", body: JSON.stringify(payload) });
      setNoticeKind("success");
      setNotice(editingId ? "Zähler wurde aktualisiert." : "Zähler wurde angelegt.");
      reset();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(item) {
    if (!window.confirm(`Zähler „${item.name}“ einschließlich Messpunkten und Messwerten löschen?`)) return;
    try {
      await api(`/meters/${item.id}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Zähler wurde gelöscht.");
      if (editingId === item.id) reset();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    }
  }

  async function setDecommissioned(item, decommissioned) {
    setStatusBusyId(item.id);
    setNotice("");
    try {
      await api(`/meters/${item.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ decommissioned }),
      });
      setNoticeKind("success");
      setNotice(decommissioned ? "Zähler wurde als ausgebaut markiert und bleibt erhalten." : "Zähler wurde wieder aktiviert.");
      if (meterFilter === String(item.id)) setMeterFilter("all");
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setStatusBusyId(null);
    }
  }

  function valuesButton(item) {
    return <>
      <button type="button" className="icon-button" aria-label="Zählerwerte anzeigen" title="Zählerwerte" onClick={() => setValuesMeter(item)}><LineChart size={21} /></button>
      <button type="button" className="icon-button" aria-label="Messwerte verwalten" title="Messwerte verwalten" onClick={() => setAdminValuesMeter(item)}><List size={21} /></button>
    </>;
  }

  function listMain(item, decommissioned = false) {
    const connection = item.reading_mode === "manual" ? "Ablesezähler" : item.reading_mode === "web_api" ? "Web API (JSON)" : "Modbus";
    return <div className="meter-list-main">
      <div className="meter-list-title"><MeterKindIcon kind={item.kind} /><div className="meter-list-identity"><strong>{item.name}</strong><span className="meter-list-number"># {item.meter_number || "—"}</span></div></div>
      <div className="meter-list-meta">
        <span>{item.renter || "Kein Mieter"}<span className="meta-separator">·</span>{item.rental_object || "Nicht zugeordnet"}</span>
        <span>{decommissioned ? `Ausgebaut: ${item.decommissioned_at ? dateTime(item.decommissioned_at) : "—"}` : connection}<span className="meta-separator">·</span>{item.reading_mode !== "manual" ? `Intervall: ${item.interval_minutes} min` : "Manuelle Erfassung"}</span>
      </div>
      <div className="meter-list-dates"><span>Installation: {item.installation_date || "—"}<span className="meta-separator">·</span>Tauschfrist: {item.replacement_date || "—"}</span>{item.is_expired && !decommissioned && <span className="meter-expired-badge"><CircleAlert size={20} /><CalendarClock size={20} /> Tauschdatum erreicht</span>}</div>
    </div>;
  }

  const testActions = <button type="button" className="button button-secondary meter-test-button" disabled={testBusy} onClick={testConnection} title="Verbindung und Messpunkte testen">
    <RefreshCw size={16} className={testBusy ? "animate-spin" : ""} />{testBusy ? "Wird gelesen…" : "Messpunkte auslesen"}
  </button>;
  const testDetails = testBusy
    ? <span className="meter-test-status">Messpunkte werden gelesen…</span>
    : testError
      ? <span className="meter-test-error">{testError}</span>
      : testResults?.length
        ? <div className="meter-test-results" aria-live="polite">
            {testResults.map((result, index) => <span className={result.error ? "meter-test-error" : "meter-test-value"} key={`${result.point}-${index}`}>
              <strong>{result.point}:</strong> {result.error || `${result.value} ${result.unit}`.trim()}
            </span>)}
          </div>
        : <span className="meter-test-status">Die Messpunkte werden ohne Speichern gelesen.</span>;

  return <>
    <div className="management-layout single-column">
    {formOpen && <Modal title={editingId ? "Zähler bearbeiten" : "Neuen Zähler anlegen"} description="Verbindung, Mietobjekt und Messpunkte über Felder konfigurieren." onClose={reset} wide>
    <form className="panel management-form" onSubmit={submit}>
      <div className="form-grid">
        <label className="field-label">Name<input required maxLength={160} value={form.name} onChange={(event) => update("name", event.target.value)} /></label>
        <MeterNumberField value={form.meter_number} onChange={(value) => update("meter_number", value)} />
        <label className="field-label">Installationsdatum<input required type="date" value={form.installation_date || ""} onChange={(event) => update("installation_date", event.target.value)} /></label>
        <label className="field-label">Geeicht für<select required value={form.calibration_years} onChange={(event) => update("calibration_years", Number(event.target.value))}>
          {[1, 2, 3, 4, 5, 6].map((years) => <option value={years} key={years}>{years} {years === 1 ? "Jahr" : "Jahre"}</option>)}
        </select></label>
        <label className="field-label">Tauschdatum<input readOnly value={replacementDate(form.installation_date, form.calibration_years)} placeholder="Aus Installation und Eichfrist" /></label>
        <label className="field-label"><span className="meter-kind-label"><MeterKindIcon kind={form.kind} />Zählerart</span><select required disabled={Boolean(form.meter_definition)} value={form.kind} onChange={(event) => update("kind", event.target.value)}>
          {meterKinds.map((kind) => <option value={kind.value} key={kind.value}>{kind.label}</option>)}
        </select>{form.meter_definition && <span className="field-help">Wird vom ausgewählten Zählerprofil übernommen.</span>}</label>
        <label className="field-label">Erfassungsart<select value={form.reading_mode} onChange={(event) => selectReadingMode(event.target.value)}>
          <option value="modbus">Modbus-Zähler</option><option value="web_api">Web API (JSON)</option><option value="manual">Ablesezähler</option>
        </select></label>
        {form.reading_mode === "manual" && <label className="checkbox-field form-span-2"><input type="checkbox" checked={Boolean(form.tenant_reading_enabled)} onChange={(event) => update("tenant_reading_enabled", event.target.checked)} /> Mieter dürfen diesen Zähler ablesen</label>}
        <label className="field-label">Mietobjekt<select value={form.rental_object_id} onChange={(event) => update("rental_object_id", event.target.value)}>
          <option value="">Nicht zugeordnet</option>{objects.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select></label>
        <label className="field-label">Zählerprofil<select value={form.meter_definition} onChange={(event) => selectProfile(event.target.value)}>
          <option value="">Ohne Profil</option>{profiles.map((item) => <option value={item.key} key={item.key}>{item.name}</option>)}
        </select></label>
        {form.reading_mode === "modbus" && <>
          <label className="field-label">Host / IP<input required maxLength={255} value={form.host || ""} onChange={(event) => update("host", event.target.value)} /></label>
          <label className="field-label">Port<input required type="number" min={1} max={65535} value={form.port} onChange={(event) => update("port", event.target.value)} /></label>
          <label className="field-label">Zähleradresse<input required type="number" min={0} max={255} value={form.unit_id} onChange={(event) => update("unit_id", event.target.value)} /></label>
          <label className="field-label">Abfrageintervall in Minuten<input required type="number" min={1} max={10080} value={form.interval_minutes} onChange={(event) => update("interval_minutes", event.target.value)} /></label>
        </>}
        {form.reading_mode === "web_api" && <>
          <label className="field-label form-span-2">Web-API-URL (JSON)<input required type="url" maxLength={255} placeholder="http://192.168.1.50/cm?cmnd=Status%2010" value={form.host || ""} onChange={(event) => update("host", event.target.value)} /></label>
          <label className="field-label">Abfrageintervall in Minuten<input required type="number" min={1} max={10080} value={form.interval_minutes} onChange={(event) => update("interval_minutes", event.target.value)} /></label>
        </>}
        <label className="field-label form-span-2">Kommentar<textarea value={form.comment || ""} onChange={(event) => update("comment", event.target.value)} /></label>
        <label className="checkbox-field form-span-2"><input type="checkbox" checked={form.enabled} onChange={(event) => update("enabled", event.target.checked)} /> Zähler aktiv</label>
      </div>
      <PointEditor points={form.points} onChange={(points) => update("points", points)} readingMode={form.reading_mode} />
      <p className="field-help">Entfernte Messpunkte werden beim Speichern gelöscht. Bestehende Messwerte eines entfernten Punktes werden ebenfalls entfernt.</p>
      {form.reading_mode !== "manual" && <div className="meter-test-info" aria-live="polite">{testDetails}</div>}
      <div className="form-actions">
        {form.reading_mode !== "manual" && testActions}
        {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
        <button className="button button-primary" disabled={busy}><RefreshCw size={20} className={busy ? "animate-spin" : ""} />{busy ? "Speichern…" : editingId ? "Änderungen speichern" : "Zähler anlegen"}</button>
      </div>
      <Notice text={notice} kind={noticeKind} />
    </form></Modal>}
    <div className="panel management-list-panel meter-list-panel">
      <div className="meter-filter-row">
        <MeterFilter meters={statusMeters} value={meterFilter} onChange={setMeterFilter} decommissioned={meterStatus === "decommissioned"} />
        <div className="tab-bar meter-status-switch" aria-label="Zählerstatus">
          <button type="button" className={meterStatus === "active" ? "tab-active" : ""} onClick={() => changeMeterStatus("active")}>Aktive</button>
          <button type="button" className={meterStatus === "decommissioned" ? "tab-active" : ""} onClick={() => changeMeterStatus("decommissioned")}>Ausgebaut</button>
        </div>
      </div>
      <div className="panel-heading"><div><h2>{meterStatus === "active" ? "Vorhandene Zähler" : "Ausgemusterte Zähler"}</h2><p>{meterStatus === "active" ? "Aktive Zähler, Eichfristen und manuelle Messwerterfassung." : "Ausgebaute Zähler und ihre Messwerte bleiben erhalten."}</p></div><div className="heading-actions"><span className="count-pill">{visibleMeters.length}</span><button type="button" className="button button-primary" onClick={openCreate}><Plus size={21} /> Neuer Zähler</button></div></div>
      {loading ? <div className="table-empty">Zähler werden geladen…</div> : <div className="management-list">
        {visibleMeters.map((item) => <div className="management-row" key={item.id}>
          {listMain(item, meterStatus === "decommissioned")}
          <div className="row-actions">
            {valuesButton(item)}
            {meterStatus === "decommissioned" ? <>
              <button type="button" className="icon-button" aria-label="Zähler wieder aktivieren" title="Wieder aktivieren" disabled={statusBusyId === item.id} onClick={() => setDecommissioned(item, false)}><ArchiveRestore size={21} /></button>
              <button type="button" className="icon-button" aria-label="Ausgemusterten Zähler bearbeiten" title="Bearbeiten" onClick={() => edit(item)}><Pencil size={21} /></button>
              <button type="button" className="icon-button danger-button" aria-label="Ausgemusterten Zähler löschen" title="Löschen" onClick={() => remove(item)}><Trash2 size={21} /></button>
            </> : <>
              {item.reading_mode === "manual" && <button type="button" className="icon-button" aria-label="Manuellen Messwert erfassen" title="Messwert erfassen" onClick={() => setReadingMeter(item)}><ClipboardPlus size={21} /></button>}
              <button type="button" className="icon-button" aria-label="Zähler als ausgebaut markieren" title="Als ausgebaut markieren" disabled={statusBusyId === item.id} onClick={() => setDecommissioned(item, true)}><Archive size={21} /></button>
              <button type="button" className="icon-button" aria-label="Zähler kopieren" title="Kopieren" onClick={() => copyMeter(item)}><Copy size={21} /></button>
              <button type="button" className="icon-button" aria-label="Zähler bearbeiten" title="Bearbeiten" onClick={() => edit(item)}><Pencil size={21} /></button>
              <button type="button" className="icon-button danger-button" aria-label="Zähler löschen" title="Löschen" onClick={() => remove(item)}><Trash2 size={21} /></button>
            </>}
          </div>
        </div>)}
        {!visibleMeters.length && <div className="table-empty">{statusMeters.length ? "Kein Zähler entspricht dem Filter." : meterStatus === "active" ? "Noch keine aktiven Zähler angelegt." : "Keine ausgemusterten Zähler."}</div>}
      </div>}
      {!formOpen && <Notice text={notice} kind={noticeKind} />}
    </div>
    </div>
    {readingMeter && <ManualReadingModal
      key={readingMeter.id}
      meter={readingMeter}
      onClose={() => setReadingMeter(null)}
      onSaved={() => {
        setNoticeKind("success");
        setNotice("Manueller Messwert wurde gespeichert.");
      }}
    />}
    {valuesMeter && <MeterValuesModal key={valuesMeter.id} meter={valuesMeter} onClose={() => setValuesMeter(null)} />}
    {adminValuesMeter && <MeterReadingsAdminModal key={adminValuesMeter.id} meter={adminValuesMeter} onClose={() => setAdminValuesMeter(null)} />}
  </>;
}

export function MeterManagement({ onError }) {
  const [view, setView] = useState("meters");
  return <>
    <PageHeading eyebrow="MODBUS VERWALTUNG" title="Zähler"
      description="Vorhandene Zähler und ihre Messpunkte konfigurieren und Mietobjekten zuordnen.">
      <div className="tab-bar"><button type="button" className={view === "meters" ? "tab-active" : ""} onClick={() => setView("meters")}>Zähler</button>
        <button type="button" className={view === "profiles" ? "tab-active" : ""} onClick={() => setView("profiles")}>Profile</button></div>
    </PageHeading>
    {view === "meters" ? <MeterManager onError={onError} /> : <ProfileManager onError={onError} />}
  </>;
}
