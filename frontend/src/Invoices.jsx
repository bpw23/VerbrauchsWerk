import { useCallback, useEffect, useState } from "react";
import { Download, FileText, Mail, RefreshCw } from "lucide-react";
import { api, dateTime, downloadApiFile } from "./api.js";
import { Notice, PageHeading } from "./Management.jsx";

const monthNames = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

export function InvoiceManagement({ onError, canCreate = true }) {
  const [renters, setRenters] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [renterId, setRenterId] = useState("");
  const [invoiceType, setInvoiceType] = useState("monthly");
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [month, setMonth] = useState(String(new Date().getMonth() + 1));
  const [headerText, setHeaderText] = useState("");
  const [footerText, setFooterText] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [downloadingId, setDownloadingId] = useState(null);
  const [sendingId, setSendingId] = useState(null);
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const [renterItems, invoiceItems] = await Promise.all([
        canCreate ? api("/consumption/renters") : Promise.resolve([]), api("/invoices"),
      ]);
      setRenters(renterItems);
      setInvoices(invoiceItems);
      setRenterId((current) => current || String(renterItems[0]?.id || ""));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [canCreate, onError]);

  useEffect(() => { load(); }, [load]);

  async function generate(event) {
    event.preventDefault();
    if (!canCreate) return;
    setBusy(true);
    setNotice("");
    try {
      await downloadApiFile("/invoices/pdf", {
        method: "POST",
        body: JSON.stringify({
          renter_id: Number(renterId),
          invoice_type: invoiceType,
          year: Number(year),
          month: invoiceType === "monthly" ? Number(month) : null,
          header_text: headerText,
          footer_text: footerText,
        }),
      });
      setNoticeKind("success");
      setNotice("Die PDF-Abrechnung wurde erzeugt und gespeichert.");
      setInvoices(await api("/invoices"));
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function download(item) {
    setDownloadingId(item.id);
    setNotice("");
    try {
      await downloadApiFile(`/invoices/${item.id}/pdf`);
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setDownloadingId(null);
    }
  }

  async function sendEmail(item) {
    setSendingId(item.id);
    setNotice("");
    try {
      const result = await api(`/invoices/${item.id}/send`, { method: "POST" });
      setNoticeKind("success");
      setNotice(`Abrechnung wurde an ${result.recipient} gesendet.`);
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setSendingId(null);
    }
  }

  const selectedRenter = renters.find((item) => String(item.id) === String(renterId));

  return <>
    <PageHeading eyebrow="ABRECHNUNGEN" title="Abrechnungen"
      description={canCreate ? "Monatliche und jahresbasierte PDF-Abrechnungen mit Verbrauchswerten." : "Ihre von der Verwaltung erstellten Monats- und Jahresabrechnungen."} />

    <div className={`management-layout invoice-layout ${canCreate ? "" : "invoice-list-only"}`}>
      {canCreate && <form className="panel management-form" onSubmit={generate}>
        <div className="panel-heading"><div><h2>Neue PDF-Abrechnung</h2><p>Kopf- und Fußtext werden mit der jeweiligen Rechnung gespeichert.</p></div><FileText size={23} /></div>
        <div className="form-grid">
          <label className="field-label">Mieter<select required value={renterId} onChange={(event) => setRenterId(event.target.value)}>
            <option value="">Mieter auswählen</option>{renters.map((renter) => <option value={renter.id} key={renter.id}>{renter.name}</option>)}
          </select></label>
          <label className="field-label">Abrechnungsart<select value={invoiceType} onChange={(event) => setInvoiceType(event.target.value)}>
            <option value="monthly">Monatsabrechnung</option><option value="yearly">Jahresabrechnung</option>
          </select></label>
          <label className="field-label">Jahr<input required type="number" min={2000} max={2100} value={year} onChange={(event) => setYear(event.target.value)} /></label>
          <label className="field-label">Monat<select required disabled={invoiceType === "yearly"} value={month} onChange={(event) => setMonth(event.target.value)}>
            {monthNames.map((name, index) => <option value={index + 1} key={name}>{name}</option>)}
          </select></label>
          <label className="field-label form-span-2">Kopftext<textarea maxLength={2000} value={headerText} onChange={(event) => setHeaderText(event.target.value)} placeholder="Freier Text im Kopftext" /></label>
          <label className="field-label form-span-2">Fußtext<textarea maxLength={2000} value={footerText} onChange={(event) => setFooterText(event.target.value)} placeholder="Freier Text im Fußteil" /></label>
        </div>
        {selectedRenter && <p className="field-help">Wohnzeitraum: {selectedRenter.move_in_date || "nicht gesetzt"} bis {selectedRenter.move_out_date || "heute"}. Die Jahresabrechnung wird auf diesen Zeitraum begrenzt.</p>}
        <div className="form-actions"><button className="button button-primary" disabled={busy || !renterId}>{busy ? "PDF wird erzeugt…" : <><RefreshCw size={20} />PDF erzeugen und herunterladen</>}</button></div>
        <Notice text={notice} kind={noticeKind} />
      </form>}

      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>{canCreate ? "Erzeugte Abrechnungen" : "Meine Abrechnungen"}</h2><p>{canCreate ? "Gespeicherte PDFs können erneut heruntergeladen werden." : "Von der Verwaltung erstellte PDFs können heruntergeladen werden."}</p></div><span className="count-pill">{invoices.length}</span></div>
        {loading ? <div className="table-empty">Abrechnungen werden geladen…</div> : <div className="management-list">
          {invoices.map((item) => <div className="management-row" key={item.id}>
            <div><strong>{item.renter_name}</strong><span>{item.invoice_type === "monthly" ? `${monthNames[item.month - 1]} ${item.year}` : `Jahr ${item.year}`} · {item.period_start || "—"} bis {item.period_end || "—"}</span><span>Erstellt: {dateTime(item.created_at)}</span></div>
            <div className="row-actions">
              {canCreate && <button type="button" className="icon-button" aria-label="Abrechnung per E-Mail senden" title="Per E-Mail senden" disabled={sendingId === item.id} onClick={() => sendEmail(item)}><Mail size={21} /></button>}
              <button type="button" className="icon-button" aria-label="PDF herunterladen" title="Herunterladen" disabled={downloadingId === item.id} onClick={() => download(item)}><Download size={21} /></button>
            </div>
          </div>)}
          {!invoices.length && <div className="table-empty">Noch keine Abrechnungen erzeugt.</div>}
        </div>}
        {!canCreate && <Notice text={notice} kind={noticeKind} />}
      </div>
    </div>
  </>;
}
