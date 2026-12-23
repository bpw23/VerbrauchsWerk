import os
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path


def _clean_step(raw: str) -> str | None:
    line = raw.strip()
    if not line:
        return None
    if line.startswith(("┌", "└")) and line.endswith(("┐", "┘")):
        return None
    if line.startswith("│") and line.endswith("│"):
        line = line[1:-1].strip()
    if not line or set(line) <= {"─"}:
        return None
    return line


def _progress_marker(raw: str) -> tuple[int, str] | None:
    parts = raw.strip().split("|", 3)
    if len(parts) != 4 or parts[0] != "UPDATE_PROGRESS":
        return None
    try:
        progress = int(parts[1])
    except ValueError:
        return None
    label = parts[3].strip()
    if not parts[2].strip() or not label or not 0 <= progress <= 100:
        return None
    return progress, label


class UpdateJobManager:
    def __init__(self, command: list[str] | None = None, state_dir: Path | None = None):
        self._command = command
        self._state_dir = state_dir or Path(
            os.getenv("UPDATE_JOB_DIR", "/var/lib/mieterstrom/update-jobs")
        )
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._active_job: str | None = None

    def _default_command(self, create_backups: bool, update_packages: bool) -> list[str]:
        script = os.getenv("UPDATE_SCRIPT", "/opt/mieterstrom/deploy/update-debian.sh")
        if not Path(script).is_file():
            raise RuntimeError(f"Update-Skript nicht gefunden: {script}")
        command = [script, "--full" if update_packages else "--app-only"]
        if not create_backups:
            command.append("--no-backup")
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            if not shutil.which("sudo"):
                raise RuntimeError("sudo wird für das Update auf dem Server benötigt.")
            command = ["sudo", "-n", *command]
        return command

    @staticmethod
    def _public_job(job: dict) -> dict:
        return {
            "id": job["id"],
            "status": job["status"],
            "steps": list(job["steps"]),
            "current_step": job["current_step"],
            "progress": job["progress"],
            "returncode": job["returncode"],
            "error": job["error"],
        }

    def start(self, *, create_backups: bool = True, update_packages: bool = False) -> dict:
        with self._lock:
            if self._active_job:
                active = self._jobs.get(self._active_job)
                if active and active["status"] == "running":
                    raise RuntimeError("Ein Update läuft bereits.")
            command = self._command or self._default_command(create_backups, update_packages)
            job_id = uuid.uuid4().hex
            job = {
                "id": job_id,
                "status": "running",
                "steps": [],
                "current_step": "Update wird gestartet",
                "progress": 0,
                "structured": False,
                "returncode": None,
                "error": None,
            }
            self._jobs[job_id] = job
            self._active_job = job_id
            try:
                self._state_dir.mkdir(parents=True, exist_ok=True)
                log_path = self._state_dir / f"{job_id}.log"
                with log_path.open("w", encoding="utf-8") as output:
                    process = subprocess.Popen(
                        command,
                        stdout=output,
                        stderr=subprocess.STDOUT,
                    )
            except Exception as exc:
                job["status"] = "failed"
                job["error"] = str(exc)
                self._active_job = None
                raise RuntimeError(f"Update konnte nicht gestartet werden: {exc}") from exc
            threading.Thread(
                target=self._consume,
                args=(job_id, process, log_path),
                daemon=True,
            ).start()
            return self._public_job(job)

    def _consume(self, job_id: str, process: subprocess.Popen, log_path: Path) -> None:
        try:
            with log_path.open("r", encoding="utf-8", errors="replace") as reader:
                while True:
                    line = reader.readline()
                    if line:
                        marker = _progress_marker(line)
                        if marker:
                            progress, label = marker
                            with self._lock:
                                job = self._jobs[job_id]
                                job["structured"] = True
                                job["progress"] = progress
                                job["current_step"] = label
                                if not job["steps"] or job["steps"][-1] != label:
                                    job["steps"].append(label)
                            continue
                        step = _clean_step(line)
                        if step:
                            with self._lock:
                                job = self._jobs[job_id]
                                if not job["structured"]:
                                    job["current_step"] = step
                                    if not job["steps"] or job["steps"][-1] != step:
                                        job["steps"].append(step)
                        continue
                    if process.poll() is not None:
                        break
                    time.sleep(0.1)
            returncode = process.wait()
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"Update exit code: {returncode}\n")
            with self._lock:
                job = self._jobs[job_id]
                job["returncode"] = returncode
                job["status"] = "completed" if returncode == 0 else "failed"
                if returncode == 0:
                    job["progress"] = 100
                    job["current_step"] = "Update abgeschlossen"
                    if job["structured"] and (not job["steps"] or job["steps"][-1] != "Update abgeschlossen"):
                        job["steps"].append("Update abgeschlossen")
                else:
                    job["error"] = f"Update-Skript wurde mit Fehlercode {returncode} beendet."
        except Exception as exc:
            with self._lock:
                job = self._jobs[job_id]
                job["status"] = "failed"
                job["error"] = str(exc)
        finally:
            with self._lock:
                if self._active_job == job_id:
                    self._active_job = None

    def log_path(self, job_id: str) -> Path | None:
        try:
            if uuid.UUID(job_id).hex != job_id:
                return None
        except (ValueError, AttributeError):
            return None
        path = self._state_dir / f"{job_id}.log"
        return path if path.is_file() else None

    def status(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._public_job(job) if job else None
