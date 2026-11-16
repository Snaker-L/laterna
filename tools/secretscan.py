#!/usr/bin/env python3
"""Secret-Scan vor Commit/Push: bricht ab, wenn in den Dateien des Repos etwas steht, das nach Zugangsdaten aussieht.

    python3 tools/secretscan.py                # alle Dateien, die git verwalten würde
    python3 tools/secretscan.py --staged       # nur das, was gerade committet wird
    python3 tools/secretscan.py --values FILE  # zusätzlich: kein Wert aus FILE (YAML "name: wert") darf vorkommen

Mit --values lassen sich die eigenen echten Zugangsdaten (z. B. die secrets.yaml von Home Assistant) gegenprüfen.
Gefundene Werte werden nie ausgegeben, nur Datei, Zeile und Name."""
import argparse
import re
import subprocess
import sys

PATTERNS = {
    "GitHub-Token": re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    "AWS-Key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google-API-Key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    "Slack-Token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
    "JWT": re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}"),
    "Key/Passwort mit Wert": re.compile(
        r"(?i)\b(api[_-]?key|apikey|secret|password|passwd|token|client_secret)\b[\"']?\s*[:=]\s*[\"']([A-Za-z0-9+/_\-.]{16,})[\"']"),
}
# a real key has its base64 body after the header (an empty placeholder header in a form has not);
# written with -{5} so that this line itself does not look like a key to gitleaks
PRIVATE_KEY = re.compile(r"-{5}BEGIN [A-Z ]*PRIVATE KEY-{5}\s*(\\n|\n)\s*[A-Za-z0-9+/=]{40,}")
# public values that are the same for everybody (see the comments at their place)
ALLOW = {
    "be1dce529476c1a6d407c4c7578c31bd",  # Samsung account sign-in gate (Samsung Certificate Manager)
}


def files(staged: bool) -> list[str]:
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"] if staged else \
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    return [f for f in subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.splitlines() if f]


def content(path: str, staged: bool) -> str | None:
    try:
        if staged:
            raw = subprocess.run(["git", "show", f":{path}"], capture_output=True, check=True).stdout
        else:
            with open(path, "rb") as fh:
                raw = fh.read()
    except (OSError, subprocess.CalledProcessError):
        return None
    if b"\0" in raw[:8000]:
        return None  # binary
    return raw.decode("utf-8", "ignore")


def own_values(path: str) -> dict[str, str]:
    out = {}
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            m = re.match(r"\s*([\w\-]+)\s*:\s*[\"']?([^\"'#\n]+)", line)
            # public by nature: account names and the license choice (they appear in URLs, image names, README)
            if m and m.group(1).endswith(("_username", "_license")):
                continue
            if m and len(v := m.group(2).strip()) >= 8 and not v.startswith("!"):
                out[v] = m.group(1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--values")
    a = ap.parse_args()
    values = own_values(a.values) if a.values else {}
    hits = 0
    for f in files(a.staged):
        text = content(f, a.staged)
        if text is None:
            continue
        if m := PRIVATE_KEY.search(text):
            print(f"  {f}:{text.count(chr(10), 0, m.start()) + 1}: privater Schlüssel")
            hits += 1
        for n, line in enumerate(text.splitlines(), 1):
            for name, rx in PATTERNS.items():
                m = rx.search(line)
                if m and m.group(m.lastindex or 0) not in ALLOW:
                    print(f"  {f}:{n}: {name}")
                    hits += 1
            for v, key in values.items():
                if v in line:
                    print(f"  {f}:{n}: Wert von '{key}' aus {a.values}")
                    hits += 1
    if hits:
        print(f"Secret-Scan: {hits} Fundstelle(n) - abgebrochen. Werte entfernen oder Datei in .gitignore aufnehmen.")
        return 1
    print(f"Secret-Scan: sauber ({len(values)} eigene Werte geprüft)" if values else "Secret-Scan: sauber")
    return 0


if __name__ == "__main__":
    sys.exit(main())
