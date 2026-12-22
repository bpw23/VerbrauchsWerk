import { useEffect, useId, useRef, useState } from "react";
import { Camera } from "lucide-react";
import { Modal } from "./Management.jsx";

function cameraErrorMessage(reason) {
  if (!window.isSecureContext) {
    return "Der Live-Kamerastream benötigt HTTPS oder localhost. Du kannst stattdessen die native Kamera verwenden.";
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

async function createBarcodeReader() {
  const [{ BrowserMultiFormatReader }, { BarcodeFormat }] = await Promise.all([
    import("@zxing/browser"),
    import("@zxing/library"),
  ]);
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
  return reader;
}

function BarcodeScannerModal({ onClose, onScan }) {
  const videoRef = useRef(null);
  const fileInputRef = useRef(null);
  const streamRef = useRef(null);
  const controlsRef = useRef(null);
  const finishedRef = useRef(false);
  const mountedRef = useRef(true);
  const callbacksRef = useRef({ onClose, onScan });
  const [nativeMode, setNativeMode] = useState(
    () => !window.isSecureContext || !navigator.mediaDevices?.getUserMedia,
  );
  const [decoding, setDecoding] = useState(false);
  const [error, setError] = useState("");
  callbacksRef.current = { onClose, onScan };

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    if (nativeMode) return undefined;
    let disposed = false;

    function stopCamera() {
      controlsRef.current?.stop();
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      if (videoRef.current) videoRef.current.srcObject = null;
    }

    async function startCamera() {
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
        setNativeMode(true);
        return;
      }
      try {
        const reader = await createBarcodeReader();
        if (disposed) return;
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
  }, [nativeMode]);

  async function decodeNativeImage(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || finishedRef.current) return;
    setDecoding(true);
    setError("");
    const imageUrl = URL.createObjectURL(file);
    try {
      const reader = await createBarcodeReader();
      if (!mountedRef.current) return;
      const result = await reader.decodeFromImageUrl(imageUrl);
      const value = result.getText().trim();
      if (!value) throw new Error("empty barcode");
      if (!mountedRef.current || finishedRef.current) return;
      finishedRef.current = true;
      callbacksRef.current.onScan(value);
      callbacksRef.current.onClose();
    } catch {
      if (mountedRef.current && !finishedRef.current) {
        setError("Auf dem Bild wurde kein Barcode oder QR-Code erkannt. Bitte einen schärferen, vollständig sichtbaren Code aufnehmen.");
      }
    } finally {
      URL.revokeObjectURL(imageUrl);
      if (mountedRef.current) setDecoding(false);
    }
  }

  return <Modal title="Zählernummer scannen" description={nativeMode ? "Nimm den Barcode oder QR-Code mit der Kamera auf." : "Halte den Barcode oder QR-Code in den Kamerablick."} onClose={onClose}>
    <div className="barcode-scanner-content">
      {nativeMode ? <div className="barcode-scanner-native">
        <input
          ref={fileInputRef}
          className="barcode-scanner-file-input"
          type="file"
          accept="image/*"
          capture="environment"
          onChange={decodeNativeImage}
          disabled={decoding}
          tabIndex={-1}
          aria-hidden="true"
        />
        <button type="button" className="button button-primary" disabled={decoding} onClick={() => fileInputRef.current?.click()}>
          <Camera size={21} />{decoding ? "Bild wird gelesen…" : "Kamera öffnen"}
        </button>
      </div> : <video ref={videoRef} className="barcode-scanner-video" autoPlay muted playsInline aria-label="Kameravorschau zum Scannen des Zählercodes" />}
      {error
        ? <p className="barcode-scanner-error" role="alert">{error}</p>
        : <p className="barcode-scanner-hint">{nativeMode
          ? "Nimm den Code mit der Kamera auf oder wähle ein Bild. Die Dekodierung erfolgt lokal im Browser."
          : "Der erkannte Code wird übernommen und das Fenster anschließend geschlossen."}</p>}
      {error && !nativeMode && <button type="button" className="button button-secondary" onClick={() => {
        setError("");
        setNativeMode(true);
      }}>Native Kamera verwenden</button>}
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
