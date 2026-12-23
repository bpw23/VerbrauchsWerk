import sys
import time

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
