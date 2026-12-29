import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-characters")

from app.database import Base
from app.heating import parse_dwd_csv, parse_dwd_stations, parse_heizspiegel_html
from app.main import (
    create_rental_object,
    fetch_dwd_settings_endpoint,
    fetch_heizspiegel_settings_endpoint,
    get_heating_settings_endpoint,
    update_dwd_settings_endpoint,
    update_heizspiegel_settings_endpoint,
    update_rental_object,
)
from app.models import User
from app.schemas import (
    DwdFetchInput,
    DwdMonthInput,
    DwdSettingsInput,
    HeizspiegelFetchInput,
    HeizspiegelRowInput,
    HeizspiegelSettingsInput,
    RentalObjectCreateInput,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def _make_admin(db):
    admin = User(username="heating-admin", password_hash="x", role="admin")
    db.add(admin)
    db.commit()
    return admin


SAMPLE_DWD_CSV = """# DWD VDI 3807
id;geoBreite;geoLaenge;Stationsname;Monat;Anzahl Tage;Monatsgradtage;Anzahl Heiztage
00433;52.4675;13.4021;Berlin-Tempelhof;202501;31;520.4;31
01270;50.9829;10.9608;Erfurt-Weimar;202501;31;540.6;31
"""

SAMPLE_HEIZSPIEGEL_HTML = """
<html>
  <title>Heizspiegel 2026 für Deutschland</title>
  <body>
    <table>
      <tr><th>Gebäudefläche</th><th>Energieträger</th><th>niedrig (kWh/m²)</th><th>mittel</th><th>erhöht</th><th>zu hoch</th></tr>
      <tr><td>100 – 250 m²</td><td>Erdgas</td><td>75</td><td>135</td><td>200</td><td>201</td></tr>
      <tr><td>251 – 500 m²</td><td>Fernwärme</td><td>60</td><td>115</td><td>165</td><td>166</td></tr>
    </table>
  </body>
</html>
"""


def test_rental_object_heated_area_sqm(db):
    admin = _make_admin(db)
    created = create_rental_object(
        RentalObjectCreateInput(
            name="Wohnung A",
            location="Berlin",
            street="Musterstr. 1",
            heated_area_sqm=85.5,
            heating_type="Wärmepumpe",
        ),
        _admin=admin,
        db=db,
    )
    assert created["heated_area_sqm"] == 85.5
    assert created["heating_type"] == "Wärmepumpe"

    updated = update_rental_object(
        created["id"],
        RentalObjectCreateInput(
            name="Wohnung A",
            location="Berlin",
            street="Musterstr. 1",
            heated_area_sqm=92.0,
            heating_type="Pellets",
        ),
        _admin=admin,
        db=db,
    )
    assert updated["heated_area_sqm"] == 92.0
    assert updated["heating_type"] == "Pellets"


def test_parse_dwd_csv_station_and_average():
    stations = parse_dwd_stations(SAMPLE_DWD_CSV)
    assert stations == [
        {"id": "00433", "name": "Berlin-Tempelhof"},
        {"id": "01270", "name": "Erfurt-Weimar"},
    ]

    deg, heat, name = parse_dwd_csv(SAMPLE_DWD_CSV, station_id="433")
    assert deg == 520.4
    assert heat == 31.0
    assert name == "Berlin-Tempelhof"

    avg_deg, avg_heat, avg_name = parse_dwd_csv(SAMPLE_DWD_CSV, station_id="")
    assert avg_deg == 530.5
    assert avg_heat == 31.0
    assert "Durchschnitt" in avg_name


def test_heating_settings_save_and_fetch(db, monkeypatch):
    admin = _make_admin(db)

    initial = get_heating_settings_endpoint(_admin=admin, db=db)
    assert len(initial["dwd"]["months"]) == 12
    assert len(initial["heizspiegel"]["rows"]) > 0

    saved_dwd = update_dwd_settings_endpoint(
        DwdSettingsInput(
            year=2025,
            station_id="433",
            station_name="Berlin-Tempelhof",
            months=[DwdMonthInput(month=1, degree_days=520.4, heating_days=31)],
        ),
        _admin=admin,
        db=db,
    )
    assert saved_dwd["year"] == 2025
    assert saved_dwd["months"][0]["degree_days"] == 520.4

    monkeypatch.setattr("app.heating._http_get_text", lambda _url, timeout=15: SAMPLE_DWD_CSV)
    fetched_dwd = fetch_dwd_settings_endpoint(DwdFetchInput(year=2025, station_id="433"), _admin=admin, db=db)
    assert fetched_dwd["station_name"] == "Berlin-Tempelhof"
    assert fetched_dwd["months"][0]["degree_days"] == 520.4

    rows = parse_heizspiegel_html(SAMPLE_HEIZSPIEGEL_HTML)
    assert len(rows) == 2
    assert rows[0]["energy_source"] == "Erdgas"
    assert rows[0]["medium"] == 135.0

    monkeypatch.setattr("app.heating._http_get_text", lambda _url, timeout=15: SAMPLE_HEIZSPIEGEL_HTML)
    fetched_spiegel = fetch_heizspiegel_settings_endpoint(
        HeizspiegelFetchInput(source_url="https://www.co2online.de/test"),
        _admin=admin,
        db=db,
    )
    assert fetched_spiegel["year"] == 2025
    assert fetched_spiegel["edition"] == "Heizspiegel 2026"
    assert len(fetched_spiegel["rows"]) == 2

    saved_spiegel = update_heizspiegel_settings_endpoint(
        HeizspiegelSettingsInput(
            year=2025,
            edition="Manuell",
            rows=[HeizspiegelRowInput(energy_source="Erdgas", area_class="100 – 250 m²", low=70, medium=130, high=190, very_high=191)],
        ),
        _admin=admin,
        db=db,
    )
    assert saved_spiegel["edition"] == "Manuell"
    assert len(saved_spiegel["rows"]) == 1
