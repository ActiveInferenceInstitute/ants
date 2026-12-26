"""Contract tests for the gate receipt and its provisioning inputs."""

import hashlib
import importlib.util
import sys
import sysconfig
import tomllib
import venv
from importlib.metadata import distribution, version
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_script(name):
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"ants_test_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _create_runtime(runtime, *packages):
    venv.EnvBuilder().create(runtime)
    site_packages = Path(sysconfig.get_path("purelib", "venv", vars={"base": str(runtime)}))
    for name in packages:
        installed = distribution(name)
        metadata = next(
            path.parent
            for path in installed.files
            if path.name == "METADATA" and path.parent.suffix == ".dist-info"
        )
        for package_path in (Path(name), metadata):
            (site_packages / package_path.name).symlink_to(installed.locate_file(package_path))
    return site_packages


def test_recorded_command_normalizes_the_host_interpreter_and_repo_paths():
    gate = _load_script("gate")
    command = (
        "/Users/someone/.venv/bin/python",
        str(REPO_ROOT / "scripts" / "validate_gnn_spec.py"),
        "--spec",
        str(REPO_ROOT / "gnn" / "ant_colony_foraging.gnn.md"),
    )
    recorded = gate._recorded_command(command, ("/Users/someone/.venv/bin/python",))
    assert recorded == "python scripts/validate_gnn_spec.py --spec gnn/ant_colony_foraging.gnn.md"
    assert "/Users/" not in recorded


def test_gnn_venv_provisions_the_pinned_runtime(monkeypatch, tmp_path):
    gate = _load_script("gate")
    requirements = gate.GNN_REQUIREMENTS.read_text(encoding="utf-8")
    assert "numpy==2.5.4" in requirements
    assert "defusedxml==0.7.1" in requirements
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked_numpy = next(package for package in lock["package"] if package["name"] == "numpy")
    assert f"numpy=={locked_numpy['version']}" in requirements

    pins = tmp_path / "runtime-requirements.txt"
    pins.write_text(f"packaging=={version('packaging')}\n", encoding="utf-8")
    commands = []

    def fake_must(command):
        commands.append(command)
        if command[:2] == ["uv", "venv"]:
            _create_runtime(Path(command[-1]), "packaging")
        return ""

    monkeypatch.setattr(gate, "CACHE", tmp_path)
    monkeypatch.setattr(gate, "GNN_REQUIREMENTS", pins)
    monkeypatch.setattr(gate, "_must", fake_must)

    interpreter = gate._gnn_venv(tmp_path)

    assert interpreter == tmp_path / "gnn-venv" / "bin" / "python"
    assert commands[0][:3] == ["uv", "venv", "--python"]
    install = commands[1]
    assert install[:4] == ["uv", "pip", "install", "--python"]
    assert "--no-deps" in install
    assert install[-2:] == ["-r", str(pins)]


def test_gnn_venv_adopts_exact_unstamped_runtime_without_uv(monkeypatch, tmp_path):
    gate = _load_script("gate")
    requirements = tmp_path / "runtime-requirements.txt"
    requirements.write_text(
        f"# Exact pins\npackaging=={version('packaging')}\npluggy=={version('pluggy')}\n",
        encoding="utf-8",
    )
    runtime = tmp_path / "gnn-venv"
    _create_runtime(runtime, "packaging", "pluggy")
    monkeypatch.setattr(gate, "CACHE", tmp_path)
    monkeypatch.setattr(gate, "GNN_REQUIREMENTS", requirements)
    monkeypatch.setenv("PATH", str(tmp_path))

    assert gate._gnn_venv(tmp_path) == runtime / "bin" / "python"
    assert (runtime / "runtime-requirements.sha256").is_file()


@pytest.mark.parametrize("stamp_kind", ["none", "legacy", "verified"])
def test_gnn_venv_does_not_adopt_metadata_only_runtime(monkeypatch, tmp_path, stamp_kind):
    gate = _load_script("gate")
    requirements = tmp_path / "runtime-requirements.txt"
    requirements.write_bytes(gate.GNN_REQUIREMENTS.read_bytes())
    runtime = tmp_path / "gnn-venv"
    site_packages = _create_runtime(runtime)
    for name, expected in (("numpy", "2.5.4"), ("defusedxml", "0.7.1")):
        metadata = site_packages / f"{name}-{expected}.dist-info" / "METADATA"
        metadata.parent.mkdir()
        metadata.write_text(f"Name: {name}\nVersion: {expected}\n", encoding="utf-8")
    stamp = runtime / "runtime-requirements.sha256"
    recorded = f"{hashlib.sha256(requirements.read_bytes()).hexdigest()}\n"
    if stamp_kind == "verified":
        recorded += "# imports verified\n"
    if stamp_kind != "none":
        stamp.write_text(recorded, encoding="utf-8")
    monkeypatch.setattr(gate, "CACHE", tmp_path)
    monkeypatch.setattr(gate, "GNN_REQUIREMENTS", requirements)
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(FileNotFoundError, match="uv"):
        gate._gnn_venv(tmp_path)
    assert (runtime / "bin" / "python").is_file()
    if stamp_kind == "none":
        assert not stamp.exists()
    else:
        assert stamp.read_text(encoding="utf-8") == recorded


@pytest.mark.parametrize("survivor", ["gnn-venv-staged", "gnn-venv-backup-previous"])
def test_gnn_venv_recovers_interrupted_swap_without_uv(monkeypatch, tmp_path, survivor):
    gate = _load_script("gate")
    requirements = tmp_path / "runtime-requirements.txt"
    requirements.write_text(f"packaging=={version('packaging')}\n", encoding="utf-8")
    runtime = tmp_path / "gnn-venv"
    _create_runtime(runtime, "packaging")
    monkeypatch.setattr(gate, "CACHE", tmp_path)
    monkeypatch.setattr(gate, "GNN_REQUIREMENTS", requirements)
    monkeypatch.setenv("PATH", str(tmp_path))
    interpreter = gate._gnn_venv(tmp_path)

    orphan = tmp_path / survivor / runtime.name
    orphan.parent.mkdir()
    runtime.rename(orphan)

    assert gate._gnn_venv(tmp_path) == interpreter
    assert interpreter.is_file()


def test_gnn_venv_reprovisions_when_pinned_requirements_change(monkeypatch, tmp_path):
    gate = _load_script("gate")
    requirements = tmp_path / "runtime-requirements.txt"
    requirements.write_text(f"packaging=={version('packaging')}\n", encoding="utf-8")
    monkeypatch.setattr(gate, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(gate, "GNN_REQUIREMENTS", requirements)
    commands = []
    offline = False
    package = "packaging"

    def fake_must(command):
        commands.append(command)
        if command[:2] == ["uv", "venv"]:
            _create_runtime(Path(command[-1]), package)
        elif offline:
            raise SystemExit("wheels unavailable offline")
        return ""

    monkeypatch.setattr(gate, "_must", fake_must)

    interpreter = gate._gnn_venv(tmp_path)
    assert interpreter.is_file()
    assert len(commands) == 2
    assert gate._gnn_venv(tmp_path) == interpreter
    assert len(commands) == 2

    runtime = interpreter.parents[1]
    stamp = runtime / "runtime-requirements.sha256"
    old_stamp = stamp.read_text(encoding="utf-8")
    requirements.write_text(f"pluggy=={version('pluggy')}\n", encoding="utf-8")
    offline = True
    with pytest.raises(SystemExit, match="wheels unavailable offline"):
        gate._gnn_venv(tmp_path)
    assert interpreter.is_file()
    assert stamp.read_text(encoding="utf-8") == old_stamp

    offline = False
    with pytest.raises(SystemExit, match="failed the pinned version and import check"):
        gate._gnn_venv(tmp_path)
    assert interpreter.is_file()
    assert stamp.read_text(encoding="utf-8") == old_stamp

    package = "pluggy"
    rename = Path.rename

    def interrupt_after_backup(source, target):
        result = rename(source, target)
        if source == runtime:
            raise KeyboardInterrupt
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", interrupt_after_backup)
        with pytest.raises(KeyboardInterrupt):
            gate._gnn_venv(tmp_path)
    assert interpreter.is_file()
    assert stamp.read_text(encoding="utf-8") == old_stamp

    assert gate._gnn_venv(tmp_path) == interpreter
    assert stamp.read_text(encoding="utf-8") != old_stamp
    backups = gate.CACHE.glob(f"gnn-venv-backup-*/{runtime.name}/{stamp.name}")
    assert any(backup.read_text(encoding="utf-8") == old_stamp for backup in backups)
    assert len(commands) == 10
    assert commands[-2][:3] == ["uv", "venv", "--python"]
    assert commands[-1][-2:] == ["-r", str(requirements)]


def test_model_reference_parameters_match_config(monkeypatch, tmp_path):
    check_docs = _load_script("check_docs")
    assert check_docs.model_parameter_problems() == []

    reference = tmp_path / "model.md"
    reference.write_text(
        "| Parameter | Current value | Meaning |\n"
        "| --- | ---: | --- |\n"
        "| `GRID` | `[40, 40]` | Environment dimensions |\n"
        "| `MAX_LEN` | `500` | Removed trajectory limit |\n"
        "| `NUM_OBSERVATIONS` | `11` | Discrete pheromone levels |\n"
        "| `NUM_ACTIONS` | `8` | One-step actions |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "MODEL_REFERENCE", reference)
    problems = check_docs.model_parameter_problems()
    assert len(problems) == 3
    assert "MAX_LEN" in problems[0]
    assert "NUM_OBSERVATIONS as 11, but config.py defines 10" in problems[1]
    assert "NUM_ACTIONS as 8, but config.py defines 9" in problems[2]


def test_gate_metrics_commands_do_not_contain_host_paths():
    check_docs = _load_script("check_docs")
    data = {
        "latest": {
            "arms": {
                "docs": {"commands": ["python /Users/someone/repo/scripts/check_docs.py"]},
                "lint": {"commands": ["python -m ruff check ."]},
            }
        }
    }
    problems = check_docs._absolute_command_paths(data)
    assert len(problems) == 1
    assert "latest.docs" in problems[0]
