import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ExternalLink, Flame, HelpCircle, Info, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api, dateTime } from "./api.js";
import { Notice } from "./Management.jsx";

const monthNames = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

function emptyMonths() {
  return monthNames.map((_name, index) => ({
    month: index + 1,
    degree_days: "",
    heating_days: "",
  }));
}

function normalizeMonths(months = []) {
  const byNum = new Map((months || []).map((entry) => [Number(entry.month), entry]));
  return monthNames.map((_name, index) => {
    const entry = byNum.get(index + 1);
    return {
      month: index + 1,
      degree_days: entry?.degree_days ?? "",
      heating_days: entry?.heating_days ?? "",
    };
  });
}

function toNullableNumber(value) {
  if (value === "" || value === null || value === undefined) return null;
  const num = Number(value);
  return Number.isFinite(num) ? num : null;
}

const HEIZSPIEGEL_URL = "https://www.co2online.de/energie-sparen/heizspiegel/heizspiegel-nach-gebaeudebaujahr/";

const DEFAULT_HEIZSPIEGEL_ROWS = [
  { energy_source: "Erdgas", area_class: "80 – 150 m²", low: "65", medium: "127", high: "220", very_high: "221" },
  { energy_source: "Erdgas", area_class: "100 – 250 m²", low: "75", medium: "135", high: "200", very_high: "201" },
  { energy_source: "Erdgas", area_class: "251 – 500 m²", low: "75", medium: "130", high: "185", very_high: "186" },
  { energy_source: "Erdgas", area_class: "501 – 1.000 m²", low: "70", medium: "125", high: "175", very_high: "176" },
  { energy_source: "Erdgas", area_class: "über 1.000 m²", low: "65", medium: "120", high: "165", very_high: "166" },
  { energy_source: "Heizöl", area_class: "100 – 250 m²", low: "80", medium: "140", high: "205", very_high: "206" },
  { energy_source: "Heizöl", area_class: "251 – 500 m²", low: "75", medium: "135", high: "195", very_high: "196" },
  { energy_source: "Fernwärme", area_class: "100 – 250 m²", low: "65", medium: "120", high: "175", very_high: "176" },
  { energy_source: "Fernwärme", area_class: "251 – 500 m²", low: "60", medium: "115", high: "165", very_high: "166" },
  { energy_source: "Wärmepumpe", area_class: "100 – 250 m²", low: "30", medium: "55", high: "80", very_high: "81" },
  { energy_source: "Pellets", area_class: "100 – 250 m²", low: "80", medium: "140", high: "205", very_high: "206" },
  { energy_source: "Holz / Scheitholz", area_class: "100 – 250 m²", low: "80", medium: "145", high: "210", very_high: "211" },
  { energy_source: "Flüssiggas", area_class: "100 – 250 m²", low: "75", medium: "135", high: "200", very_high: "201" },
  { energy_source: "Nachtspeicher / Strom", area_class: "100 – 250 m²", low: "60", medium: "110", high: "165", very_high: "166" },
];

function DwdStationSelect({ stations, value, stationName, loading, disabled, onChange }) {
  const options = [
    { id: "", name: "Durchschnitt aller Stationen" },
    ...stations,
  ];
  const matched = options.find((item) => item.id === value);
  const displayLabel = value
    ? (matched ? `${matched.name} (${matched.id})` : `${stationName || "Station"} (${value})`)
    : options[0].name;
  const [query, setQuery] = useState(displayLabel);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);

  useEffect(() => { setQuery(displayLabel); }, [displayLabel]);

  const normalizedQuery = query.trim().toLocaleLowerCase("de");
  const filtered = options.filter((item) =>
    `${item.name} ${item.id}`.toLocaleLowerCase("de").includes(normalizedQuery)
  );

  function choose(item) {
    onChange(item.id, item.id ? item.name : "");
    setQuery(item.id ? `${item.name} (${item.id})` : item.name);
    setOpen(false);
  }

  function handleKeyDown(event) {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((current) => {
        const direction = event.key === "ArrowDown" ? 1 : -1;
        return Math.max(0, Math.min(filtered.length - 1, current + direction));
      });
    } else if (event.key === "Enter" && open && filtered[activeIndex]) {
      event.preventDefault();
      choose(filtered[activeIndex]);
    } else if (event.key === "Escape") {
      setOpen(false);
      setQuery(displayLabel);
    }
  }

  return <div className="field-label compact-label searchable-select">
    <span>DWD-Station (optional)</span>
    <div className="searchable-input-wrap">
      <input
        aria-label="DWD-Station suchen"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        disabled={disabled}
        placeholder={loading ? "Stationen werden geladen…" : "Station oder ID suchen…"}
        value={query}
        onFocus={() => { setOpen(true); setQuery(""); setActiveIndex(0); }}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); setActiveIndex(0); }}
        onBlur={() => { setOpen(false); setQuery(displayLabel); }}
        onKeyDown={handleKeyDown}
      />
      <button type="button" className="searchable-select-toggle" tabIndex={-1} aria-label="Stationsauswahl öffnen" disabled={disabled}
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => { setQuery(""); setOpen((current) => !current); setActiveIndex(0); }}>
        <ChevronDown size={21} />
      </button>
    </div>
    {open && <div className="searchable-dropdown" role="listbox" onMouseDown={(event) => event.preventDefault()}>
      {filtered.map((item, idx) => <button type="button" role="option" aria-selected={item.id === value}
        className={`searchable-option ${idx === activeIndex ? "active" : ""}`} key={item.id || "__avg__"} onClick={() => choose(item)}>
        <span>{item.name}</span>{item.id && <small>ID: {item.id}</small>}
      </button>)}
      {!filtered.length && <div className="searchable-empty">{loading ? "Stationen werden geladen…" : "Keine Station gefunden."}</div>}
    </div>}
    <span className="field-help">{loading ? "Stationsliste wird vom DWD geladen…" : stationName ? `Ausgewählt: ${stationName}` : "Leer / Standard: bundesweiter Monatsdurchschnitt."}</span>
  </div>;
}

export function HeatingSettings({ onError }) {
  const [dwd, setDwd] = useState({
    year: new Date().getFullYear(),
    station_id: "",
    station_name: "",
    source_url: "",
    updated_at: null,
    months: emptyMonths(),
  });
  const [heizspiegel, setHeizspiegel] = useState({
    year: new Date().getFullYear() - 1,
    edition: "",
    source_url: "",
    updated_at: null,
    rows: [],
  });
  const [stations, setStations] = useState([]);
  const [stationsLoading, setStationsLoading] = useState(true);
  const [loading, setLoading] = useState(true);
  const [dwdBusy, setDwdBusy] = useState(false);
  const [dwdFetchBusy, setDwdFetchBusy] = useState(false);
  const [dwdNotice, setDwdNotice] = useState("");
  const [dwdNoticeKind, setDwdNoticeKind] = useState("error");
  const [spiegelBusy, setSpiegelBusy] = useState(false);
  const [spiegelNotice, setSpiegelNotice] = useState("");
  const [spiegelNoticeKind, setSpiegelNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const result = await api("/settings/heating");
      setDwd({
        ...result.dwd,
        months: normalizeMonths(result.dwd?.months),
      });
      setHeizspiegel({
        ...result.heizspiegel,
        rows: (result.heizspiegel?.rows || []).map((row) => ({
          energy_source: row.energy_source || "",
          area_class: row.area_class || "",
          low: row.low ?? "",
          medium: row.medium ?? "",
          high: row.high ?? "",
          very_high: row.very_high ?? "",
        })),
      });
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    let active = true;
    setStationsLoading(true);
    api(`/settings/heating/dwd/stations?year=${encodeURIComponent(dwd.year || new Date().getFullYear())}`)
      .then((result) => {
        if (active) setStations(result.stations || []);
      })
      .catch(() => {
        if (active) setStations([]);
      })
      .finally(() => {
        if (active) setStationsLoading(false);
      });
    return () => { active = false; };
  }, []);

  function updateDwdMonth(monthIndex, field, value) {
    setDwd((current) => ({
      ...current,
      months: current.months.map((entry, idx) => idx === monthIndex ? { ...entry, [field]: value } : entry),
    }));
  }

  async function saveDwd(event) {
    event.preventDefault();
    setDwdBusy(true);
    setDwdNotice("");
    try {
      const saved = await api("/settings/heating/dwd", {
        method: "PUT",
        body: JSON.stringify({
          year: Number(dwd.year),
          station_id: dwd.station_id,
          station_name: dwd.station_name,
          source_url: dwd.source_url,
          months: dwd.months.map((entry) => ({
            month: entry.month,
            degree_days: toNullableNumber(entry.degree_days),
            heating_days: toNullableNumber(entry.heating_days),
          })),
        }),
      });
      setDwd({ ...saved, months: normalizeMonths(saved.months) });
      setDwdNoticeKind("success");
      setDwdNotice("DWD-Gradtagszahlen wurden gespeichert.");
    } catch (reason) {
      setDwdNoticeKind("error");
      setDwdNotice(reason.message);
    } finally {
      setDwdBusy(false);
    }
  }

  async function fetchDwd() {
    setDwdFetchBusy(true);
    setDwdNotice("");
    try {
      const saved = await api("/settings/heating/dwd/fetch", {
        method: "POST",
        body: JSON.stringify({
          year: Number(dwd.year),
          station_id: dwd.station_id,
        }),
      });
      setDwd({ ...saved, months: normalizeMonths(saved.months) });
      setDwdNoticeKind("success");
      setDwdNotice(`Gradtagszahlen für ${saved.year} wurden vom DWD geladen (${saved.station_name || "alle Stationen"}).`);
    } catch (reason) {
      setDwdNoticeKind("error");
      setDwdNotice(reason.message);
    } finally {
      setDwdFetchBusy(false);
    }
  }

  function updateRow(index, field, value) {
    setHeizspiegel((current) => ({
      ...current,
      rows: current.rows.map((row, idx) => idx === index ? { ...row, [field]: value } : row),
    }));
  }

  function addRow() {
    setHeizspiegel((current) => ({
      ...current,
      rows: [
        ...current.rows,
        { energy_source: "", area_class: "", low: "", medium: "", high: "", very_high: "" },
      ],
    }));
  }

  function addMissingDefaults() {
    setHeizspiegel((current) => {
      const existing = new Set(current.rows.map((row) => `${row.energy_source.trim().toLowerCase()}|${row.area_class.trim().toLowerCase()}`));
      const additions = DEFAULT_HEIZSPIEGEL_ROWS.filter(
        (row) => !existing.has(`${row.energy_source.toLowerCase()}|${row.area_class.toLowerCase()}`)
      );
      if (!additions.length) return current;
      return { ...current, rows: [...current.rows, ...additions] };
    });
  }

  function removeRow(index) {
    setHeizspiegel((current) => ({
      ...current,
      rows: current.rows.filter((_row, idx) => idx !== index),
    }));
  }

  async function saveHeizspiegel(event) {
    event.preventDefault();
    setSpiegelBusy(true);
    setSpiegelNotice("");
    try {
      const saved = await api("/settings/heating/heizspiegel", {
        method: "PUT",
        body: JSON.stringify({
          year: Number(heizspiegel.year),
          edition: heizspiegel.edition,
          source_url: heizspiegel.source_url,
          rows: heizspiegel.rows.map((row) => ({
            energy_source: row.energy_source,
            area_class: row.area_class,
            low: toNullableNumber(row.low),
            medium: toNullableNumber(row.medium),
            high: toNullableNumber(row.high),
            very_high: toNullableNumber(row.very_high),
          })),
        }),
      });
      setHeizspiegel({
        ...saved,
        rows: (saved.rows || []).map((row) => ({
          energy_source: row.energy_source || "",
          area_class: row.area_class || "",
          low: row.low ?? "",
          medium: row.medium ?? "",
          high: row.high ?? "",
          very_high: row.very_high ?? "",
        })),
      });
      setSpiegelNoticeKind("success");
      setSpiegelNotice("Heizspiegel wurde gespeichert.");
    } catch (reason) {
      setSpiegelNoticeKind("error");
      setSpiegelNotice(reason.message);
    } finally {
      setSpiegelBusy(false);
    }
  }

  const totalDegreeDays = dwd.months.reduce((sum, entry) => {
    const val = toNullableNumber(entry.degree_days);
    return val !== null ? sum + val : sum;
  }, 0);
  const totalHeatingDays = dwd.months.reduce((sum, entry) => {
    const val = toNullableNumber(entry.heating_days);
    return val !== null ? sum + val : sum;
  }, 0);

  return <div className="settings-stack">
    <form className="panel" onSubmit={saveDwd}>
      <div className="panel-heading">
        <div>
          <h2>DWD-Gradtagszahlen (VDI 3807)</h2>
          <p>Monatliche Heizgradtage vom Deutschen Wetterdienst (Open Data CDC).</p>
        </div>
        <Flame size={23} />
      </div>
      <div className="table-scroll mt-4">
        <table>
          <thead><tr>
            <th>Monat</th>
            <th><span className="th-with-help">Gradtage (K·d)<span className="help-icon" title="Monatsgradtage nach VDI 3807: Summe der Differenzen zwischen 20 °C Raumtemperatur und dem Tagesmittel der Außentemperatur an allen Heiztagen (< 15 °C). Einheit: Kelvin × Tag (K·d)." aria-label="Hilfe zu Gradtage"><HelpCircle size={14} /></span></span></th>
            <th><span className="th-with-help">Heiztage<span className="help-icon" title="Anzahl der Tage im Monat, an denen das Tagesmittel der Außentemperatur unter der Heizgrenztemperatur von 15 °C lag." aria-label="Hilfe zu Heiztage"><HelpCircle size={14} /></span></span></th>
          </tr></thead>
          <tbody>
            {dwd.months.map((entry, idx) => <tr key={entry.month}>
              <td>{monthNames[idx]}</td>
              <td><input type="number" min={0} max={2000} step="0.01" disabled={loading} value={entry.degree_days}
                onChange={(event) => updateDwdMonth(idx, "degree_days", event.target.value)} /></td>
              <td><input type="number" min={0} max={31} step="0.01" disabled={loading} value={entry.heating_days}
                onChange={(event) => updateDwdMonth(idx, "heating_days", event.target.value)} /></td>
            </tr>)}
            <tr>
              <td><strong>Summe</strong></td>
              <td><strong>{totalDegreeDays.toLocaleString("de-DE", { maximumFractionDigits: 2 })}</strong></td>
              <td><strong>{totalHeatingDays.toLocaleString("de-DE", { maximumFractionDigits: 2 })}</strong></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div className="form-grid settings-card-fields mt-4">
        <label className="field-label">Jahr
          <input required type="number" min={2010} max={2100} disabled={loading} value={dwd.year}
            onChange={(event) => setDwd((current) => ({ ...current, year: event.target.value }))} />
        </label>
        <DwdStationSelect
          stations={stations}
          value={dwd.station_id}
          stationName={dwd.station_name}
          loading={stationsLoading}
          disabled={loading}
          onChange={(stationId, stationName) => setDwd((current) => ({ ...current, station_id: stationId, station_name: stationName }))}
        />
      </div>
      <p className="field-help">
        {dwd.updated_at ? `Zuletzt aktualisiert: ${dateTime(dwd.updated_at)} · ` : ""}
        <a href={dwd.source_url || "https://opendata.dwd.de/climate_environment/CDC/derived_germany/techn/monthly/heating_degreedays/hdd_3807/"} target="_blank" rel="noreferrer">
          DWD Open Data Quelle öffnen <ExternalLink size={13} />
        </a>
      </p>
      <div className="form-actions">
        <button type="button" className="button button-secondary" disabled={loading || dwdFetchBusy} onClick={fetchDwd}>
          <RefreshCw size={18} className={dwdFetchBusy ? "animate-spin" : ""} />{dwdFetchBusy ? "Lädt vom DWD…" : "Von DWD laden"}
        </button>
        <button type="submit" className="button button-primary" disabled={loading || dwdBusy}>
          {dwdBusy ? "Speichern…" : "Gradtagszahlen speichern"}
        </button>
      </div>
      <Notice text={dwdNotice} kind={dwdNoticeKind} />
    </form>

    <form className="panel" onSubmit={saveHeizspiegel}>
      <div className="panel-heading">
        <div>
          <h2>Bundesweiter Heizspiegel</h2>
          <p>Jährliche Vergleichswerte (kWh/(m²·a)) z. B. von co2online.de.</p>
        </div>
        <div className="heading-actions">
          <button type="button" className="button button-secondary" onClick={addMissingDefaults}>Standard-Energieträger ergänzen</button>
          <button type="button" className="button button-secondary" onClick={addRow}><Plus size={18} /> Zeile hinzufügen</button>
        </div>
      </div>
      <div className="info-card">
        <Info size={20} />
        <div>
          Die offiziellen Werte finden sich in den PDFs unter{" "}
          <a href={HEIZSPIEGEL_URL} target="_blank" rel="noreferrer">
            <strong>Heizspiegel nach Gebäudebaujahr | co2online</strong> <ExternalLink size={14} />
          </a>.
        </div>
      </div>
      <div className="form-grid settings-card-fields mt-4">
        <label className="field-label">Abrechnungsjahr
          <input required type="number" min={2000} max={2100} disabled={loading} value={heizspiegel.year}
            onChange={(event) => setHeizspiegel((current) => ({ ...current, year: event.target.value }))} />
        </label>
        <label className="field-label">Ausgabe / Bezeichnung
          <input maxLength={120} disabled={loading} placeholder="z. B. Heizspiegel 2026" value={heizspiegel.edition}
            onChange={(event) => setHeizspiegel((current) => ({ ...current, edition: event.target.value }))} />
        </label>
      </div>
      <div className="table-scroll mt-4">
        <table>
          <thead>
            <tr>
              <th>Energieträger</th>
              <th>Gebäudefläche</th>
              <th>Niedrig (kWh/(m²·a))</th>
              <th>Mittel (kWh/(m²·a))</th>
              <th>Erhöht (kWh/(m²·a))</th>
              <th>Zu hoch (kWh/(m²·a))</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {heizspiegel.rows.map((row, idx) => <tr key={idx}>
              <td><input required maxLength={120} value={row.energy_source} onChange={(event) => updateRow(idx, "energy_source", event.target.value)} /></td>
              <td><input required maxLength={120} value={row.area_class} onChange={(event) => updateRow(idx, "area_class", event.target.value)} /></td>
              <td><input type="number" min={0} max={10000} step="0.1" value={row.low} onChange={(event) => updateRow(idx, "low", event.target.value)} /></td>
              <td><input type="number" min={0} max={10000} step="0.1" value={row.medium} onChange={(event) => updateRow(idx, "medium", event.target.value)} /></td>
              <td><input type="number" min={0} max={10000} step="0.1" value={row.high} onChange={(event) => updateRow(idx, "high", event.target.value)} /></td>
              <td><input type="number" min={0} max={10000} step="0.1" value={row.very_high} onChange={(event) => updateRow(idx, "very_high", event.target.value)} /></td>
              <td><button type="button" className="icon-button danger-button" aria-label="Zeile entfernen" title="Entfernen" onClick={() => removeRow(idx)}><Trash2 size={18} /></button></td>
            </tr>)}
          </tbody>
        </table>
      </div>
      <p className="field-help">
        {heizspiegel.updated_at ? `Zuletzt aktualisiert: ${dateTime(heizspiegel.updated_at)}` : "Richtwerte können angepasst und gespeichert werden."}
      </p>
      <div className="form-actions">
        <button type="submit" className="button button-primary" disabled={loading || spiegelBusy}>
          {spiegelBusy ? "Speichern…" : "Heizspiegel speichern"}
        </button>
      </div>
      <Notice text={spiegelNotice} kind={spiegelNoticeKind} />
    </form>
  </div>;
}
