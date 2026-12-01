"""Single-command launcher: seeds SQLite DB (if empty) and runs FastAPI + Streamlit."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

from scripts.seed_db import seed_database, seed_sample_tickets
from ticketpilot.config import get_settings
from ticketpilot.db.engine import create_db_engine, get_session_factory, init_db


def main() -> None:
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    factory = get_session_factory(engine)
    with factory() as session:
        counts = seed_database(session, reset=False)
        demo_tickets = seed_sample_tickets(session)
    engine.dispose()
    if counts["customers"] > 0:
        print(f"[start] Seeded database: {counts}")
    else:
        print("[start] Commerce database already seeded; skipping seed.")
    if demo_tickets > 0:
        print(f"[start] Seeded {demo_tickets} sample tickets, escalations, and traces for UI.")

    env = os.environ.copy()
    env.setdefault("TICKETPILOT_API_URL", f"http://{settings.api_host}:{settings.api_port}")

    api_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "api.main:app",
        "--host",
        settings.api_host,
        "--port",
        str(settings.api_port),
    ]
    ui_cmd = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        "ui/app.py",
        "--server.port",
        str(settings.ui_port),
        "--server.headless",
        "true",
    ]

    print(f"[start] Starting FastAPI on http://{settings.api_host}:{settings.api_port}")
    api_proc = subprocess.Popen(api_cmd, env=env)
    time.sleep(1.5)
    print(f"[start] Starting Streamlit UI on http://localhost:{settings.ui_port}")
    ui_proc = subprocess.Popen(ui_cmd, env=env)

    def _shutdown(*_args) -> None:
        for proc in (ui_proc, api_proc):
            if proc.poll() is None:
                proc.terminate()
        for proc in (ui_proc, api_proc):
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    while True:
        if api_proc.poll() is not None or ui_proc.poll() is not None:
            _shutdown()
        time.sleep(1.0)


if __name__ == "__main__":
    main()
