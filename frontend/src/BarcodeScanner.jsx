import { useEffect, useId, useRef, useState } from "react";
import { Camera } from "lucide-react";
import { Modal } from "./Management.jsx";

function cameraErrorMessage(reason) {
  if (!window.isSecureContext) {
    return "Der Kamerazugriff benötigt HTTPS oder localhost. Bitte die Seite über eine sichere Adresse öffnen.";
  }
  if (reason?.name === "NotAllowedError" || reason?.name === "PermissionDeniedError") {
    return "Der Kamerazugriff wurde nicht erlaubt. Bitte die Berechtigung im Browser aktivieren.";
  }
  if (reason?.name === "NotFoundError" || reason?.name === "DevicesNotFoundError") {
    return "Es wurde keine Kamera gefunden.";
  }
  return "Die Kamera konnte nicht gestartet werden. Bitte Berechtigung und Kamera prüfen.";
}

function playConfirmationTone(context) {
  if (!context) return;
  try {
    if (context.state === "suspended") context.resume().catch(() => {});
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const now = context.currentTime;
    oscillator.type = "sine";
    oscillator.frequency.setValueAtTime(880, now);
    gain.gain.setValueAtTime(0.12, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.18);
    oscillator.connect(gain);
    gain.connect(context.destination);
    oscillator.start(now);
    oscillator.stop(now + 0.18);
    oscillator.onended = () => {
      oscillator.disconnect();
      gain.disconnect();
    };
  } catch {
    // Der Scan funktioniert auch ohne Audiowiedergabe.
  }
}

function BarcodeScannerModal({ onClose, onScan }) {
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const controlsRef = useRef(null);
  const finishedRef = useRef(false);
  const callbacksRef = useRef({ onClose, onScan });
  const [error, setError] = useState("");
  callbacksRef.current = { onClose, onScan };

  useEffect(() => {
    let disposed = false;

    function stopCamera() {
      controlsRef.current?.stop();
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      if (videoRef.current) videoRef.current.srcObject = null;
    }

    async function startCamera() {
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        setError(cameraErrorMessage());
        return;
      }
      try {
        const [{ BrowserMultiFormatReader }, { BarcodeFormat }] = await Promise.all([
          import("@zxing/browser"),
          import("@zxing/library"),
        ]);
        if (disposed) return;
        const reader = new BrowserMultiFormatReader();
        reader.possibleFormats = [
          BarcodeFormat.AZTEC,
          BarcodeFormat.CODABAR,
          BarcodeFormat.CODE_39,
          BarcodeFormat.CODE_93,
          BarcodeFormat.CODE_128,
          BarcodeFormat.DATA_MATRIX,
          BarcodeFormat.EAN_8,
          BarcodeFormat.EAN_13,
          BarcodeFormat.ITF,
          BarcodeFormat.MAXICODE,
          BarcodeFormat.PDF_417,
          BarcodeFormat.QR_CODE,
          BarcodeFormat.RSS_14,
          BarcodeFormat.RSS_EXPANDED,
          BarcodeFormat.UPC_A,
          BarcodeFormat.UPC_E,
        ];
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: "environment" } },
        });
        streamRef.current = stream;
        if (disposed) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        const controls = await reader.decodeFromStream(stream, videoRef.current, (result, _error, scannerControls) => {
          if (!result || disposed || finishedRef.current) return;
          const value = result.getText().trim();
          if (!value) return;
          finishedRef.current = true;
          scannerControls.stop();
          stopCamera();
          callbacksRef.current.onScan(value);
          callbacksRef.current.onClose();
        });
        controlsRef.current = controls;
        if (disposed || finishedRef.current) stopCamera();
      } catch (reason) {
        stopCamera();
        if (!disposed && !finishedRef.current) setError(cameraErrorMessage(reason));
      }
    }

    startCamera();
    return () => {
      disposed = true;
      stopCamera();
    };
  }, []);

  return <Modal title="Zählernummer scannen" description="Halte den Barcode oder QR-Code in den Kamerablick." onClose={onClose}>
    <div className="barcode-scanner-content">
      <video ref={videoRef} className="barcode-scanner-video" autoPlay muted playsInline aria-label="Kameravorschau zum Scannen des Zählercodes" />
      {error
        ? <p className="barcode-scanner-error" role="alert">{error}</p>
        : <p className="barcode-scanner-hint">Der erkannte Code wird übernommen und das Fenster anschließend geschlossen.</p>}
    </div>
  </Modal>;
}

export function MeterNumberField({ value, onChange }) {
  const [scannerOpen, setScannerOpen] = useState(false);
  const inputId = useId();
  const audioContextRef = useRef(null);

  useEffect(() => () => {
    if (audioContextRef.current) audioContextRef.current.close().catch(() => {});
  }, []);

  function openScanner() {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (AudioContextClass) {
      if (!audioContextRef.current) audioContextRef.current = new AudioContextClass();
      if (audioContextRef.current.state === "suspended") audioContextRef.current.resume().catch(() => {});
    }
    setScannerOpen(true);
  }

  function handleScan(code) {
    playConfirmationTone(audioContextRef.current);
    onChange(code);
  }

  return <div className="field-label meter-number-field">
    <label htmlFor={inputId}>Zählernummer</label>
    <div className="meter-number-input-row">
      <input id={inputId} required maxLength={100} value={value} onChange={(event) => onChange(event.target.value)} />
      <button type="button" className="icon-button meter-camera-button" aria-label="Zählernummer per Kamera scannen" title="Barcode oder QR-Code scannen" onClick={openScanner}><Camera size={22} /></button>
    </div>
    {scannerOpen && <BarcodeScannerModal onClose={() => setScannerOpen(false)} onScan={handleScan} />}
  </div>;
}
