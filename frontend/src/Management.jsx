import { useCallback, useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "./api.js";

function todayInputValue() {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

const emptyRenter = {
  first_name: "",
  last_name: "",
  street: "",
  postal_code: "",
  city: "",
  email: "",
  phone: "",
  move_in_date: todayInputValue(),
  move_out_date: "",
  user_id: null,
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
  meter_ids: [],
};

export function Notice({ text, kind }) {
  if (!text) return null;
  return <p className={`notice ${kind === "success" ? "notice-success" : "notice-error"} mt-4`}>{text}</p>;
}

export function PageHeading({ eyebrow, title, description, children }) {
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
    setForm({
      ...item,
      username: item.username || "",
      password: "",
      move_in_date: item.move_in_date || "",
      move_out_date: item.move_out_date || "",
    });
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
      move_in_date: form.move_in_date || null,
      move_out_date: form.move_out_date || null,
    };
    if (form.username) payload.username = form.username;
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
    const confirmation = item.is_former
      ? `${item.first_name} ${item.last_name} ist ein älterer Mieter. Dessen Daten und Messwerte werden endgültig gelöscht. Wirklich löschen?`
      : `${item.first_name} ${item.last_name} wirklich löschen? Zugehörige Daten werden dabei ebenfalls entfernt.`;
    if (!window.confirm(confirmation)) return;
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
      description="Personendaten und zugehörige Lesezugänge werden in der Datenbank gespeichert." />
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
          <label className="field-label">Einzugsdatum<input required type="date" value={form.move_in_date || ""} onChange={(event) => update("move_in_date", event.target.value)} /></label>
          <label className="field-label">Auszugsdatum<input type="date" value={form.move_out_date || ""} onChange={(event) => update("move_out_date", event.target.value)} /><span className="field-help">Leer lassen, solange der Mieter wohnt. Das Speichern löscht keine Daten.</span></label>
          <label className="field-label">Benutzername<input required={!editingId || Boolean(form.user_id)} minLength={3} maxLength={64} pattern="[a-zA-Z0-9_.@-]+" autoComplete="username" value={form.username} onChange={(event) => update("username", event.target.value)} />{editingId && !form.user_id && <span className="field-help">Ohne primären Zugang; weitere Benutzer werden unter „Benutzer“ verwaltet.</span>}</label>
          <label className="field-label">Passwort<input required={!editingId || (Boolean(form.username) && !form.user_id)} type="password" minLength={12} maxLength={1024} autoComplete="new-password" value={form.password} onChange={(event) => update("password", event.target.value)} /><span className="field-help">Mindestens 12 Zeichen{editingId ? "; leer lassen für unverändert" : ""}</span></label>
        </div>
        <div className="form-actions">
          {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
          <button className="button button-primary" disabled={busy}>{busy ? "Wird gespeichert…" : editingId ? "Änderungen speichern" : "Mieter anlegen"}</button>
        </div>
        <Notice text={notice} kind={noticeKind} />
      </form>
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Mieter</h2><p>Mieter und ihre Lesezugänge werden verwaltet.</p></div><span className="count-pill">{items.length}</span></div>
        {loading ? <div className="table-empty">Mieter werden geladen…</div> : <div className="management-list">
          {items.map((item) => <div className="management-row" key={item.id}>
            <div><strong>{item.first_name} {item.last_name}</strong><span>{item.username || "Kein primärer Lesezugang"} · {item.city || "Ort nicht angegeben"}</span>
              <span>Einzug: {item.move_in_date || "nicht gesetzt"} · {item.is_former ? `Auszug: ${item.move_out_date}` : "aktiver Mieter"}</span></div>
            <div className="row-actions"><button type="button" className="icon-button" aria-label="Bearbeiten" title="Bearbeiten" onClick={() => edit(item)}><Pencil size={16} /></button>
              <button type="button" className="icon-button danger-button" aria-label="Löschen" title="Löschen" onClick={() => remove(item)}><Trash2 size={16} /></button></div>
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
  const [meters, setMeters] = useState([]);
  const [form, setForm] = useState({ ...emptyRentalObject });
  const [editingId, setEditingId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const [objects, renterItems, meterItems] = await Promise.all([
        api("/rental-objects"), api("/renters"), api("/meters"),
      ]);
      setItems(objects);
      setRenters(renterItems);
      setMeters(meterItems);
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
    setForm({ ...item, renter_id: String(item.renter_id), meter_ids: item.meter_ids || [] });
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
      meter_ids: form.meter_ids.map(Number),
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
    if (!window.confirm(`Mietobjekt „${item.name}“ wirklich löschen? Zähler und Messwerte bleiben als nicht zugeordnet erhalten.`)) return;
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
          <label className="field-label">Mieter<select required value={form.renter_id} onChange={(event) => update("renter_id", event.target.value)}>
            <option value="">Mieter auswählen</option>
            {renters.map((renter) => <option value={renter.id} key={renter.id}>{renter.first_name} {renter.last_name} ({renter.username}){renter.is_former ? " · älterer Mieter" : ""}</option>)}
          </select></label>
          <label className="field-label">Intervall in Minuten<input required type="number" min={1} max={10080} value={form.interval_minutes} onChange={(event) => update("interval_minutes", event.target.value)} /></label>
          <label className="field-label form-span-2">Zähler zuordnen<select multiple value={form.meter_ids.map(String)} onChange={(event) => update("meter_ids", Array.from(event.target.selectedOptions, (option) => Number(option.value)))}>
            {meters.map((meter) => <option value={meter.id} key={meter.id}>{meter.name} · Nr. {meter.meter_number || "—"} · {meter.host}</option>)}
          </select><span className="field-help">Mehrfachauswahl mit Strg/Cmd. Nicht ausgewählte Zähler werden aus diesem Objekt entfernt.</span></label>
        </div>
        <div className="form-actions">
          {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
          <button className="button button-primary" disabled={busy || !renters.length}>{busy ? "Wird gespeichert…" : editingId ? "Änderungen speichern" : "Mietobjekt anlegen"}</button>
        </div>
        {!renters.length && <p className="field-help mt-4">Legen Sie zuerst unter „Mieter“ einen Mieter mit Lesezugang an.</p>}
        <Notice text={notice} kind={noticeKind} />
      </form>
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Mietobjekte</h2><p>Mieter und Zähler werden direkt dem Objekt zugeordnet.</p></div><span className="count-pill">{items.length}</span></div>
        {loading ? <div className="table-empty">Mietobjekte werden geladen…</div> : <div className="management-list">
          {items.map((item) => <div className="management-row" key={item.id}>
            <div><strong>{item.name}</strong><span>{item.renter} · {[item.location, item.street].filter(Boolean).join(", ") || "Adresse nicht angegeben"}</span>
              <span>Flur: {item.level || "—"} · Etage: {item.floor || "—"}</span>
              <span>Zähler: {item.meter_ids?.map((id) => {
                const meter = meters.find((entry) => entry.id === id);
                return meter ? `${meter.name} · Nr. ${meter.meter_number || "—"} · ${meter.kind}` : null;
              }).filter(Boolean).join("; ") || "—"}</span></div>
            <div className="row-actions"><button type="button" className="icon-button" aria-label="Bearbeiten" title="Bearbeiten" onClick={() => edit(item)}><Pencil size={16} /></button>
              <button type="button" className="icon-button danger-button" aria-label="Löschen" title="Löschen" onClick={() => remove(item)}><Trash2 size={16} /></button></div>
          </div>)}
          {!items.length && <div className="table-empty">Noch keine Mietobjekte angelegt.</div>}
        </div>}
      </div>
    </div>
  </>;
}
