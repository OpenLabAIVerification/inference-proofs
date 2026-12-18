"""G9 (STANDARD.md §13): one byte that is not UTF-8 does not hide a text file's secrets, and a
`version` field only excuses the address-like value it holds."""

from pathlib import Path

from iproofs.validate.tree import g9_secrets

IP = ".".join(["10", "20", "30", "40"]).encode()  # built here, so this file holds no address


def scan(tmp_path: Path, data: bytes) -> list[str]:
    (tmp_path / "log.txt").write_bytes(data)
    return [f.rule for f in g9_secrets(tmp_path, ["log.txt"])]


def test_non_utf8_text_is_still_scanned(tmp_path: Path) -> None:
    assert scan(tmp_path, b"caf\xe9\nhost " + IP + b"\n") == ["SEC-5"]


def test_binary_file_is_skipped(tmp_path: Path) -> None:
    assert scan(tmp_path, b"\x89PNG\x00\x00 " + IP) == []


def test_version_field_covers_only_its_own_value(tmp_path: Path) -> None:
    version = ".".join(["570", "124", "6", "1"]).encode()
    assert scan(tmp_path, b'{"driver_version": "' + version + b'"}\n') == []
    assert scan(tmp_path, b'{"version": "1.2.3", "host": "' + IP + b'"}\n') == ["SEC-5"]
