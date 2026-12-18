"""G7 (STANDARD.md §13: pins in full form, PIN-2, PIN-4, PIN-5): continued lines,
`FROM --platform`, `uv pip install`, version-control URLs and serving profiles; apt packages are
not pinned by version."""

from pathlib import Path

from iproofs.validate.tree import g7_pins

DOCKERFILE = """\
FROM --platform=linux/amd64 docker.io/library/python:3.12
RUN apt-get update \\
 && apt-get install -y --no-install-recommends \\
    git=1:2.43.0 curl \\
 && rm -rf /var/lib/apt/lists/*
RUN apt install -y make=4.3
RUN pip install --no-cache-dir \\
    numpy==2.1.0 \\
    requests
RUN uv pip install --python=/opt/v/bin/python --requirement /src/req.txt torch /src/local
RUN pip install git+https://example.org/a/b@main
RUN pip install git+https://example.org/a/b@0123456789abcdef0123456789abcdef01234567
"""
WORDS = {"docker.io/library/python:3.12", "torch", "git+https://example.org/a/b@main",
         "requests"}  # fmt: skip


def test_dockerfile_instructions(tmp_path: Path) -> None:
    (tmp_path / "systems/x").mkdir(parents=True)
    (tmp_path / "systems/x/Dockerfile").write_text(DOCKERFILE)
    found = g7_pins(tmp_path, ["systems/x/Dockerfile"])
    d = "systems/x/Dockerfile"
    named = [w for f in found for w in f.message.split() if w in WORDS]
    assert sorted(zip((f.path for f in found), (f.rule for f in found), named, strict=True)) == [
        (f"{d}:1", "PIN-2", "docker.io/library/python:3.12"),
        (f"{d}:10", "PIN-5", "torch"),
        (f"{d}:11", "PIN-5", "git+https://example.org/a/b@main"),
        (f"{d}:7", "PIN-5", "requests"),
    ]


def test_serving_profile_range_fails(tmp_path: Path) -> None:
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference/v9.yaml").write_text(
        'profiles:\n  serving-h200:\n    kind: "serving"\n    driver: ">=560"\n'
    )
    found = g7_pins(tmp_path, ["reference/v9.yaml"])
    assert [(f.rule, f.pointer) for f in found] == [("PIN-4", "/profiles/serving-h200/driver")]
