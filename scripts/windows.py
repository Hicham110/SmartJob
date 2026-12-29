"""Lance SmartJob au premier plan depuis le terminal, avec des journaux par service."""
from __future__ import annotations

import argparse
from contextlib import ExitStack, suppress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener
import venv

ROOT = Path(__file__).resolve().parents[1]
JAVA_PROJECT = ROOT / "jade-mas"
LOGS = ROOT / "logs"
WINDOWS = os.name == "nt"
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
OPENER = build_opener(ProxyHandler({}))


def run(args: list[str | Path], cwd: Path = ROOT) -> None:
    subprocess.run([str(item) for item in args], cwd=cwd, check=True)


def jdk_tool(tool: str) -> Path:
    exe = tool + (".exe" if WINDOWS else "")
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home.strip('"')) / "bin" / exe
        if candidate.is_file():
            return candidate
    path = shutil.which(exe)
    if path:
        return Path(path)
    if WINDOWS:
        for pattern in ("Eclipse Adoptium/jdk-*/bin", "Microsoft/jdk-*/bin",
                        "Java/jdk-*/bin"):
            for folder in sorted(Path(os.environ.get("ProgramFiles", r"C:\Program Files")).glob(pattern),
                                 reverse=True):
                if (folder / exe).is_file():
                    return folder / exe
    raise RuntimeError("JDK 17+ introuvable. Installe le JDK (Java), puis rouvre VS Code.")


def compile_agents() -> None:
    javac = jdk_tool("javac")
    jar = jdk_tool("jar")
    build = JAVA_PROJECT / "build"
    classes = build / "classes"
    if classes.exists():
        shutil.rmtree(classes)
    classes.mkdir(parents=True)
    sources = sorted((JAVA_PROJECT / "src/main/java").rglob("*.java"))
    # Les chemins relatifs gardent le fichier d'arguments compatible avec les dossiers Windows.
    args = build / "smartjob-javac.args"
    args.write_text("".join(f'"{path.relative_to(JAVA_PROJECT).as_posix()}"\n' for path in sources),
                    encoding="ascii")
    run([javac, "-encoding", "UTF-8", "--release", "17", "-cp", "lib/*",
         "-d", "build/classes", "@build/smartjob-javac.args"], cwd=JAVA_PROJECT)
    run([jar, "--create", "--file", "build/smartjob-mas.jar",
         "--main-class", "com.smartjob.mas.SmartJobPlatform", "-C", "build/classes", "."],
        cwd=JAVA_PROJECT)


def prepare_environment() -> None:
    dotenv = ROOT / ".env"
    if not dotenv.exists():
        template = (ROOT / ".env.example").read_text(encoding="utf-8")
        defaults = {
            "DATABASE_URL": "sqlite:///./data/smartjob.db",
            "TEST_DATABASE_URL": "sqlite:///./data/smartjob-test.db",
        }
        for name, value in defaults.items():
            template = re.sub(rf"^{name}=.*$", f"{name}={value}", template, flags=re.MULTILINE)
        dotenv.write_text(template, encoding="utf-8")
    else:
        content = dotenv.read_bytes()
        previous_default = rb"(?m)^JOB_SOURCES=remotive,arbeitnow,themuse,local(?:,greenhouse,lever,ashby)?(?=\r?$)"
        updated = re.sub(previous_default,
                         b"JOB_SOURCES=smartrecruiters,remotive,arbeitnow,themuse,local,greenhouse,lever,ashby", content)
        if content != updated:
            dotenv.write_bytes(updated)
    (ROOT / "data").mkdir(exist_ok=True)


def setup(models: bool) -> None:
    if sys.version_info[:2] < (3, 10) or sys.version_info[:2] > (3, 13):
        raise RuntimeError("Utilise Python 3.10 à 3.13. Python 3.12 est recommandé.")
    jdk_tool("javac")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    run([PYTHON, "-m", "pip", "install", "-r", "requirements.txt"])
    if models:
        for model in ("fr_core_news_sm", "en_core_web_sm"):
            run([PYTHON, "-m", "spacy", "download", model])
    prepare_environment()
    compile_agents()
    run([PYTHON, "database/init_db.py"])
    print("\nInstallation OK. Lance maintenant : .\\SmartJob-Windows.cmd start", flush=True)


def load_service_settings(env: dict[str, str]) -> dict[str, str]:
    from dotenv import dotenv_values

    values = dotenv_values(ROOT / ".env", encoding="utf-8-sig")
    keys = {"BACKEND_PORT": "8000", "JADE_GATEWAY_PORT": "8090", "JADE_PORT": "1099"}
    ports = {}
    for key, default in keys.items():
        value = env.get(key) or values.get(key) or default
        if not value.isdecimal() or not 1 <= int(value) <= 65535:
            raise RuntimeError(f"{key} doit être un port entre 1 et 65535.")
        ports[key] = str(int(value))
    if len(set(ports.values())) != len(ports):
        raise RuntimeError("Les ports BACKEND_PORT, JADE_GATEWAY_PORT et JADE_PORT doivent être distincts.")
    return ports


def ensure_ports_available(ports: dict[str, str]) -> None:
    for name, port in ports.items():
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", int(port)))
            except OSError as exc:
                raise RuntimeError(f"Le port {port} ({name}) est déjà occupé. "
                                   "Ferme le service qui l'utilise ou change ce port dans .env.") from exc


def wait_ready(process: subprocess.Popen, name: str, url: str, log: Path) -> None:
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        if process.poll() is not None:
            break
        try:
            with OPENER.open(url, timeout=2) as response:
                health = json.load(response)
                if health.get("status") == "ok" and (name != "backend" or health.get("database") is True):
                    return
        except (URLError, TimeoutError, ValueError):
            pass
        time.sleep(0.4)
    raise RuntimeError(f"{name} n'a pas démarré. Consulte {log.relative_to(ROOT)}.")


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if WINDOWS:
        with suppress(OSError):
            process.send_signal(signal.CTRL_BREAK_EVENT)
        try:
            process.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    if process.poll() is None:
        process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def start() -> None:
    jar = JAVA_PROJECT / "build/smartjob-mas.jar"
    if not (ROOT / "interface-react" / "dist" / "index.html").is_file():
        raise RuntimeError("Interface React manquante. Réextrais l’archive SmartJob React.")
    if not PYTHON.exists() or not (ROOT / ".env").exists() or not jar.exists():
        raise RuntimeError("Commence par : .\\SmartJob-Windows.cmd setup")
    if Path(sys.prefix).resolve() != VENV.resolve():
        raise RuntimeError("Lance le projet via .\\SmartJob-Windows.cmd start.")
    prepare_environment()
    java = jdk_tool("java")
    LOGS.mkdir(exist_ok=True)
    env = os.environ.copy()
    ports = load_service_settings(env)
    ensure_ports_available(ports)

    backend_url = f"http://127.0.0.1:{ports['BACKEND_PORT']}"
    jade_url = f"http://127.0.0.1:{ports['JADE_GATEWAY_PORT']}"
    package_paths = ("config", "database", "python-ai", "backend", "interface")
    env.update(ports)
    existing_no_proxy = env.get("NO_PROXY") or env.get("no_proxy")
    no_proxy = ",".join(filter(None, [existing_no_proxy, "127.0.0.1", "localhost"]))
    env["NO_PROXY"] = env["no_proxy"] = no_proxy
    env.update(
        PYTHONPATH=os.pathsep.join(str(ROOT / name) for name in package_paths),
        PYTHONUTF8="1",
        PYTHONUNBUFFERED="1",
        BACKEND_HOST="127.0.0.1",
        SMARTJOB_BACKEND_URL=backend_url,
        JADE_GATEWAY_URL=jade_url,
    )
    services = [
        ("backend", [PYTHON, "-m", "uvicorn", "smartjob_backend.main:app",
                     "--host", "127.0.0.1", "--port", ports["BACKEND_PORT"]], f"{backend_url}/health"),
        ("jade", [java, "-Dfile.encoding=UTF-8", f"-Dsmartjob.home={ROOT}",
                  "-Djava.util.logging.config.file=jade-mas/logging.properties",
                  "-cp", os.pathsep.join(("jade-mas/build/smartjob-mas.jar", "jade-mas/lib/*")),
                  "com.smartjob.mas.SmartJobPlatform"], f"{jade_url}/health"),
    ]

    with ExitStack() as stack:
        processes = []
        for name, command, health in services:
            print(f"Démarrage de {name}...", flush=True)
            log = LOGS / f"{name}.out"
            output = stack.enter_context(log.open("wb"))
            process = subprocess.Popen([str(item) for item in command], cwd=ROOT, env=env,
                                       stdout=output, stderr=subprocess.STDOUT,
                                       creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0)
            stack.callback(stop_process, process)
            processes.append((name, process))
            wait_ready(process, name, health, log)
        print(f"\nSmartJob React est démarré : {backend_url}", flush=True)
        print(f"API : {backend_url}/docs | JADE : {jade_url}/health", flush=True)
        print("Laisse ce terminal ouvert. Ctrl+C pour arrêter FastAPI et JADE.", flush=True)
        while True:
            for name, process in processes:
                if process.poll() is not None:
                    raise RuntimeError(f"{name} s'est arrêté. Consulte logs/{name}.out.")
            time.sleep(0.5)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "start"), nargs="?", default="start")
    parser.add_argument("--models", action="store_true", help="Installe aussi les modèles spaCy FR et EN.")
    args = parser.parse_args()
    try:
        if args.action == "setup":
            setup(args.models)
        else:
            start()
    except KeyboardInterrupt:
        print("\nSmartJob arrêté.", flush=True)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
