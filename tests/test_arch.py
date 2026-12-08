"""Спецификация architecture-baseline."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mag import arch
from mag.cli import main

from .conftest import ROOT


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    write(tmp_path / "src/app/__init__.py", "")
    write(tmp_path / "src/app/core.py", "X = 1\n")
    write(tmp_path / "src/app/util.py", "Y = 2\n")
    write(tmp_path / "src/app/adapters/__init__.py", "")
    write(tmp_path / "src/app/adapters/db.py", "from ..core import X\nfrom app import util, core\n")
    return tmp_path


def test_relative_and_multi_name_imports(repo):
    edges = set(arch.python_edges(repo, ["src"]))
    assert ("src/app/adapters/db.py", "src/app/core.py") in edges
    assert ("src/app/adapters/db.py", "src/app/util.py") in edges


def test_init_freezes_graph_and_refuses_overwrite(repo):
    baseline = arch.init(repo, ["src"])
    assert ("adapters", "core") in baseline.edges and ("adapters", "util") in baseline.edges
    with pytest.raises(arch.ArchError):
        arch.init(repo, ["src"])


def test_new_edge_fails_and_accept_ratchets(repo):
    arch.init(repo, ["src"])
    write(repo / "src/app/core.py", "from app.adapters import db\nX = 1\n")
    result = arch.check(arch.load(repo), arch.python_edges(repo, ["src"]))
    assert result.failed and ("core", "adapters") in result.new
    assert "mag arch accept" in arch.to_markdown(result, arch.load(repo))
    write(repo / "src/app/core.py", "X = 1\n")
    write(repo / "src/app/adapters/db.py", "from ..core import X\n")
    result = arch.check(arch.load(repo), arch.python_edges(repo, ["src"]))
    assert not result.failed and ("adapters", "util") in result.missing
    _, added, removed = arch.accept(repo)
    assert removed == [("adapters", "util")] and added == []


def test_forbid_rule_fails_even_when_frozen(repo):
    arch.init(repo, ["src"])
    path = repo / arch.BASELINE
    text = path.read_text(encoding="utf-8").replace(
        "rules: []",
        "rules:\n- {from: adapters, to: core, mode: forbid, adr: ADR-0001, why: тест}",
    )
    path.write_text(text, encoding="utf-8")
    result = arch.check(arch.load(repo), arch.python_edges(repo, ["src"]))
    assert result.failed
    assert any(v["rule"] and v["rule"]["adr"] == "ADR-0001" for v in result.violations)
    assert "ADR-0001" in arch.to_markdown(result, arch.load(repo))


def test_edge_drift_slide_18():
    elements = [{"name": f"e{i}", "paths": [f"e{i}/*"]} for i in range(40)]
    frozen = {(f"e{i}", f"e{i + 1}") for i in range(24)}
    baseline = arch.Baseline(elements=elements, edges=frozen, new_edges="warn")
    observed = sorted(frozen)[2:] + [(f"e{30 + i}", f"e{i}") for i in range(5)]
    file_edges = [(f"{a}/x.py", f"{b}/y.py") for a, b in observed]
    result = arch.check(baseline, file_edges)
    assert (len(result.new), len(result.missing)) == (5, 2)
    assert result.edge_drift == Decimal("0.25")


def test_json_edges_from_dependency_cruiser(tmp_path):
    out = tmp_path / "deps.json"
    out.write_text(
        json.dumps(
            {
                "modules": [
                    {
                        "source": "src/a.js",
                        "dependencies": [
                            {"resolved": "src/b.js"},
                            {"resolved": "fs", "coreModule": True},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    assert arch.json_edges(out) == [("src/a.js", "src/b.js")]


def test_unmapped_files_are_listed(repo):
    baseline = arch.Baseline(elements=[{"name": "core", "paths": ["src/app/core.py"]}])
    result = arch.check(baseline, arch.python_edges(repo, ["src"]))
    assert "src/app/adapters/db.py" in result.unmapped


def test_mag_respects_its_own_boundaries(capsys):
    """MAG проверяет границы ADR-0001 на себе: этот тест и шаг CI."""
    assert main(["arch", "check", "--repo", str(ROOT)]) == 0


def _with(repo, extra: str) -> None:
    path = repo / arch.BASELINE
    path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")


def test_planned_edge_passes_until_deadline_then_fails(repo):
    arch.init(repo, ["src"])
    write(repo / "src/app/core.py", "from app import util\nX = 1\n")
    path = repo / arch.BASELINE
    text = path.read_text(encoding="utf-8").replace(
        "planned: []",
        "planned:\n- {edge: core -> util, adr: ADR-0042, until: 2027-01-31}",
    )
    path.write_text(text, encoding="utf-8")
    edges = arch.python_edges(repo, ["src"])
    ok = arch.check(arch.load(repo), edges, today=date(2027, 1, 31))
    assert not ok.failed and ok.planned_ok == [("core", "util")]
    late = arch.check(arch.load(repo), edges, today=date(2027, 2, 1))
    assert late.failed
    text = arch.to_markdown(late, arch.load(repo))
    assert "просроченное planned-ребро" in text and "ADR-0042" in text


def test_planned_without_adr_is_baseline_error(repo):
    arch.init(repo, ["src"])
    path = repo / arch.BASELINE
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "planned: []", "planned:\n- {edge: core -> util, until: 2027-01-31}"
        ),
        encoding="utf-8",
    )
    with pytest.raises(arch.ArchError, match="adr"):
        arch.load(repo)


def test_accept_turns_planned_into_edge(repo):
    arch.init(repo, ["src"])
    write(repo / "src/app/core.py", "from app import util\nX = 1\n")
    path = repo / arch.BASELINE
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "planned: []", "planned:\n- {edge: core -> util, adr: ADR-0042, until: 2099-01-01}"
        ),
        encoding="utf-8",
    )
    baseline, added, _ = arch.accept(repo)
    assert ("core", "util") in baseline.edges and baseline.planned == []


def test_price_in_message(repo):
    arch.init(repo, ["src"])
    path = repo / arch.BASELINE
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "rules: []",
            "rules:\n- {from: adapters, to: core, mode: forbid, price_rub_month: 85800}",
        ),
        encoding="utf-8",
    )
    result = arch.check(arch.load(repo), arch.python_edges(repo, ["src"]))
    assert "цена хака ≈ 85 800 ₽/мес" in arch.to_markdown(result, arch.load(repo))
