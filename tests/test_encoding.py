import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEXT_EXTENSIONS = {".py", ".md", ".css", ".html", ".toml", ".txt"}
MOJIBAKE_PREFIXES = (
    "\u00e2\u20ac",
    "\u00e2\u2020",
    "\u00e2\u2014",
    "\u00e2\u02dc",
    "\u00c2\u00b7",
    "\u00c2\u00a0",
    "\u00c3\u00a9",
    "\u00f0\u0178",
)


def test_tracked_text_files_are_utf8_without_mojibake():
    tracked = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    ).stdout.decode("utf-8")
    failures = []

    for relative_path in tracked.split("\0"):
        if not relative_path or Path(relative_path).suffix.lower() not in TEXT_EXTENSIONS:
            continue
        path = ROOT / relative_path
        content = path.read_text(encoding="utf-8")
        if any(prefix in content for prefix in MOJIBAKE_PREFIXES):
            failures.append(relative_path)

    assert not failures, "Mojibake found in tracked text files: {}".format(
        ", ".join(failures)
    )
