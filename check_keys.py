"""Fail if an API key is in the site folder, the files git would commit, or git history."""
import re
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).parent
PATTERN = re.compile(rb"sk-ant-[A-Za-z0-9_-]{8,}")
key = (dotenv_values(ROOT / ".env").get("ANTHROPIC_API_KEY") or "").strip().encode()


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def bad(blob: bytes) -> bool:
    return bool(PATTERN.search(blob)) or bool(key and key in blob)


files = {p for p in (ROOT / "site").rglob("*") if p.is_file()}
listed = git("ls-files", "-co", "--exclude-standard", "-z").split(b"\0")
files |= {ROOT / f.decode() for f in listed if f and (ROOT / f.decode()).is_file()}
found = [str(p.relative_to(ROOT)) for p in sorted(files) if bad(p.read_bytes())]
if git("rev-list", "--all") and bad(git("log", "--all", "-p", "--text", "--format=%B")):
    found.append("git history")
if found:
    sys.exit("KEY FOUND in: " + ", ".join(found))
print(f"No keys found in {len(files)} files or git history")
