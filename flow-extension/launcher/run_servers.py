from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

LAUNCHER_DIR = Path(__file__).resolve().parent
EXT_DIR = LAUNCHER_DIR.parent
WORKSPACES_ROOT = EXT_DIR.parent
YT_DIR = WORKSPACES_ROOT / "yt-downloader"
IG_DIR = WORKSPACES_ROOT / "ig-downloader"
TT_DIR = WORKSPACES_ROOT / "tt-downloader"

LOG_PATH = LAUNCHER_DIR / "servers.log"
PID_PATH = LAUNCHER_DIR / "servers.pid"
MAX_LOG_BYTES = 1_500_000


def rotate_log_if_needed() -> None:
    try:
        if LOG_PATH.is_file() and LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            bak = LAUNCHER_DIR / "servers.log.1"
            if bak.is_file():
                bak.unlink()
            LOG_PATH.replace(bak)
    except OSError:
        pass


def log_line(msg: str) -> None:
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        rotate_log_if_needed()
        with LOG_PATH.open("a", encoding="utf-8", errors="replace") as f:
            f.write(line + "\n")
    except OSError:
        pass


def is_port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) == 0


def probe_service_health(port: int, expected_app_substr: str, timeout: float = 2.5) -> str:
    """Return 'ok' if our service answers, 'other' if another HTTP app answers, or 'down'."""
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return "other"
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            app_name = str(payload.get("app_name") or "")
            if expected_app_substr.lower() in app_name.lower():
                return "ok"
            return "other"
    except Exception:
        return "other" if is_port_open(port) else "down"


def find_python(project_dir: Path) -> str:
    if os.name == "nt":
        venv_py = project_dir / ".venv" / "Scripts" / "python.exe"
    else:
        venv_py = project_dir / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable


def _is_windows_pid_alive(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            text=True,
            errors="ignore",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return str(pid) in out
    except Exception:
        return False


def stop_existing_flow_processes() -> None:
    """Stop only previous FlowDownloader supervisor and TubeFlow/InstaFlow/TikFlow server processes."""
    my_pid = os.getpid()
    my_ppid = os.getppid() if hasattr(os, "getppid") else 0
    safe_pids = {p for p in (my_pid, my_ppid) if p > 0}
    pids: set[int] = set()

    if PID_PATH.is_file():
        try:
            old_pid = int(PID_PATH.read_text(encoding="utf-8").strip())
            if old_pid not in safe_pids:
                pids.add(old_pid)
        except Exception:
            pass

    if os.name == "nt":
        ps_cmd = (
            "Get-CimInstance Win32_Process | Where-Object { "
            "$_.Name -match '^python' -and "
            "($_.CommandLine -match 'run_servers\\.py' -or "
            "($_.CommandLine -match 'server\\.py' -and $_.CommandLine -match 'yt-downloader|ig-downloader|tt-downloader')) "
            "} | ForEach-Object { $_.ProcessId }"
        )
        try:
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                text=True,
                errors="ignore",
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for line in out.splitlines():
                line = line.strip()
                if line.isdigit():
                    pid_val = int(line)
                    if pid_val not in safe_pids:
                        pids.add(pid_val)
        except Exception:
            pass

        for pid in sorted(pids):
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        if pids:
            time.sleep(0.8)


def _spawn_server(label: str, proj_dir: Path, creation_flags: int, log_file: object) -> subprocess.Popen[bytes]:
    py_exe = find_python(proj_dir)
    log_line(f"[iniciando] {label}...")
    return subprocess.Popen(
        [py_exe, "-u", "server.py"],
        cwd=str(proj_dir),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        creationflags=creation_flags,
    )


def _terminate_proc(proc: subprocess.Popen[bytes] | None) -> None:
    if not proc or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=4)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description="FlowDownloader persistent server supervisor")
    parser.add_argument("--restart", action="store_true", help="Restart any existing FlowDownloader servers")
    args = parser.parse_args()

    if args.restart:
        stop_existing_flow_processes()
    elif PID_PATH.is_file():
        try:
            existing_pid = int(PID_PATH.read_text(encoding="utf-8").strip())
            if _is_windows_pid_alive(existing_pid):
                log_line(f"Supervisor já ativo (PID {existing_pid}). Saindo.")
                return 0
        except Exception:
            pass

    try:
        PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass

    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    targets = [
        {"label": "TubeFlow (YouTube :8765)", "dir": YT_DIR, "port": 8765, "app": "TubeFlow"},
        {"label": "InstaFlow (Instagram :8766)", "dir": IG_DIR, "port": 8766, "app": "InstaFlow"},
        {"label": "TikFlow (TikTok :8767)", "dir": TT_DIR, "port": 8767, "app": "TikFlow"},
    ]

    rotate_log_if_needed()
    log_handle = LOG_PATH.open("a", encoding="utf-8", errors="replace")

    managed: list[dict[str, object]] = []
    for item in targets:
        proj_dir: Path = item["dir"]  # type: ignore[assignment]
        port: int = item["port"]  # type: ignore[assignment]
        app_substr: str = item["app"]  # type: ignore[assignment]
        label: str = item["label"]  # type: ignore[assignment]

        if not proj_dir.is_dir():
            log_line(f"[aviso] Pasta não encontrada: {proj_dir}")
            continue

        health = probe_service_health(port, app_substr)
        if health == "ok":
            log_line(f"[ok] {label} já está saudável na porta {port}.")
            managed.append({
                **item,
                "proc": None,
                "started_at": time.monotonic(),
                "next_retry_at": 0.0,
                "fails": 0,
                "health_fails": 0,
                "external": True,
            })
            continue
        if health == "other":
            log_line(f"[aviso] Porta {port} em uso por outro processo; tentando iniciar {label} mesmo assim.")

        proc = _spawn_server(label, proj_dir, creation_flags, log_handle)
        managed.append({
            **item,
            "proc": proc,
            "started_at": time.monotonic(),
            "next_retry_at": 0.0,
            "fails": 0,
            "health_fails": 0,
            "external": False,
        })

    if not managed:
        log_line("Nenhum serviço configurado para iniciar.")
        return 0

    stopping = False

    def _handle_stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    log_line("Supervisor FlowDownloader ativo com auto-recuperação (portas 8765, 8766, 8767).")
    last_health_check = time.monotonic()

    try:
        while not stopping:
            time.sleep(2.0)
            now = time.monotonic()

            for entry in managed:
                if entry.get("external"):
                    continue
                proc = entry.get("proc")  # type: ignore[assignment]
                if proc is not None:
                    code = proc.poll()
                    if code is not None:
                        uptime = now - float(entry.get("started_at", now))
                        fails = 1 if uptime > 30 else int(entry.get("fails", 0)) + 1
                        backoff = min(15.0, 2.0 * fails)
                        entry["fails"] = fails
                        entry["proc"] = None
                        entry["next_retry_at"] = now + backoff
                        log_line(
                            f"[alerta] {entry['label']} encerrou (código {code}). Reiniciando em {backoff:.0f}s..."
                        )
                elif now >= float(entry.get("next_retry_at", 0.0)):
                    entry["proc"] = _spawn_server(
                        str(entry["label"]),
                        entry["dir"],  # type: ignore[arg-type]
                        creation_flags,
                        log_handle,
                    )
                    entry["started_at"] = now
                    entry["health_fails"] = 0

            if now - last_health_check >= 12.0:
                last_health_check = now
                for entry in managed:
                    port = int(entry["port"])  # type: ignore[arg-type]
                    app_substr = str(entry["app"])
                    status = probe_service_health(port, app_substr, timeout=3.0)
                    if status == "ok":
                        entry["health_fails"] = 0
                        if now - float(entry.get("started_at", now)) > 60:
                            entry["fails"] = 0
                    elif not entry.get("external"):
                        # Give fresh spawns 12s grace period to boot uvicorn
                        if now - float(entry.get("started_at", now)) < 12.0:
                            continue
                        hf = int(entry.get("health_fails", 0)) + 1
                        entry["health_fails"] = hf
                        if hf >= 3:
                            log_line(
                                f"[watchdog] {entry['label']} sem resposta após 3 checagens. Reiniciando..."
                            )
                            _terminate_proc(entry.get("proc"))  # type: ignore[arg-type]
                            entry["proc"] = _spawn_server(
                                str(entry["label"]),
                                entry["dir"],  # type: ignore[arg-type]
                                creation_flags,
                                log_handle,
                            )
                            entry["started_at"] = time.monotonic()
                            entry["health_fails"] = 0
    finally:
        for entry in managed:
            proc = entry.get("proc")  # type: ignore[assignment]
            if proc is not None and not entry.get("external"):
                log_line(f"[encerrando] {entry['label']}...")
                _terminate_proc(proc)
        try:
            if PID_PATH.is_file() and PID_PATH.read_text(encoding="utf-8").strip() == str(os.getpid()):
                PID_PATH.unlink()
        except OSError:
            pass
        try:
            log_handle.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
