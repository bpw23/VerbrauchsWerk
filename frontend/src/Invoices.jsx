import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, Download, FileText, Mail, RefreshCw, Trash2 } from "lucide-react";
import { api, apiFileUrl, dateTime, downloadApiFile } from "./api.js";
import { Modal, Notice, PageHeading } from "./Management.jsx";

const monthNames = [
  "Januar", "Februar", "März", "April", "Mai", "Juni",
  "Juli", "August", "September", "Oktober", "November", "Dezember",
];

const UNRENTED_RECIPIENT = "unrented";

function rentalObjectNames(item) {
  return (item.rental_object_names || "").split(", ").map((name) => name.trim()).filter(Boolean);
}

function renterFilterKey(item) {
  return `renter:${item.renter_id ?? item.renter_name}`;
}

function rentalObjectFilterKey(name) {
  return `rental-object:${name}`;
}

export function InvoiceManagement({ onError, canCreate = true }) {
  const [renters, setRenters] = useState([]);
  const [rentalObjects, setRentalObjects] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [invoiceFilter, setInvoiceFilter] = useState("all");
  const [invoiceSort, setInvoiceSort] = useState("date");
  const [renterId, setRenterId] = useState("");
  const [invoiceType, setInvoiceType] = useState("monthly");
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [month, setMonth] = useState(String(new Date().getMonth() + 1));
  const [headerText, setHeaderText] = useState("");
  const [footerText, setFooterText] = useState("");
  const [includePreviousYear, setIncludePreviousYear] = useState(false);
  const [textBlocks, setTextBlocks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [downloadingId, setDownloadingId] = useState(null);
  const [previewingId, setPreviewingId] = useState(null);
  const [pdfPreview, setPdfPreview] = useState(null);
  const [sendingId, setSendingId] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [deletingInvoice, setDeletingInvoice] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [notice, setNotice] = useState("");
  const [noticeKind, setNoticeKind] = useState("error");

  const load = useCallback(async () => {
    try {
      const [renterItems, rentalObjectItems, invoiceItems, invoiceSettings] = await Promise.all([
        canCreate ? api("/consumption/renters") : Promise.resolve([]),
        canCreate ? api("/rental-objects") : Promise.resolve([]),
        api("/invoices"),
        canCreate ? api("/invoice-settings") : Promise.resolve(null),
      ]);
      setRenters(renterItems);
      setRentalObjects(rentalObjectItems);
      setInvoices(invoiceItems);
      setTextBlocks(invoiceSettings?.invoice_text_blocks || []);
      const hasUnrentedObjects = rentalObjectItems.some((item) => item.renter_id === null);
      setRenterId((current) => current || String(
        renterItems[0]?.id || (hasUnrentedObjects ? UNRENTED_RECIPIENT : "")
      ));
    } catch (reason) {
      onError(reason.message);
    } finally {
      setLoading(false);
    }
  }, [canCreate, onError]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => () => {
    if (pdfPreview?.url) URL.revokeObjectURL(pdfPreview.url);
  }, [pdfPreview]);

  async function generate(event) {
    event.preventDefault();
    if (!canCreate) return;
    setBusy(true);
    setNotice("");
    try {
      await api("/invoices/pdf?download=false", {
        method: "POST",
        body: JSON.stringify({
          renter_id: renterId === UNRENTED_RECIPIENT ? null : Number(renterId),
          invoice_type: invoiceType,
          year: Number(year),
          month: invoiceType === "monthly" ? Number(month) : null,
          include_previous_year: includePreviousYear,
          header_text: headerText,
          footer_text: footerText,
        }),
      });
      setNoticeKind("success");
      setNotice("Die PDF-Abrechnung wurde erzeugt und gespeichert.");
      setCreateOpen(false);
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

  async function preview(item) {
    setPreviewingId(item.id);
    setNotice("");
    try {
      const url = await apiFileUrl(`/invoices/${item.id}/pdf`);
      setPdfPreview({ item, url });
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setPreviewingId(null);
    }
  }

  async function sendEmail(item) {
    setSendingId(item.id);
    setNotice("");
    try {
      const result = await api(`/invoices/${item.id}/send`, { method: "POST" });
      setNoticeKind("success");
      setNotice(`Abrechnung wurde an ${result.recipient} gesendet.`);
      setInvoices(await api("/invoices"));
    } catch (reason) {
      setNoticeKind("error");
      setNotice(reason.message);
    } finally {
      setSendingId(null);
    }
  }

  async function deleteInvoice() {
    if (!deletingInvoice) return;
    setDeleteBusy(true);
    setDeleteError("");
    try {
      await api(`/invoices/${deletingInvoice.id}`, { method: "DELETE" });
      setDeletingInvoice(null);
      setNoticeKind("success");
      setNotice("Abrechnung wurde gelöscht.");
      setInvoices(await api("/invoices"));
    } catch (reason) {
      setDeleteError(reason.message);
    } finally {
      setDeleteBusy(false);
    }
  }

  function insertTextBlock(target, indexValue) {
    if (indexValue === "") return;
    const block = textBlocks[Number(indexValue)];
    if (!block?.text) return;
    const update = target === "header" ? setHeaderText : setFooterText;
    update((current) => current.trim()
      ? `${current.replace(/\s+$/, "")}\n\n${block.text}`
      : block.text);
  }

  function openCreate() {
    setNotice("");
    setCreateOpen(true);
  }

  const selectedRenter = renters.find((item) => String(item.id) === String(renterId));
  const unrentedObjects = rentalObjects.filter((item) => item.renter_id === null);
  const isUnrentedInvoice = renterId === UNRENTED_RECIPIENT;

  const filterOptions = useMemo(() => {
    const renterOptions = new Map();
    const objectOptions = new Map();
    for (const item of invoices) {
      renterOptions.set(renterFilterKey(item), item.renter_name || "Unbekannter Mieter");
      for (const name of rentalObjectNames(item)) {
        objectOptions.set(rentalObjectFilterKey(name), name);
      }
    }
    const options = (map) => [...map.entries()]
      .map(([value, label]) => ({ value, label }))
      .sort((a, b) => a.label.localeCompare(b.label, "de"));
    return { renters: options(renterOptions), objects: options(objectOptions) };
  }, [invoices]);

  const visibleInvoices = useMemo(() => {
    const filtered = invoices.filter((item) => {
      if (invoiceFilter === "all") return true;
      if (invoiceFilter.startsWith("renter:")) return renterFilterKey(item) === invoiceFilter;
      return rentalObjectNames(item).some((name) => rentalObjectFilterKey(name) === invoiceFilter);
    });
    if (invoiceSort === "created_at") {
      return [...filtered].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
    }
    if (invoiceSort === "date") return filtered;
    return [...filtered].sort((a, b) => {
      const aValue = invoiceSort === "renter" ? a.renter_name : rentalObjectNames(a).join(", ");
      const bValue = invoiceSort === "renter" ? b.renter_name : rentalObjectNames(b).join(", ");
      return (aValue || "").localeCompare(bValue || "", "de")
        || (a.renter_name || "").localeCompare(b.renter_name || "", "de");
    });
  }, [invoices, invoiceFilter, invoiceSort]);

  return <>
    <PageHeading eyebrow="ABRECHNUNGEN" title="Abrechnungen"
      description={canCreate ? "Monatliche und jahresbasierte PDF-Abrechnungen mit Verbrauchswerten." : "Ihre von der Verwaltung erstellten Monats- und Jahresabrechnungen."}>
      {canCreate && <button type="button" className="button button-primary" onClick={openCreate}><FileText size={21} />Neue PDF-Abrechnung</button>}
    </PageHeading>
    <Notice text={notice} kind={noticeKind} />

    <div className="management-layout invoice-layout invoice-list-only">
      <div className="panel management-list-panel">
        <div className="panel-heading"><div><h2>{canCreate ? "Erzeugte Abrechnungen" : "Meine Abrechnungen"}</h2><p>{canCreate ? "Gespeicherte PDFs können angezeigt und erneut heruntergeladen werden." : "Von der Verwaltung erstellte PDFs können heruntergeladen werden."}</p></div><span className="count-pill">{visibleInvoices.length}</span></div>
        <div className="invoice-list-controls">
          <label className="field-label">Filter<select value={invoiceFilter} onChange={(event) => setInvoiceFilter(event.target.value)}>
            <option value="all">Alle Mieter und Mietobjekte</option>
            <optgroup label="Mieter">{filterOptions.renters.map((option) => <option value={option.value} key={option.value}>{option.label}</option>)}</optgroup>
            <optgroup label="Mietobjekte">{filterOptions.objects.map((option) => <option value={option.value} key={option.value}>{option.label}</option>)}</optgroup>
          </select></label>
          <label className="field-label">Sortierung<select value={invoiceSort} onChange={(event) => setInvoiceSort(event.target.value)}>
            <option value="date">Zeitraum (neueste zuerst)</option>
            <option value="created_at">Erstelldatum (neueste zuerst)</option>
            <option value="renter">Mieter A–Z</option>
            <option value="rental_object">Mietobjekt A–Z</option>
          </select></label>
        </div>
        {loading ? <div className="table-empty">Abrechnungen werden geladen…</div> : <div className="management-list">
          {visibleInvoices.map((item) => <div className="management-row" key={item.id}>
            <div><strong>{item.renter_name}</strong><span>Mietobjekt: {rentalObjectNames(item).join(", ") || "nicht hinterlegt"}</span><span>{item.invoice_type === "monthly" ? `${monthNames[item.month - 1]} ${item.year}` : `Jahr ${item.year}`} · {item.period_start || "—"} bis {item.period_end || "—"}</span><span>Erstellt: {dateTime(item.created_at)}</span></div>
            <div className="row-actions">
              {canCreate && <button type="button" className="icon-button" aria-label="PDF anzeigen" title="PDF anzeigen" disabled={previewingId === item.id} onClick={() => preview(item)}><FileText size={21} /></button>}
              {canCreate && item.renter_id !== null && <button type="button" className="icon-button" aria-label="Abrechnung per E-Mail senden" title={item.email_sent_at ? "Bereits per E-Mail gesendet" : "Per E-Mail senden"} disabled={sendingId === item.id} onClick={() => sendEmail(item)}><span className="invoice-mail-action"><Mail size={21} />{item.email_sent_at && <Check size={14} className="invoice-mail-check" />}</span></button>}
              <button type="button" className="icon-button" aria-label="PDF herunterladen" title="Herunterladen" disabled={downloadingId === item.id} onClick={() => download(item)}><Download size={21} /></button>
              {canCreate && <button type="button" className="icon-button danger-button" aria-label="Abrechnung löschen" title="Abrechnung löschen" onClick={() => { setDeletingInvoice(item); setDeleteError(""); }}><Trash2 size={21} /></button>}
            </div>
          </div>)}
          {!visibleInvoices.length && <div className="table-empty">{invoices.length ? "Keine Abrechnungen für diesen Filter." : "Noch keine Abrechnungen erzeugt."}</div>}
        </div>}
      </div>
    </div>

    {pdfPreview && <Modal title={`PDF · ${pdfPreview.item.renter_name}`} description="Vorschau der gespeicherten PDF-Abrechnung." onClose={() => setPdfPreview(null)} fullscreen>
      <iframe className="invoice-pdf-preview" src={pdfPreview.url} title="PDF-Abrechnung" type="application/pdf" />
    </Modal>}

    {canCreate && createOpen && <Modal title="Neue PDF-Abrechnung" description="Kopf- und Fußtext werden mit der jeweiligen Rechnung gespeichert." onClose={() => setCreateOpen(false)} wide>
      <form className="management-form" onSubmit={generate}>
        <div className="form-grid">
          <label className="field-label">Mieter / Empfänger<select required value={renterId} onChange={(event) => setRenterId(event.target.value)}>
            <option value="">Mieter auswählen</option>{renters.map((renter) => <option value={renter.id} key={renter.id}>{renter.name}</option>)}
            {unrentedObjects.length > 0 && <option value={UNRENTED_RECIPIENT}>Hausverwaltung / unvermietete Mietobjekte ({unrentedObjects.length})</option>}
          </select></label>
          <label className="field-label">Abrechnungsart<select value={invoiceType} onChange={(event) => setInvoiceType(event.target.value)}>
            <option value="monthly">Monatsabrechnung</option><option value="yearly">Jahresabrechnung</option>
          </select></label>
          <label className="field-label">Jahr<input required type="number" min={2000} max={2100} value={year} onChange={(event) => setYear(event.target.value)} /></label>
          <label className="field-label">Monat<select required disabled={invoiceType === "yearly"} value={month} onChange={(event) => setMonth(event.target.value)}>
            {monthNames.map((name, index) => <option value={index + 1} key={name}>{name}</option>)}
          </select></label>
          <label className="checkbox-field form-span-2"><input type="checkbox" checked={includePreviousYear} onChange={(event) => setIncludePreviousYear(event.target.checked)} /> Vorjahreswerte und prozentuale Abweichung in der PDF anzeigen</label>
          <p className="field-help form-span-2">Bei Jahresabrechnung wird das vorige Jahr verglichen, bei Monatsabrechnung derselbe Monat des Vorjahres.</p>
          <div className="field-label form-span-2">Kopftext
            <textarea aria-label="Kopftext" maxLength={2000} value={headerText} onChange={(event) => setHeaderText(event.target.value)} placeholder="Freier Text im Kopftext" />
            <select aria-label="Textbaustein für Kopftext übernehmen" value="" onChange={(event) => insertTextBlock("header", event.target.value)}>
              <option value="">Textbaustein anfügen…</option>
              {textBlocks.map((block, index) => block.position === "header" ? <option value={index} key={index}>{block.name}</option> : null)}
            </select>
          </div>
          <div className="field-label form-span-2">Fußtext
            <textarea aria-label="Fußtext" maxLength={2000} value={footerText} onChange={(event) => setFooterText(event.target.value)} placeholder="Freier Text im Fußteil" />
            <select aria-label="Textbaustein für Fußtext übernehmen" value="" onChange={(event) => insertTextBlock("footer", event.target.value)}>
              <option value="">Textbaustein anfügen…</option>
              {textBlocks.map((block, index) => block.position === "footer" ? <option value={index} key={index}>{block.name}</option> : null)}
            </select>
          </div>
        </div>
        {selectedRenter && <p className="field-help">Wohnzeitraum: {selectedRenter.move_in_date || "nicht gesetzt"} bis {selectedRenter.move_out_date || "heute"}. Die Jahresabrechnung wird auf diesen Zeitraum begrenzt.</p>}
        {isUnrentedInvoice && <p className="field-help">Alle unvermieteten Mietobjekte werden in dieser einen Abrechnung zusammengefasst.</p>}
        <Notice text={notice} kind={noticeKind} />
        <div className="form-actions"><button className="button button-primary" disabled={busy || !renterId}>{busy ? "PDF wird erzeugt…" : <><RefreshCw size={20} />PDF erzeugen</>}</button></div>
      </form>
    </Modal>}

    {deletingInvoice && <Modal title="Abrechnung löschen" onClose={() => setDeletingInvoice(null)}>
      <p>Bedenken Sie, dass per Mail gesendete Abrechnung sich auch nach dem löschen im Umlauf befinden</p>
      <Notice text={deleteError} kind="error" />
      <div className="form-actions">
        <button type="button" className="button button-secondary" disabled={deleteBusy} onClick={() => setDeletingInvoice(null)}>Abbrechen</button>
        <button type="button" className="button button-danger" disabled={deleteBusy} onClick={deleteInvoice}><Trash2 size={19} />{deleteBusy ? "Wird gelöscht…" : "Abrechnung löschen"}</button>
      </div>
    </Modal>}
  </>;
}
