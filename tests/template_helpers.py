"""Render chezmoi sources without touching the real destination or persistent state."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHEZMOI = shutil.which("chezmoi")


def render_template(path, arch="arm64", env=None):
    if not CHEZMOI:
        raise unittest.SkipTest("chezmoi is required")
    with tempfile.TemporaryDirectory(prefix="chezmoi-render-") as directory:
        temporary = Path(directory)
        home = temporary / "home"
        home.mkdir()
        config = temporary / "config.toml"
        config.write_text("")
        environment = dict(os.environ, HOME=str(home)) if env is None else env
        return subprocess.run(
            [CHEZMOI, "--no-tty", "--config", str(config), "--source", str(ROOT),
             "--destination", str(home), "--cache", str(temporary / "cache"),
             "--persistent-state", str(temporary / "state"),
             "--override-data", json.dumps({"chezmoi": {"arch": arch}}), "execute-template"],
            input=(ROOT / path).read_text(), env=environment,
            capture_output=True, text=True, check=True, timeout=15,
        ).stdout


def template_module(name, path, arch="arm64"):
    module = types.ModuleType(name)
    module.__file__ = str(ROOT / path)
    exec(compile(render_template(path, arch), module.__file__, "exec"), module.__dict__)
    return module
