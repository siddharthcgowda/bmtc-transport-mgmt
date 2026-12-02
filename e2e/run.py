"""Run the full end-to-end suite against an isolated copy of the system (Milestone 7).

    python e2e/run.py                 # everything: clone, build, start servers, both suites, clean up
    python e2e/run.py --only api      # only the pytest integration suite (no browser)
    python e2e/run.py --only browser  # only the Playwright browser suite
    python e2e/run.py --keep          # leave bmtc_e2e and the servers' logs for inspection
    python e2e/run.py --screenshots   # only (re)capture the documentation screenshots in docs/screenshots

Steps:
 1. clone the application databases into `bmtc_e2e` (MySQL + MongoDB) and create a throw-away admin
    with a random password that exists only in this process (stack.py);
 2. build the frontend (`npm run build`) and start Flask on :5001 (pointed at bmtc_e2e) and
    `vite preview` on :4174 (proxying /api to :5001) - the production build, as a user would get it;
 3. run the API/database integration tests (`e2e/integration`, pytest) and the browser tests
    (`e2e/tests`, Playwright);
 4. stop the servers and drop `bmtc_e2e` (unless --keep).

The application databases (`bmtc_ttmc`) are only read, never changed.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import stack  # noqa: E402

API_PORT = int(os.environ.get("E2E_API_PORT", "5001"))
WEB_PORT = int(os.environ.get("E2E_WEB_PORT", "4174"))
LOGS = HERE / "logs"


def wait_for(url: str, timeout: float = 60) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.5)
    raise SystemExit(f"timed out waiting for {url} (see {LOGS})")


def check_prerequisites() -> None:
    if not (REPO / "ml" / "artifacts" / "registry.json").exists():
        raise SystemExit("Trained models are missing: run `(cd ml && python -m bmtc_ml train)` first (README).")
    if not (REPO / "frontend" / "node_modules").exists():
        raise SystemExit("Frontend dependencies are missing: run `(cd frontend && npm ci)` first.")
    if not (HERE / "node_modules").exists():
        raise SystemExit("E2E dependencies are missing: run `(cd e2e && npm ci)` first.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["api", "browser"])
    ap.add_argument("--keep", action="store_true", help="keep bmtc_e2e after the run")
    ap.add_argument("--skip-build", action="store_true", help="reuse frontend/dist")
    ap.add_argument("--screenshots", action="store_true", help="capture docs/screenshots instead of testing")
    ap.add_argument("pytest_or_playwright_args", nargs="*")
    a = ap.parse_args()

    check_prerequisites()
    password = "e2e-" + secrets.token_urlsafe(18)
    LOGS.mkdir(exist_ok=True)
    print(f"[e2e] cloning bmtc_ttmc into {stack.E2E_DB} …", flush=True)
    t0 = time.time()
    stack.up(password)
    print(f"[e2e] databases ready in {time.time() - t0:.0f} s", flush=True)

    env = {**os.environ, "MYSQL_DATABASE": stack.E2E_DB, "MONGO_DATABASE": stack.E2E_DB, "FLASK_ENV": "development",
           "E2E_API": f"http://127.0.0.1:{API_PORT}/api", "E2E_BASE_URL": f"http://127.0.0.1:{WEB_PORT}",
           "E2E_ADMIN_USER": stack.E2E_ADMIN, "E2E_ADMIN_PASSWORD": password, "E2E_DATABASE": stack.E2E_DB,
           "VITE_PROXY_TARGET": f"http://127.0.0.1:{API_PORT}", "PYTHONUNBUFFERED": "1"}
    procs: list[subprocess.Popen] = []
    rc = 1
    try:
        need_browser = a.only != "api"
        if need_browser and not a.skip_build:
            print("[e2e] building the frontend …", flush=True)
            subprocess.run(["npm", "run", "build"], cwd=REPO / "frontend", check=True, stdout=subprocess.DEVNULL)
        api_log = open(LOGS / "api.log", "w")
        procs.append(subprocess.Popen([sys.executable, "-m", "flask", "--app", "backend.app", "run", "--port", str(API_PORT)],
                                      cwd=REPO, env=env, stdout=api_log, stderr=subprocess.STDOUT))
        if need_browser:
            web_log = open(LOGS / "web.log", "w")
            procs.append(subprocess.Popen(["npx", "vite", "preview", "--port", str(WEB_PORT), "--strictPort"],
                                          cwd=REPO / "frontend", env=env, stdout=web_log, stderr=subprocess.STDOUT))
        wait_for(f"http://127.0.0.1:{API_PORT}/api/health")
        if need_browser:
            wait_for(f"http://127.0.0.1:{WEB_PORT}/api/health")
        print("[e2e] servers up", flush=True)

        results = []
        if a.screenshots:
            print("[e2e] capturing documentation screenshots …", flush=True)
            results.append(subprocess.run(["npx", "playwright", "test", "--config", "playwright.screenshots.config.ts"],
                                          cwd=HERE, env=env).returncode)
        elif a.only in (None, "api"):
            print("[e2e] integration suite (pytest) …", flush=True)
            results.append(subprocess.run([sys.executable, "-m", "pytest", "e2e/integration", "-q",
                                           *(a.pytest_or_playwright_args if a.only == "api" else [])],
                                          cwd=REPO, env=env).returncode)
        if need_browser and not a.screenshots:
            print("[e2e] browser suite (Playwright) …", flush=True)
            results.append(subprocess.run(["npx", "playwright", "test",
                                           *(a.pytest_or_playwright_args if a.only == "browser" else [])],
                                          cwd=HERE, env=env).returncode)
        rc = max(results) if results else 0
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        if a.keep:
            print(f"[e2e] kept {stack.E2E_DB}; drop it with `python e2e/stack.py down`")
        else:
            stack.down()
            print(f"[e2e] dropped {stack.E2E_DB}")
    print("[e2e] PASSED" if rc == 0 else "[e2e] FAILED", flush=True)
    return rc


if __name__ == "__main__":
    if shutil.which("docker") is None:
        raise SystemExit("docker is required")
    sys.exit(main())
