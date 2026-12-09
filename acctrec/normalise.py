"""Normalisation helpers for messy CRM account data."""
import re
import unicodedata

LEGAL_SUFFIXES = {
    "gmbh", "ag", "kg", "ltd", "limited", "llc", "inc", "incorporated", "plc",
    "sa", "sas", "sarl", "bv", "nv", "spa", "srl", "co", "corp", "corporation",
    "company", "oy", "ab", "as", "se", "ug", "mbh", "holding", "holdings", "group", "aktiengesellschaft", "gesellschaft",
}
STOPWORDS = {"the", "and", "und", "of", "&"}
FREE_MAIL = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "gmx.de", "web.de"}
EMAIL_RE = re.compile(r"^[^@\s]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})$")
FX_TO_EUR = {"EUR": 1.0, "GBP": 1.17, "USD": 0.92, "CHF": 1.04}


def strip_accents(s: str) -> str:
    s = s.replace("ß", "ss")
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def name_tokens(name: str) -> list:
    s = strip_accents(name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [t for t in s.split() if t not in STOPWORDS]
    while len(toks) > 1 and toks[-1] in LEGAL_SUFFIXES:
        toks.pop()
    return toks


def normalise_name(name: str) -> str:
    return " ".join(name_tokens(name))


def normalise_domain(value: str) -> str:
    """Accepts URLs, emails or bare domains; returns a registrable-looking domain or ''."""
    v = (value or "").strip().lower()
    if not v:
        return ""
    m = EMAIL_RE.match(v)
    if m:
        v = m.group(1)
    v = re.sub(r"^[a-z]+://", "", v)
    v = v.split("/")[0].split("?")[0].split(":")[0]
    v = re.sub(r"^www\d?\.", "", v)
    if "." not in v or " " in v:
        return ""
    return "" if v in FREE_MAIL else v


def parse_amount(value: str, currency: str = "EUR"):
    """Parse '1.250.000,50', '1,250,000.50', '€ 12k' style strings -> EUR float, or None."""
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    cur = (currency or "EUR").upper()
    m = re.match(r"^(eur|gbp|usd|chf)\b\s*", s)
    if m:
        cur, s = m.group(1).upper(), s[m.end():]
    for sym, code in (("€", "EUR"), ("£", "GBP"), ("$", "USD")):
        if sym in s:
            cur, s = code, s.replace(sym, "")
    s = s.strip()
    if not re.fullmatch(r"[\d.,\s-]+[km]?", s):
        return None
    mult = 1.0
    if s.endswith("k"):
        mult, s = 1e3, s[:-1]
    elif s.endswith("m"):
        mult, s = 1e6, s[:-1]
    s = re.sub(r"[^\d.,-]", "", s)
    if not s or s in "-.,":
        return None
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        tail = s.split(sep)[-1]
        dec = sep if (s.count(sep) == 1 and len(tail) != 3) else None
    else:
        dec = None
    if dec:
        other = "." if dec == "," else ","
        s = s.replace(other, "").replace(dec, ".")
    else:
        s = s.replace(",", "").replace(".", "")
    try:
        val = float(s) * mult
    except ValueError:
        return None
    rate = FX_TO_EUR.get(cur)
    return round(val * rate, 2) if rate else None


def valid_email(value: str) -> bool:
    return bool(EMAIL_RE.match((value or "").strip()))


