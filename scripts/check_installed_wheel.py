"""Build and smoke-test the wheel in a standalone installation."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
UPGRADE_BASE = "1b7fd5eca3e1ef6559c07858f7e55552d705d1d7"
INSTALLED_ASSETS = """
import sys
from pathlib import Path

import stock_predict_mailer
from stock_predict_mailer.control.server import CONSOLE_ASSETS, STATIC
from stock_predict_mailer.operations.schema_models import catalogue

package = Path(stock_predict_mailer.__file__).resolve().parent
assert package.is_relative_to(Path(sys.prefix).resolve()), package
assets = [STATIC / filename for filename, _ in CONSOLE_ASSETS.values()]
assets.append(package.parent / "mcp_server" / "openapi_example.yaml")
assets.extend([STATIC / "vendor" / "cobe-2.1.0.js", package / "web" / "index.html"])
for asset in assets:
    assert asset.is_file() and asset.stat().st_size, asset
assert catalogue()
"""


def previous_wheel(folder, uv, env):
    """Build only the reviewed local commit. Never switch branches or fetch repositories."""
    previous, wheels, archive = folder / "source", folder / "previous", folder / "source.zip"
    subprocess.run(["git", "archive", "--format=zip", f"--output={archive}", UPGRADE_BASE],
                   cwd=ROOT, check=True, env=env)
    with zipfile.ZipFile(archive) as files:
        files.extractall(previous)
    if (previous / "uv.lock").read_bytes().replace(b"\r\n", b"\n") != (ROOT / "uv.lock").read_bytes().replace(b"\r\n", b"\n"):
        raise RuntimeError("两版依赖锁不同，需单独核对依赖升级")
    subprocess.run([*uv, "build", "--wheel", "--no-sources", "--out-dir", wheels], cwd=previous, env=env, check=True)
    wheel, = wheels.glob("*.whl")
    return wheel


def smoke(folder: Path, *, offline: bool, upgrade: bool = False) -> None:
    excluded = {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}
    env = {name: value for name, value in os.environ.items()
           if name.upper() not in excluded and not name.upper().startswith(("STOCK_PREDICT_MAILER_", "SPM_"))}
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    uv = ["uv", "--offline"] if offline else ["uv"]
    wheelhouse, install, demo = (folder / name for name in ("wheelhouse", "venv", "demo"))
    demo.mkdir()
    subprocess.run([*uv, "build", "--wheel", "--no-sources", "--out-dir", wheelhouse], cwd=ROOT, env=env, check=True)
    wheel, = wheelhouse.glob("*.whl")
    subprocess.run([*uv, "sync", "--locked", "--no-dev", "--no-install-project", "--python", sys.executable],
                   cwd=ROOT, env={**env, "UV_PROJECT_ENVIRONMENT": str(install)}, check=True)
    scripts = install / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = scripts / f"python{suffix}"
    installer = [*uv, "pip", "install", "--no-deps", "--python", python]
    if upgrade:
        old = previous_wheel(folder, uv, env)
        history = folder / "history"
        history.mkdir()
        verifier = [python, "-I", "-X", "utf8", ROOT / "scripts" / "installed_wheel_history.py"]
        subprocess.run([*installer, old], cwd=demo, env=env, check=True)
        # Pass the synthetic owners between isolated processes via pipes only.
        checkpoint = subprocess.run([*verifier, "seed"], cwd=history, env=env, check=True, stdout=subprocess.PIPE).stdout
        installer.append("--reinstall")
    subprocess.run([*installer, wheel], cwd=demo, env=env, check=True)
    if upgrade:
        for cycle, state in enumerate(("upgrade_available", "current"), start=1):
            subprocess.run([*verifier, "verify", state], cwd=history, env=env, check=True, input=checkpoint)
            print(f"升级检查通过 · {UPGRADE_BASE[:7]} · 第 {cycle} 次打开历史库")
        for action in ("adopt", "reopen"):
            subprocess.run([*verifier, action], cwd=history, env=env, check=True, input=checkpoint)

    def output(command, *args, code=0):
        completed = subprocess.run([scripts / (command + suffix), *args], cwd=demo, env=env,
                                   capture_output=True, text=True, encoding="utf-8", timeout=30)
        if completed.returncode != code:
            raise RuntimeError(f"{command} {args} exited {completed.returncode}:\n{completed.stdout}{completed.stderr}")
        return completed.stdout

    canonical, compatibility = "stock-research-workbench", "stock-predict-mailer"
    for variant in ("", "-crawler", "-crawler-verify", "-datamart"):
        for name in (canonical, compatibility):
            output(name + variant, "--help")
    version = output(canonical, "--version")
    assert version.startswith("Stock-Research-Workbench ")
    assert output(compatibility, "--version") == version

    config = json.loads(output(canonical, "init-config"))["config"]
    assert Path(config) == demo / "workbench.toml", config
    original = Path(config).read_bytes()
    collision = json.loads(output(compatibility, "init-config", code=2))
    assert collision["error"]["code"] == "CONFIG_EXISTS", collision
    assert Path(config).read_bytes() == original
    assert not (demo / "workspace").exists()
    run = json.loads(output(canonical, "--config", config, "run", "--send"))
    assert Path(run["report"]).is_file(), run
    assert run["mail"]["status"] == "simulated", run
    mail = json.loads(output(compatibility, "--config", config, "mail-status", run["mail"]["id"]))
    assert mail["status"] == "simulated", mail
    output("python", "-c", INSTALLED_ASSETS)
    print(f"Installed wheel passed: {wheel.name} ({version.strip()})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Use the local uv cache")
    parser.add_argument("--upgrade", action="store_true", help="从本地已核验主线 1b7fd5e 的安装包升级合成历史库")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="workbench-wheel-") as folder:
        smoke(Path(folder), offline=args.offline, upgrade=args.upgrade)


if __name__ == "__main__":
    main()
