"""Fail (exit 1) if the repository tree contains something that looks like a secret.

    python scripts/scan_secrets.py            # prints nothing and exits 0 when clean
    python scripts/scan_secrets.py --root .   # another folder

Finds: private key blocks, JWTs, and API keys of common providers (Google AIza..., sk-..., gsk_..., AKIA..., GitHub,
Slack), and KEY=value lines for secret-named settings (JWT_SECRET, LLM_API_KEY, ... PASSWORD, TOKEN) with a real-looking
value. Matched values are NEVER printed: only file, line and the kind. Skipped: .env files, .git, node_modules, .venv, var,
export, dist, caches, binary files. Values that are obvious placeholders (test, example, changeme, your-..., <...>) pass.
This is a pattern check, not a guarantee: it cannot find a secret that does not look like one."""

import argparse
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "var", "export", "dist", "__pycache__", ".pytest_cache",
             ".cache", ".tanstack", ".mypy_cache", ".ruff_cache"}
SKIP_FILES = {".env"}
MAX_BYTES = 2_000_000

PATTERNS = [
    ("private key block", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("sk- API key", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}")),
    ("Groq key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
]
# Two shapes only, so code that merely mentions access_token or token_count does not match:
#   NAME=value at the start of a line (.env style, upper-case name), or NAME = "quoted literal" / NAME: "quoted literal".
# The value must be 16+ plausible secret characters with at least one letter and one digit.
_NAME = r"[A-Za-z0-9_]*(?:SECRET|API_?KEY|PASSWORD|TOKEN|PRIVATE_KEY)[A-Za-z0-9_]*"
_VALUE = r"[A-Za-z0-9_\-+/=.]{16,}"
ASSIGNMENTS = [
    re.compile(rf"^\s*(?:export\s+)?(?P<name>[A-Z0-9_]*(?:SECRET|API_?KEY|PASSWORD|TOKEN|PRIVATE_KEY)[A-Z0-9_]*)=[\"']?(?P<value>{_VALUE})"),
    re.compile(rf"(?i)\b(?P<name>{_NAME})\"?\s*[=:]\s*[\"'](?P<value>{_VALUE})[\"']"),
]
PLACEHOLDER = re.compile(r"(?i)test|example|changeme|change-me|placeholder|your|dummy|sample|fake|xxxx|\.\.\.|secrets\.|environ|getenv")


def scan_text(text: str) -> list[tuple[int, str]]:
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > 4000:  # minified or generated: look at the head only
            line = line[:4000]
        for kind, pattern in PATTERNS:
            match = pattern.search(line)
            if match and (kind == "private key block" or not PLACEHOLDER.search(match.group(0))):
                found.append((number, kind))
        for pattern in ASSIGNMENTS:
            for match in pattern.finditer(line):
                value = match.group("value")
                if (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)
                        and not PLACEHOLDER.search(value) and not PLACEHOLDER.search(match.group("name"))):
                    found.append((number, f"value assigned to {match.group('name')}"))
    return found


def scan_tree(root: Path) -> list[tuple[str, int, str]]:
    results = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel.parts[:-1]) or not path.is_file():
            continue
        if path.name in SKIP_FILES or (path.name.startswith(".env.") and path.name != ".env.example"):
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data[:8000]:
            continue  # binary
        for number, kind in scan_text(data.decode("utf-8", errors="replace")):
            results.append((rel.as_posix(), number, kind))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    findings = scan_tree(Path(parser.parse_args().root))
    for rel, number, kind in findings:
        print(f"{rel}:{number}: looks like a secret ({kind})")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
