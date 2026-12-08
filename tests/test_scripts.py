import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_docs = load("check_docs")
check_changelog = load("check_changelog")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_repository_docs_are_clean():
    assert check_docs.check(ROOT) == []


def test_broken_link_and_missing_summary(tmp_path):
    write(tmp_path / "README.md", "[x](docs/nope.md)\n")
    write(tmp_path / "docs" / "SUMMARY.md", "# Оглавление\n")
    write(tmp_path / "docs" / "page.md", "текст\n")
    problems = check_docs.check(tmp_path)
    assert any("битая ссылка" in p for p in problems)
    assert any("нет страницы page.md" in p for p in problems)


def test_adr_missing_from_index(tmp_path):
    write(tmp_path / "docs" / "adr" / "index.md", "# ADR\n")
    write(tmp_path / "docs" / "adr" / "0007-x.md", "# 0007\n")
    assert any("0007-x.md" in p for p in check_docs.check(tmp_path))


def test_links_inside_code_blocks_are_ignored(tmp_path):
    write(tmp_path / "README.md", "```\n[x](nope.md)\n```\n")
    assert check_docs.check(tmp_path) == []


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (["src/mag/cli.py"], True),
        (["pyproject.toml"], True),
        (["docs/PRD.md"], False),
        (["tests/test_cli.py"], False),
    ],
)
def test_changelog_needs_entry(files, expected):
    assert check_changelog.needs_entry(files) is expected


@pytest.mark.skipif(shutil.which("sh") is None, reason="нужен sh")
@pytest.mark.parametrize(("ref", "code"), [("refs/heads/prod", 1), ("refs/heads/dev", 0)])
def test_pre_push_blocks_prod(ref, code):
    hook = (ROOT / "scripts" / "hooks" / "pre-push").as_posix()
    result = subprocess.run(
        ["sh", hook, "origin", "url"],
        input=f"refs/heads/x abc {ref} def\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == code
