import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Download, ExternalLink, FileText, Info, KeyRound, Mail, Plus, RefreshCw, Send, Settings2, Trash2 } from "lucide-react";
import { api, dateTime, downloadApiFile } from "./api.js";
import { Modal, Notice, PageHeading } from "./Management.jsx";
import { HeatingSettings } from "./HeatingSettings.jsx";

const emptySettings = {
  issuer_name: "",
  issuer_street: "",
  issuer_postal_code: "",
  issuer_city: "",
  issuer_email: "",
  issuer_phone: "",
  admin_email: "",
  auto_monthly_invoices: false,
  auto_yearly_invoices: false,
  invoice_text_blocks: [],
  smtp_host: "",
  smtp_port: 25,
  smtp_username: "",
  smtp_use_tls: false,
  smtp_use_ssl: false,
  smtp_from: "",
  email_greeting: "Mit freundlichen Grüßen",
  email_name: "VerbrauchsWerk",
};

const databaseLabels = {
  users: "Benutzer",
  renters: "Mieter",
  buildings: "Gebäude",
  rental_objects: "Mietobjekte",
  meters: "Zähler",
  readings: "Messwerte",
  invoices: "Abrechnungen",
};

const settingsSections = [
  { id: "invoices", label: "Abrechnungen" },
  { id: "heating", label: "Heizberechnungen" },
  { id: "mail", label: "E-Mail & SMTP" },
  { id: "login", label: "Login" },
  { id: "database", label: "Datenbank" },
  { id: "logging", label: "Logging" },
  { id: "update", label: "Softwareupdate" },
  { id: "danger", label: "Datenbank löschen" },
];

function formatBytes(value) {
  return `${(Number(value || 0) / 1024 / 1024).toLocaleString("de-DE", { maximumFractionDigits: 2 })} MB`;
}

export function SettingsManagement({ onError, onReset }) {
  const [settings, setSettings] = useState({ ...emptySettings });
  const [activeSection, setActiveSection] = useState("invoices");
  const [selectedTextBlockIndex, setSelectedTextBlockIndex] = useState(-1);
  const [database, setDatabase] = useState({ counts: {}, size_bytes: 0, last_download: null });
  const [loggingSettings, setLoggingSettings] = useState({ exclude_modbus_no_response: true });
  const [loginSettings, setLoginSettings] = useState({ token_expire_minutes: 720 });
  const [updateInfo, setUpdateInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [downloadBusy, setDownloadBusy] = useState(false);
  const [updateBusy, setUpdateBusy] = useState(false);
  const [updateConfirmOpen, setUpdateConfirmOpen] = useState(false);
  const [updateConfirmed, setUpdateConfirmed] = useState(false);
  const [releaseNotesRead, setReleaseNotesRead] = useState(false);
  const [updateCreateBackups, setUpdateCreateBackups] = useState(true);
  const [updatePackages, setUpdatePackages] = useState(false);
  const [updateJob, setUpdateJob] = useState(null);
  const [updateModalOpen, setUpdateModalOpen] = useState(false);
  const [updateError, setUpdateError] = useState("");
  const [emailTestBusy, setEmailTestBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");
  const [databaseNotice, setDatabaseNotice] = useState("");
  const [databaseNoticeKind, setDatabaseNoticeKind] = useState("error");
  const [loggingBusy, setLoggingBusy] = useState(false);
  const [loggingNotice, setLoggingNotice] = useState("");
  const [loggingNoticeKind, setLoggingNoticeKind] = useState("error");
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginNotice, setLoginNotice] = useState("");
  const [loginNoticeKind, setLoginNoticeKind] = useState("error");
  const [emailNotice, setEmailNotice] = useState("");
  const [emailNoticeKind, setEmailNoticeKind] = useState("error");
  const [smtpHelpOpen, setSmtpHelpOpen] = useState(false);
  const [resetBusy, setResetBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [settingsResult, databaseResult, updateResult, loggingResult, loginResult] = await Promise.all([
        api("/invoice-settings"), api("/settings/database"), api("/settings/update"), api("/settings/logging"), api("/settings/login"),
      ]);
      const nextSettings = { ...emptySettings, ...settingsResult };
      setSettings(nextSettings);
      setSelectedTextBlockIndex(nextSettings.invoice_text_blocks?.length ? 0 : -1);
      setDatabase(databaseResult);
      setUpdateInfo(updateResult);
      setLoggingSettings({ exclude_modbus_no_response: true, ...loggingResult });
      setLoginSettings({ token_expire_minutes: 720, ...loginResult });
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [onError]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!updateJob?.id || updateJob.status !== "running") return;
    const interval = window.setInterval(() => {
      api(`/settings/update/jobs/${updateJob.id}`).then((result) => {
        setUpdateJob(result);
        if (result.status !== "running") {
          api("/settings/update?force=true").then(setUpdateInfo).catch(() => {});
        }
      }).catch(() => {
        setUpdateError("Die Statusabfrage wurde unterbrochen. Der Backend-Neustart kann einige Minuten dauern. Die Seite wird im Hintergrund geprüft und nach dem Neustart automatisch neu geladen.");
        setUpdateJob((current) => current ? {
          ...current,
          status: "restarting",
          current_step: "Backend-Neustart läuft",
          progress: 95,
        } : current);
      });
    }, 1000);
    return () => window.clearInterval(interval);
  }, [updateJob?.id, updateJob?.status]);

  useEffect(() => {
    if (updateJob?.status !== "restarting") return;
    let active = true;
    let timeoutId;
    const checkBackend = async () => {
      try {
        await api("/health");
        await api("/settings/update?force=true").catch(() => {});
        if (active) window.location.reload();
      } catch {
        if (active) timeoutId = window.setTimeout(checkBackend, 3000);
      }
    };
    timeoutId = window.setTimeout(checkBackend, 2000);
    return () => {
      active = false;
      window.clearTimeout(timeoutId);
    };
  }, [updateJob?.status]);

  function update(field, value) {
    setSettings((current) => ({ ...current, [field]: value }));
  }

  function updateTextBlock(index, field, value) {
    setSettings((current) => ({
      ...current,
      invoice_text_blocks: (current.invoice_text_blocks || []).map((block, blockIndex) =>
        blockIndex === index ? { ...block, [field]: value } : block),
    }));
  }

  function addTextBlock() {
    const newIndex = (settings.invoice_text_blocks || []).length;
    setSettings((current) => ({
      ...current,
      invoice_text_blocks: [
        ...(current.invoice_text_blocks || []),
        { name: "", text: "", position: "header" },
      ],
    }));
    setSelectedTextBlockIndex(newIndex);
  }

  function removeTextBlock(index) {
    const remaining = (settings.invoice_text_blocks || []).filter((_block, blockIndex) => blockIndex !== index);
    setSettings((current) => ({ ...current, invoice_text_blocks: remaining }));
    setSelectedTextBlockIndex((current) => {
      if (!remaining.length) return -1;
      if (current < 0) return 0;
      if (current === index) return Math.min(index, remaining.length - 1);
      return current > index ? current - 1 : current;
    });
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    try {
      const saved = await api("/invoice-settings", { method: "PUT", body: JSON.stringify(settings) });
      const nextSettings = { ...emptySettings, ...saved };
      setSettings(nextSettings);
      setSelectedTextBlockIndex((current) => {
        const count = nextSettings.invoice_text_blocks?.length || 0;
        return count ? Math.min(Math.max(current, 0), count - 1) : -1;
      });
      setNoticeKind("success");
      setNotice("Die Einstellungen wurden gespeichert.");
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function saveLoginSettings(event) {
    event.preventDefault();
    setLoginBusy(true);
    setLoginNotice("");
    try {
      const saved = await api("/settings/login", {
        method: "PUT",
        body: JSON.stringify({ token_expire_minutes: Number(loginSettings.token_expire_minutes) }),
      });
      setLoginSettings({ token_expire_minutes: 720, ...saved });
      setLoginNoticeKind("success");
      setLoginNotice("Die Login-Einstellungen wurden gespeichert. Neue Anmeldungen nutzen die aktualisierte Gültigkeit.");
    } catch (reason) {
      setLoginNoticeKind("error");
      setLoginNotice(reason.message);
    } finally {
      setLoginBusy(false);
    }
  }

  async function saveLoggingSettings(event) {
    event.preventDefault();
    setLoggingBusy(true);
    setLoggingNotice("");
    try {
      const saved = await api("/settings/logging", { method: "PUT", body: JSON.stringify(loggingSettings) });
      setLoggingSettings({ exclude_modbus_no_response: true, ...saved });
      setLoggingNoticeKind("success");
      setLoggingNotice("Die Logging-Einstellungen wurden gespeichert.");
    } catch (reason) {
      setLoggingNoticeKind("error");
      setLoggingNotice(reason.message);
    } finally {
      setLoggingBusy(false);
    }
  }

  async function testEmail() {
    setEmailTestBusy(true);
    setEmailNotice("");
    try {
      const result = await api("/settings/email-test", {
        method: "POST",
        body: JSON.stringify(settings),
      });
      setEmailNoticeKind("success");
      setEmailNotice(`Test-E-Mail an ${result.recipient} gesendet.`);
    } catch (reason) {
      setEmailNoticeKind("error");
      setEmailNotice(reason.message);
    } finally {
      setEmailTestBusy(false);
    }
  }

  async function downloadDatabase() {
    setDownloadBusy(true);
    setDatabaseNotice("");
    try {
      await downloadApiFile("/settings/database/download");
      setDatabase(await api("/settings/database"));
      setDatabaseNoticeKind("success");
      setDatabaseNotice("Der Datenbank-Download wurde gestartet und der Zeitpunkt gespeichert.");
    } catch (reason) {
      setDatabaseNoticeKind("error");
      setDatabaseNotice(reason.message);
    } finally {
      setDownloadBusy(false);
    }
  }

  async function checkUpdate() {
    setUpdateBusy(true);
    try {
      setUpdateInfo(await api("/settings/update?force=true"));
    } catch (reason) {
      setUpdateInfo({ error: reason.message });
    } finally {
      setUpdateBusy(false);
    }
  }

  function openUpdateConfirmation() {
    setUpdateConfirmed(false);
    setReleaseNotesRead(false);
    setUpdateCreateBackups(true);
    setUpdatePackages(false);
    setUpdateConfirmOpen(true);
  }

  async function startUpdate() {
    if (!updateConfirmed || !releaseNotesRead) return;
    setUpdateConfirmOpen(false);
    setUpdateModalOpen(true);
    setUpdateJob(null);
    setUpdateError("");
    try {
      const job = await api("/settings/update/run", {
        method: "POST",
        body: JSON.stringify({
          confirm_update: true,
          confirm_release_notes: true,
          create_backups: updateCreateBackups,
          update_packages: updatePackages,
        }),
      });
      setUpdateJob(job);
    } catch (reason) {
      setUpdateError(reason.message);
    }
  }

  async function downloadUpdateLog() {
    if (!updateJob?.id) return;
    try {
      await downloadApiFile(`/settings/update/jobs/${updateJob.id}/log`);
    } catch (reason) {
      setUpdateError(reason.message);
    }
  }

  async function resetDatabase() {
    const firstConfirmation = window.confirm(
      "Wirklich die gesamte Datenbank löschen? Alle Mieter, Zähler, Messwerte, Benutzer und Abrechnungen werden gelöscht.",
    );
    if (!firstConfirmation) return;
    const secondConfirmation = window.confirm(
      "Letzte Sicherheitsabfrage: Vor dem Löschen wird eine Sicherungskopie mit Datum erstellt. Danach muss ein neuer Administrator angelegt werden, bevor die App wieder verwendet werden kann. Fortfahren?",
    );
    if (!secondConfirmation) return;

    setResetBusy(true);
    setNotice("");
    try {
      const result = await api("/settings/reset", {
        method: "POST",
        body: JSON.stringify({ confirm_delete: true, confirm_backup: true }),
      });
      onReset(`Die Datenbank wurde vollständig zurückgesetzt. Sicherungskopie mit Datum: ${result.backup_path}. Bitte lege jetzt den neuen Administrator an.`);
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setResetBusy(false);
    }
  }

  const textBlocks = settings.invoice_text_blocks || [];
  const selectedTextBlock = textBlocks[selectedTextBlockIndex];
  const showFormSection = ["invoices", "mail"].includes(activeSection);
  const updateProgress = Math.min(100, Math.max(0, Number(updateJob?.progress) || 0));
  const updateCurrentStep = updateJob?.current_step || "Update wird gestartet";

  return <div className="settings-page">
    <PageHeading eyebrow="VERWALTUNG" title="Einstellungen"
      description="Zentrale Angaben für die VerbrauchsWerk-Verwaltung.">
      <div className="settings-section-picker">
        <select aria-label="Einstellungsbereich" value={activeSection} onChange={(event) => setActiveSection(event.target.value)}>
          {settingsSections.map((section) => <option value={section.id} key={section.id}>{section.label}</option>)}
        </select>
      </div>
    </PageHeading>
    {updateInfo?.available && <div className="notice notice-success update-notice">
      Softwareupdate verfügbar: Version {updateInfo.latest_version} (aktuell {updateInfo.current_version}). <a href={updateInfo.url} target="_blank" rel="noreferrer">Release öffnen</a>
    </div>}
    {showFormSection && <form className="settings-form" onSubmit={save}>
      {loading ? <div className="panel"><div className="table-empty">Einstellungen werden geladen…</div></div> : <>
        {activeSection === "invoices" && <>
          <section className="panel invoice-settings-card">
            <div className="panel-heading"><div><h2>Absenderadresse</h2>
              <p>Absenderangaben auf allen Abrechnungen.</p></div><Settings2 size={23} /></div>
            <div className="form-grid">
              <label className="field-label">Name<input required maxLength={160} value={settings.issuer_name} onChange={(event) => update("issuer_name", event.target.value)} /></label>
              <label className="field-label">Straße<input maxLength={255} value={settings.issuer_street} onChange={(event) => update("issuer_street", event.target.value)} /></label>
              <label className="field-label">PLZ<input maxLength={20} value={settings.issuer_postal_code} onChange={(event) => update("issuer_postal_code", event.target.value)} /></label>
              <label className="field-label">Ort<input maxLength={120} value={settings.issuer_city} onChange={(event) => update("issuer_city", event.target.value)} /></label>
              <label className="field-label">E-Mail<input type="email" maxLength={255} value={settings.issuer_email} onChange={(event) => update("issuer_email", event.target.value)} /></label>
              <label className="field-label">Telefon<input maxLength={80} value={settings.issuer_phone} onChange={(event) => update("issuer_phone", event.target.value)} /></label>
            </div>
          </section>
          <section className="panel invoice-settings-card">
            <div className="panel-heading"><div><h2>Automatische Erstellung</h2>
              <p>Monatliche und jährliche Abrechnungen für alle Mieter.</p></div><RefreshCw size={23} /></div>
            <div className="form-grid settings-checkbox-grid">
              <label className="checkbox-field settings-checkbox"><input type="checkbox" checked={settings.auto_monthly_invoices} onChange={(event) => update("auto_monthly_invoices", event.target.checked)} /> Monatliche Abrechnungen automatisch erstellen</label>
              <label className="checkbox-field settings-checkbox"><input type="checkbox" checked={settings.auto_yearly_invoices} onChange={(event) => update("auto_yearly_invoices", event.target.checked)} /> Jährliche Abrechnungen automatisch erstellen</label>
            </div>
            <p className="field-help">Monatsabrechnungen werden für den vorherigen Monat, Jahresabrechnungen für das vorige Jahr erzeugt.</p>
          </section>
          <section className="panel invoice-settings-card">
            <div className="panel-heading invoice-text-blocks-heading"><div><h2>Textbausteine</h2>
              <p>Standardtexte für Kopf- und Fußtext im Abrechnungsdialog.</p></div>
              <button type="button" className="button button-secondary" onClick={addTextBlock}><Plus size={18} />Neu anlegen</button>
            </div>
            <label className="field-label settings-text-block-picker">Textbaustein zum Bearbeiten
              <select value={selectedTextBlockIndex < 0 ? "" : selectedTextBlockIndex} disabled={!textBlocks.length} onChange={(event) => setSelectedTextBlockIndex(event.target.value === "" ? -1 : Number(event.target.value))}>
                <option value="">{textBlocks.length ? "Textbaustein auswählen…" : "Keine Textbausteine vorhanden"}</option>
                {textBlocks.map((block, index) => <option value={index} key={index}>{block.name || `Baustein ${index + 1}`}</option>)}
              </select>
            </label>
            {selectedTextBlock && <div className="text-block-editor">
              <div className="settings-group-heading"><div><h3>Baustein {selectedTextBlockIndex + 1}</h3></div>
                <button type="button" className="icon-button danger-button" aria-label="Ausgewählten Textbaustein löschen" title="Textbaustein löschen" onClick={() => removeTextBlock(selectedTextBlockIndex)}><Trash2 size={19} /></button>
              </div>
              <div className="form-grid">
                <label className="field-label">Name<input required maxLength={160} value={selectedTextBlock.name} onChange={(event) => updateTextBlock(selectedTextBlockIndex, "name", event.target.value)} /></label>
                <label className="field-label">Position<select value={selectedTextBlock.position} onChange={(event) => updateTextBlock(selectedTextBlockIndex, "position", event.target.value)}><option value="header">Oben (Kopftext)</option><option value="footer">Unten (Fußtext)</option></select></label>
                <label className="field-label form-span-2">Text<textarea required maxLength={2000} value={selectedTextBlock.text} onChange={(event) => updateTextBlock(selectedTextBlockIndex, "text", event.target.value)} /></label>
              </div>
            </div>}
            {!textBlocks.length && <p className="field-help">Noch keine Textbausteine angelegt.</p>}
          </section>
          <div className="form-actions invoice-settings-actions">
            <button type="submit" className="button button-primary" disabled={busy}>{busy ? "Speichern…" : "Abrechnungseinstellungen speichern"}</button>
          </div>
        </>}

        {activeSection === "mail" && <>
          <section className="panel mail-settings-card">
            <div className="panel-heading"><div><h2>E-Mail & SMTP</h2>
              <p>Admin-Benachrichtigung und SMTP-Versand.</p></div><Mail size={23} /></div>
            <div className="form-grid settings-card-fields">
              <label className="field-label">Admin-E-Mail<input type="email" maxLength={255} value={settings.admin_email} onChange={(event) => update("admin_email", event.target.value)} /><span className="field-help">Empfänger der jährlichen Backup-Erinnerung und des E-Mail-Tests.</span></label>
              <label className="field-label">SMTP-Host<input maxLength={255} placeholder="smtp.example.com" value={settings.smtp_host} onChange={(event) => update("smtp_host", event.target.value)} /></label>
              <label className="field-label">SMTP-Port<input required type="number" min={1} max={65535} value={settings.smtp_port} onChange={(event) => update("smtp_port", Number(event.target.value))} /></label>
              <label className="field-label">SMTP-Benutzername<input maxLength={255} autoComplete="off" value={settings.smtp_username} onChange={(event) => update("smtp_username", event.target.value)} /></label>
              <label className="field-label">Absender-E-Mail<input type="email" maxLength={255} value={settings.smtp_from} onChange={(event) => update("smtp_from", event.target.value)} /></label>
              <label className="field-label">Verschlüsselung<select value={settings.smtp_use_ssl ? "ssl" : settings.smtp_use_tls ? "starttls" : "none"} onChange={(event) => {
                const mode = event.target.value;
                setSettings((current) => ({ ...current, smtp_use_tls: mode === "starttls", smtp_use_ssl: mode === "ssl" }));
              }}><option value="none">Keine</option><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option></select></label>
            </div>
            <div className="smtp-password-info-trigger">
              <button type="button" className="button button-secondary" onClick={() => setSmtpHelpOpen(true)}><Info size={19} />SMTP-Passwort einrichten</button>
            </div>
            <div className="form-actions mail-settings-actions">
              <button type="button" className="button button-secondary" disabled={emailTestBusy || !settings.admin_email} onClick={testEmail}><Send size={19} />{emailTestBusy ? "Test wird gesendet…" : "E-Mail testen"}</button>
              <button type="submit" className="button button-primary" disabled={busy}>{busy ? "Speichern…" : "Mail-Einstellungen speichern"}</button>
            </div>
            <Notice text={emailNotice} kind={emailNoticeKind} />
          </section>

          <section className="panel email-signature-settings-card">
            <div className="panel-heading"><div><h2>E-Mail-Signatur</h2>
              <p>Grußformel und Name für ausgehende E-Mails.</p></div><Mail size={23} /></div>
            <div className="form-grid settings-card-fields">
              <label className="field-label">Grußformel<input maxLength={255} value={settings.email_greeting} onChange={(event) => update("email_greeting", event.target.value)} /></label>
              <label className="field-label">Name in E-Mail-Signatur<input maxLength={255} value={settings.email_name} onChange={(event) => update("email_name", event.target.value)} /></label>
            </div>
            <div className="form-actions">
              <button type="submit" className="button button-primary" disabled={busy}>{busy ? "Speichern…" : "Signatur speichern"}</button>
            </div>
          </section>
        </>}
      </>}
    </form>}
    <Notice text={notice} kind={noticeKind} />
    {smtpHelpOpen && <Modal title="SMTP-Passwort einrichten" onClose={() => setSmtpHelpOpen(false)}>
      <div className="smtp-password-info">
        <strong>SMTP-Passwort einrichten</strong>
        <p>Das Passwort wird nicht in der App gespeichert. Trage es auf dem Debian-Server in <code>/etc/mieterstrom/mieterstrom.env</code> ein:</p>
        <code>SMTP_PASSWORD=dein-passwort</code>
        <p>Falls das Passwort bereits in einem Secrets-Manager oder einer anderen Umgebung liegt, muss <code>SMTP_PASSWORD</code> für den Backend-Dienst bereitgestellt werden. Bei Gmail beispielsweise ein App-Passwort verwenden.</p>
        <p>Danach den Backend-Dienst neu starten:</p>
        <code>sudo systemctl restart mieterstrom</code>
      </div>
    </Modal>}
    {activeSection === "database" && <section className="panel database-settings">
      <div className="panel-heading"><div><h2>Datenbank</h2><p>Statistikdaten und Sicherheitskopie der aktuellen Datenbank.</p></div><Database size={23} /></div>
      {loading ? <div className="table-empty">Datenbankstatistik wird geladen…</div> : <>
        <div className="compact-stats database-stats">
          {Object.entries(databaseLabels).map(([key, label]) => <div className="mini-stat" key={key}><span>{label}</span><strong>{database.counts?.[key] || 0}</strong></div>)}
        </div>
        <p className="field-help">Dateigröße: {formatBytes(database.size_bytes)} · Letzter Download: {database.last_download ? dateTime(database.last_download) : "noch nicht heruntergeladen"}</p>
        <Notice text={databaseNotice} kind={databaseNoticeKind} />
        <div className="form-actions"><button type="button" className="button button-secondary" disabled={downloadBusy} onClick={downloadDatabase}><Download size={20} />{downloadBusy ? "Download wird vorbereitet…" : "Datenbank herunterladen"}</button></div>
      </>}
    </section>}
    {activeSection === "update" && <section className="panel update-settings">
      <div className="panel-heading"><div><h2>Softwareupdate</h2><p>Prüfung der neuesten Version auf GitHub.</p></div><button type="button" className="button button-secondary" disabled={updateBusy} onClick={checkUpdate}><RefreshCw size={19} className={updateBusy ? "animate-spin" : ""} />Prüfen</button></div>
      <div className="update-version-grid">
        <div className="update-version-box"><span>Installierte Version</span><strong>{updateInfo?.current_version || "…"}</strong></div>
        <div className="update-version-box"><span>Neueste Version</span><strong>{updateInfo?.latest_version || "…"}</strong></div>
      </div>
      {updateInfo?.error
        ? <div className="update-status update-status-error"><Info size={22} /><div><strong>Prüfung fehlgeschlagen</strong><p>{updateInfo.error}</p></div></div>
        : updateInfo?.available
          ? <div className="update-status update-status-available"><Download size={22} /><div><strong>Update verfügbar</strong><p>Version {updateInfo.latest_version} kann mit vorheriger Sicherung installiert werden.</p></div><div className="update-status-actions"><a className="button button-secondary" href={updateInfo.url} target="_blank" rel="noreferrer">Release Notes<ExternalLink size={16} /></a><button type="button" className="button button-primary" disabled={updateBusy} onClick={() => ["running", "restarting"].includes(updateJob?.status) ? setUpdateModalOpen(true) : openUpdateConfirmation()}><RefreshCw size={18} className={["running", "restarting"].includes(updateJob?.status) ? "animate-spin" : ""} />{["running", "restarting"].includes(updateJob?.status) ? "Update läuft…" : "Update durchführen"}</button></div></div>
          : <div className="update-status update-status-current"><CheckCircle2 size={22} /><div><strong>{updateInfo ? "Sie verwenden die neueste Version." : "Update-Status wird geladen…"}</strong><p>{updateInfo ? "Es ist keine neue Version auf GitHub verfügbar." : "Die Versionen werden von GitHub abgerufen."}</p></div></div>}
    </section>}
    {activeSection === "heating" && <HeatingSettings onError={onError} />}
    {activeSection === "login" && <form className="panel login-settings" onSubmit={saveLoginSettings}>
      <div className="panel-heading"><div><h2>Login</h2><p>Gültigkeit der Anmeldung und künftige Sicherheitsoptionen.</p></div><KeyRound size={23} /></div>
      <div className="form-grid settings-card-fields">
        <label className="field-label">Gültigkeit des Login-Tokens (Minuten)
          <input required type="number" min={5} max={43200} disabled={loading} value={loginSettings.token_expire_minutes}
            onChange={(event) => setLoginSettings((current) => ({ ...current, token_expire_minutes: event.target.value }))} />
          <span className="field-help">5 bis 43.200 Minuten (jetzt {(Number(loginSettings.token_expire_minutes || 0) / 60).toLocaleString("de-DE", { maximumFractionDigits: 1 })} Stunden). Gilt für alle neuen Anmeldungen.</span>
        </label>
      </div>
      <p className="field-help">Zwei-Faktor-Authentifizierung (2FA) wird in einer zukünftigen Version ebenfalls hier konfiguriert.</p>
      <div className="form-actions"><button type="submit" className="button button-primary" disabled={loading || loginBusy}>{loginBusy ? "Speichern…" : "Login-Einstellungen speichern"}</button></div>
      <Notice text={loginNotice} kind={loginNoticeKind} />
    </form>}
    {activeSection === "logging" && <form className="panel logging-settings" onSubmit={saveLoggingSettings}>
      <div className="panel-heading"><div><h2>Logging</h2><p>Meldungen filtern, die im Logging nicht angezeigt werden sollen.</p></div><FileText size={23} /></div>
      <label className="checkbox-field">
        <input type="checkbox" disabled={loading} checked={loggingSettings.exclude_modbus_no_response} onChange={(event) => setLoggingSettings((current) => ({ ...current, exclude_modbus_no_response: event.target.checked }))} />
        Modbus-Fehlermeldung vom Logging ausnehmen
      </label>
      <p className="field-help"><code>Modbus Error: [Input/Output] No response received after 3 retries, continue with next request</code></p>
      <p className="field-help">Neue passende Einträge werden nicht gespeichert. Bereits vorhandene Einträge werden im Logging ausgeblendet.</p>
      <div className="form-actions"><button type="submit" className="button button-primary" disabled={loading || loggingBusy}>{loggingBusy ? "Speichern…" : "Logging-Einstellungen speichern"}</button></div>
      <Notice text={loggingNotice} kind={loggingNoticeKind} />
    </form>}
    {activeSection === "danger" && <section className="panel danger-zone">
      <div className="panel-heading"><div><h2>Datenbank löschen</h2>
        <p>Setzt das gesamte Programm zurück. Vorher wird automatisch eine datierte Sicherungskopie erstellt.</p></div><Trash2 size={23} /></div>
      <p className="field-help">Alle Daten werden gelöscht. Nach dem Reset muss ein neuer Administrator angelegt werden, bevor die Anwendung wieder nutzbar ist.</p>
      <div className="form-actions"><button type="button" className="button button-danger" disabled={resetBusy} onClick={resetDatabase}><Trash2 size={21} />{resetBusy ? "Datenbank wird gelöscht…" : "Datenbank löschen"}</button></div>
    </section>}
    {updateConfirmOpen && <Modal title="Softwareupdate durchführen?" onClose={() => setUpdateConfirmOpen(false)} wide>
      <p>Update auf Version {updateInfo?.latest_version}.</p>
      <div className="notice notice-error update-risk-note">Bei größeren Versionssprüngen kann die Anwendung anschließend nicht mehr korrekt laufen. Prüfen Sie deshalb die Release Notes und erstellen Sie eine eigene Sicherungskopie.</div>
      <div className="update-options">
        <strong>Wählen Sie die Optionen für dieses Update.</strong>
        <label className="checkbox-field"><input type="checkbox" checked={updateCreateBackups} onChange={(event) => setUpdateCreateBackups(event.target.checked)} /> Sicherungskopien von Anwendung und Datenbank erstellen</label>
        <label className="checkbox-field"><input type="checkbox" checked={updatePackages} onChange={(event) => setUpdatePackages(event.target.checked)} /> Python- und npm-Abhängigkeiten aktualisieren</label>
      </div>
      <div className="release-notes-preview"><div className="release-notes-header"><strong>Release Notes</strong><a href={updateInfo?.url} target="_blank" rel="noreferrer" aria-label="Release Notes auf GitHub öffnen" title="Release Notes auf GitHub öffnen"><ExternalLink size={15} /></a></div><pre>{updateInfo?.release_notes || "Für dieses Release sind keine Release Notes hinterlegt."}</pre></div>
      <label className="checkbox-field update-confirm-check"><input type="checkbox" checked={updateConfirmed} onChange={(event) => setUpdateConfirmed(event.target.checked)} /> Ich bin sicher, dass ich das Update durchführen möchte.</label>
      <label className="checkbox-field update-confirm-check"><input type="checkbox" checked={releaseNotesRead} onChange={(event) => setReleaseNotesRead(event.target.checked)} /> Ich habe die Release Notes gelesen und akzeptiere das Risiko.</label>
      <div className="form-actions"><button type="button" className="button button-secondary" onClick={() => setUpdateConfirmOpen(false)}>Abbrechen</button><button type="button" className="button button-primary" disabled={!updateConfirmed || !releaseNotesRead} onClick={startUpdate}><RefreshCw size={19} />Update durchführen</button></div>
    </Modal>}
    {updateModalOpen && <Modal title="Softwareupdate" onClose={() => setUpdateModalOpen(false)} wide>
      <p className="update-job-status">{!updateJob ? "Update-Prozess wird gestartet…" : updateJob.status === "running" ? "Update läuft. Bitte warten…" : updateJob.status === "restarting" ? "Backend-Neustart läuft. Die Seite wird im Hintergrund geprüft und danach automatisch neu geladen." : updateJob.status === "completed" ? "Update abgeschlossen. Der Neustart kann einige Minuten dauern." : "Update fehlgeschlagen."}</p>
      <Notice text={updateError} kind="error" />
      <div className="update-progress">
        <div className="update-progress-heading"><span>{updateCurrentStep}</span><strong>{updateProgress} %</strong></div>
        <div className="update-progress-track" role="progressbar" aria-label="Update-Fortschritt" aria-valuemin={0} aria-valuemax={100} aria-valuenow={updateProgress}>
          <div className="update-progress-bar" style={{ width: `${updateProgress}%` }} />
          {updateJob?.status === "restarting" && <div className="update-progress-tail" aria-hidden="true" />}
        </div>
      </div>
      {updateJob && <>
        <button type="button" className="button button-secondary update-log-button" onClick={downloadUpdateLog}><Download size={18} />Detailiertes Log herunterladen</button>
        <Notice text={updateJob.error} kind="error" />
      </>}
      <div className="form-actions"><button type="button" className="button button-secondary" onClick={() => setUpdateModalOpen(false)}>Schließen</button></div>
    </Modal>}
  </div>;
}
