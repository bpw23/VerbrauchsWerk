import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from .models import AppMetadata

DWD_BASE_URL = (
    "https://opendata.dwd.de/climate_environment/CDC/"
    "derived_germany/techn/monthly/heating_degreedays/hdd_3807/"
)
HEIZSPIEGEL_DEFAULT_URL = (
    "https://www.co2online.de/energie-sparen/heizspiegel/heizspiegel-nach-gebaeudebaujahr/"
)
DWD_METADATA_KEY = "heating:dwd_degree_days"
HEIZSPIEGEL_METADATA_KEY = "heating:heizspiegel"

# Fallback/initial nationwide Heizspiegel reference table (kWh/m²a) editable in the UI.
DEFAULT_HEIZSPIEGEL_ROWS = [
    {"energy_source": "Erdgas", "area_class": "80 – 150 m²", "low": 65, "medium": 127, "high": 220, "very_high": 221},
    {"energy_source": "Erdgas", "area_class": "100 – 250 m²", "low": 75, "medium": 135, "high": 200, "very_high": 201},
    {"energy_source": "Erdgas", "area_class": "251 – 500 m²", "low": 75, "medium": 130, "high": 185, "very_high": 186},
    {"energy_source": "Erdgas", "area_class": "501 – 1.000 m²", "low": 70, "medium": 125, "high": 175, "very_high": 176},
    {"energy_source": "Erdgas", "area_class": "über 1.000 m²", "low": 65, "medium": 120, "high": 165, "very_high": 166},
    {"energy_source": "Heizöl", "area_class": "100 – 250 m²", "low": 80, "medium": 140, "high": 205, "very_high": 206},
    {"energy_source": "Heizöl", "area_class": "251 – 500 m²", "low": 75, "medium": 135, "high": 195, "very_high": 196},
    {"energy_source": "Fernwärme", "area_class": "100 – 250 m²", "low": 65, "medium": 120, "high": 175, "very_high": 176},
    {"energy_source": "Fernwärme", "area_class": "251 – 500 m²", "low": 60, "medium": 115, "high": 165, "very_high": 166},
    {"energy_source": "Wärmepumpe", "area_class": "100 – 250 m²", "low": 30, "medium": 55, "high": 80, "very_high": 81},
    {"energy_source": "Pellets", "area_class": "100 – 250 m²", "low": 80, "medium": 140, "high": 205, "very_high": 206},
    {"energy_source": "Holz / Scheitholz", "area_class": "100 – 250 m²", "low": 80, "medium": 145, "high": 210, "very_high": 211},
    {"energy_source": "Flüssiggas", "area_class": "100 – 250 m²", "low": 75, "medium": 135, "high": 200, "very_high": 201},
    {"energy_source": "Nachtspeicher / Strom", "area_class": "100 – 250 m²", "low": 60, "medium": 110, "high": 165, "very_high": 166},
]


def _default_dwd(year: int | None = None) -> dict:
    target_year = year or datetime.now(timezone.utc).year
    return {
        "year": target_year,
        "station_id": "",
        "station_name": "",
        "source_url": DWD_BASE_URL,
        "updated_at": None,
        "months": [
            {"month": month, "degree_days": None, "heating_days": None}
            for month in range(1, 13)
        ],
    }


def _default_heizspiegel() -> dict:
    return {
        "year": 2025,
        "edition": "Heizspiegel 2026 (Richtwerte)",
        "source_url": HEIZSPIEGEL_DEFAULT_URL,
        "updated_at": None,
        "rows": [dict(row) for row in DEFAULT_HEIZSPIEGEL_ROWS],
    }


def _load_json(db: Session, key: str) -> dict | None:
    item = db.get(AppMetadata, key)
    if item is None or not item.value:
        return None
    try:
        data = json.loads(item.value)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _save_json(db: Session, key: str, payload: dict) -> None:
    encoded = json.dumps(payload, ensure_ascii=False)
    item = db.get(AppMetadata, key)
    if item is None:
        db.add(AppMetadata(key=key, value=encoded))
    else:
        item.value = encoded
    db.flush()


def get_dwd_settings(db: Session) -> dict:
    stored = _load_json(db, DWD_METADATA_KEY)
    if stored is None:
        return _default_dwd()
    months_by_num = {
        int(entry["month"]): {
            "month": int(entry["month"]),
            "degree_days": entry.get("degree_days"),
            "heating_days": entry.get("heating_days"),
        }
        for entry in (stored.get("months") or [])
        if isinstance(entry, dict) and 1 <= int(entry.get("month", 0)) <= 12
    }
    return {
        "year": int(stored.get("year") or datetime.now(timezone.utc).year),
        "station_id": str(stored.get("station_id") or ""),
        "station_name": str(stored.get("station_name") or ""),
        "source_url": str(stored.get("source_url") or DWD_BASE_URL),
        "updated_at": stored.get("updated_at"),
        "months": [
            months_by_num.get(month, {"month": month, "degree_days": None, "heating_days": None})
            for month in range(1, 13)
        ],
    }


def save_dwd_settings(db: Session, data: dict) -> dict:
    months_by_num = {
        int(entry["month"]): {
            "month": int(entry["month"]),
            "degree_days": entry.get("degree_days"),
            "heating_days": entry.get("heating_days"),
        }
        for entry in (data.get("months") or [])
    }
    payload = {
        "year": int(data["year"]),
        "station_id": str(data.get("station_id") or "").strip(),
        "station_name": str(data.get("station_name") or "").strip(),
        "source_url": str(data.get("source_url") or DWD_BASE_URL).strip() or DWD_BASE_URL,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "months": [
            months_by_num.get(month, {"month": month, "degree_days": None, "heating_days": None})
            for month in range(1, 13)
        ],
    }
    _save_json(db, DWD_METADATA_KEY, payload)
    return payload


def get_heizspiegel_settings(db: Session) -> dict:
    stored = _load_json(db, HEIZSPIEGEL_METADATA_KEY)
    if stored is None:
        return _default_heizspiegel()
    return {
        "year": int(stored.get("year") or 2025),
        "edition": str(stored.get("edition") or ""),
        "source_url": str(stored.get("source_url") or HEIZSPIEGEL_DEFAULT_URL),
        "updated_at": stored.get("updated_at"),
        "rows": list(stored.get("rows") or []),
    }


def save_heizspiegel_settings(db: Session, data: dict) -> dict:
    payload = {
        "year": int(data["year"]),
        "edition": str(data.get("edition") or "").strip(),
        "source_url": str(data.get("source_url") or HEIZSPIEGEL_DEFAULT_URL).strip() or HEIZSPIEGEL_DEFAULT_URL,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "rows": [
            {
                "energy_source": str(row["energy_source"]).strip(),
                "area_class": str(row["area_class"]).strip(),
                "low": row.get("low"),
                "medium": row.get("medium"),
                "high": row.get("high"),
                "very_high": row.get("very_high"),
            }
            for row in (data.get("rows") or [])
        ],
    }
    _save_json(db, HEIZSPIEGEL_METADATA_KEY, payload)
    return payload


def _http_get_text(url: str, timeout: float = 15) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL muss mit http:// oder https:// beginnen")
    request = Request(url.strip(), headers={"User-Agent": "VerbrauchsWerk"})
    with urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def _parse_german_float(raw: str) -> float | None:
    text = raw.strip()
    if not text or text in ("-", "—", "n/a"):
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_dwd_csv(csv_text: str, station_id: str = "") -> tuple[float | None, float | None, str]:
    """Parse a single monthly DWD VDI 3807 CSV file.

    Returns (degree_days, heating_days, station_name).
    If station_id is empty, returns the average across all valid stations.
    """
    target = station_id.strip().lstrip("0")
    degree_values: list[float] = []
    heating_values: list[float] = []
    matched_name = ""

    for line in csv_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("id;"):
            continue
        parts = [part.strip() for part in stripped.split(";")]
        if len(parts) < 7:
            continue
        row_station_id = parts[0].lstrip("0")
        row_station_name = parts[3]
        if target and row_station_id != target:
            continue
        # DWD hdd_3807 columns: id;geoBreite;geoLaenge;Stationsname;Monat;Anzahl Tage;Monatsgradtage;Anzahl Heiztage
        deg = _parse_german_float(parts[6])
        heat = _parse_german_float(parts[7]) if len(parts) > 7 else None
        if deg is not None:
            degree_values.append(deg)
            if target and not matched_name:
                matched_name = row_station_name
        if heat is not None:
            heating_values.append(heat)
        if target and deg is not None:
            break

    if not degree_values:
        return None, None, matched_name
    avg_deg = round(sum(degree_values) / len(degree_values), 2)
    avg_heat = round(sum(heating_values) / len(heating_values), 2) if heating_values else None
    label = matched_name if target else "Durchschnitt aller DWD-Stationen"
    return avg_deg, avg_heat, label


def parse_dwd_stations(csv_text: str) -> list[dict]:
    """Extract sorted unique DWD stations from a monthly VDI 3807 CSV file."""
    stations: dict[str, str] = {}
    for line in csv_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("id;"):
            continue
        parts = [part.strip() for part in stripped.split(";")]
        if len(parts) < 4:
            continue
        station_id = parts[0].strip()
        station_name = parts[3].strip()
        if station_id and station_name:
            stations[station_id] = station_name
    return [
        {"id": station_id, "name": name}
        for station_id, name in sorted(stations.items(), key=lambda item: (item[1].casefold(), item[0]))
    ]


def fetch_dwd_stations(year: int | None = None) -> list[dict]:
    """Load the available DWD station list from the most recent monthly CSV file."""
    target_year = year or datetime.now(timezone.utc).year
    candidates = [target_year, target_year - 1]
    for candidate_year in candidates:
        for month in range(12, 0, -1):
            filename = f"gradtage_{candidate_year}{month:02d}.csv"
            for folder in ("recent", "historical"):
                url = f"{DWD_BASE_URL}{folder}/{filename}"
                try:
                    csv_text = _http_get_text(url, timeout=15)
                except Exception:
                    continue
                stations = parse_dwd_stations(csv_text)
                if stations:
                    return stations
    raise ValueError("Die DWD-Stationsliste konnte derzeit nicht geladen werden.")


def fetch_dwd_degree_days(year: int, station_id: str = "") -> dict:
    """Download monthly VDI 3807 degree days for the given year from DWD Open Data."""
    station_id = station_id.strip()
    months = []
    station_name = ""
    found_any = False
    for month in range(1, 13):
        filename = f"gradtage_{year}{month:02d}.csv"
        csv_text = None
        for folder in ("historical", "recent"):
            url = f"{DWD_BASE_URL}{folder}/{filename}"
            try:
                csv_text = _http_get_text(url, timeout=15)
                break
            except Exception:
                continue
        if csv_text is None:
            months.append({"month": month, "degree_days": None, "heating_days": None})
            continue
        deg, heat, label = parse_dwd_csv(csv_text, station_id=station_id)
        if deg is not None:
            found_any = True
            if label and not station_name:
                station_name = label
        months.append({"month": month, "degree_days": deg, "heating_days": heat})

    if not found_any:
        detail = f" für Station {station_id}" if station_id else ""
        raise ValueError(f"Keine DWD-Gradtagszahlen für {year}{detail} gefunden.")
    return {
        "year": year,
        "station_id": station_id,
        "station_name": station_name,
        "source_url": DWD_BASE_URL,
        "months": months,
    }


class _HtmlTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            text = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append(text)
            self._cell = None
        elif tag == "tr" and self._row is not None and self._table is not None:
            if any(cell for cell in self._row):
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            if self._table:
                self.tables.append(self._table)
            self._table = None


def _extract_number(text: str) -> float | None:
    match = re.search(r"(\d+(?:[.,]\d+)?)", text)
    return _parse_german_float(match.group(1)) if match else None


def parse_heizspiegel_html(html: str) -> list[dict]:
    """Extract heating mirror rows from an HTML page containing numeric comparison tables."""
    parser = _HtmlTableParser()
    parser.feed(html)
    rows: list[dict] = []
    for table in parser.tables:
        if len(table) < 2:
            continue
        header = " ".join(table[0]).lower()
        if not any(word in header for word in ("niedrig", "mittel", "erhöht", "hoch", "kwh")):
            continue
        energy_guess = ""
        for candidate in ("erdgas", "heizöl", "fernwärme", "wärmepumpe", "holz", "pellets"):
            if candidate in header:
                energy_guess = candidate.capitalize()
                break
        for raw_row in table[1:]:
            if len(raw_row) < 5:
                continue
            nums = [_extract_number(cell) for cell in raw_row[-4:]]
            if sum(value is not None for value in nums) < 3:
                continue
            area_class = raw_row[0]
            energy_source = raw_row[1] if len(raw_row) >= 6 and raw_row[1] else (energy_guess or "Heizenergie")
            rows.append({
                "energy_source": energy_source,
                "area_class": area_class,
                "low": nums[0],
                "medium": nums[1],
                "high": nums[2],
                "very_high": nums[3],
            })
    return rows


def fetch_heizspiegel(source_url: str = "") -> dict:
    url = source_url.strip() or HEIZSPIEGEL_DEFAULT_URL
    html = _http_get_text(url, timeout=15)
    rows = parse_heizspiegel_html(html)
    if not rows:
        raise ValueError(
            "Aus der Quelle konnte keine Heizspiegel-Tabelle automatisch gelesen werden. "
            "Bitte die Werte manuell eintragen oder eine andere Quell-URL angeben."
        )
    year_match = re.search(r"heizspiegel\s+(20\d{2})", html, flags=re.IGNORECASE)
    edition_year = int(year_match.group(1)) if year_match else datetime.now(timezone.utc).year
    return {
        "year": edition_year - 1,
        "edition": f"Heizspiegel {edition_year}",
        "source_url": url,
        "rows": rows,
    }
