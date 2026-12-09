from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "octo-1021"
SERIAL = "10000-00001"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()
