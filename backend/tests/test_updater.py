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
