"""Contract tests for the gate receipt and its provisioning inputs."""

import importlib.util
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_script(name):
    path = REPO_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"ants_test_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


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
    commands = []

    def fake_must(command):
        commands.append(command)
        return ""

    monkeypatch.setattr(gate, "CACHE", tmp_path)
    monkeypatch.setattr(gate, "_must", fake_must)

    interpreter = gate._gnn_venv(tmp_path)

    assert interpreter == tmp_path / "gnn-venv" / "bin" / "python"
    assert commands[0][:3] == ["uv", "venv", "--python"]
    install = commands[1]
    assert install[:4] == ["uv", "pip", "install", "--python"]
    assert "--no-deps" in install
    assert install[-2:] == ["-r", str(gate.GNN_REQUIREMENTS)]
    requirements = gate.GNN_REQUIREMENTS.read_text(encoding="utf-8")
    assert "numpy==2.5.4" in requirements
    assert "defusedxml==0.7.1" in requirements
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked_numpy = next(package for package in lock["package"] if package["name"] == "numpy")
    assert f"numpy=={locked_numpy['version']}" in requirements


def test_gnn_venv_reprovisions_when_pinned_requirements_change(monkeypatch, tmp_path):
    gate = _load_script("gate")
    requirements = tmp_path / "runtime-requirements.txt"
    requirements.write_text("numpy==2.5.4\ndefusedxml==0.7.1\n", encoding="utf-8")
    monkeypatch.setattr(gate, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(gate, "GNN_REQUIREMENTS", requirements)
    commands = []

    def fake_must(command):
        commands.append(command)
        if command[:2] == ["uv", "venv"]:
            interpreter = Path(command[-1]) / "bin" / "python"
            interpreter.parent.mkdir(parents=True, exist_ok=True)
            interpreter.write_text("", encoding="utf-8")
        return ""

    monkeypatch.setattr(gate, "_must", fake_must)

    interpreter = gate._gnn_venv(tmp_path)
    assert interpreter.is_file()
    assert len(commands) == 2
    assert gate._gnn_venv(tmp_path) == interpreter
    assert len(commands) == 2

    requirements.write_text("numpy==2.5.5\ndefusedxml==0.7.1\n", encoding="utf-8")
    assert gate._gnn_venv(tmp_path) == interpreter
    assert len(commands) == 4
    assert commands[2][:3] == ["uv", "venv", "--python"]
    assert commands[3][-2:] == ["-r", str(requirements)]


def test_model_reference_parameters_match_config(monkeypatch, tmp_path):
    check_docs = _load_script("check_docs")
    assert check_docs.model_parameter_problems() == []

    reference = tmp_path / "model.md"
    reference.write_text(
        "| Parameter | Current value | Meaning |\n"
        "| --- | ---: | --- |\n"
        "| `GRID` | `[40, 40]` | Environment dimensions |\n"
        "| `MAX_LEN` | `500` | Removed trajectory limit |\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "MODEL_REFERENCE", reference)
    problems = check_docs.model_parameter_problems()
    assert len(problems) == 1
    assert "MAX_LEN" in problems[0]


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
