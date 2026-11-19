"""Container startup script: applies Alembic migrations, auto-seeds if the database is empty (or SEED_ON_START=true), and launches Uvicorn."""
from __future__ import annotations

import os
import subprocess
import sys

from sqlalchemy import text

from app.core.database import engine


def main() -> None:
    print("[start] Applying Alembic migrations (alembic upgrade head)...", flush=True)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)

    seed_on_start = os.getenv("SEED_ON_START", "auto").strip().lower()
    needs_seed = False
    try:
        with engine.connect() as conn:
            emp_count = conn.scalar(text("SELECT count(*) FROM employees")) or 0
            if seed_on_start in ("true", "1", "yes") or (seed_on_start == "auto" and emp_count == 0):
                needs_seed = emp_count == 0
    except Exception as exc:
        print(f"[start] Could not check employees count: {exc}", flush=True)

    if needs_seed:
        print("[start] Empty database detected — running one-transaction seed loader (python -m scripts.seed)...", flush=True)
        subprocess.run([sys.executable, "-m", "scripts.seed"], check=True)
    else:
        print("[start] Database already seeded and ready.", flush=True)

    port = os.getenv("PORT", "8000")
    print(f"[start] Starting Uvicorn on 0.0.0.0:{port}...", flush=True)
    os.execvp(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", port],
    )


if __name__ == "__main__":
    main()
