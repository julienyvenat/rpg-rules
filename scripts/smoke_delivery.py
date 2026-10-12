"""Smoke the installed wheel and Docker CLI arguments without a Docker daemon.

Run with Python 3.10+ from any directory. Dependencies are installed in a fresh
temporary venv; neither the checkout nor its editable install serves requests.
This checks packaging/runtime behavior, not the container or Traefik.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
EDITION = "dnd5e-srd-5.2.1"
TOOLS = {"list_editions", "search_rules", "get_section", "get_entity",
         "query_entities", "list_entity_types", "get_character_mechanics"}


def run(*args: str, cwd: Path) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def check_service(base: str) -> None:
    def get(path: str):
        with urllib.request.urlopen(base + path, timeout=10) as response:
            assert response.status == 200
            return json.load(response)

    def rpc(method: str, params: dict):
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        request = urllib.request.Request(base + "/mcp", json.dumps(payload).encode(),
            {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.load(response)
        assert "error" not in result, result
        return result["result"]

    assert get("/healthz")["status"] == "ok"
    assert get("/api/v1/editions")["data"][0]["id"] == EDITION
    api = f"/api/v1/editions/{EDITION}"
    entity = get(api + "/entities/spell/fireball?lang=fr")
    assert entity["data"]["id"] == "spell/fireball"
    assert entity["license"] == "CC-BY-4.0" and entity["attribution"]
    assert get(f"/api/v1/search?q=fireball&edition={EDITION}")["total"] > 0
    for version in ("1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.3.1"):
        assert get(api + f"/character-mechanics?version={version}")["data"]["version"] == version
    mechanics = get(api + "/character-mechanics?version=1.3.1&lang=fr")
    assert get(api + "/character-mechanics")["data"]["version"] == "1.3.1"
    schema = get("/api/openapi.json")
    assert api.replace(EDITION, "{edition}") + "/character-mechanics" in schema["paths"]
    for path, marker in (
        (f"/{EDITION}/spell/fireball?lang=fr", "Boule de feu"),
        ("/api/docs", "/static/swagger-ui-bundle.js"),
        ("/static/htmx.min.js", "htmx"),
        ("/static/rules.css", "body"),
        ("/static/swagger-ui-bundle.js", "SwaggerUIBundle"),
        ("/static/swagger-ui.css", ".swagger-ui"),
        ("/static/favicon.svg", "<svg"),
    ):
        with urllib.request.urlopen(base + path, timeout=10) as response:
            assert marker in response.read().decode(), path
    rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                       "clientInfo": {"name": "delivery-smoke", "version": "1"}})
    assert {tool["name"] for tool in rpc("tools/list", {})["tools"]} == TOOLS
    for name, arguments, expected in (
        ("get_entity", {"edition": EDITION, "type": "spell", "slug_or_name": "boule de feu", "lang": "fr"}, entity),
        ("get_character_mechanics", {"edition": EDITION, "version": "1.3.1", "lang": "fr"}, mechanics),
    ):
        result = rpc("tools/call", {"name": name, "arguments": arguments})
        assert not result.get("isError"), result
        assert result["structuredContent"] == expected
    resource = rpc("resources/read", {"uri": f"rules://{EDITION}/spell/fireball"})
    assert json.loads(resource["contents"][0]["text"])["data"]["id"] == "spell/fireball"


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="rpg-delivery-") as directory:
        root = Path(directory)
        source = root / "build-source"
        source.mkdir()
        for filename in ("pyproject.toml", "README.md"):
            shutil.copy2(ROOT / filename, source / filename)
        shutil.copytree(ROOT / "rpg_rules", source / "rpg_rules",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        wheels = root / "wheels"
        run(sys.executable, "-m", "pip", "wheel", "--no-deps",
            "--wheel-dir", str(wheels), str(source), cwd=root)
        wheel, = wheels.glob("rpg_rules-*.whl")
        environment = root / "venv"
        run(sys.executable, "-m", "venv", str(environment), cwd=root)
        python = environment / "bin/python"
        run(str(python), "-m", "pip", "install", str(wheel), cwd=root)
        app = root / "app"
        shutil.copytree(ROOT / "data", app / "data")
        readonly = list((app / "data").rglob("*")) + [app / "data", app]
        for path in readonly:
            path.chmod(0o555 if path.is_dir() else 0o444)
        runtime = root / "runtime"
        runtime.mkdir()
        db = runtime / "rules.sqlite"
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        origin = subprocess.check_output([str(python), "-c", "import rpg_rules; print(rpg_rules.__file__)"],
                                         cwd=app, env=env, text=True).strip()
        assert Path(origin).is_relative_to(environment), origin
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        command = [str(python), "-m", "rpg_rules.cli", "serve", "--host", "0.0.0.0",
                   "--port", str(port), "--data", str(app / "data"), "--db", str(db)]
        process = None
        try:
            with (root / "server.log").open("w+") as log:
                process = subprocess.Popen(command, cwd=app, env=env, stdout=log, stderr=log)
                base = f"http://127.0.0.1:{port}"
                deadline = time.monotonic() + 60
                while True:
                    if process.poll() is not None:
                        raise RuntimeError("Installed wheel service exited before readiness")
                    try:
                        with urllib.request.urlopen(base + "/api/v1/editions", timeout=1):
                            break
                    except (urllib.error.URLError, TimeoutError):
                        if time.monotonic() >= deadline:
                            raise RuntimeError("Installed wheel service did not become ready")
                        time.sleep(0.2)
                check_service(base)
                assert db.is_file() and not list(app.rglob("*.sqlite*"))
                print("PASS: installed wheel, Docker CLI, read-only data, temporary SQLite/FTS, REST/MCP, catalogue 1.3.1 and web assets", flush=True)
        except Exception:
            print((root / "server.log").read_text(), file=sys.stderr)
            raise
        finally:
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            for path in readonly:
                path.chmod(0o755 if path.is_dir() else 0o644)


if __name__ == "__main__":
    main()
