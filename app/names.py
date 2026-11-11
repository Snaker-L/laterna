"""Names people give themselves or their profiles. A blocklist for what must not appear (Nazi figures and codes,
slurs, sexual terms) plus a list the admin can extend in the settings. Checked wherever a name is created or changed:
users, household profiles, the own display name - in the browser, the apps and on the TV."""
import re

from . import serverconf

# matched anywhere in the name (separators and leetspeak removed): distinctive enough not to hit ordinary names
BLOCKED_ANYWHERE = [
    "hitler", "himmler", "goebbels", "goering", "goring", "heydrich", "mengele", "eichmann", "hakenkreuz", "swastika",
    "siegheil", "heilhitler", "auschwitz", "judensau", "waffenss", "1488", "kanake", "kanacke", "nigger", "nigga",
    "faggot", "hurensohn", "hurenkind", "fotze", "wichser", "arschloch", "schlampe", "nutte", "pedo", "paedo", "porno",
    "scheisskerl", "drecksau", "missgeburt",
]
# matched as whole words only (too short or too common inside harmless names, e.g. "Nazim", "Essex")
BLOCKED_WORDS = [
    "nazi", "nazis", "neonazi", "nsdap", "ss", "sa", "kz", "hh", "88", "18", "sex", "fick", "fuck", "bitch", "cunt", "whore",
    "hure", "penis", "vagina", "dick", "cock", "slut", "isis", "arsch", "scheisse", "neger", "ficker", "porn", "hurensohn",
]
_LEET = str.maketrans("013457@$!", "oieastasi")


def _forms(name: str) -> tuple[str, str, str]:
    n = name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    words = re.sub(r"[^a-z0-9]+", " ", n).strip()
    joined = words.replace(" ", "")
    return words, joined, joined.translate(_LEET)


def check(name: str) -> str | None:
    """None if the name is fine, otherwise the message for the user."""
    words, joined, leet = _forms(name or "")
    if not joined:
        return None
    extra = [t.strip() for t in str(serverconf.get("blocked_names") or "").replace("\n", ",").split(",") if t.strip()]
    for term in BLOCKED_ANYWHERE + extra:
        t = _forms(term)[1]
        if len(t) >= 3 and (t in joined or t in leet):
            return "Dieser Name ist nicht erlaubt."
    tokens = set(words.split()) | set(_forms(name.translate(_LEET))[0].split())
    if any(w in tokens for w in BLOCKED_WORDS) or any(_forms(t)[1] in tokens for t in extra if len(_forms(t)[1]) < 3):
        return "Dieser Name ist nicht erlaubt."
    return None


def ensure(name: str) -> None:
    """Raise the API error for a blocked name."""
    msg = check(name)
    if msg:
        from fastapi import HTTPException
        raise HTTPException(400, msg)


def offending(user: dict) -> str | None:
    """The name of this user or profile that is blocked (now), or None. Checked on every page load and app start."""
    full = (user.get("full_name") or "").strip()
    uname = (user.get("username") or "").strip()
    if user.get("is_managed"):  # profiles: the shown name counts (the internal username is just its first version plus a hidden suffix)
        shown = full or uname.split(" · ")[0]
        return shown if shown and check(shown) else None
    for n in (full, uname):
        if n and check(n):
            return n
    return None


def apply_rename(user: dict, new: str) -> str | None:
    """Forced rename by the person themselves: the blocked name(s) are replaced. Returns an error message or None."""
    from . import db
    new = (new or "").strip()[:80]
    if not new:
        return "Bitte einen Namen eingeben"
    msg = check(new)
    if msg:
        return msg
    full = (user.get("full_name") or "").strip()
    if user.get("is_managed"):
        uname = new if not db.q1("SELECT 1 FROM users WHERE username = ? AND id != ?", (new, user["id"])) else f"{new} · {user['id']}"
        db.ex("UPDATE users SET full_name = ?, username = ? WHERE id = ?", (new, uname, user["id"]))
        return None
    if full and check(full) and not check(user.get("username") or ""):
        db.ex("UPDATE users SET full_name = ? WHERE id = ?", (new, user["id"]))
        return None
    if db.q1("SELECT 1 FROM users WHERE LOWER(username) = LOWER(?) AND id != ?", (new, user["id"])):
        return "Dieser Name ist schon vergeben"
    db.ex("UPDATE users SET username = ? WHERE id = ?", (new, user["id"]))
    if full and check(full):
        db.ex("UPDATE users SET full_name = ? WHERE id = ?", (new, user["id"]))
    return None
