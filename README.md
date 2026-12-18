# Mieterstrom

Webanwendung zum regelmäßigen Erfassen von Messwerten über Modbus TCP und zur
Anzeige des Verbrauchs je Mieter. Das MVP besteht aus einem Python/FastAPI-
Backend, SQLite, einem React-/Tailwind-Frontend und einem Debian-Installer.

## Funktionen

- Admin- und Lesezugänge mit Passwort-Hashing und signierten Zugriffstokens.
- Mieter, Messstellen, Geräte und Registerpunkte über einen JSON-Editor pflegen.
- Individuelles Erfassungsintervall je Mieter.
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

Melde dich als Admin an und öffne **Konfiguration**. Dort kann die vollständige
Konfiguration als JSON exportiert, bearbeitet und importiert werden. Der Import
legt neue Einträge an und aktualisiert passende Einträge anhand ihrer IDs; er
löscht keine bestehenden Einträge oder Messwerte. Für Konfigurationsdateien
ohne IDs werden Einträge anhand ihres Namens innerhalb des jeweiligen
Elterneintrags zugeordnet.

Ein minimales Beispiel ist in [`config/example.json`](config/example.json)
enthalten. `register` beschreibt den Registerpunkt:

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

Unter **Benutzer** kann ein Admin reine Lesezugänge anlegen. Ein Mieter kann
einem Benutzernamen zugeordnet werden; dieser Benutzer sieht dann nur die
Messwerte des zugeordneten Mieters. Nicht zugeordnete Mieter sind für
Lesezugänge nicht sichtbar. Admins können alle Daten sehen und konfigurieren.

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
- Messwerte werden nicht automatisch gelöscht. Für den langfristigen Betrieb
  sollten Backups und Aufbewahrungsregeln eingerichtet werden.

## Herkunft

Originalautor: BPW, Copyright (c) 2026. Siehe [`license.md`](license.md).
Nachfolgende Beiträge und Änderungen sind von der ursprünglichen Urheberschaft
zu unterscheiden.
