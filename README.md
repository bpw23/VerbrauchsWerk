# VerbrauchsWerk

Webanwendung zum regelmäßigen Erfassen von Messwerten über Modbus TCP und zur
Anzeige des Verbrauchs je Mieter. Das MVP besteht aus einem Python/FastAPI-
Backend, SQLite, einem React-/Tailwind-Frontend und einem Debian-Installer.

## Funktionen

- Admin- und Lesezugänge mit Passwort-Hashing und signierten Zugriffstokens;
  Lesezugänge sind einem Mieter zugeordnet, Admins haben keine Mieterzuordnung.
- Mietobjekte mit Name, Ort, Straße, Flur, Etage und optionalem Mieter verwalten.
- Mieter mit Adresse, Kontaktdaten und mehreren Lesezugängen in der Datenbank anlegen.
- Zähler mit Zählernummer, Zählerart, Formularfeldern und Dropdowns für Verbindung,
  Mietobjekt und Messpunkte konfigurieren und kopieren.
- zwischen Modbus-Zähler und Ablesezähler wählen; bei Modbus sind Host, Port,
  Zähleradresse, Profil und Register sichtbar, bei Ablesezählern nur Messpunktname und Einheit.
- Abfrageintervall ausschließlich am Modbus-Zähler hinterlegen (Standard: 15 Minuten).
- Installationsdatum und Eichfrist (1–6 Jahre) je Zähler verwalten; das Tauschdatum
  wird automatisch berechnet und erreichtes Ablaufdatum markiert.
- Manuelle Messwerte mit Datum und Uhrzeit für Zähler ohne digitale Auslese erfassen.
- Ausgebaute Zähler als ausgemustert markieren, ohne ihre Messwerte zu löschen.
- Zählerprofile als JSON-Vorlagen vorhalten und formularbasiert in der
  Weboberfläche bearbeiten; Arten: `strom`, `wasser`, `gas`, `heizung`, `luft`.
- KOSTAL Smart Energy Meter als Modbus-Profil mit Wirkleistung, Wirkenergie,
  Strom und Spannung; Registermap gemäß KOSTAL-Schnittstellendokumentation.
- Datenbank-Reset unter **Einstellungen** mit doppelter Bestätigung, datiertem
  SQLite-Backup im Ordner `backups` neben der Datenbank und anschließender
  Admin-Ersteinrichtung.
- Mehrere Zähler einem Mietobjekt zuordnen und Messwerte je Zähler filtern.
- Monatsverbrauch für ein wählbares Jahr aus Energie-Zählerständen berechnen.
- Messwertverlauf als Balkendiagramm mit Tages- und Monatswerten.
- Monats- und Jahresabrechnungen als PDF mit Absenderadresse, freiem Kopf- und
  Fußtext sowie Verbrauchswerten je Zähler und Monat erstellen.
- Erzeugte Abrechnungen einschließlich PDF in der Datenbank speichern und später
  erneut herunterladen; Abrechnungszeiträume werden auf Einzugs- und Auszugsdatum
  begrenzt.
- Modbus-TCP-Abfrage von Holding- und Input-Registern; Werte werden als
  `uint16`, `int16`, `uint32`, `int32`, `uint64`, `int64`, `float32` oder
  `float64` dekodiert und skaliert gespeichert.
- Messwertübersicht und Verlauf für angemeldete Benutzer.
- Debian-Installation mit systemd und Nginx.

## Lokal starten

Voraussetzungen: Python 3.11+, Node.js 18+ und npm.

```sh
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=sqlite:///./mieterstrom.db
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
ADMIN_USERNAME=admin ADMIN_PASSWORD='change-this-password' python -m app.cli create-admin
uvicorn app.main:app --reload
```

In einem zweiten Terminal:

```sh
cd frontend
npm install
npm run dev
```

Die API ist unter `http://localhost:8000/api` erreichbar, die lokale
Vite-Oberfläche unter `http://localhost:5173`. Vite leitet `/api` an das
Backend weiter.

## Konfiguration und erste Schritte

Melde dich als Admin an und öffne **Zähler**. Dort werden vorhandene Zähler und
ihre Messpunkte über Eingabefelder und Dropdowns konfiguriert. Zählernummer ist
Pflichtangabe; die Zählerart wird bei einem ausgewählten Profil aus diesem übernommen.
Installationsdatum und die Eichfrist von 1 bis 6 Jahren bestimmen das automatische
Tauschdatum. Die Erfassungsart bestimmt das Formular: Modbus-Zähler benötigen Host/IP,
Port, Zähleradresse und Register; Ablesezähler benötigen nur Messpunktname und Einheit.
Das Abfrageintervall wird ausschließlich am Zähler gespeichert (Standard: 15 Minuten).
Der suchbare Filter über **Vorhandene Zähler** listet aktive Zähler nach Zählernummer;
ausgemusterte Zähler stehen separat darunter. Das Kopieren-Symbol übernimmt die
Konfiguration in einen neuen Datensatz, dessen Nummer vor dem Speichern einzutragen ist.
Der Tab **Profile** enthält die formularbasierte Verwaltung der Zählerprofile. Die API
stellt zusätzlich eine JSON-Konfigurationsschnittstelle für Importe und Exporte bereit.

Unter **Mietobjekte** wird optional ein Mieter und eine Mehrfachauswahl der Zähler
getroffen. Objekte ohne Mieterzuordnung können ebenfalls angelegt werden. Auf **Verbrauchsdaten** kann ein Mieter über ein suchbares Combobox und
danach optional ein Mietobjekt und ein einzelner Zähler ausgewählt werden. „Alle
Mietobjekte“ aggregiert die Daten aller Objekte desselben Mieters. Mieter mit
einem vergangenen Auszugsdatum erscheinen unter **Ältere Mieter**; das Setzen des
Datums löscht keine Objekte oder Messwerte.

Unter **Einstellungen → Verwaltung** kann ein Admin die auf allen Rechnungen erscheinende
Absenderadresse pflegen. Unter **Abrechnungen** können für jeden Mieter monatliche PDFs für einen
wählbaren Monat oder ein Jahres-PDF für das gewählte Jahr erzeugt werden. Kopf-
und Fußtext sind je Abrechnung frei editierbar. Die PDFs tragen die Überschrift
„Energieabrechnung …“, den Abrechnungsempfänger links und den Rechnungssteller rechts.
Das Jahres-PDF umfasst nur den
Zeitraum, in dem der Mieter im Mietobjekt wohnte; eine Abrechnung außerhalb von
Einzugs- und Auszugsdatum wird abgelehnt. Erzeugte PDFs und ihre Metadaten werden
in der Datenbank gespeichert und können aus der Abrechnungshistorie erneut
heruntergeladen werden. Lesezugänge sehen nur Abrechnungen ihres zugeordneten
Mieters; das Erzeugen und E-Mail-Versenden ist nur für Admins möglich. Für die
PDF-Erzeugung wird ReportLab verwendet.

Bei der Mieterverwaltung werden Einzugs- und Auszugsdatum gespeichert. Das
Einzugsdatum wird bei der Anlage standardmäßig auf heute gesetzt. Ein Auszug vor
dem Einzug wird abgelehnt; vorhandene Datumsangaben bleiben bei Updates ohne
entsprechende Felder erhalten.

Die JSON-Vorlagen für Messgeräte liegen unter [`config/meter-devices`](config/meter-devices).
Beim Start werden neue JSON-Dateien einmal in die Tabelle `meter_definitions`
übernommen. Spätere Änderungen in der Weboberfläche bleiben dabei erhalten;
gelöschte Profile werden nicht bei jedem Start wieder eingesetzt. Profile können
formularbasiert bearbeitet und gelöscht werden. Bei der Zuordnung eines Profils
zu einem neuen Gerät werden dessen Messpunkte automatisch übernommen, sofern das
Gerät keine eigenen Punkte enthält.

Ein minimales Beispiel ist in [`config/example.json`](config/example.json)
enthalten. Bei Mietobjekten werden in der JSON-Konfiguration die vorhandenen
Felder `level` als Flur und `floor` als Etage verwendet. Eine Messstelle kann
mit `rental_object_id: null` in einem `tenants`-Eintrag erneut einem Mieter
zugeordnet werden. `register` beschreibt den Registerpunkt:

```json
{
  "address": 0,
  "function": "holding",
  "data_type": "uint32",
  "endian": "big",
  "word_order": "big",
  "scale": 1,
  "offset": 0
}
```

Bei Ablesezählern wird `register` nicht verwendet. Die Beispieladressen sind Platzhalter. Vor der Inbetriebnahme müssen
Registeradresse, Funktion, Datentyp, Skalierung und ggf. Wortreihenfolge anhand
des Handbuchs und der Modbus-Einstellungen des konkreten Zählers geprüft
werden. Geräte werden über IP/Hostname, TCP-Port und Zähleradresse (`unit_id`) konfiguriert.

Unter **Mieter** kann ein Admin Personendaten sowie den primären Benutzername und
Passwort eines Lesezugangs anlegen. Unter **Mietobjekte** wird dieser Mieter einem
Objekt zugeordnet. Unter **Benutzer** können weitere Lesezugänge desselben Mieters
angelegt, bearbeitet, deaktiviert und gelöscht werden; jeder Lesezugang muss einem
Mieter zugeordnet sein und sieht nur dessen Messwerte. Admins können per Checkbox
angelegt werden, sind keinem Mieter zugeordnet und können alle Daten sehen. Der
letzte Admin kann nicht gelöscht, deaktiviert oder herabgestuft werden.

## Debian installieren

Das Skript muss auf einem unterstützten Debian-System als root ausgeführt
werden. Es installiert Python, Node.js/npm, Nginx und die Anwendung, baut das
Frontend, richtet systemd ein und fragt Zugangsdaten für den ersten Admin ab.
Die Anwendung ist anschließend über die IP/den Hostnamen des Servers erreichbar.

```sh
sudo bash deploy/install-debian.sh
```

Anwendungsdaten liegen unter `/var/lib/mieterstrom`, Einstellungen unter
`/etc/mieterstrom/mieterstrom.env`. Für eine produktive öffentliche Installation
Nginx zusätzlich mit TLS (z. B. Let's Encrypt) konfigurieren und die
Anwendung nicht unverschlüsselt über ein öffentliches Netz betreiben.

Die Anwendungsversion steht in `version.txt` im Repository und wird bei der
Installation sowie beim Update mitinstalliert. Das Backend liest diese Datei;
`APP_VERSION` in der Umgebung hat Vorrang. Das Updateskript verwendet `git fetch`
und `git archive FETCH_HEAD`, ohne den Produktiv-Checkout mit `git pull` zu
verändern. Dadurch bleiben lokale und untracked Dateien erhalten.

Der Live-Kamerastream im Browser benötigt HTTPS oder localhost. Bei einem Aufruf
über HTTP wird stattdessen der native Kamera- oder Dateidialog verwendet; das
aufgenommene Bild wird lokal im Browser dekodiert und nicht hochgeladen. Für eine
Live-Vorschau oder eine öffentliche Installation kann das folgende Skript ein
Let's-Encrypt-Zertifikat einrichten. Domain und E-Mail-Adresse werden interaktiv
abgefragt; die Domain muss auf den Server zeigen und Port 80 muss für die
Zertifikatsprüfung erreichbar sein:

```sh
sudo bash deploy/setup-https-debian.sh
```

Die nicht geheimen SMTP-Felder (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`,
`SMTP_USE_TLS`, `SMTP_USE_SSL` und `SMTP_FROM`) können unter **Einstellungen →
SMTP-Server** gepflegt werden. Das Passwort wird ausschließlich über
`SMTP_PASSWORD` in der Systemumgebung des Backend-Dienstes konfiguriert;
`SMTP_TIMEOUT` ist dort ebenfalls optional. Zugangsdaten werden nicht im
Repository gespeichert.

## Betriebshinweise und Grenzen

- Die Polling-Schleife prüft jeden Modbus-Zähler unabhängig nach seinem eigenen
  Intervall (Standard: 15 Minuten). Ablesezähler werden nicht per Modbus abgefragt.
- Modbus-TCP bietet selbst keine Verschlüsselung oder Authentifizierung.
  Geräteports sollten daher nur in einem vertrauenswürdigen, segmentierten
  Netzwerk erreichbar sein.
- Das Schema wird beim Start für eine neue Datenbank automatisch angelegt. Für
  Produktivsysteme sind Schemaänderungen über versionierte Migrationen zu planen.
- Messwerte werden nicht automatisch gelöscht. Beim Löschen eines Mietobjekts
  bleiben seine Zähler und Messwerte als nicht zugeordnet erhalten. Das manuelle
  Löschen eines Zählers oder Messpunkts entfernt auch die zugehörigen Messwerte.
  Für den langfristigen Betrieb sollten Backups und Aufbewahrungsregeln eingerichtet
  werden.

## Herkunft

© 2026 by B. Prins-Wißgott. Siehe [`license.md`](license.md).
Nachfolgende Beiträge und Änderungen sind von der ursprünglichen Urheberschaft
zu unterscheiden.
