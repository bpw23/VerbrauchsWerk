import { useCallback, useEffect, useState } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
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

const heatingTypeOptions = [
  "Wärmepumpe",
  "Erdgas",
  "Heizöl",
  "Pellets",
  "Fernwärme",
  "Holz / Scheitholz",
  "Flüssiggas",
  "Nachtspeicher / Strom",
  "Solarthermie",
  "Sonstige",
];

const unitTypeOptions = [
  "Wohnung",
  "Laden",
  "Lager",
  "Büro",
  "Gewerbe",
  "Sonstige",
];

const emptyBuilding = {
  name: "",
  location: "",
  postal_code: "",
  street: "",
  comment: "",
};

const emptyRentalObject = {
  name: "",
  unit_type: "",
  building_id: "",
  location: "",
  street: "",
  heated_area_sqm: "",
  heating_type: "",
  level: "",
  floor: "",
  renter_id: "",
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

export function Modal({ title, description, onClose, children, wide = false, fullscreen = false, actions = null, details = null }) {
  useEffect(() => {
    function closeOnEscape(event) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return <div className={`modal-backdrop ${fullscreen ? "modal-backdrop-fullscreen" : ""}`} onMouseDown={(event) => {
    if (event.target === event.currentTarget) onClose();
  }}>
    <div className={`modal-card ${wide ? "modal-card-wide" : ""} ${fullscreen ? "modal-card-fullscreen" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
      <div className="panel-heading modal-heading"><div className="modal-heading-content">
        <div className="modal-title-row"><h2>{title}</h2>{actions}{details && <div className="modal-header-details">{details}</div>}</div>
        {description && <p>{description}</p>}</div>
        <button type="button" className="icon-button" aria-label="Dialog schließen" onClick={onClose}><X size={23} /></button></div>
      {children}
    </div>
  </div>;
}

export function RenterManagement({ onError }) {
  const [items, setItems] = useState([]);
  const [form, setForm] = useState({ ...emptyRenter });
  const [editingId, setEditingId] = useState(null);
  const [formOpen, setFormOpen] = useState(false);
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
    setFormOpen(false);
  }

  function openCreate() {
    setEditingId(null);
    setForm({ ...emptyRenter });
    setNotice("");
    setFormOpen(true);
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
    setFormOpen(true);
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

  const activeRenters = items.filter((item) => !item.is_former);
  const formerRenters = items.filter((item) => item.is_former);

  function renderRenter(item) {
    return <div className="management-row" key={item.id}>
      <div><strong>{item.first_name} {item.last_name}</strong><span>{item.username || "Kein primärer Lesezugang"} · {item.city || "Ort nicht angegeben"}</span>
        <span>Einzug: {item.move_in_date || "nicht gesetzt"} · {item.is_former ? `Auszug: ${item.move_out_date}` : "aktiver Mieter"}</span></div>
      <div className="row-actions"><button type="button" className="icon-button" aria-label="Bearbeiten" title="Bearbeiten" onClick={() => edit(item)}><Pencil size={21} /></button>
        <button type="button" className="icon-button danger-button" aria-label="Löschen" title="Löschen" onClick={() => remove(item)}><Trash2 size={21} /></button></div>
    </div>;
  }

  return <>
    <PageHeading eyebrow="MIETER VERWALTEN" title="Mieter"
      description="Personendaten und zugehörige Lesezugänge werden in der Datenbank gespeichert." />
    <div className="management-layout single-column">
      {formOpen && <Modal title={editingId ? "Mieter bearbeiten" : "Neuen Mieter anlegen"} description={editingId ? "Passwort nur ausfüllen, wenn es geändert werden soll." : "Der Benutzername ist zugleich der Lesezugang."} onClose={reset} wide>
      <form className="panel management-form" onSubmit={submit}>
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
      </form></Modal>}
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Mieter</h2><p>Mieter und ihre Lesezugänge werden verwaltet.</p></div><div className="heading-actions"><span className="count-pill">{items.length}</span><button type="button" className="button button-primary" onClick={openCreate}><Plus size={21} /> Neuer Mieter</button></div></div>
        {loading ? <div className="table-empty">Mieter werden geladen…</div> : !items.length ? <div className="table-empty">Noch keine Mieter angelegt.</div> : <>
          <section className="renter-group">
            <div className="renter-group-heading"><h3>Aktive Mieter</h3><span className="count-pill">{activeRenters.length}</span></div>
            <div className="management-list">{activeRenters.map(renderRenter)}{!activeRenters.length && <div className="table-empty">Keine aktiven Mieter.</div>}</div>
          </section>
          <section className="renter-group">
            <div className="renter-group-heading"><h3>Ausgezogene Mieter</h3><span className="count-pill">{formerRenters.length}</span></div>
            <div className="management-list">{formerRenters.map(renderRenter)}{!formerRenters.length && <div className="table-empty">Keine ausgezogenen Mieter.</div>}</div>
          </section>
        </>}
        {!formOpen && <Notice text={notice} kind={noticeKind} />}
      </div>
    </div>
  </>;
}

export function RentalObjectManagement({ onError }) {
  const [view, setView] = useState("units");
  const [items, setItems] = useState([]);
  const [buildings, setBuildings] = useState([]);
  const [renters, setRenters] = useState([]);
  const [meters, setMeters] = useState([]);
  const [form, setForm] = useState({ ...emptyRentalObject });
  const [buildingForm, setBuildingForm] = useState({ ...emptyBuilding });
  const [editingId, setEditingId] = useState(null);
  const [editingBuildingId, setEditingBuildingId] = useState(null);
  const [formOpen, setFormOpen] = useState(false);
  const [buildingFormOpen, setBuildingFormOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const [objects, buildingItems, renterItems, meterItems] = await Promise.all([
        api("/rental-objects"), api("/buildings"), api("/renters"), api("/meters?include_decommissioned=true"),
      ]);
      setItems(objects);
      setBuildings(buildingItems);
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
    setFormOpen(false);
  }

  function openCreate() {
    setEditingId(null);
    setForm({ ...emptyRentalObject });
    setNotice("");
    setFormOpen(true);
  }

  function edit(item) {
    setEditingId(item.id);
    setForm({
      ...item,
      unit_type: item.unit_type || "",
      building_id: item.building_id ? String(item.building_id) : "",
      heated_area_sqm: item.heated_area_sqm ?? "",
      heating_type: item.heating_type || "",
      renter_id: item.renter_id ? String(item.renter_id) : "",
      meter_ids: item.meter_ids || [],
    });
    setNotice("");
    setFormOpen(true);
  }

  function resetBuilding() {
    setEditingBuildingId(null);
    setBuildingForm({ ...emptyBuilding });
    setBuildingFormOpen(false);
  }

  function openCreateBuilding() {
    setEditingBuildingId(null);
    setBuildingForm({ ...emptyBuilding });
    setNotice("");
    setBuildingFormOpen(true);
  }

  function editBuilding(item) {
    setEditingBuildingId(item.id);
    setBuildingForm({
      name: item.name || "",
      location: item.location || "",
      postal_code: item.postal_code || "",
      street: item.street || "",
      comment: item.comment || "",
    });
    setNotice("");
    setBuildingFormOpen(true);
  }

  async function submitBuilding(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const payload = {
      name: buildingForm.name,
      location: buildingForm.location,
      postal_code: buildingForm.postal_code,
      street: buildingForm.street,
      comment: buildingForm.comment,
    };
    try {
      if (editingBuildingId) {
        await api(`/buildings/${editingBuildingId}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await api("/buildings", { method: "POST", body: JSON.stringify(payload) });
      }
      setNoticeKind("success");
      setNotice(editingBuildingId ? "Gebäude wurde aktualisiert." : "Gebäude wurde angelegt.");
      resetBuilding();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeBuilding(item) {
    if (!window.confirm(`Gebäude „${item.name}“ wirklich löschen? Zugeordnete Mieteinheiten bleiben erhalten.`)) return;
    try {
      await api(`/buildings/${item.id}`, { method: "DELETE" });
      setNoticeKind("success");
      setNotice("Gebäude wurde gelöscht.");
      if (editingBuildingId === item.id) resetBuilding();
      await load();
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    }
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    const payload = {
      name: form.name,
      unit_type: form.unit_type || "",
      building_id: form.building_id ? Number(form.building_id) : null,
      location: form.location,
      street: form.street,
      heated_area_sqm: form.heated_area_sqm === "" || form.heated_area_sqm === null ? null : Number(form.heated_area_sqm),
      heating_type: form.heating_type || "",
      level: form.level,
      floor: form.floor,
      renter_id: form.renter_id ? Number(form.renter_id) : null,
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
      description="Gebäude mit Adresse sowie zugeordnete Mieteinheiten (Wohnung, Laden, Lager …).">
      <div className="tab-bar">
        <button type="button" className={view === "units" ? "tab-active" : ""} onClick={() => setView("units")}>Mieteinheiten</button>
        <button type="button" className={view === "buildings" ? "tab-active" : ""} onClick={() => setView("buildings")}>Gebäude</button>
      </div>
    </PageHeading>
    {view === "buildings" ? <div className="management-layout single-column">
      {buildingFormOpen && <Modal title={editingBuildingId ? "Gebäude bearbeiten" : "Neues Gebäude"} description="Adresse und Stammdaten des Gebäudes." onClose={resetBuilding} wide>
        <form className="panel management-form" onSubmit={submitBuilding}>
          <div className="form-grid">
            <label className="field-label form-span-2">Name<input required maxLength={160} placeholder="z. B. Sprickbergweg 23" value={buildingForm.name} onChange={(event) => setBuildingForm((current) => ({ ...current, name: event.target.value }))} /></label>
            <label className="field-label">PLZ<input maxLength={20} value={buildingForm.postal_code} onChange={(event) => setBuildingForm((current) => ({ ...current, postal_code: event.target.value }))} /></label>
            <label className="field-label">Ort<input maxLength={120} value={buildingForm.location} onChange={(event) => setBuildingForm((current) => ({ ...current, location: event.target.value }))} /></label>
            <label className="field-label form-span-2">Straße<input maxLength={255} value={buildingForm.street} onChange={(event) => setBuildingForm((current) => ({ ...current, street: event.target.value }))} /></label>
            <label className="field-label form-span-2">Kommentar<textarea value={buildingForm.comment} onChange={(event) => setBuildingForm((current) => ({ ...current, comment: event.target.value }))} /></label>
          </div>
          <div className="form-actions">
            {editingBuildingId && <button type="button" className="button button-secondary" onClick={resetBuilding}>Abbrechen</button>}
            <button className="button button-primary" disabled={busy}>{busy ? "Wird gespeichert…" : editingBuildingId ? "Änderungen speichern" : "Gebäude anlegen"}</button>
          </div>
          <Notice text={notice} kind={noticeKind} />
        </form>
      </Modal>}
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Gebäude</h2><p>Jedes Gebäude bündelt Adresse und zugehörige Mieteinheiten.</p></div><div className="heading-actions"><span className="count-pill">{buildings.length}</span><button type="button" className="button button-primary" onClick={openCreateBuilding}><Plus size={21} /> Neues Gebäude</button></div></div>
        {loading ? <div className="table-empty">Gebäude werden geladen…</div> : <div className="management-list">
          {buildings.map((item) => <div className="management-row" key={item.id}>
            <div>
              <strong>{item.name}</strong>
              <span>{[ [item.postal_code, item.location].filter(Boolean).join(" "), item.street ].filter(Boolean).join(", ") || "Adresse nicht angegeben"}<span className="meta-separator">·</span>{item.unit_count || 0} {item.unit_count === 1 ? "Mieteinheit" : "Mieteinheiten"}</span>
            </div>
            <div className="row-actions">
              <button type="button" className="icon-button" aria-label="Bearbeiten" title="Bearbeiten" onClick={() => editBuilding(item)}><Pencil size={21} /></button>
              <button type="button" className="icon-button danger-button" aria-label="Löschen" title="Löschen" onClick={() => removeBuilding(item)}><Trash2 size={21} /></button>
            </div>
          </div>)}
          {!buildings.length && <div className="table-empty">Noch keine Gebäude angelegt.</div>}
        </div>}
        {!buildingFormOpen && <Notice text={notice} kind={noticeKind} />}
      </div>
    </div> : <div className="management-layout single-column">
      {formOpen && <Modal title={editingId ? "Mieteinheit bearbeiten" : "Neue Mieteinheit"} description="Optional kann ein Gebäude und ein Mieter zugeordnet werden." onClose={reset} wide>
      <form className="panel management-form" onSubmit={submit}>
        <div className="form-grid">
          <label className="field-label">Name<input required maxLength={160} value={form.name} onChange={(event) => update("name", event.target.value)} /></label>
          <label className="field-label">Art der Mieteinheit<select value={form.unit_type} onChange={(event) => update("unit_type", event.target.value)}>
            <option value="">Keine Angabe</option>
            {unitTypeOptions.map((option) => <option value={option} key={option}>{option}</option>)}
          </select></label>
          <label className="field-label form-span-2">Gebäude<select value={form.building_id} onChange={(event) => update("building_id", event.target.value)}>
            <option value="">Kein Gebäude zugeordnet</option>
            {buildings.map((building) => <option value={building.id} key={building.id}>{building.name}{building.street ? ` (${building.street})` : ""}</option>)}
          </select></label>
          <label className="field-label">Ort (optional)<input maxLength={120} value={form.location} onChange={(event) => update("location", event.target.value)} /></label>
          <label className="field-label">Straße (optional)<input maxLength={255} value={form.street} onChange={(event) => update("street", event.target.value)} /></label>
          <label className="field-label">Beheizte Fläche (m²)<input type="number" min="0.01" max="100000" step="0.01" placeholder="z. B. 85,5" value={form.heated_area_sqm} onChange={(event) => update("heated_area_sqm", event.target.value)} /></label>
          <label className="field-label">Heizart (optional)<select value={form.heating_type} onChange={(event) => update("heating_type", event.target.value)}>
            <option value="">Keine Angabe</option>
            {heatingTypeOptions.map((option) => <option value={option} key={option}>{option}</option>)}
          </select></label>
          <label className="field-label">Flur<input maxLength={80} value={form.level} onChange={(event) => update("level", event.target.value)} /></label>
          <label className="field-label">Etage<input maxLength={80} value={form.floor} onChange={(event) => update("floor", event.target.value)} /></label>
          <label className="field-label">Mieter<select value={form.renter_id} onChange={(event) => update("renter_id", event.target.value)}>
            <option value="">Keine Mieterzuordnung</option>
            {renters.map((renter) => <option value={renter.id} key={renter.id}>{renter.first_name} {renter.last_name} ({renter.username}){renter.is_former ? " · älterer Mieter" : ""}</option>)}
          </select></label>
          <label className="field-label form-span-2">Zähler zuordnen<select multiple value={form.meter_ids.map(String)} onChange={(event) => update("meter_ids", Array.from(event.target.selectedOptions, (option) => Number(option.value)))}>
            {meters.map((meter) => <option value={meter.id} key={meter.id}>{meter.name} · Nr. {meter.meter_number || "—"} · {meter.host}</option>)}
          </select><span className="field-help">Mehrfachauswahl mit Strg/Cmd. Nicht ausgewählte Zähler werden aus dieser Mieteinheit entfernt.</span></label>
        </div>
        <div className="form-actions">
          {editingId && <button type="button" className="button button-secondary" onClick={reset}>Abbrechen</button>}
          <button className="button button-primary" disabled={busy}>{busy ? "Wird gespeichert…" : editingId ? "Änderungen speichern" : "Mieteinheit anlegen"}</button>
        </div>
        <Notice text={notice} kind={noticeKind} />
      </form></Modal>}
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>Vorhandene Mieteinheiten</h2><p>Gebäude, Mieter und Zähler werden direkt der Einheit zugeordnet.</p></div><div className="heading-actions"><span className="count-pill">{items.length}</span><button type="button" className="button button-primary" onClick={openCreate}><Plus size={21} /> Neue Mieteinheit</button></div></div>
        {loading ? <div className="table-empty">Mieteinheiten werden geladen…</div> : <div className="management-list">
          {items.map((item) => {
            const addressLabel = item.building_address || [item.location, item.street].filter(Boolean).join(", ") || "Adresse nicht angegeben";
            return <div className="management-row" key={item.id}>
              <div><strong>{item.name}{item.unit_type ? ` (${item.unit_type})` : ""}</strong><span>{item.building_name ? <>{item.building_name}<span className="meta-separator">·</span></> : null}{item.renter || "Kein Mieter zugeordnet"}<span className="meta-separator">·</span>{addressLabel}{item.heated_area_sqm ? <><span className="meta-separator">·</span>{Number(item.heated_area_sqm).toLocaleString("de-DE", { maximumFractionDigits: 2 })} m²</> : null}{item.heating_type ? <><span className="meta-separator">·</span>{item.heating_type}</> : null}</span>
                <span><b>Flur:</b> {item.level || "—"}<span className="meta-separator">·</span><b>Etage:</b> {item.floor || "—"}</span>
                <span><b>Zähler:</b> {item.meter_ids?.map((id) => {
                  const meter = meters.find((entry) => entry.id === id);
                  return meter ? `${meter.name} · Nr. ${meter.meter_number || "—"} · ${meter.kind}` : null;
                }).filter(Boolean).join("; ") || "—"}</span></div>
              <div className="row-actions"><button type="button" className="icon-button" aria-label="Bearbeiten" title="Bearbeiten" onClick={() => edit(item)}><Pencil size={21} /></button>
                <button type="button" className="icon-button danger-button" aria-label="Löschen" title="Löschen" onClick={() => remove(item)}><Trash2 size={21} /></button></div>
            </div>;
          })}
          {!items.length && <div className="table-empty">Noch keine Mieteinheiten angelegt.</div>}
        </div>}
        {!formOpen && <Notice text={notice} kind={noticeKind} />}
      </div>
    </div>}
  </>;
}
