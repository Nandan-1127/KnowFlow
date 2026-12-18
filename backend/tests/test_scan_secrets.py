"""scripts/scan_secrets.py finds secret-looking strings and ignores placeholders and code identifiers.
The fake secrets are assembled in pieces so this file does not trip the scanner itself."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "scan_secrets.py"
spec = importlib.util.spec_from_file_location("scan_secrets", SCRIPT)
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)

GOOGLE = "AI" + "za" + "Ab1" * 11 + "ZZ"  # 39 characters, shaped like a Google key
BEGIN = "-----BEGIN " + "RSA PRIVATE KEY-----"


def kinds(text):
    return [kind for _, kind in scan.scan_text(text)]


def test_finds_real_looking_secrets_without_printing_them():
    assert kinds(f"key = '{GOOGLE}'") == ["Google API key"]
    assert kinds(BEGIN) == ["private key block"]
    assert kinds("JWT_SECRET=" + "k9" * 20) == ["value assigned to JWT_SECRET"]
    assert kinds('LLM_API_KEY = "' + "ab12" * 6 + '"') == ["value assigned to LLM_API_KEY"]
    assert kinds("gsk" + "_" + "a1" * 15) == ["Groq key"]


def test_ignores_placeholders_empty_values_and_code():
    assert kinds("JWT_SECRET=") == [] and kinds("LLM_API_KEY=") == []
    assert kinds("JWT_SECRET=your-secret-here-please-change") == []
    assert kinds("KEY = 'sk-" + "TEST-" + "a" * 20 + "'") == []
    assert kinds("const accessToken = tokenFromResponse;") == [] and kinds("token_count = compute_the_tokens(x)") == []
    assert kinds("python -c \"import secrets; print(secrets.token_urlsafe(48))\"") == []


def test_tree_scan_skips_env_and_ignored_folders_and_reports_location_only(tmp_path):
    secret = "k9" * 20
    (tmp_path / ".env").write_text("JWT_SECRET=" + secret)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("JWT_SECRET=" + secret)
    (tmp_path / "var").mkdir()
    (tmp_path / "var" / "y.txt").write_text("JWT_SECRET=" + secret)
    assert scan.scan_tree(tmp_path) == []
    (tmp_path / "config.txt").write_text("a\nJWT_SECRET=" + secret)
    assert scan.scan_tree(tmp_path) == [("config.txt", 2, "value assigned to JWT_SECRET")]
