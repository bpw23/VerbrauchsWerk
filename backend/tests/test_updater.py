import json
import sys
import time
from unittest.mock import Mock

from app.updater import UpdateJobManager


def wait_for_job(manager, job_id):
    for _ in range(100):
        job = manager.status(job_id)
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("Update-Job wurde nicht abgeschlossen")


def test_update_job_filters_box_frames_and_completes(tmp_path):
    manager = UpdateJobManager(state_dir=tmp_path, command=[
        sys.executable,
        "-c",
        "import sys; sys.stdout.reconfigure(encoding='utf-8'); print('Creating backup'); print('┌────┐'); print('│ Fetching source │'); print('Update complete')",
    ])

    started = manager.start()
    result = wait_for_job(manager, started["id"])

    assert result["status"] == "completed"
    assert result["returncode"] == 0
    assert result["steps"] == ["Creating backup", "Fetching source", "Update complete"]
    assert result["current_step"] == "Update abgeschlossen"
    assert result["progress"] == 100
    assert "Creating backup" in (tmp_path / f"{started['id']}.log").read_text(encoding="utf-8")


def test_update_job_exposes_structured_progress_and_detailed_log(tmp_path, monkeypatch):
    manager = UpdateJobManager(state_dir=tmp_path, command=[
        sys.executable,
        "-c",
        "print('UPDATE_PROGRESS|40|2026-01-01T12:00:00+00:00|Quellcode laden'); "
        "print('Detail output'); "
        "print('UPDATE_PROGRESS|100|2026-01-01T12:01:00+00:00|Update abgeschlossen')",
    ])

    started = manager.start()
    result = wait_for_job(manager, started["id"])

    assert result["steps"] == ["Quellcode laden", "Update abgeschlossen"]
    assert result["current_step"] == "Update abgeschlossen"
    assert result["progress"] == 100
    log_path = tmp_path / f"{started['id']}.log"
    log_content = log_path.read_text(encoding="utf-8")
    assert "Detail output" in log_content
    assert "UPDATE_PROGRESS|40|2026-01-01T12:00:00+00:00|Quellcode laden" in log_content
    assert "Update exit code: 0" in log_content
    assert manager.log_path(started["id"]) == log_path
    assert manager.log_path("../invalid") is None

    monkeypatch.setenv("SECRET_KEY", "test-secret-key-with-at-least-32-characters")
    from app import main
    monkeypatch.setattr(main, "update_jobs", manager)
    response = main.get_software_update_job_log(started["id"], None)
    assert response.path == log_path
    assert f"verbrauchswerk-update-{started['id']}.log" in response.headers["content-disposition"]


def test_default_command_forwards_backup_and_package_options(tmp_path, monkeypatch):
    script = tmp_path / "update.sh"
    script.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    monkeypatch.setenv("UPDATE_SCRIPT", str(script))
    monkeypatch.setattr("app.updater.os.geteuid", lambda: 0, raising=False)
    manager = UpdateJobManager(state_dir=tmp_path)

    assert manager._default_command(create_backups=True, update_packages=False) == [
        str(script), "--app-only",
    ]
    assert manager._default_command(create_backups=False, update_packages=False) == [
        str(script), "--app-only", "--no-backup",
    ]
    assert manager._default_command(create_backups=True, update_packages=True) == [
        str(script), "--full",
    ]
    assert manager._default_command(create_backups=False, update_packages=True) == [
        str(script), "--full", "--no-backup",
    ]


def test_software_update_input_defaults():
    from app.schemas import SoftwareUpdateRunInput

    data = SoftwareUpdateRunInput.model_validate({
        "confirm_update": True,
        "confirm_release_notes": True,
    })

    assert data.create_backups is True
    assert data.update_packages is False


def test_update_endpoint_forwards_options(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-with-at-least-32-characters")
    from app import main
    from app.schemas import SoftwareUpdateRunInput

    monkeypatch.setattr(main, "_software_update", lambda db: {"available": True})
    captured = {}

    def start(**options):
        captured.update(options)
        return {"id": "update-job"}

    monkeypatch.setattr(main.update_jobs, "start", start)
    data = SoftwareUpdateRunInput.model_validate({
        "confirm_update": True,
        "confirm_release_notes": True,
        "create_backups": False,
        "update_packages": True,
    })

    assert main.run_software_update(data, None, None) == {"id": "update-job"}
    assert captured == {"create_backups": False, "update_packages": True}


def test_software_update_rechecks_when_cached_version_is_stale(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-with-at-least-32-characters")
    from app import main

    cached_result = {
        "available": True,
        "current_version": "0.1.23",
        "latest_version": "0.1.24",
    }
    monkeypatch.setattr(
        main,
        "_metadata_text",
        lambda db, key: json.dumps({
            "checked_at": main.utc_now().isoformat(),
            "result": cached_result,
        }),
    )
    monkeypatch.setattr(main, "_load_app_version", lambda: "0.1.24")
    calls = []

    def github_json(path):
        calls.append(path)
        return [{
            "tag_name": "v0.1.24",
            "html_url": "https://example.invalid/release",
            "body": "",
        }]

    monkeypatch.setattr(main, "_github_json", github_json)
    monkeypatch.setattr(main, "_set_metadata", lambda db, key, value: None)

    result = main._software_update(Mock())

    assert calls == ["/releases?per_page=1"]
    assert result["current_version"] == "0.1.24"
    assert result["available"] is False
