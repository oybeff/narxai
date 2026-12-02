"""Auto-deploy on the lead PC: every push to origin/main updates the running server.

Runs the API from a separate git worktree (default ../narxai-deploy) so development in the
main checkout is never touched. Loop:
  git fetch -> if origin/main moved: reset the worktree to it -> pip / npm install only when
  requirements.txt / package-lock.json changed -> npm run build -> restart uvicorn.
If the build fails, the previous server keeps running and the failed commit is skipped until
the next push.

The database is shared with the dev checkout through NARXAI_DB (data/*.db is not in git).

Usage (from the dev checkout):
  .venv\\Scripts\\python scripts\\autodeploy.py            # loop forever
  .venv\\Scripts\\python scripts\\autodeploy.py --once     # one check, for testing
Env: DEPLOY_DIR, DEPLOY_INTERVAL_S (60), DEPLOY_PORT (8000).
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DEV = Path(__file__).resolve().parents[1]
DEPLOY = Path(os.getenv("DEPLOY_DIR", str(DEV.parent / "narxai-deploy")))
PY = DEV / ".venv" / "Scripts" / "python.exe"
PORT = int(os.getenv("DEPLOY_PORT", "8000"))
INTERVAL = float(os.getenv("DEPLOY_INTERVAL_S", "60"))
LOG = DEV / "data" / "processed" / "autodeploy.log"
NPM = shutil.which("npm") or "npm"

server: subprocess.Popen | None = None
failed_target = ""


def log(msg: str) -> None:
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


# the watcher runs under pythonw (no console); without this flag every git / npm / taskkill call
# pops up a console window on the desktop for a moment (git fetch runs every minute)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run(cmd: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", shell=(cmd[0] == NPM and os.name == "nt"), creationflags=NO_WINDOW)
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    return p


def git(*args: str, cwd: Path = DEPLOY) -> str:
    return run(["git", *args], cwd).stdout.strip()


def ensure_worktree() -> None:
    if (DEPLOY / ".git").exists():
        return
    log(f"creating worktree {DEPLOY}")
    run(["git", "fetch", "origin", "main"], DEV)
    run(["git", "worktree", "add", "--detach", str(DEPLOY), "origin/main"], DEV)
    if (DEV / ".env").exists():
        shutil.copy2(DEV / ".env", DEPLOY / ".env")


def changed(old: str, new: str, path: str) -> bool:
    if not old:
        return True
    return bool(git("diff", "--name-only", old, new, "--", path))


def build(old: str, new: str) -> None:
    if changed(old, new, "requirements.txt"):
        log("pip install -r requirements.txt")
        run([str(PY), "-m", "pip", "install", "-q", "-r", "requirements.txt"], DEPLOY)
    fe = DEPLOY / "frontend"
    if not (fe / "node_modules").exists() or changed(old, new, "frontend/package-lock.json"):
        log("npm ci")
        run([NPM, "ci", "--no-audit", "--no-fund"], fe)
    log("npm run build")
    run([NPM, "run", "build"], fe)


def healthy(timeout: float = 90) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/health", timeout=5) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def port_pids() -> list[int]:
    out = run(["netstat", "-ano", "-p", "TCP"], DEV, check=False).stdout
    pids = set()
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) >= 5 and parts[1].endswith(f"127.0.0.1:{PORT}") and parts[3] == "LISTENING":
            pids.add(int(parts[4]))
    return sorted(pids)


def restart() -> None:
    global server
    if server and server.poll() is None:
        server.terminate()
        try:
            server.wait(15)
        except subprocess.TimeoutExpired:
            server.kill()
    for pid in port_pids():  # a server started by hand before the watcher
        run(["taskkill", "/PID", str(pid), "/T", "/F"], DEV, check=False)
    env = {**os.environ, "NARXAI_DB": str(DEV / "data" / "narxai.db"), "PYTHONIOENCODING": "utf-8"}
    out = open(DEV / "data" / "processed" / "server.log", "a", encoding="utf-8")
    server = subprocess.Popen(
        [str(PY), "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=DEPLOY, env=env, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    log(f"server pid {server.pid} " + ("healthy" if healthy() else "NOT healthy, see server.log"))


def check(first: bool) -> None:
    global failed_target
    git("fetch", "-q", "origin", "main")
    current = git("rev-parse", "HEAD")
    target = git("rev-parse", "origin/main")
    if target == failed_target:
        target = current
    if current == target and not first:
        if server is not None and server.poll() is not None:
            log("server exited, restarting")
            restart()
        return
    if current != target:
        log(f"update {current[:7]} -> {target[:7]}: {git('log', '-1', '--format=%s', target)}")
        git("reset", "-q", "--hard", target)
    try:
        build(current if current != target else "", target)
    except RuntimeError as e:
        log(f"BUILD FAILED, keeping the old server: {e}")
        failed_target = target
        git("reset", "-q", "--hard", current)
        if server is None or server.poll() is not None:
            restart()
        return
    restart()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    ensure_worktree()
    log(f"watching origin/main every {INTERVAL:.0f}s, deploy dir {DEPLOY}")
    first = True
    while True:
        try:
            check(first)
            first = False
        except Exception as e:  # network blips, git lock files
            log(f"error: {e}")
        if a.once:
            return
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main())
