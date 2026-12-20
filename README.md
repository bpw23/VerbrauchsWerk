# Mieterstrom

Webanwendung zum regelmäßigen Erfassen von Messwerten über Modbus TCP und zur
Anzeige des Verbrauchs je Mieter. Das MVP besteht aus einem Python/FastAPI-
Backend, SQLite, einem React-/Tailwind-Frontend und einem Debian-Installer.

## Funktionen

- Admin- und Lesezugänge mit Passwort-Hashing und signierten Zugriffstokens.
- Mietobjekte mit Name, Ort, Straße, Flur, Etage und zugehörigem Mieter verwalten.
- Mieter mit Adresse, Kontaktdaten und eigenem Lesezugang in der Datenbank anlegen.
- Zähler mit Formularfeldern und Dropdowns für Verbindung, Mietobjekt und
  Messpunkte konfigurieren.
- Zählerprofile als JSON-Vorlagen vorhalten und formularbasiert in der
  Weboberfläche bearbeiten.
- Mehrere Zähler einem Mietobjekt zuordnen und Messwerte je Zähler filtern.
- Monatsverbrauch für ein wählbares Jahr aus Energie-Zählerständen berechnen.
- Individuelles Erfassungsintervall je Mieter oder Mietobjekt.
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
ihre Messpunkte über Eingabefelder und Dropdowns konfiguriert. Der Tab **Profile**
enthält die formularbasierte Verwaltung der Zählerprofile. Die API stellt zusätzlich
eine JSON-Konfigurationsschnittstelle für Importe und Exporte bereit.

Unter **Mietobjekte** wird neben dem Mieter auch eine Mehrfachauswahl der Zähler
getroffen. Auf **Verbrauchsdaten** kann ein Mietobjekt und optional ein einzelner
Zähler ausgewählt werden. Die Jahresauswahl berechnet den Monatsverbrauch als
Differenz aufeinanderfolgender Energie-Zählerstände. **Abrechnungen** ist als
Platzhalter für einen späteren Funktionsumfang angelegt.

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

Die Beispieladressen sind Platzhalter. Vor der Inbetriebnahme müssen
Registeradresse, Funktion, Datentyp, Skalierung und ggf. Wortreihenfolge anhand
des Handbuchs und der Modbus-Einstellungen des konkreten Zählers geprüft
werden. Geräte werden über IP/Hostname, TCP-Port und Unit-ID konfiguriert.

Unter **Mieter** kann ein Admin Personendaten sowie Benutzername und Passwort
eines Lesezugangs anlegen. Unter **Mietobjekte** wird dieser Mieter einem Objekt
zugeordnet. Der zugehörige Benutzer sieht dann nur die Messwerte des Objekts.
Unter **Benutzer** können zusätzlich allgemeine, nicht einem Mieter zugeordnete
Lesezugänge verwaltet werden. Admins können alle Daten sehen und konfigurieren.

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

## Betriebshinweise und Grenzen

- Die Polling-Schleife prüft alle 10 Sekunden, ob ein Mieter aufgrund seines
  Intervalls fällig ist. Die Abfragen eines Mieters erfolgen nacheinander.
- Modbus-TCP bietet selbst keine Verschlüsselung oder Authentifizierung.
  Geräteports sollten daher nur in einem vertrauenswürdigen, segmentierten
  Netzwerk erreichbar sein.
- Das MVP legt Tabellen automatisch an; für produktive Schemaänderungen sind
  künftig versionierte Datenbankmigrationen erforderlich.
- Messwerte werden nicht automatisch gelöscht. Beim Löschen eines Mietobjekts
  bleiben seine Zähler und Messwerte als nicht zugeordnet erhalten. Das manuelle
  Löschen eines Zählers oder Messpunkts entfernt auch die zugehörigen Messwerte.
  Für den langfristigen Betrieb sollten Backups und Aufbewahrungsregeln eingerichtet
  werden.

## Herkunft

Originalautor: BPW, Copyright (c) 2026. Siehe [`license.md`](license.md).
Nachfolgende Beiträge und Änderungen sind von der ursprünglichen Urheberschaft
zu unterscheiden.
