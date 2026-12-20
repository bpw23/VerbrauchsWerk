import { useCallback, useEffect, useState } from "react";
import { ArrowDownToLine, ArrowUpFromLine, Plus, RefreshCw } from "lucide-react";
import { api } from "./api.js";

const emptyRenter = {
  first_name: "",
  last_name: "",
  street: "",
  postal_code: "",
  city: "",
  email: "",
  phone: "",
  username: "",
  password: "",
};

const emptyRentalObject = {
  name: "",
  location: "",
  street: "",
  level: "",
  floor: "",
  renter_id: "",
  interval_minutes: 15,
};

const newMeterProfile = {
  key: "neues_messgeraet",
  name: "Neues Messgerät",
  manufacturer: "",
  model: "",
  config: {
    schema_version: 1,
    protocol: "modbus_tcp",
    description: "",
    documentation_url: "",
    defaults: { port: 502, unit_id: 1 },
    points: [],
  },
};

function Notice({ text, kind }) {
  if (!text) return null;
  return <p className={`notice ${kind === "success" ? "notice-success" : "notice-error"} mt-4`}>{text}</p>;
}

function PageHeading({ eyebrow, title, description, children }) {
  return <div className="page-heading">
    <div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="text-muted">{description}</p></div>
    {children}
  </div>;
}

export function RenterManagement({ onError }) {
  const [items, setItems] = useState([]);
  const [form, setForm] = useState({ ...emptyRenter });
  const [editingId, setEditingId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      setItems(await api("/renters"));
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
    setForm({ ...emptyRenter });
  }

  function edit(item) {
    setEditingId(item.id);
    setForm({ ...item, password: "" });
    setNotice("");
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const payload = {
      first_name: form.first_name,
      last_name: form.last_name,
      street: form.street,
      postal_code: form.postal_code,
      city: form.city,
      email: form.email,
      phone: form.phone,
      username: form.username,
    };
    if (!editingId || form.password) payload.password = form.password;
    try {
      if (editingId) {
        await api(`/renters/${editingId}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await api("/renters", { method: "POST", body: JSON.stringify(payload) });
      }
      setNoticeKind("success");
      setNotice(editingId ? "Mieter wurde aktualisiert." : "Mieter und Lesezugang wurden angelegt.");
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
    if (!window.confirm(`${item.first_name} ${item.last_name} wirklich löschen?`)) return;
    try {
      await api(`/renters/${item.id}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Mieter wurde gelöscht.");
      if (editingId === item.id) reset();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    }
  }

  return <>
    <PageHeading eyebrow="MIETER VERWALTEN" title="Mieter"
      description="Personendaten und der zugehörige Lesezugang werden gemeinsam in der Datenbank gespeichert." />
    <div className="management-layout">
      <form className="panel management-form" onSubmit={submit}>
        <div className="panel-heading"><div><h2>{editingId ? "Mieter bearbeiten" : "Neuen Mieter anlegen"}</h2>
          <p>{editingId ? "Passwort nur ausfüllen, wenn es geändert werden soll." : "Der Benutzername ist zugleich der Lesezugang."}</p></div>
          <span className="panel-icon"><Plus size={18} /></span></div>
        <div className="form-grid">
          <label className="field-label">Vorname<input required maxLength={120} value={form.first_name} onChange={(event) => update("first_name", event.target.value)} /></label>
          <label className="field-label">Nachname<input required maxLength={120} value={form.last_name} onChange={(event) => update("last_name", event.target.value)} /></label>
          <label className="field-label">Straße<input maxLength={255} value={form.street} onChange={(event) => update("street", event.target.value)} /></label>
          <label className="field-label">PLZ<input maxLength={20} value={form.postal_code} onChange={(event) => update("postal_code", event.target.value)} /></label>
          <label className="field-label">Ort<input maxLength={120} value={form.city} onChange={(event) => update("city", event.target.value)} /></label>
          <label className="field-label">Telefon<input maxLength={80} value={form.phone} onChange={(event) => update("phone", event.target.value)} /></label>
          <label className="field-label form-span-2">E-Mail<input type="email" maxLength={255} value={form.email} onChange={(event) => update("email", event.target.value)} /></label>
          <label className="field-label">Benutzername<input required minLength={3} maxLength={64} pattern="[a-zA-Z0-9_.@-]+" autoComplete="username" value={form.username} onChange={(event) => update("username", event.target.value)} /></label>
          <label className="field-label">Passwort<input required={!editingId} type="password" minLength={12} maxLength={1024} autoComplete="new-password" value={form.password} onChange={(event) => update("password", event.target.value)} /><span className="field-help">Mindestens 12 Zeichen{editingId ? "; leer lassen für unverändert" : ""}</span></label>
        </div>
        <div className="form-actions">
          {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
          <button className="button button-primary" disabled={busy}>{busy ? "Wird gespeichert…" : editingId ? "Änderungen speichern" : "Mieter anlegen"}</button>
        </div>
        <Notice text={notice} kind={noticeKind} />
      </form>
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Mieter</h2><p>Jeder Mieter besitzt einen eigenen Lesezugang.</p></div><span className="count-pill">{items.length}</span></div>
        {loading ? <div className="table-empty">Mieter werden geladen…</div> : <div className="management-list">
          {items.map((item) => <div className="management-row" key={item.id}>
            <div><strong>{item.first_name} {item.last_name}</strong><span>{item.username} · {item.city || "Ort nicht angegeben"}</span></div>
            <div className="row-actions"><button type="button" className="button button-secondary" onClick={() => edit(item)}>Bearbeiten</button>
              <button type="button" className="button button-secondary danger-button" onClick={() => remove(item)}>Löschen</button></div>
          </div>)}
          {!items.length && <div className="table-empty">Noch keine Mieter angelegt.</div>}
        </div>}
      </div>
    </div>
  </>;
}

export function RentalObjectManagement({ onError }) {
  const [items, setItems] = useState([]);
  const [renters, setRenters] = useState([]);
  const [form, setForm] = useState({ ...emptyRentalObject });
  const [editingId, setEditingId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const [objects, renterItems] = await Promise.all([api("/rental-objects"), api("/renters")]);
      setItems(objects);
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
    setForm({ ...emptyRentalObject });
  }

  function edit(item) {
    setEditingId(item.id);
    setForm({ ...item, renter_id: String(item.renter_id) });
    setNotice("");
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const payload = {
      name: form.name,
      location: form.location,
      street: form.street,
      level: form.level,
      floor: form.floor,
      renter_id: Number(form.renter_id),
      interval_minutes: Number(form.interval_minutes),
    };
    try {
      if (editingId) {
        await api(`/rental-objects/${editingId}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await api("/rental-objects", { method: "POST", body: JSON.stringify(payload) });
      }
      setNoticeKind("success");
      setNotice(editingId ? "Mietobjekt wurde aktualisiert." : "Mietobjekt wurde angelegt.");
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
    if (!window.confirm(`Mietobjekt „${item.name}“ einschließlich zugeordneter Messstellen und Messwerte wirklich löschen?`)) return;
    try {
      await api(`/rental-objects/${item.id}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Mietobjekt wurde gelöscht.");
      if (editingId === item.id) reset();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    }
  }

  return <>
    <PageHeading eyebrow="OBJEKTE VERWALTEN" title="Mietobjekte"
      description="Ort, Flur, Etage und der zugeordnete Mieter bilden die Basis für die Messwerterfassung.">
      <span className="role-pill">Adminbereich</span>
    </PageHeading>
    <div className="management-layout">
      <form className="panel management-form" onSubmit={submit}>
        <div className="panel-heading"><div><h2>{editingId ? "Mietobjekt bearbeiten" : "Neues Mietobjekt"}</h2>
          <p>Der ausgewählte Mieter kann nur die Werte dieses Objekts sehen.</p></div><span className="panel-icon"><Plus size={18} /></span></div>
        <div className="form-grid">
          <label className="field-label form-span-2">Name<input required maxLength={160} value={form.name} onChange={(event) => update("name", event.target.value)} /></label>
          <label className="field-label">Ort<input maxLength={120} value={form.location} onChange={(event) => update("location", event.target.value)} /></label>
          <label className="field-label">Straße<input maxLength={255} value={form.street} onChange={(event) => update("street", event.target.value)} /></label>
          <label className="field-label">Flur<input maxLength={80} value={form.level} onChange={(event) => update("level", event.target.value)} /></label>
          <label className="field-label">Etage<input maxLength={80} value={form.floor} onChange={(event) => update("floor", event.target.value)} /></label>
          <label className="field-label">Mieter / Lesezugang<select required value={form.renter_id} onChange={(event) => update("renter_id", event.target.value)}>
            <option value="">Mieter auswählen</option>
            {renters.map((renter) => <option value={renter.id} key={renter.id}>{renter.first_name} {renter.last_name} ({renter.username})</option>)}
          </select></label>
          <label className="field-label">Intervall in Minuten<input required type="number" min={1} max={10080} value={form.interval_minutes} onChange={(event) => update("interval_minutes", event.target.value)} /></label>
        </div>
        <div className="form-actions">
          {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
          <button className="button button-primary" disabled={busy || !renters.length}>{busy ? "Wird gespeichert…" : editingId ? "Änderungen speichern" : "Mietobjekt anlegen"}</button>
        </div>
        {!renters.length && <p className="field-help mt-4">Legen Sie zuerst unter „Mieter“ einen Mieter mit Lesezugang an.</p>}
        <Notice text={notice} kind={noticeKind} />
      </form>
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Mietobjekte</h2><p>Messstellen werden in der JSON-Konfiguration zugeordnet.</p></div><span className="count-pill">{items.length}</span></div>
        {loading ? <div className="table-empty">Mietobjekte werden geladen…</div> : <div className="management-list">
          {items.map((item) => <div className="management-row" key={item.id}>
            <div><strong>{item.name}</strong><span>{item.renter} · {[item.location, item.street].filter(Boolean).join(", ") || "Adresse nicht angegeben"}</span>
              <span>Flur: {item.level || "—"} · Etage: {item.floor || "—"}</span></div>
            <div className="row-actions"><button type="button" className="button button-secondary" onClick={() => edit(item)}>Bearbeiten</button>
              <button type="button" className="button button-secondary danger-button" onClick={() => remove(item)}>Löschen</button></div>
          </div>)}
          {!items.length && <div className="table-empty">Noch keine Mietobjekte angelegt.</div>}
        </div>}
      </div>
    </div>
  </>;
}

export function MeterDefinitionManagement({ onError }) {
  const [definitions, setDefinitions] = useState([]);
  const [selectedKey, setSelectedKey] = useState("");
  const [text, setText] = useState("");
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
      setText(chosen ? JSON.stringify(chosen, null, 2) : JSON.stringify(newMeterProfile, null, 2));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { load(); }, [load]);

  function selectProfile(key) {
    const item = definitions.find((definition) => definition.key === key);
    setSelectedKey(key);
    setText(item ? JSON.stringify(item, null, 2) : JSON.stringify(newMeterProfile, null, 2));
    setNotice("");
  }

  function createNew() {
    setSelectedKey("");
    setText(JSON.stringify(newMeterProfile, null, 2));
    setNoticeKind("success");
    setNotice("Neues Profil geladen. Schlüssel und Messpunkte anpassen, dann speichern.");
  }

  async function save() {
    let payload;
    try {
      payload = JSON.parse(text);
      if (!payload || typeof payload !== "object" || !payload.key) throw new Error("Ein Profil-Schlüssel ist erforderlich.");
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
      return;
    }
    setBusy(true);
    setNotice("");
    try {
      const saved = await api(`/meter-definitions/${encodeURIComponent(payload.key)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setNoticeKind("success");
      setNotice("Geräteprofil wurde in der Datenbank gespeichert.");
      await load(saved.key);
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!selectedKey || !window.confirm(`Geräteprofil „${selectedKey}“ wirklich löschen?`)) return;
    setBusy(true);
    setNotice("");
    try {
      await api(`/meter-definitions/${encodeURIComponent(selectedKey)}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Geräteprofil wurde gelöscht. Bereits übernommene Messpunkte bleiben erhalten.");
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      const payload = parsed.definitions?.length === 1 ? parsed.definitions[0] : parsed;
      if (!payload?.key) throw new Error("Die Datei enthält kein einzelnes Geräteprofil.");
      setSelectedKey("");
      setText(JSON.stringify(payload, null, 2));
      setNoticeKind("success");
      setNotice(`Datei ${file.name} geladen. Prüfen und anschließend speichern.`);
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message || "Datei konnte nicht gelesen werden.");
    }
    event.target.value = "";
  }

  function download() {
    const blob = new Blob([text], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${selectedKey || "geraeteprofil"}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return <>
    <PageHeading eyebrow="MODBUS GERÄTE" title="Geräteprofile"
      description="Für jedes Messgerät eine JSON-Konfiguration mit Registerpunkten, Einheiten und Modbus-Standardwerten.">
      <div className="heading-actions"><label className="button button-secondary upload-button"><ArrowUpFromLine size={16} /> JSON laden
        <input type="file" accept=".json,application/json" onChange={upload} /></label>
        <button type="button" className="button button-secondary" onClick={download}><ArrowDownToLine size={16} /> Export</button>
        <button type="button" className="button button-primary" onClick={createNew}><Plus size={16} /> Neues Profil</button></div>
    </PageHeading>
    <div className="management-layout profile-layout">
      <div className="panel profile-list-panel">
        <div className="panel-heading"><div><h2>Verfügbare Profile</h2><p>JSON-Vorlagen werden beim Start in die Datenbank übernommen.</p></div><span className="count-pill">{definitions.length}</span></div>
        {loading ? <div className="table-empty">Profile werden geladen…</div> : <div className="profile-list">
          {definitions.map((item) => <button type="button" key={item.key} className={`profile-list-item ${selectedKey === item.key ? "profile-list-active" : ""}`} onClick={() => selectProfile(item.key)}>
            <strong>{item.name}</strong><span>{[item.manufacturer, item.model].filter(Boolean).join(" ") || item.key}</span><code>{item.key}</code>
          </button>)}
          {!definitions.length && <div className="table-empty">Noch keine Geräteprofile vorhanden.</div>}
        </div>}
      </div>
      <div className="panel editor-panel profile-editor-panel">
        <div className="panel-heading"><div><h2>JSON-Konfiguration</h2><p>Änderungen werden erst nach dem Speichern in der Datenbank übernommen.</p></div><span className="json-pill">JSON</span></div>
        <textarea className="json-editor profile-json-editor" spellCheck="false" aria-label="Geräteprofil JSON" value={text} onChange={(event) => setText(event.target.value)} />
        <div className="editor-footer"><div className="muted-hint">Messpunkte ohne ID werden beim Zuordnen an ein Gerät aus dem Profil übernommen.</div>
          <div className="form-actions editor-actions">
            <button type="button" className="button button-secondary danger-button" onClick={remove} disabled={busy || !selectedKey}>Profil löschen</button>
            <button type="button" className="button button-primary" onClick={save} disabled={busy || !text}><RefreshCw size={16} className={busy ? "animate-spin" : ""} />{busy ? "Speichern…" : "Profil speichern"}</button>
          </div></div>
        <Notice text={notice} kind={noticeKind} />
      </div>
    </div>
    <div className="info-card"><RefreshCw size={19} /><div><strong>Vor Inbetriebnahme prüfen</strong><p>Registeradresse, Funktion, Datentyp, Byte- und Wortreihenfolge müssen zum konkreten Gerät und dessen Firmware passen. Das Eastron-Profil ist eine Beispielkonfiguration.</p></div></div>
  </>;
}
