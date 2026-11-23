"""This module says whether a file, a key or a column holds personal data (gate audit
4.6, D-2.3: name fields dropped; phy_addr1, homestead and state_par_id internal only).
b2p.publish refuses a published file and b2p.release an asset column with it, so both
use one rule. Session V27 made it from the publish gate (lead decisions 2026-11-22)."""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path
from typing import Any

# The site carries Figures, rules and counts, so a hit is a leak. A method id
# (smooth_max@2.0.0) is not an email: the domain must end in letters. Parcel ids are
# the DOR NAL form 00000-000-000 (or 11 digits under a parcel key); street addresses
# are the NAL upper-case form, or a mixed-case form with a direction or a house number
# of 3 or more digits (lead delta checker 2026-11-22: bill text such as "Table 12
# Housing Court" is no address).
_NANP = r"[2-9]\d{2}"  # a North American area code or exchange never starts 0 or 1
_SUFFIX = (
    "ST|STREET|AVE|AVENUE|RD|ROAD|DR|DRIVE|BLVD|BOULEVARD|LN|LANE|CT|COURT|WAY|TER|"
    "TERRACE|PL|PLACE|CIR|CIRCLE|HWY|HIGHWAY|PKWY|PARKWAY|LOOP|TRL|TRAIL"
)
# The mixed-case form leaves out the suffixes that are ordinary words in bill text
# (Court, Place, Way, Loop, Trail, Circle).
_MIXED_SUFFIX = (
    "St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Blvd|Boulevard|Ln|Lane|Ter|Terrace|Hwy|"
    "Highway|Pkwy|Parkway"
)
# Words that open a measure or a phrase, never a street name: "20 PERCENT OF THE AREA
# ST", "5 MILE WAY", "4 LANE ROAD" are ordinary text (lead checker 2026-11-22).
_NOT_A_NAME = (
    "PERCENT|PER|OF|THE|AND|OR|FOR|TO|IN|ON|AT|BY|A|AN|MILE|MILES|FOOT|FEET|ACRE|ACRES|"
    "STORY|STORIES|UNIT|UNITS|YEAR|YEARS|DAY|DAYS|LANE|LANES|PERSON|PERSONS|HOUR|HOURS|"
    "WEEK|WEEKS|BED|BEDS|FAMILY|PART"
)
# A number after one of these words labels a section, table or count, not a house.
_LABELS = frozenset(
    {"section", "sections", "table", "tables", "figure", "fig", "chapter", "ch",
     "policy", "part", "item", "step", "page", "rule", "exhibit", "appendix", "map",
     "line", "lines", "for", "the", "of", "s", "ss", "subsection", "paragraph",
     "article", "objective", "goal", "phase", "tier", "class", "type", "option"}
)  # fmt: skip
_UPPER_WORD = rf"(?!(?:{_NOT_A_NAME})\b)(?:\d+(?:ST|ND|RD|TH)|[A-Z]{{2,}})"
_MIXED_WORD = (
    rf"(?!(?i:{_NOT_A_NAME})\b)(?:\d+(?i:st|nd|rd|th)|[A-Z][a-z]+|[A-Z]{{2,}})"
)
_DIR = r"(?:[NSEW]|NE|NW|SE|SW)"
_STREETS = (
    # NAL upper case: 3609 NW 108TH BLVD, 100 MAIN STREET, 12 OAK DRIVE
    re.compile(
        rf"(?<![\w.,])\d{{1,6}} (?:(?:{_DIR}|NORTH|SOUTH|EAST|WEST) )?{_UPPER_WORD}"
        rf"(?: {_UPPER_WORD}){{0,3}} (?:{_SUFFIX})\.?(?![\w-])"
    ),
    # mixed case: 3609 NW 108th Blvd, 12 SE Oak Dr, 1200 Main Street
    re.compile(
        rf"(?<![\w.,])(?:\d{{1,6}} {_DIR} |\d{{3,6}} (?:{_DIR} )?){_MIXED_WORD}"
        rf"(?: {_MIXED_WORD}){{0,3}} (?:{_MIXED_SUFFIX}|{_SUFFIX})\.?(?![\w-])"
    ),
)
_PERSONAL_TEXT = {
    "email": re.compile(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w.])"
    ),
    # 352-555-0147, (352) 555-0147, (352)555-0147, 1-352-..., +1-352-..., and a bare
    # 3525550147 only when no digit, letter or dash touches it (never inside a hash)
    "phone number": re.compile(
        rf"(?<![\w.+-])(?:\+?1[ .-]?)?(?:\({_NANP}\) ?|{_NANP}[ .-]){_NANP}[ .-]\d{{4}}"
        rf"(?![\w-])|(?<![\w.+-]){_NANP}{_NANP}\d{{4}}(?![\w-])"
    ),
    # the DOR NAL form 00000-000-000, with a letter suffix, also after id_ or similar
    "parcel id": re.compile(r"(?<![A-Za-z0-9-])\d{5}-\d{3}-\d{3}[A-Za-z]?(?![\w-])"),
}
_PREV_WORD = re.compile(r"([A-Za-z]+)\.?\s*$")

# Keys are compared by token (split on _ - . space and case, lead checker 2026-11-22),
# so a tenure figure (owner_occupied, renter_vs_owner) and mailing or gmail pass. A key
# is personal when it is one of these columns (DOR NAL OWN_*, PHY_*, PARCEL_ID, situs,
# mailing address) or an owner/own/phy/situs/mail token followed by a name, address,
# city, state or zip token.
_KEY_SPLIT = re.compile(r"[_\-.\s]+|(?<=[a-z])(?=[A-Z])")
_PERSONAL_KEYS = frozenset(
    {"owner", "owners", "parcel_id", "parcelid", "parcel_no", "parcel_number", "pin",
     "folio", "situs", "phyaddr", "phyaddr1", "phyaddr2", "ownaddr", "ownaddr1",
     "ownaddr2", "ownname", "email", "e_mail", "phone", "telephone", "street_address",
     "address", "addr"}
)  # fmt: skip
_PERSON_HEAD = frozenset({"owner", "owners", "own", "phy", "situs", "mail", "mailing"})
_PERSON_FIELD = frozenset(
    {"name", "names", "addr", "addr1", "addr2", "address", "city", "state", "zip",
     "zipcd", "zipcode", "street", "phone", "email"}
)  # fmt: skip
_PARCEL_TOKENS = frozenset({"parcel", "parcels", "pin", "folio"})
_NODASH_ID = re.compile(r"\d{11}[A-Za-z]?")


def _key_tokens(key: str) -> list[str]:
    return [t for t in _KEY_SPLIT.split(key.strip().strip('"')) if t]


def personal_key(key: str) -> bool:
    """True when a key or column name is an owner, parcel id, situs, physical or
    mailing address, email or phone column (by token, never by substring)."""
    tokens = [t.lower() for t in _key_tokens(key)]
    if "_".join(tokens) in _PERSONAL_KEYS:
        return True
    for i, t in enumerate(tokens):
        if t in _PERSON_HEAD and any(u in _PERSON_FIELD for u in tokens[i + 1 :]):
            return True
    return False


def _parcel_key(key: str) -> bool:
    return bool({t.lower() for t in _key_tokens(key)} & _PARCEL_TOKENS)


def _walk(obj: Any) -> tuple[set[str], bool]:
    """The keys of a parsed JSON value, and whether a parcel-ish key holds an
    11-digit DOR parcel id written without dashes."""
    keys: set[str] = set()
    nodash = False
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            for k, v in o.items():
                keys.add(str(k))
                plain = isinstance(v, str | int) and not isinstance(v, bool)
                if plain and _parcel_key(str(k)) and _NODASH_ID.fullmatch(str(v)):
                    nodash = True
                stack.append(v)
        elif isinstance(o, list):
            stack.extend(o)
    return keys, nodash


def _parsed(text: str) -> list[Any] | None:
    """The file as JSON, else as JSON lines, else None."""
    try:
        return [json.loads(text)]
    except ValueError:
        pass
    lines = [line for line in text.splitlines() if line.strip()]
    try:
        return [json.loads(line) for line in lines] if len(lines) > 1 else None
    except ValueError:
        return None


def _street(text: str) -> int | None:
    """The offset of the first street address in text, or None; a number after a
    label word (Section 5, Table 12, For 2) is no house number."""
    for pattern in _STREETS:
        for m in pattern.finditer(text):
            prev = _PREV_WORD.search(text, max(0, m.start() - 24), m.start())
            if prev is None or prev.group(1).lower() not in _LABELS:
                return m.start()
    return None


def personal_data(data: bytes) -> str | None:
    """What personal data a published file holds (gate audit 4.6), or None: an email,
    phone number, parcel id or street address in its text, or a key (JSON, JSON lines
    or a CSV header) named like an owner, parcel id, situs, physical or mailing
    address column. The kind and the offset or key class are named, never the value."""
    text = data.decode("utf-8", errors="replace")
    for kind, pattern in _PERSONAL_TEXT.items():
        found = pattern.search(text)
        if found is not None:
            return f"{kind} at byte offset {found.start()}"
    at = _street(text)
    if at is not None:
        return f"street address at byte offset {at}"
    docs = _parsed(text)
    keys: set[str] = set()
    if docs is None:
        header = text.split("\n", 1)[0]
        keys = set(header.split(",")) if "," in header else set()
    for doc in docs or []:
        found_keys, nodash = _walk(doc)
        if nodash:
            return "a parcel id without dashes under a parcel key"
        keys |= found_keys
    if any(personal_key(k) for k in keys):
        return "a key named like an owner, parcel id, situs or mailing column"
    return None


# The exact check (lead checker 2026-11-22): when the parcel store is present at
# publish, no published file may hold one of its parcel ids (any table, any form the
# table stores) or one of its NAL phy_addr1 values; with no store it is skipped.
# Lead delta checker: an id of 10 or fewer digits (13 Alachua ids are 6-digit numbers)
# counts only under a parcel key, a number never counts outside one, and an address
# must end in a word (a store value such as "7000 I 75" is no full address).
_ID_TABLES = ("nal-dor", "sdf-dor", "parcels-fgio", "parcels-fgio-rest",
              "parcels-mapdata-dor")  # fmt: skip
_ID_TOKEN = re.compile(r"(?<![0-9A-Za-z.-])[0-9][0-9A-Za-z-]{5,}(?![0-9A-Za-z-]|\.\d)")
_ADDR_START = re.compile(r"(?<![0-9A-Z])\d{1,6} ")
_SHORT_ID = re.compile(r"\d{1,10}")
_PARCEL_CONTEXT = re.compile(
    r"(?i)(?:parcel|pin|folio)[\w -]{0,20}?[\"']?\s*[:=,]\s*[\"']?(\d{1,10})(?![\d.])"
)


class StoreSets:
    """The store values the exact check looks for: long ids (any token), short ids
    (only under a parcel key) and full addresses."""

    __slots__ = ("addrs", "long_ids", "short_ids")

    def __init__(
        self, ids: frozenset[str], short: frozenset[str], addrs: frozenset[str]
    ):
        self.long_ids = ids
        self.short_ids = short
        self.addrs = addrs


def store_sets(ids: list[str] | set[str], addrs: list[str] | set[str]) -> StoreSets:
    """Split raw store ids and phy_addr1 values into what store_hit looks for."""
    long_ids: set[str] = set()
    short: set[str] = set()
    for i in ids:
        i = str(i).strip()
        if not i:
            continue
        (short if _SHORT_ID.fullmatch(i) else long_ids).add(i)
    full: set[str] = set()
    for a in addrs:
        a = " ".join(str(a).upper().split())
        words = a.split(" ")
        last = words[-1] if words else ""
        if (
            len(words) >= 3
            and _ADDR_START.match(a + " ")
            and sum(c.isalpha() for c in last) >= 2
        ):
            full.add(a)
    return StoreSets(frozenset(long_ids), frozenset(short), frozenset(full))


_StoreKey = tuple[tuple[str, str, int, int], ...]


def store_values(data: Path) -> StoreSets | None:
    """The parcel ids and phy_addr1 values of the store under data, or None when no
    store table is present. Read once per process while its files keep their size and
    mtime (a warm or repeat publish costs nothing; a changed file is read again)."""
    key: list[tuple[str, str, int, int]] = []
    for t in _ID_TABLES:
        for path in sorted((data / "current" / t).glob("co_no=*/part.parquet")):
            st = path.stat()
            key.append((t, str(path), st.st_size, st.st_mtime_ns))
    return _read_store(tuple(key)) if key else None


@functools.lru_cache(maxsize=2)
def _read_store(key: _StoreKey) -> StoreSets:
    import duckdb

    con = duckdb.connect()
    ids: set[str] = set()
    addrs: set[str] = set()
    for table, name, _, _ in key:
        cols = {r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)",
                                          [name]).fetchall()}  # fmt: skip
        if "parcel_id" in cols:
            ids.update(
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT CAST(parcel_id AS VARCHAR) FROM "
                    "read_parquet(?) WHERE parcel_id IS NOT NULL",
                    [name],
                ).fetchall()
            )
        if table == "nal-dor" and "phy_addr1" in cols:
            addrs.update(
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT phy_addr1 FROM read_parquet(?) WHERE "
                    "phy_addr1 IS NOT NULL",
                    [name],
                ).fetchall()
            )
    con.close()
    return store_sets(ids, addrs)


def _addr_hit(text: str, addrs: frozenset[str]) -> bool:
    up = " ".join(text.upper().split())
    for m in _ADDR_START.finditer(up):
        words = up[m.start() : m.start() + 80].split(" ")
        for n in range(3, min(len(words), 9) + 1):
            if " ".join(words[:n]).rstrip('",;:.') in addrs:
                return True
    return False


def _strings(obj: Any) -> tuple[list[str], list[str]]:
    """The keys and string values of a parsed JSON value, and the values (any type
    but bool) under a parcel key."""
    strings: list[str] = []
    parcel: list[str] = []
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            for k, v in o.items():
                strings.append(str(k))
                scalar = isinstance(v, str | int | float) and not isinstance(v, bool)
                if scalar and _parcel_key(str(k)):
                    parcel.append(str(v).strip())
                stack.append(v)
        elif isinstance(o, list):
            stack.extend(o)
        elif isinstance(o, str):
            strings.append(o)
    return strings, parcel


def store_hit(data: bytes, store: StoreSets) -> str | None:
    """Which store value a published file holds, named by kind only, or None."""
    text = data.decode("utf-8", errors="replace")
    docs = _parsed(text)
    if docs is None:
        strings = [text]
        parcel = [m.group(1) for m in _PARCEL_CONTEXT.finditer(text)]
    else:
        strings, parcel = [], []
        for doc in docs:
            found, under = _strings(doc)
            strings += found
            parcel += under
    for v in parcel:
        if v in store.short_ids or v in store.long_ids:
            return "a parcel id of the parcel store"
    for s in strings:
        if any(t in store.long_ids for t in _ID_TOKEN.findall(s)):
            return "a parcel id of the parcel store"
    if store.addrs and any(_addr_hit(s, store.addrs) for s in strings):
        return "a phy_addr1 value of the parcel store"
    return None
