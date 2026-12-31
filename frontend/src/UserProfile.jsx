import { useCallback, useEffect, useState } from "react";
import { Building2, Gauge, KeyRound, UserRound } from "lucide-react";
import { api } from "./api.js";
import { Notice, PageHeading } from "./Management.jsx";

function accessDate(value) {
  if (!value) return "Nicht verfügbar";
  return new Intl.DateTimeFormat("de-DE", { dateStyle: "long" }).format(new Date(value));
}

export function UserProfile({ user }) {
  const [account, setAccount] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [passwordConfirmation, setPasswordConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      setAccount(await api("/account"));
      setLoadError("");
    } catch (reason) {
      setLoadError(reason.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function changePassword(event) {
    event.preventDefault();
    setNotice("");
    if (newPassword !== passwordConfirmation) {
      setNoticeKind("error");
      setNotice("Die neuen Passwörter stimmen nicht überein.");
      return;
    }
    setBusy(true);
    try {
      await api("/auth/password", {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setPasswordConfirmation("");
      setNoticeKind("success");
      setNotice("Ihr Passwort wurde geändert.");
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  const currentUser = account?.user || user;
  const objects = account?.rental_objects || [];
  const meters = account?.meters || [];

  return <>
    <PageHeading eyebrow="BENUTZERKONTO" title="Mein Konto"
      description="Zugang, Passwort und Ihre zugeordneten Mietobjekte und Zähler." />
    <div className="account-grid">
      <section className="panel account-details">
        <div className="panel-heading"><div><h2>Kontoinformationen</h2><p>Ihr persönlicher Zugang zu VerbrauchsWerk.</p></div><UserRound size={21} /></div>
        {loading ? <p className="table-empty">Konto wird geladen…</p> : loadError ? <Notice text={loadError} kind="error" /> : <dl className="account-details-list">
          <div><dt>Benutzername</dt><dd>{currentUser.username}</dd></div>
          <div><dt>Rolle</dt><dd>{currentUser.role === "admin" ? "Administrator" : "Mieter"}</dd></div>
          <div><dt>Zugriff seit</dt><dd>{accessDate(currentUser.created_at)}</dd></div>
        </dl>}
      </section>
      <form className="panel account-password" onSubmit={changePassword}>
        <div className="panel-heading"><div><h2>Passwort ändern</h2><p>Das neue Passwort muss mindestens 12 Zeichen haben.</p></div><KeyRound size={21} /></div>
        <div className="form-grid">
          <label className="field-label form-span-2">Aktuelles Passwort<input required type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} /></label>
          <label className="field-label">Neues Passwort<input required minLength={12} type="password" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
          <label className="field-label">Neues Passwort wiederholen<input required minLength={12} type="password" autoComplete="new-password" value={passwordConfirmation} onChange={(event) => setPasswordConfirmation(event.target.value)} /></label>
        </div>
        <Notice text={notice} kind={noticeKind} />
        <div className="form-actions"><button className="button button-primary" disabled={busy}><KeyRound size={18} />{busy ? "Wird geändert…" : "Passwort ändern"}</button></div>
      </form>
    </div>
    <div className="account-lists">
      <section className="panel">
        <div className="panel-heading"><div><h2><Building2 size={20} /> Meine Mietobjekte</h2><p>Nur Ihre zugeordneten Objekte, ohne Messwerte.</p></div><span className="count-pill">{objects.length}</span></div>
        {loading ? <p className="table-empty">Mietobjekte werden geladen…</p> : <div className="account-list">
          {objects.map((item) => <div className="account-list-row" key={item.id}><strong>{item.name}</strong><span>{item.building_name ? `${item.building_name} · ` : ""}{item.building_address || "Keine Adresse hinterlegt"}</span></div>)}
          {!objects.length && <p className="table-empty">Ihrem Konto sind keine Mietobjekte zugeordnet.</p>}
        </div>}
      </section>
      <section className="panel">
        <div className="panel-heading"><div><h2><Gauge size={20} /> Meine Zähler</h2><p>Übersicht ohne Messwerte und Messpunktkonfiguration.</p></div><span className="count-pill">{meters.length}</span></div>
        {loading ? <p className="table-empty">Zähler werden geladen…</p> : <div className="account-list">
          {meters.map((item) => <div className="account-list-row" key={item.id}><strong>{item.name} <code>{item.meter_number}</code></strong><span>{item.rental_object || "Nicht zugeordnet"}{item.site ? ` · ${item.site}` : ""}{item.is_decommissioned ? " · Ausgebaut" : ""}</span></div>)}
          {!meters.length && <p className="table-empty">Ihrem Konto sind keine Zähler zugeordnet.</p>}
        </div>}
      </section>
    </div>
  </>;
}
