"""This module defines the layer manifest, the run manifest and the results models.

A layer manifest says where one data layer comes from and whether it is usable.
Session 01 made it; Session 02 added the layer index, the add-layer form and its checks;
Session 03 added the calibration consumer step; Session 05 added the input and output
hashes, counties and chunk size a run manifest needs for b2p reproduce. Session V03
added the licence classes (classify_licence, ships), the state FIPS registry behind the
widened CountyFips and the run manifest's lock_sha, in review round 2 the fail-closed
restriction rule of classify_licence, and in review round 3 its positive allowlist
(exact licence identifiers plus a reviewed table of real licence texts). Session V09
added the gate fields of the result rows (coverage_tier, backtest_pass,
pooled_gate_passed, residential_parcels, excluded counties and their parcel share) and
the run manifest's methods_ref and the approved rules each scenario records but does
not simulate (A2-2). Session V21 added the demand-limited fields of the 2.x headline
rows and the manifest's per-scenario summary (team lead decision 2026-11-22).
"""

import datetime as dt
import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple

import pydantic
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_serializer,
    model_validator,
)

from b2p import states
from b2p.fields import Step
from b2p.options import ALL_OPTIONS
from b2p.rules import Hex64, HttpsUrl, Semver, Slug, read_yaml
from b2p.runhash import methods_ref as _methods_ref
from b2p.vocab import CoverageTier

_STRICT = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)

# State FIPS codes in use, by two digit prefix. Source: U.S. Census Bureau, ANSI/FIPS
# state codes, https://www.census.gov/library/reference/code-lists/ansi.html, accessed
# 2026-11-05, "State" table (09 Connecticut, 12 Florida, 49 Utah).
STATE_FIPS: dict[str, str] = {"09": "Connecticut", "12": "Florida", "49": "Utah"}


def _registered_state(code: str) -> str:
    """Return a five digit county FIPS code whose state prefix is in STATE_FIPS."""
    if code[:2] not in STATE_FIPS:
        known = ", ".join(sorted(STATE_FIPS))
        raise ValueError(f"state prefix {code[:2]} of {code} is not one of {known}")
    return code


def _pack_county(number: int) -> int:
    """Return a county number of the active state pack (Florida: DOR 11 to 77)."""
    pack = states.active()
    if number not in pack.county_fips:
        lo, hi = pack.county_numbers
        raise ValueError(f"county number {number} is not one of {lo} to {hi}")
    return number


# A county number of the state pack active at import: its range (Florida: DOR 11 to
# 77, the bounds in the exported run manifest schema), then membership.
_CO_LO, _CO_HI = states.active().county_numbers
CountyNumber = Annotated[int, Field(ge=_CO_LO, le=_CO_HI), AfterValidator(_pack_county)]
# The pattern names the registered state prefixes too, so the exported JSON Schema (and
# the app's ajv gate, V09) refuses what _registered_state refuses.
_FIPS_PATTERN = "^(" + "|".join(sorted(STATE_FIPS)) + ")[0-9]{3}$"
CountyFips = Annotated[
    str, StringConstraints(pattern=_FIPS_PATTERN), AfterValidator(_registered_state)
]
GitCommit = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,40}$")]
RunId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]+$")]
# Session F7 (Q2, lead decision 2026-11-22): a registered post-run analysis the run
# computed, "id@semver" (b2p.analyses.ref; the run writes only registered ones).
AnalysisRef = Annotated[
    str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*@\d+\.\d+\.\d+$")
]
ConsumerStep = Step | Literal["map", "calibration"]

# The licence classes of 06-DESIGN D-2.4 and D-4.9, plus fetch-only (used in runs,
# never shipped) and unclassified (anything else; the data.lock writer refuses it).
LicenceClass = Literal[
    "refused",
    "share-alike",
    "public-record",
    "attribution",
    "permissive",
    "fetch-only",
    "unclassified",
]
# classify_licence first NFKC-normalises the text, so fullwidth and other compatibility
# forms (fullwidth "CC BY-NC", U+FF23 and the like) read as their plain letters (review
# round 2, BUG-D). It then casefolds the text and keeps only its runs of a to z and of
# 0 to 9 as tokens, joined by one space with a space at each end, so "CC BY-NC 4.0",
# "CC_BY_NC", "CC.BY/NC", "(NC)" and "CC-BY-NC4.0" all read " cc by nc ... " (review
# round 1, BUG-A and BUG-C). Every pattern below starts at a token, which the compiled
# class pattern enforces with one leading literal space; that literal prefix lets the
# regex engine skip ahead to spaces, about ten times faster than a leading \b.
_TOKEN = re.compile(r"[a-z]+|[0-9]+")
_CC = r"(?:cc|creative ?commons)"
# A text that names a Creative Commons licence (any spelling, glued or a CC URL path).
# In such a text a lone "nc" or "nd" token is refused and a lone "sa" token is
# share-alike, wherever it stands ("CC BY 4.0 NC", "Creative Commons Attribution (NC)").
# Review round 6 (BUG-I): "creative commons" alone (spaced or glued) names a CC
# licence too ("Creative Commons, see terms. NC").
_NAMES_CC = re.compile(
    rf" (?:{_CC} ?(?:by|attribution|licen[cs]es?)|ccby[a-z]*|by ?(?:sa|nc|nd))\b"
    r"| creative ?commons"
)
_CC_TOKENS: dict[str, tuple[str, ...]] = {"refused": (" nc ", " nd ")}
# Review round 5 (BUG-H): in a text that names a CC licence, a token glued from the CC
# parts sa, nc and nd that holds nc or nd ("ncsa", "ndsa", "sanc", "ncnd") is refused
# like a lone " nc " or " nd " ("Creative Commons Attribution NCSA 4.0"). "sand" is a
# word, not a CC name, so it is left alone. Review round 6 (BUG-J): the round 5 form
# (?:sa|nc|nd)*n[cd](?:sa|nc|nd)* tried every split of one long token, quadratic
# ("CC BY 4.0 " + "nc" * 16000 + "x" took about 3 s). Here only sa may come before the
# first nc or nd, and every quantifier is possessive, so one start costs at most the
# length of its token and the whole search stays linear. Review round 6 (BUG-I, LOW
# edge cases) also lets the glued token end in "igo" (the CC 3.0 IGO port,
# "ncsaigo") and refuses, in such a text, NC or ND spelt with a dot or dash between
# the letters ("N.C.", "N-D" read " n c ", " n d ") and NonCommercial cut short and
# glued ("NoComm", "NonComm"); "no comment" stays apart and is not refused. A lone
# "sand" token right before a digit or at the end of the text reads as SA plus ND
# ("CC BY 4.0 SAND", "CC BY 4.0SAND-4.0") and is refused; before a word it stays a
# word ("CC BY 4.0, sand and gravel pits").
_CC_GLUED_REFUSED = re.compile(
    r" (?:(?!sand )(?:sa)*+n[cd](?:sa|nc|nd|igo)*+ |sand (?:[0-9]|$)|n [cd] |non?comm)"
)
# Review round 6 (BUG-I and BUG-J): one linear rule for NC or ND next to a CC name,
# separate or glued. A run starts at a token that begins with a CC name (cc, by,
# attribution, creative commons or creativecommons) and goes on over the CC units
# cc, by, sa, attribution, creative and commons, with or without spaces between
# them. When the first unit that is none of these is nc or nd and the rest of that
# token is CC units too (or "igo", the CC 3.0 IGO port), the text is refused:
# "Attribution-NC-SA 4.0", "Creative Commons NC", "creativecommonsbyncsa", "CREATIVE
# COMMONS ATTRIBUTIONNCSA", "cc by sa nc", "ccncsa", "CC BY-NCIGO", "CCSAND". The
# units form a prefix-free code, so a run has one reading, and every quantifier is
# possessive, so nothing backtracks. A run never crosses a space into a token that
# begins with a CC name: a new run starts there instead, so each token is scanned by
# one run at most and the rule stays linear however many names a text repeats ("by "
# * 16000). That loses nothing: the last name before an nc or nd starts a run that
# reaches it. As before, a lone "sand" token right after cc, attribution or
# (creative) commons is a word, not "sa nd" ("cc sand", "Attribution: Sand County");
# after "by" it is still refused ("by sand"). The rule replaces the round 5 patterns
# (?:cc ?)?by ?(?!sand\b)(?:sa|nc|nd)*n[cd](?:sa|nc|nd)*\b and
# cc ?(?!sand\b)(?:(?:by|sa|nc|nd) ?)*?n[cd](?:by|sa|nc|nd)*\b, which tried every
# split of one long token ("cc by " + "nc" * 16000 + "x" took about 13 s). It is one
# more alternative of the refused pattern, so it adds no extra scan of the text.
_CC_NAME = "(?:cc|by|attribution|creative ?commons)"
_CC_UNITS = "cc|by|sa|attribution|creative|commons"
_CC_RUN = (
    _CC_NAME
    + rf"(?:{_CC_UNITS}|(?:(?<= cc)|(?<=attribution)|(?<=commons)) sand(?= )"
    + rf"| (?!{_CC_NAME}))*+n[cd](?:{_CC_UNITS}|nc|nd|igo)*+(?= )"
)

# Review round 7 (BUG-K, confirmed by the team lead): the rule is order free. A text is
# refused when it has any NC or ND token AND any CC-family word, anywhere, in either
# order. Rounds 5 and 6 only looked after a CC name, so "Attribution-ShareAlike-NC 4.0"
# fell to the share-alike fallback (and entered data.lock with no free path) and
# "NC-BY 4.0" plus a free path was accepted. Two precompiled searches on the token
# form, no per-character loop. A "run" is one token read as glued units, where a unit
# may hold one space of its own spelling ("n c" for N.C., "non comm", "share alike",
# "creative commons"), so "AttributionN.C.", "NonComm-BY" glued and "ncattribution"
# all parse:
#   CC units       creativecommons, creative commons, cc, by, attribution, attrib,
#                  sharealike, share alike
#   neutral units  sa, igo, international
#   NC units       nc, nd, n c, n d, ncomm, nocomm, noncom, noncomm, noncommerical
#                  (and the spaced forms non com, non comm), noderiv, noderivs,
#                  noderivative(s), noderivitive(s) (and "no deriv...")
#   _NC_TOKEN finds a run with an NC unit; _CC_WORD finds a run with a CC unit. The
#   text is refused when both match, so "bync", "ccbyndsa", "attributionnc",
#   "ncattribution", "sanc" are refused on their own, while "ncsa" alone (no CC unit)
#   is not: "University of Illinois/NCSA Open Source License" stays unclassified.
# A lone "sand" token right before a digit or at the end reads as SA plus ND ("by
# sand", "attrib sand 4.0"), except right after cc, attribution or commons, where the
# round 6 rule keeps it a word ("cc sand"); glued ("ccsand") it parses as units.
# The units are a prefix-free code (longer spellings first where one is a prefix of
# another), every loop is possessive and a run must end at a space, so each token is
# parsed once and a miss costs at most the token plus one split unit: both searches
# are linear (1 MB cases are in the tests).
_CC_UNIT = "creative ?commons|cc|by|attribution|attrib|share ?alike"
_NEUTRAL_UNIT = "sa|igo|international"
# In "noderivs" the s is part of the unit unless it starts "sa" or "share" ("noderiv" +
# "sa", "noderiv" + "sharealike"), but "noderivs" + "attribution" keeps its s.
_NC_UNIT = (
    "no ?deriv(?:atives?|itives?|ives?|s(?!a(?!ttrib)|hare))?+"
    "|non ?comm(?:erical)?+|non ?com|nocomm|ncomm|n ?[cd]"
)
_ANY_UNIT = f"{_CC_UNIT}|{_NEUTRAL_UNIT}|{_NC_UNIT}"
# The two-letter lookahead is a cheap guard: every unit starts with one of these pairs,
# so most words fail at once (the 17 real texts search about 40 percent faster).
_UNIT_START = "(?=cc|cr|by|at|sh|sa|ig|in|n[ocd ])"
_NC_TOKEN = re.compile(
    rf" {_UNIT_START}(?:(?!sand )(?:{_CC_UNIT}|{_NEUTRAL_UNIT})*+(?:{_NC_UNIT})"
    rf"(?:{_ANY_UNIT})*+(?= )"
    r"|(?<! cc )(?<! attribution )(?<! commons )sand (?:[0-9]|$))"
)
_CC_WORD = re.compile(
    rf" {_UNIT_START}(?:{_NEUTRAL_UNIT}|{_NC_UNIT})*+(?:{_CC_UNIT})"
    rf"(?:{_ANY_UNIT})*+(?= )"
)

# The refused patterns (NonCommercial, NoDerivatives, commercial-use limits, closed).
# Since run 19 (team lead decision, 2026-11-06) they only choose the message: refused
# instead of unclassified. Every usable class, share-alike included, comes from the
# reviewed ALLOW_LIST below by exact match, so removing every pattern here cannot let a
# restricted text reach a usable class. Each entry starts at a token; the leading
# space is added when the class compiles.
_CLASS_SOURCES: tuple[tuple[LicenceClass, tuple[str, ...]], ...] = (
    (
        "refused",
        (
            # NonCommercial or NoDerivatives next to "by" ("cc by nc", "by nc nd",
            # "by sa nc", the URL path "licenses by nc 4 0") or glued ("ccbync").
            r"(?:cc ?)?by ?(?:sa ?)?n[cd]\b",
            r"ccby[a-z]*n[cd]\b",
            # Review round 5 (BUG-H): NC or ND glued to SA, to each other or after
            # "cc" or "by" ("ccbyncsa", "cc byncsa", "by ncsa", "byndsa", "ccncsa",
            # "cc by ncnd", the URL path "licenses byncsa 4 0"). The rules above need a
            # word boundary right after nc or nd, so "ncsa" slipped past them. Since
            # review round 6 (BUG-J) the linear _CC_RUN rule above does this check.
            _CC_RUN,
            # Review round 7 (BUG-K): NC or ND next to SA or to each other as separate
            # tokens needs no CC word ("NC-SA 4.0", "NC-ND 4.0", "SA-NC", "ND SA"), and
            # so does a glued token with two NC or ND parts ("ncnd", "ncndsa"). A lone
            # glued "ncsa" is not refused here, so "University of Illinois/NCSA Open
            # Source License" stays unclassified.
            r"n[cd] (?:n[cd]|sa) ",
            r"sa n[cd] ",
            r"(?:sa)*+n[cd](?:sa)*+n[cd](?:sa|nc|nd)*+ ",
            r"non ?commercial\b",
            r"no ?deriv(?:ative)?s?\b",
            r"derivative works? (?:are |is )?(?:not permitted|not allowed|prohibited"
            r"|forbidden)\b",
            r"(?:may|must|shall|can|do) ?not (?:[a-z0-9]+ ){0,15}?(?:create|make"
            r"|produce|prepare) derivative works?\b",
            # Commercial-use limits (review round 1, BUG-B).
            r"commercial use (?:is |are )?(?:prohibited|forbidden|not permitted"
            r"|not allowed)\b",
            r"no commercial\b",
            r"not for commercial\b",
            r"except (?:for )?commercial\b",
            r"personal use only\b",
            r"not for resale\b",
            r"educational use only\b",
            r"non ?profit use only\b",
            r"proprietary\b",
            r"all rights reserved\b",
            r"log ?in required\b",
            r"requires? (?:a )?(?:log ?in|sign ?in|paid account)\b",
            r"paid (?:access|subscription|licen[cs]e)\b",
            r"subscription required\b",
            r"(?:by|upon|on) request only\b",
        ),
    ),
)
_CLASS_PATTERNS: tuple[tuple[LicenceClass, re.Pattern[str]], ...] = tuple(
    (name, re.compile(" (?:" + "|".join(parts) + ")")) for name, parts in _CLASS_SOURCES
)
_REFUSED = dict(_CLASS_PATTERNS)["refused"]
SHIPPED_CLASSES: frozenset[LicenceClass] = frozenset({"permissive", "attribution"})

# Review round 2 (BUG-B2): the fail-closed restriction rule. A restriction word is any
# word containing "commerc" (commercial, commercially, noncommercial, ecommerce), the
# words "profit", "nonprofit" and "nonprofits" ("non-profit" and "for-profit" read
# "non profit" and "for profit"), or any word starting with "resal", "resell" or
# "deriv" (resale, reselling, derivative, derivatives, derivs, derived), or "resold".
# "profits" is not one: "loss of anticipated profits" in the acsc-boundaries liability
# disclaimer limits no use. A text with a restriction word outside every allow phrase
# is refused, whatever permissive, attribution, public-record or fetch-only words it
# also has. The tests in test_licence_classes.py pin the rule. A plain substring test
# finds "commerc" anywhere; one regex, anchored on the leading space every token has
# in the token form, finds the other words. Together they run faster than one regex
# or eight substring tests.
_RESTRICTION = re.compile(r" (?:profit |nonprofits? |res(?:old |al|ell)|deriv)")
# The only phrases that lift a restriction word. A phrase does not count right after a
# negation (no, not, non, nor, never, cannot, without, or the t of don't, can't) or
# right before a word that adds a condition (only, with, upon, if, subject, ...); the
# possessive ?+ stops "including commercial use only" from matching without its "use".
_ALLOW_PHRASES: tuple[str, ...] = (
    r"commercial use (?:is |are )?(?:permitted|allowed)",
    r"(?:for any purpose )?including commercial(?: uses?| purposes?)?+",
    r"derivative works? (?:are |is )?(?:permitted|allowed)",
    r"may create derivative works?",
)
# The lookbehinds sit after the phrase's leading literal space, so the regex engine
# can skip ahead to spaces; each one checks the word before that space.
_NEGATED = "".join(
    f"(?<! {word} )"
    for word in ("no", "not", "non", "nor", "never", "cannot", "without", "t")
)
_CONDITION = (
    r"(?! (?:only|with|upon|if|when|where|subject|provided|unless|except|after|by"
    r"|under|but|on|for|to|at|via|pending|following|per)\b)"
)
_ALLOWED = re.compile(
    " " + _NEGATED + "(?:" + "|".join(_ALLOW_PHRASES) + ")" + _CONDITION + r"\b"
)


# Run 19 (team lead decision, 2026-11-06): the reviewed ALLOW_LIST. A text gets a usable
# class (permissive, attribution, share-alike) only when its normalised key EXACTLY
# equals the key of one spelling of one entry below, or its token form hashes to a
# reviewed real licence text (REVIEWED_LICENCES). There is no "contains" matching:
# "MIT; no modifications" is not "MIT". The key is the token form (NFKC, casefold, runs
# of a to z and 0 to 9) minus exactly these noise tokens: "version", "international",
# "license", "licence", and "v" when a number follows it. Nothing else is dropped.
# Each entry cites the SPDX License List (https://spdx.org/licenses/, which lists every
# id below) and the licence's own page: the Creative Commons deed
# (https://creativecommons.org/...), the Open Data Commons page
# (https://opendatacommons.org/licenses/...), the OSI or ASF page, or 17 U.S.C. 105.
# Every cited page was fetched on 2026-11-06: by the V03 run 20 checker (the SPDX list,
# CC by/2.0, by/3.0/us, by-sa/2.5, by-sa/3.0/igo, zero/1.0, mark/1.0, the three ODC
# pages, OSI mit, bsd-2-clause, bsd-3-clause, ASF LICENSE-2.0, Cornell 17 U.S.C. 105)
# or by the V03 session lead (CC by/4.0, by/3.0, by/2.5, by-sa/4.0, by-sa/3.0,
# by-sa/2.0). Per-id spdx.org/licenses/<id>.html pages were not fetched, so they are not
# cited. Spellings per entry are generated from
# the small rows below: SPDX id, short CC name ("CC BY-SA 4.0"), full deed name, SPDX
# name, and the deed URLs (http and https, with and without a trailing slash, with
# /legalcode and /deed.en). The trailing slash needs no variant: the token form drops
# it.
NOISE_TOKENS = frozenset({"version", "international", "license", "licence"})
_ACCESSED = "accessed 2026-11-06"


class AllowedLicence(NamedTuple):
    """One reviewed licence: SPDX id or plain name, class, source, spellings."""

    spdx_id: str
    licence_class: LicenceClass
    source: str
    spellings: tuple[str, ...]


def _urls(*bases: str) -> tuple[str, ...]:
    return tuple(
        f"{scheme}://{base}{suffix}"
        for base in bases
        for scheme in ("https", "http")
        for suffix in ("", "/", "/legalcode", "/deed.en")
    )


def _spdx_source(spdx_id: str, page: str) -> str:
    return (
        f"SPDX License List https://spdx.org/licenses/ (lists {spdx_id}); {page}, "
        f"{_ACCESSED}"
    )


def _cc_entry(kind: str, ver: str, tail: str, region: str = "") -> AllowedLicence:
    """Return the CC BY or CC BY-SA entry for one version (region: "us" or "igo")."""
    sa = kind == "BY-SA"
    cls: LicenceClass = "share-alike" if sa else "attribution"
    spdx = f"CC-{kind}-{ver}" + (f"-{region.upper()}" if region else "")
    short = f"CC {kind} {ver}" + (f" {region.upper()}" if region else "")
    name = "Attribution-ShareAlike" if sa else "Attribution"
    spdx_name = "Attribution Share Alike" if sa else "Attribution"
    path = f"creativecommons.org/licenses/{kind.lower()}/{ver}" + (
        f"/{region}" if region else ""
    )
    return AllowedLicence(
        spdx,
        cls,
        _spdx_source(spdx, f"CC deed https://{path}/"),
        (
            spdx,
            short,
            f"Creative Commons {name} {ver} {tail}",
            f"Creative Commons {spdx_name} {ver} {tail}",
            *_urls(path),
        ),
    )


ALLOW_LIST: tuple[AllowedLicence, ...] = (
    AllowedLicence(
        "CC0-1.0",
        "permissive",
        _spdx_source(
            "CC0-1.0", "CC deed https://creativecommons.org/publicdomain/zero/1.0/"
        ),
        (
            "CC0-1.0",
            "CC0 1.0",
            "CC0 1.0 Universal",
            "Creative Commons Zero v1.0 Universal",
            *_urls("creativecommons.org/publicdomain/zero/1.0"),
        ),
    ),
    AllowedLicence(
        "PDDL-1.0",
        "permissive",
        _spdx_source(
            "PDDL-1.0", "ODC page https://opendatacommons.org/licenses/pddl/1-0/"
        ),
        (
            "PDDL-1.0",
            "PDDL 1.0",
            "Open Data Commons Public Domain Dedication & License 1.0",
            "Open Data Commons Public Domain Dedication and License v1.0",
            *_urls("opendatacommons.org/licenses/pddl/1-0"),
        ),
    ),
    AllowedLicence(
        "Public Domain",
        "permissive",
        "Plain name, existing V03 allow-list entry; CC Public Domain Mark deed "
        f"https://creativecommons.org/publicdomain/mark/1.0/, {_ACCESSED}",
        ("Public Domain", "Public-Domain"),
    ),
    AllowedLicence(
        "Public Domain Mark 1.0",
        "permissive",
        "CC Public Domain Mark 1.0 deed "
        f"https://creativecommons.org/publicdomain/mark/1.0/, {_ACCESSED}",
        (
            "Public Domain Mark 1.0",
            "PDM 1.0",
            *_urls("creativecommons.org/publicdomain/mark/1.0"),
        ),
    ),
    AllowedLicence(
        "U.S. Government Work",
        "permissive",
        "Plain name, existing V03 allow-list entry; 17 U.S.C. 105 "
        f"https://www.law.cornell.edu/uscode/text/17/105, {_ACCESSED}",
        ("U.S. Government Work", "US Government Work"),
    ),
    AllowedLicence(
        "MIT",
        "permissive",
        _spdx_source("MIT", "OSI https://opensource.org/license/mit"),
        ("MIT", "MIT License"),
    ),
    AllowedLicence(
        "BSD-2-Clause",
        "permissive",
        _spdx_source("BSD-2-Clause", "OSI https://opensource.org/license/bsd-2-clause"),
        (
            "BSD-2-Clause",
            "BSD 2-Clause",
            'BSD 2-Clause "Simplified" License',
        ),
    ),
    AllowedLicence(
        "BSD-3-Clause",
        "permissive",
        _spdx_source("BSD-3-Clause", "OSI https://opensource.org/license/bsd-3-clause"),
        (
            "BSD-3-Clause",
            "BSD 3-Clause",
            'BSD 3-Clause "New" or "Revised" License',
        ),
    ),
    AllowedLicence(
        "Apache-2.0",
        "permissive",
        _spdx_source("Apache-2.0", "ASF https://www.apache.org/licenses/LICENSE-2.0"),
        (
            "Apache-2.0",
            "Apache 2.0",
            "Apache License 2.0",
            "Apache License, Version 2.0",
            *_urls("www.apache.org/licenses/LICENSE-2.0"),
        ),
    ),
    _cc_entry("BY", "4.0", "International"),
    _cc_entry("BY", "3.0", "Unported"),
    _cc_entry("BY", "3.0", "United States", "us"),
    _cc_entry("BY", "2.5", "Generic"),
    _cc_entry("BY", "2.0", "Generic"),
    AllowedLicence(
        "ODC-By-1.0",
        "attribution",
        _spdx_source(
            "ODC-By-1.0", "ODC page https://opendatacommons.org/licenses/by/1-0/"
        ),
        (
            "ODC-By-1.0",
            "ODC-By 1.0",
            "Open Data Commons Attribution License v1.0",
            *_urls("opendatacommons.org/licenses/by/1-0"),
        ),
    ),
    _cc_entry("BY-SA", "4.0", "International"),
    _cc_entry("BY-SA", "3.0", "Unported"),
    _cc_entry("BY-SA", "3.0", "IGO", "igo"),
    _cc_entry("BY-SA", "2.5", "Generic"),
    _cc_entry("BY-SA", "2.0", "Generic"),
    AllowedLicence(
        "ODbL-1.0",
        "share-alike",
        _spdx_source(
            "ODbL-1.0", "ODC page https://opendatacommons.org/licenses/odbl/1-0/"
        ),
        (
            "ODbL-1.0",
            "ODbL",
            "ODbL 1.0",
            "Open Database License (ODbL) v1.0",
            "Open Data Commons Open Database License v1.0",
            *_urls(
                "opendatacommons.org/licenses/odbl/1-0",
                "opendatacommons.org/licenses/odbl",
            ),
        ),
    ),
)


class ReviewedLicence(BaseModel):
    """One reviewed real licence text: its class, the layers that quote it, a note."""

    model_config = _STRICT

    licence_class: LicenceClass
    layers: tuple[str, ...]
    note: str


_REVIEW_NOTE = (
    "approved by the team lead, STATUS Decisions row "
    '"V03 reviewed layer licences", 2026-11-07'
)
# transit-gtfs is fetch-only (lock-only, not shipped) until its current licence is
# confirmed: the 2022 "Public Domain" listing is quoted, but the Fall 2026 feed zip has
# no licence (D-2.3; same Decisions row).
# The reviewed table: sha256 of the token form (see _normalise) of each real
# layers/<id>/manifest.yaml licence text whose class is usable today. Changing any
# letter or digit of a reviewed text changes its hash, so the text drops to
# unclassified until a reviewer adds the new hash here. impact-fees and
# income-limits-fhfc are refused by the patterns; acsc-boundaries, flood-nfhl and
# property-insurance wait for team lead rulings and are not listed. A dict lookup on a
# hash is faster than scanning the old class patterns over a two-kilobyte text.
_REVIEWED_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "3276804fbc0db7795e15ace0003f47621d833797df2a1a38f47ee5b742832714",
        "fetch-only",
        ("bebr-projections",),
    ),
    (
        "dc59962bcbb09863f53132a0f520937fdd0eae0304fd3bf02af13afabab437f1",
        "permissive",
        ("construction-cost-bps",),
    ),
    (
        "c7a0b4bde923dffe93960ee6cefde3d15a5d0af62792a1d3eeacf042c80c26c7",
        "permissive",
        ("counties-census", "places-census"),
    ),
    (
        "57f6b4ec6a2baa6f088a6ca65e2c9b39026b1390751ab1e447aa3dc420e211a1",
        "permissive",
        ("permits-bps",),
    ),
    (
        "4b799d48e2cb1efe2a46ede279e50001da0d3b2585b5e1c8bea1985a4b2a7c4b",
        "fetch-only",
        ("transit-gtfs",),
    ),
    (
        "cae108cdf8d2d1d4bd671e21e044433154a75f55d20868424d2e505be425adb2",
        "public-record",
        ("millage-dor",),
    ),
    (
        "e0585804783e6b5b864c0b7c0a623b12ddef2f16fb5fe9781686d98e9fd4aaa4",
        "public-record",
        ("nal-dor",),
    ),
    (
        "9a2bff6f3283900996f9967d370c27b004d9f0152802e130d1666529d16cc495",
        "public-record",
        ("parcels-fgio",),
    ),
    (
        "6f145304c31851c86e974952406c1e9bad6d1f8175002d1bf36295f630c42c89",
        "public-record",
        ("zoning-verified",),
    ),
)
# Session V11a (team lead, STATUS Decisions row "V11a licence classes", 2026-11-07):
# zoning-rules (the hand table of adopted code values), zoning-proxy after A1-4 (the
# keyless UF GeoPlan MapServer FLU text; its old FeatureServer text, reviewed
# public-record, is quoted by no layer any more and was removed so a stale text cannot
# pass) and the lock-only Flix GTFS row (transit-gtfs-flix-us, the lock text in
# layers/transit-gtfs/licences.yaml). A lock source that is not a layer is listed by
# its data.lock source id.
_V11A_NOTE = (
    'approved by the team lead, STATUS Decisions row "V11a licence classes", 2026-11-07'
)
_V11A_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "80320aace492a827b6927b5eaa0488ef87a556377069f5c704d21395058b3461",
        "public-record",
        ("zoning-rules",),
    ),
    (
        "8507b1483cdf61b2da82089c3d63608ea34eca408af5f8164b2ebdadfc5835de",
        "attribution",
        ("zoning-proxy",),
    ),
    (
        "b369f12f131395b1325a476c5348c44ae058dd01f38f56e40c208eebd8eeabed",
        "fetch-only",
        ("transit-gtfs-flix-us",),
    ),
)
# Session V12 (D-1.15): rents-acs replaces the retired HUD rents layer, whose reviewed
# text is quoted by no layer any more and was removed so a stale text cannot pass. The
# rents-acs text is the three Census quotes reviewed permissive for
# construction-cost-bps plus the Census Data API attribution notice (shown although the
# layer reads the keyless summary files, not the API; 06-source-sweep row 9). Proposed
# permissive by the V12 builder, the same class as construction-cost-bps; the team lead
# confirms it in the STATUS Decisions table (TEAM NOTE in session-V12.md).
_V12_NOTE = (
    "proposed by the V12 builder (construction-cost-bps Census quotes plus the Census "
    "API attribution notice); team lead to confirm in STATUS Decisions, 2026-11-07"
)
_V12_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "7a1a49be6ab87c4ad6cbd7ff61b31e9936024f37fcae545fd0c98389fb70833c",
        "permissive",
        ("rents-acs",),
    ),
)
# Session V22 (B12 walk network): the two new layers the team lead approved on
# 2026-11-08, STATUS Decisions rows "V22 roads (A3 exception)" (TIGER/Line roads, US
# government work, public domain, 17 USC 105: permissive) and "V22 NTAD stops" (BTS
# NTAD ArcGIS Online item 959b4adc3ff94bc6a46f2c1d515d09aa, CC-BY-3.0 US with
# attribution in NOTICE: attribution).
_V22_NOTE = (
    'approved by the team lead, STATUS Decisions rows "V22 roads (A3 exception)" and '
    '"V22 NTAD stops", 2026-11-08'
)
_V22_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "267bad52d08d5329a64dc650b3ab7078d56a74fcb9772fbb812023f9aaeed7c7",
        "permissive",
        ("roads-tiger",),
    ),
    (
        "23fd956bab34e77c81c59729cc00053e0ecc530ed26869ca0620ade24d9a3ef9",
        "attribution",
        ("transit-ntad",),
    ),
)
# Session V14b (D-1.18): nfip-policies quotes the OpenFEMA terms with the first
# sentence of their required "not endorsed by FEMA" notice (the second, which holds
# the restriction word "derived", is in its known_limits) and names the data a U.S.
# Government Work (17 U.S.C. 105, the permissive class of the U.S. Government Work
# entry); oir-premiums states that
# OIR gives no reuse terms, so it is fetch-only (R-3.15: lock only, never shipped).
# Proposed by the V14b builder; the team lead confirms both in STATUS Decisions.
_V14B_NOTE = (
    "proposed by the V14b builder (OpenFEMA terms plus 17 U.S.C. 105; OIR no reuse "
    "terms, fetch-only R-3.15); team lead to confirm in STATUS Decisions, 2026-11-09"
)
_V14B_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "e96d4742f88d69118a3a3d030e54a1e716bb8266c4a7f6b693bb578562823d29",
        "permissive",
        ("nfip-policies",),
    ),
    (
        "9a2ef7dc8940402c6fe4a11ade44ecd5652e30795af54be86efe57e02bb0cecf",
        "fetch-only",
        ("oir-premiums",),
    ),
)
# impact-fees: the team lead ruled the reviewed text fetch-only (used in runs and pinned
# in data.lock, never shipped, R-3.15): the Municode/CivicPlus terms restrict
# republication, other hosts state no reuse terms, and s.119.01 F.S. is quoted only as
# a fact. Any edit of the text drops it out of this class until reviewed again.
_V11E_NOTE = (
    'approved by the team lead in the lead session ("Yes, fetch-only"), STATUS '
    'Decisions row "impact-fees licence", 2026-11-16'
)
_V11E_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "6863c2bd3875343bc7c7e6c71644ab29d5c42457883e72a3fd260515d8c23a4d",
        "fetch-only",
        ("impact-fees",),
    ),
)
# Session V11b layers reuse a reviewed text of the same agency word for word, so they
# join that text's entry: parcels-fgio-rest the parcels-fgio text, parcels-mapdata-dor
# and databook-dor the nal-dor text.
_V11B_NOTE = (
    '; V11b layers added by the lead, STATUS Decisions row "V11b licence tuples", '
    "2026-11-09"
)
_V11B_SHARED: dict[str, tuple[str, ...]] = {
    "9a2bff6f3283900996f9967d370c27b004d9f0152802e130d1666529d16cc495": (
        "parcels-fgio-rest",
    ),
    "e0585804783e6b5b864c0b7c0a623b12ddef2f16fb5fe9781686d98e9fd4aaa4": (
        "parcels-mapdata-dor",
        "databook-dor",
    ),
}
# Session V15: census-vintages (ACS and BPS backtest vintages) quotes the rents-acs
# text word for word, so it joins that entry; proposed by the V15 builder, the team
# lead confirms it in STATUS Decisions (session-V15.md FOR THE TEAM LEAD). nal-prior-dor
# (prior-year NAL 2023F, team lead OK 2026-11-09) quotes the nal-dor text word for word.
_V15_NOTE = (
    "; census-vintages proposed by the V15 builder (rents-acs text word for word) "
    "and nal-prior-dor (nal-dor text word for word, team lead OK 2026-11-09), "
    "team lead to confirm in STATUS Decisions, 2026-11-09"
)
_V15_SHARED: dict[str, tuple[str, ...]] = {
    "e0585804783e6b5b864c0b7c0a623b12ddef2f16fb5fe9781686d98e9fd4aaa4": (
        "nal-prior-dor",
    ),
    "7a1a49be6ab87c4ad6cbd7ff61b31e9936024f37fcae545fd0c98389fb70833c": (
        "census-vintages",
    ),
}
# Session V20 (W1-12): fit-vintages quotes the Federal Reserve Board website policy
# (public domain unless marked, cite the Board) and the reviewed nfip-policies text
# word for word; census-seq-vintages quotes the three Census quotes of the rents-acs
# text word for word plus its keyless sequence-file sentence. Proposed by the V20
# builder, confirmed by the lead in STATUS Decisions rows "V20 W1-12 licences" and
# "V20 ACS 2018-2020 (A2)" (2026-11-15).
_V20_NOTE = (
    "proposed by the V20 builder (fit-vintages: Board website policy public domain "
    "quote plus the nfip-policies text word for word; census-seq-vintages: the Census "
    "quotes word for word plus the keyless sequence-file sentence); confirmed by the "
    'lead, STATUS Decisions rows "V20 W1-12 licences" and "V20 ACS 2018-2020 (A2)", '
    "2026-11-15; housing-units-pep: the Census quotes word for word plus the keyless "
    'popest-tables sentence, lead row "V20 WP3 decisions" Q-W3-3, 2026-11-15'
)
_V20_ROWS: tuple[tuple[str, LicenceClass, tuple[str, ...]], ...] = (
    (
        "f494e00e99e70f99fc321e2e8b61af18467345ed5c1747f3ede8461495bcd45e",
        "permissive",
        ("fit-vintages",),
    ),
    (
        "064bbb039bea9d21d6f95fda9bc1da211091258c1cee3ba646e9fce9ecf7aea0",
        "permissive",
        ("census-seq-vintages",),
    ),
    # WP3: housing-units-pep, the Census quotes word for word plus its keyless
    # popest-tables sentence (STATUS "V20 WP3 decisions" Q-W3-3, 2026-11-15)
    (
        "01bb7be00acec37766b369f279f2dd73238e448839898ebbdeb851477c018b3c",
        "permissive",
        ("housing-units-pep",),
    ),
)
REVIEWED_LICENCES: dict[str, ReviewedLicence] = {
    sha: ReviewedLicence(
        licence_class=cls,
        layers=layers + _V11B_SHARED.get(sha, ()) + _V15_SHARED.get(sha, ()),
        note=note
        + (_V11B_NOTE if sha in _V11B_SHARED else "")
        + (_V15_NOTE if sha in _V15_SHARED else ""),
    )
    for rows, note in (
        (_REVIEWED_ROWS, _REVIEW_NOTE),
        (_V11A_ROWS, _V11A_NOTE),
        (_V12_ROWS, _V12_NOTE),
        (_V22_ROWS, _V22_NOTE),
        (_V14B_ROWS, _V14B_NOTE),
        (_V20_ROWS, _V20_NOTE),
        (_V11E_ROWS, _V11E_NOTE),
    )
    for sha, cls, layers in rows
}
_REVIEWED_CLASS: dict[str, LicenceClass] = {
    sha: entry.licence_class for sha, entry in REVIEWED_LICENCES.items()
}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _tokens(folded: str) -> str:
    return " " + " ".join(_TOKEN.findall(folded)) + " "


def _normalise(text: str) -> str:
    """Return the token form classify_licence matches against (see _TOKEN)."""
    return _tokens(_fold(text))


# Review round 4, BUG-F and BUG-G: the token form keeps only a to z and 0 to 9, so
# anything else drops out of it. A restriction written in another script (Chinese "no
# commercial use" after "MIT") or with symbols that have no NFKC decomposition
# (negative squared letters, Braille, regional indicators, tag characters, emoji) used
# to vanish and the text kept the class of its ASCII part. The rule fails closed:
# after NFKC and casefold, a text is foreign when it has any non-ASCII character
# outside HARMLESS_NON_ASCII, a fixed allowlist of punctuation and spaces seen in real
# licence texts (no-break space, copyright and registered signs, hyphens and dashes
# U+2010 to U+2015, curly quotes, bullet, ellipsis). Letters, digits, symbols,
# combining marks, format characters (zero-width space, byte order mark, tags),
# private use, surrogates and unassigned code points are all foreign. A foreign text
# never takes the identifier or reviewed path. Deleting the ASCII bytes first leaves
# only the few non-ASCII characters to test, so the check stays a short set test, not
# a scan of the whole text.
HARMLESS_NON_ASCII = frozenset(
    "\u00a0\u00a9\u00ae\u2010\u2011\u2012\u2013\u2014\u2015"
    "\u2018\u2019\u201c\u201d\u2022\u2026"
)
_ASCII = bytes(range(128))


def _has_foreign(folded: str) -> bool:
    if folded.isascii():
        return False
    rest = folded.encode("utf-8", "surrogatepass").translate(None, _ASCII)
    return not HARMLESS_NON_ASCII.issuperset(rest.decode("utf-8", "surrogatepass"))


def _allow_key(normal: str) -> str:
    """Return the allow-list key of a token form: NOISE_TOKENS dropped, and "v" when a
    number follows it. Everything else must match exactly."""
    words = normal.split()
    kept = [
        w
        for i, w in enumerate(words)
        if w not in NOISE_TOKENS
        and not (w == "v" and i + 1 < len(words) and words[i + 1].isdigit())
    ]
    return " " + " ".join(kept) + " "


def allow_list_key(text: str) -> str:
    """Return the key the ALLOW_LIST is matched on (public for tests)."""
    return _allow_key(_normalise(text))


def _build_identifiers() -> dict[str, LicenceClass]:
    table: dict[str, LicenceClass] = {}
    for entry in ALLOW_LIST:
        for spelling in entry.spellings:
            key = allow_list_key(spelling)
            if table.setdefault(key, entry.licence_class) != entry.licence_class:
                raise ValueError(f"allow-list spelling {spelling!r} has two classes")
    return table


# The key of every reviewed spelling, built once at import.
LICENCE_IDENTIFIERS: dict[str, LicenceClass] = _build_identifiers()
# No spelling key is longer than this; a longer text skips the key step (it can only
# match by its reviewed hash), which keeps long and hostile texts linear and fast.
_MAX_KEY = 2 * max(len(k) for k in LICENCE_IDENTIFIERS) + 64


def _has_restriction_word(normal: str) -> bool:
    return "commerc" in normal or _RESTRICTION.search(normal) is not None


def _classify(normal: str, foreign: bool = False) -> LicenceClass:
    # Usable classes come only from here: an exact ALLOW_LIST key or a reviewed real
    # text hash. A text with characters the token form cannot see never takes this
    # path (BUG-F, BUG-G).
    if not foreign:
        if len(normal) <= _MAX_KEY:
            exact = LICENCE_IDENTIFIERS.get(_allow_key(normal))
            if exact is not None:
                return exact
        reviewed = _REVIEWED_CLASS.get(hashlib.sha256(normal.encode()).hexdigest())
        if reviewed is not None:
            return reviewed
    # From here the result is refused or unclassified, never usable. The patterns only
    # choose the clearer message; with every one removed the result is unclassified.
    if _REFUSED.search(normal):
        return "refused"
    if _has_restriction_word(normal) and _has_restriction_word(
        _ALLOWED.sub(" ", normal)
    ):
        return "refused"
    # Review round 7 (BUG-K): any NC or ND token plus any CC-family word.
    if _CC_WORD.search(normal) and _NC_TOKEN.search(normal):
        return "refused"
    if _NAMES_CC.search(normal) is not None and (
        any(tok in normal for tok in _CC_TOKENS["refused"])
        or _CC_GLUED_REFUSED.search(normal) is not None
    ):
        return "refused"
    return "unclassified"


def classify_licence(text: str) -> LicenceClass:
    """Return the licence class of a licence text. A usable class (permissive,
    attribution, share-alike, public-record, fetch-only) only when the normalised text
    exactly matches a reviewed ALLOW_LIST spelling (noise words aside, see
    NOISE_TOKENS) or hashes to a reviewed real text in REVIEWED_LICENCES. Otherwise
    refused when a refused pattern or restriction rule matches (message only), else
    unclassified (fail closed). A text with any non-ASCII character outside
    HARMLESS_NON_ASCII after NFKC and casefold is never usable (review round 4)."""
    folded = _fold(text)
    return _classify(_tokens(folded), _has_foreign(folded))


def ships(licence_class: str) -> bool:
    """Return True when data of this class may ship as a release asset (D-4.9):
    permissive and attribution only; share-alike is a note, never a shipped asset."""
    return licence_class in SHIPPED_CLASSES


def _check_interval(p10: float, median: float, p90: float) -> None:
    if not p10 <= median <= p90:
        raise ValueError(f"need p10 <= median <= p90, got {p10}, {median}, {p90}")


class Snapshot(BaseModel):
    model_config = _STRICT

    date: dt.date
    sha256: Hex64
    rows: int = Field(ge=0)


class DownloadSize(BaseModel):
    """The largest single file a layer's fetch downloads, as its publisher lists it
    (Session F7 for V34, G1, lead decision 2026-11-22): a sample fetch skips a layer
    listed over b2p.registry.SAMPLE_MAX_BYTES and names it with this size."""

    model_config = _STRICT

    listed_bytes: int = Field(gt=0)
    extent: Literal["county", "statewide", "national"]
    listed: str = Field(min_length=1)  # where and when the size was listed


class Fallback(BaseModel):
    """What a layer-variant run does without this layer (AMENDMENT-A1 A1-4, session
    V25b). kind fallback: text is the stamp every variant Figure carries; kind none:
    the layer cannot be turned off and text is the refusal reason."""

    model_config = _STRICT

    kind: Literal["fallback", "none"]
    text: str = Field(min_length=1)


class LayerManifest(BaseModel):
    model_config = _STRICT

    id: Slug
    name: str
    source_url: HttpsUrl | None
    license: str
    fetch_command: str | None
    join_key: str
    fields: list[str]
    consumer_steps: list[ConsumerStep]
    refresh_cadence: str
    status: Literal["connected", "partial", "proposed", "stale"]
    coverage: str
    snapshot: Snapshot | None
    known_limits: list[str]
    # V25b (A1-4): None means the manifest declares no fallback, so a variant refuses it
    fallback: Fallback | None = None
    # V20-vac: every file the fetch reads when it is more than source_url (NOTICE
    # lists them); left out of the YAML when empty
    source_files: list[HttpsUrl] = Field(default_factory=list)
    # F7 for V34 (G1): the largest single download, when listed; None when not recorded
    download: DownloadSize | None = None

    @model_validator(mode="after")
    def _status_fits(self) -> "LayerManifest":
        if self.status == "connected" and self.snapshot is None:
            raise ValueError("a connected layer needs a snapshot")
        if self.status == "proposed" and self.fetch_command is not None:
            raise ValueError("a proposed layer must have fetch_command null")
        return self


class IndexEntry(BaseModel):
    """One entry of layers/index.yaml, so a deleted layer folder shows as missing."""

    model_config = _STRICT

    id: Slug
    name: str
    consumer_steps: list[ConsumerStep]


class LayerIndex(BaseModel):
    model_config = _STRICT

    layers: list[IndexEntry]

    @model_validator(mode="after")
    def _ids_unique(self) -> "LayerIndex":
        ids = [entry.id for entry in self.layers]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate layer ids in index: {dupes}")
        return self


class LayerForm(BaseModel):
    """The form b2p data add reads; free_path says how anyone gets the data for free."""

    model_config = _STRICT

    name: str = Field(min_length=1, pattern=r"^[^\r\n]+$")
    id: Slug
    source_url: HttpsUrl | None
    license: str = Field(min_length=1)
    free_path: str | None = None
    fetch_command: str | None = None
    join_key: str
    fields: list[str]
    consumer_steps: list[ConsumerStep] = Field(min_length=1)
    refresh_cadence: str


class UserLayerForm(LayerForm):
    """The form b2p data add --user reads (AMENDMENT-A1 A1-4, session V25b): a user
    layer must name its source URL, the date it was accessed and the assumption key
    it feeds, besides the LayerForm fields and the licence gate."""

    source_url: HttpsUrl  # required here, never None
    access_date: dt.date
    feeds_key: str = Field(min_length=1)

    @pydantic.field_validator("access_date")
    @classmethod
    def _not_future(cls, value: dt.date) -> dt.date:
        # V25b (checker low): a source cannot be accessed after today (UTC + 1 day
        # of slack for any time zone)
        if value > dt.datetime.now(dt.UTC).date() + dt.timedelta(days=1):
            raise ValueError(f"access_date {value} is in the future")
        return value


def license_problem(license: str, free_path: str | None) -> str | None:
    """Return why a license is refused, or None when it may be added.

    A refused class (NonCommercial, NoDerivatives, a commercial, profit, resale or
    derivative-use limit, closed) is refused even with a free path (D-2.4), and so is
    an unclassified text with any restriction word, even inside an allow phrase; any
    other unclassified text needs a free_path sentence, except a text with any
    non-ASCII character outside HARMLESS_NON_ASCII, which cannot be checked and is
    refused even with a free path (review round 4, BUG-F and BUG-G); every other
    class is accepted."""
    folded = _fold(license)
    normal = _tokens(folded)
    foreign = _has_foreign(folded)
    licence_class = _classify(normal, foreign)
    if licence_class == "refused" or (
        licence_class == "unclassified" and _has_restriction_word(normal)
    ):
        return (
            f"refused: license {license!r} is restricted (NonCommercial, "
            "NoDerivatives, a commercial, profit, resale or derivative-use limit, "
            "proprietary or closed access); a free_path does not lift this refusal"
        )
    if foreign:
        return (
            f"refused: license {license!r} has characters other than plain ASCII "
            "and common punctuation, so its terms cannot be checked; a free_path "
            "does not lift this refusal (add the licence text in plain English or as "
            "a standard identifier)"
        )
    if (free_path or "").strip() or licence_class != "unclassified":
        return None
    return (
        f"refused: license {license!r} is not a known licence class and the form has "
        "no free_path; add free_path with one sentence saying how anyone can get this "
        "data for free"
    )


def form_manifest(form: LayerForm) -> LayerManifest:
    """Return a new layer manifest: proposed without a fetch command, else stale."""
    free_path = (form.free_path or "").strip()
    return LayerManifest(
        **form.model_dump(exclude={"free_path"}),
        status="proposed" if form.fetch_command is None else "stale",
        coverage="none",
        snapshot=None,
        known_limits=[f"Free path: {free_path}"] if free_path else [],
    )


def error_lines(err: pydantic.ValidationError) -> list[str]:
    """Return one short line per validation error, led by its dotted location."""
    locs = [(".".join(map(str, e["loc"])), e["msg"]) for e in err.errors()]
    return [f"{loc}: {msg}" if loc else msg for loc, msg in locs]


def load_layer(path: Path) -> LayerManifest:
    """Read and validate one layer manifest; raise YamlError or ValidationError."""
    return LayerManifest.model_validate(read_yaml(path))


def read_index(layers: Path) -> list[IndexEntry]:
    """Return the entries of layers/index.yaml, or [] when the file does not exist."""
    path = layers / "index.yaml"
    return LayerIndex.model_validate(read_yaml(path)).layers if path.exists() else []


def is_active(m: LayerManifest) -> bool:
    """Return True when the layer may feed a run, that is, it is not proposed."""
    return m.status != "proposed"


class InputRef(BaseModel):
    model_config = _STRICT

    id: Slug
    version: Semver
    hash: Hex64


class LayerSnapshotRef(BaseModel):
    model_config = _STRICT

    id: Slug
    date: dt.date
    sha256: Hex64


InputRole = Literal[
    "rules",
    "assumptions",
    "assumption_key",
    "baseline",
    "parcels",
    "ceilings",
    "layer_snapshot",
    "state_pack",
    "fitted",  # V21: a county's fitted-parameter file (b2p.fitted), 2.x runs
]


class InputHash(BaseModel):
    """One input of a run: a file (raw bytes hashed), one assumption key, the logical
    parcels of a county chunk, the demand ceilings or a layer snapshot."""

    model_config = _STRICT

    path: str = Field(min_length=1)
    role: InputRole
    key: str | None = None
    sha256: Hex64


class RecordedRule(BaseModel):
    """An approved rule the engine records but does not simulate (A2-2): its field is
    outside the field registry or not read by the engine, or it has no value (a lookup
    table rule). Its clause may still matter; the run only cannot model it."""

    model_config = _STRICT

    id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    clause: str = Field(min_length=1)


class AduStatusCount(BaseModel):
    """One today ADU status of a county's eligible lots (D-1.40, V25 row 10): how many
    eligible lots have it and the jurisdictions (names of assumptions/baseline-zoning)
    any of them lie in."""

    model_config = _STRICT

    lots: int = Field(ge=0)
    jurisdictions: list[str]


class AduBaseline(BaseModel):
    """One county's D-1.40 counts (V25 row 10): the eligible lots (DOR use codes of
    base_use_codes_adu) and those whose ADU status today is "not allowed" or
    "unknown" in assumptions/baseline-zoning.yaml."""

    model_config = _STRICT

    use_codes: list[str] = Field(min_length=1)
    eligible_lots: int = Field(ge=0)
    not_allowed: AduStatusCount
    unknown: AduStatusCount

    @model_validator(mode="after")
    def _within(self) -> "AduBaseline":
        if self.not_allowed.lots + self.unknown.lots > self.eligible_lots:
            raise ValueError("more lots by status than eligible lots")
        return self


class SetAsideRent(BaseModel):
    """One county of a set-aside: the parcels with a set-aside share, those of them
    with both a cap rent and a market rent (measured; NOT FOUND on the rest), and
    those measured whose cap rent is below market rent (elsewhere among the measured
    the set-aside lowers no rent)."""

    model_config = _STRICT

    parcels: int = Field(ge=0)
    # None: a run recorded before the measured count (0828eec to cdb2cbd); its
    # cap_below_market counted a NOT FOUND rent as not below, so nothing is measured.
    measured: int | None = Field(default=None, ge=0)
    cap_below_market: int = Field(ge=0)

    @model_validator(mode="after")
    def _subsets(self) -> "SetAsideRent":
        top = self.parcels if self.measured is None else self.measured
        if not self.cap_below_market <= top <= self.parcels:
            raise ValueError(
                "cap_below_market <= measured <= parcels must hold: "
                f"{self.cap_below_market}, {self.measured}, {self.parcels}"
            )
        return self


class ScenarioScope(BaseModel):
    """A1-6 (V25 row 8): the scope of a bill for one county or city, as its rules file
    names it (county FIPS or place GEOID codes) and, for a county, the land it covers
    (rules.effective_county_area). A statewide bill records none."""

    model_config = _STRICT

    applies_to: Literal["county", "municipality"]
    jurisdictions: list[str] = Field(min_length=1)
    county_area: Literal["unincorporated", "whole_county"] | None = None


class ScenarioRules(BaseModel):
    """The approved rule ids of one scenario and those recorded but not simulated."""

    model_config = _STRICT

    approved: list[str]
    not_simulated: list[RecordedRule]
    # V30 (A2 block): an approved rule sets approval_by_right true (by-right or
    # administrative approval); the Figures then say approval time is not modelled.
    by_right: bool = False
    # V25 (lead decision 2026-11-22): the affordability term years an approved rule
    # sets; no number reads it, so the Figures say it is not valued. Left out of the
    # file when None, so other runs keep their manifest bytes.
    term_years: float | None = None
    # V25 row 8 (A1-6): the scope of a county or city bill; the Figures then say it
    # applies only there and neighbours are not modelled. Left out when None (a
    # statewide bill), so other runs keep their manifest bytes.
    scope: ScenarioScope | None = None
    # V26-sobol (lead decision B 2026-11-23, worklist row 1, D-1.27): per approved
    # rule the parcel column it needs and the data lacks (b2p.scenario
    # MISSING_COLUMN_REASONS says why); left out of the file when empty.
    missing_columns: dict[str, str] = Field(default_factory=dict)

    @model_serializer(mode="wrap")
    def _drop_no_term(self, handler: Any) -> Any:
        out = handler(self)
        if isinstance(out, dict):
            for key in ("term_years", "scope"):
                if out.get(key) is None:
                    out.pop(key, None)
        if isinstance(out, dict) and not out.get("missing_columns"):
            out.pop("missing_columns", None)
        return out

    @model_validator(mode="after")
    def _subset(self) -> "ScenarioRules":
        extra = sorted({r.id for r in self.not_simulated} - set(self.approved))
        if extra:
            raise ValueError(f"not simulated rules not approved: {', '.join(extra)}")
        stray = sorted(set(self.missing_columns) - set(self.approved))
        if stray:
            raise ValueError(f"missing-column rules not approved: {', '.join(stray)}")
        return self


class LayerVariant(BaseModel):
    """A layer-variant run's record (AMENDMENT-A1 A1-4, session V25b): the parent it was
    made from (None for a run started with a layer set directly), the layers off and
    the stamps every Figure of the run carries."""

    model_config = _STRICT

    parent: str | None
    layers_off: list[str] = Field(min_length=1)
    labels: list[str] = Field(min_length=1)


class MethodVariant(BaseModel):
    """A method-variant run's record (AMENDMENT-A2 A2-M5, session V25b WP2): the parent
    it was made from (None for a run started with a methods map directly), the slots
    off the pre-registered defaults with their "id@version", and the stamps every
    Figure of the run carries."""

    model_config = _STRICT

    parent: str | None
    methods: dict[str, str] = Field(min_length=1)
    labels: list[str] = Field(min_length=1)


class RunManifest(BaseModel):
    model_config = _STRICT

    # V30 (WP1, drift S01): manifest_version 2 holds every rules file of the run in
    # rules; a version 1 manifest held only the first as one ref and still reads, as a
    # one-item list (lead decision 2026-11-16, Q4). Another version is refused.
    manifest_version: Literal[1, 2] = 2
    run_id: RunId
    engine_version: str
    git_commit: GitCommit | None
    git_dirty: bool | None = None  # V21 WP2: metadata, not in run_hash
    # V21 (lead, V20-fit's real file): what the run warns about without refusing,
    # such as a fitted file fitted on another data.lock (fit inputs are fit only).
    warnings: list[str] = Field(default_factory=list)
    # V21 (lead, V20-fit): each county class whose fitted alpha is unfit or a zero
    # target in some draws, so it adds 0 units there ("12001 3-4 units: no fit-year
    # starts, adds 0 units in 1,023 of 1,024 draws"); 2.x runs only.
    fit_notes: list[str] = Field(default_factory=list)
    # F7 (Q2): the registered analyses (b2p.analyses) this run computed, empty if none;
    # the Reproduce page lists them from here only. Metadata, not in run_hash.
    analyses: list[AnalysisRef] = Field(default_factory=list)
    rules: list[InputRef] = Field(min_length=1)
    assumptions: InputRef
    layer_snapshots: list[LayerSnapshotRef]
    data_snapshot_date: dt.date
    scenarios: list[str] = Field(min_length=1)
    geography: str
    horizon_years: Literal[5, 10]
    draws: int = Field(gt=0)
    seed: int = Field(ge=0)
    outcome_metric: str
    started_at: dt.datetime
    duration_s: float = Field(ge=0)
    status: Literal["unpublished", "published", "archived"]
    counties: list[CountyNumber] = Field(default_factory=list)
    counties_per_chunk: int | None = Field(default=None, gt=0)
    inputs: list[InputHash] = Field(default_factory=list)
    outputs: dict[str, Hex64] = Field(default_factory=dict)
    # The data.lock sha the run's store was built from; None on legacy data.
    lock_sha: Hex64 | None = None
    # Session V04 (ARCH-4, A2-M2): the run's identity. run_hash names the run folder
    # (run_id equals it); tree_hash is the engine tree hash; methods is the resolved
    # {slot: id@version} map. None only in manifests written before V04.
    run_hash: Hex64 | None = None
    tree_hash: Hex64 | None = None
    methods: dict[str, str] | None = None
    # Session V04 (ARCH-5): the numeric fingerprint of the result files (b2p.numprint:
    # version, per-output records, sha256), the near ties of the option choice, settle
    # and per-draw verdict steps (atom, step, margin, scenario, county), the window
    # they were found with (`estimate`, ARCH-5), and the store fingerprint the reuse
    # check compares first. None only in manifests written before V04 WP3.
    fingerprint: dict[str, Any] | None = None
    near_ties: list[dict[str, Any]] | None = None
    near_ties_window_rel: float | None = None
    store_fingerprint: str | None = None
    # Session V09 (A2-M2): the sha of the methods map above (b2p.runhash.methods_ref);
    # every Figure carries only this reference, the map sits here once. A2-2: per
    # scenario, the approved rules and those recorded but not simulated. Both None
    # only in manifests written before V09.
    methods_ref: Hex64 | None = None
    rules_simulated: dict[str, ScenarioRules] | None = None
    # Session V13 (D-1.11): the BPS hard cost year and, per class, the share of the
    # run's counties and histogram atoms at each fallback level. None before V13.
    hard_cost: dict[str, Any] | None = None
    # Session V13 (D-1.36): the cap-rate draw method and, per group, the median
    # feasible units by the new per-atom millage factor and the old cap0 / cap (every
    # Alachua number changes once; both are logged). None before V13 WP3.
    cap_fix: dict[str, Any] | None = None

    # V30 (WP1): where this run's per-draw outcomes may pair with another run's draw
    # by draw (b2p.outcome_draws.frame_hash); None before V30.
    frame_hash: Hex64 | None = None
    # V21 (team lead decision 2026-11-22): per scenario, whether the 2.x state
    # headline is demand-limited; None (left out of the file) on a 1.x run.
    demand_limited: dict[str, "DemandLimitedSummary"] | None = None
    # V25b (A1-4): set only on a layer-variant run, so other manifests keep their bytes
    layer_variant: LayerVariant | None = None
    # Session V25b WP2 (A2-M5): set on a method-variant run only.
    method_variant: MethodVariant | None = None
    # V30 (lead F1, 2026-11-22, D-1.39 (d)): the builder-response floor of a 2.x run
    # whose option rule's registered e0 is above the fitted e range; every state and
    # county difference Figure then carries its badge and label. None otherwise.
    builder_floor: "BuilderFloor | None" = None
    # V25 (checker A4, 2026-11-22): per county whose ADU alpha was pooled over other
    # run counties (D-1.3 zero-history rule), "region" or "state"; {} on a 2.x run that
    # pooled none, None (left out of the file) on a 1.x run. An amendment reaching a
    # pooled county re-runs every run county (b2p.clauses.amendment_counties).
    adu_pooled: dict[str, Literal["region", "state"]] | None = None
    # V25 (lead decision 2026-11-22, D-3.10): per scenario with a set-aside, per county
    # the parcels it reaches and those whose 120% AMI cap rent is below market rent;
    # None (left out of the file) on a run without a set-aside.
    set_aside_rent: dict[str, dict[str, "SetAsideRent"]] | None = None
    # V25 row 10 (D-1.40): per county the eligible lots and those whose ADU status
    # today is not allowed or unknown; None (left out of the file) on a run before it.
    adu_baseline: dict[str, AduBaseline] | None = None
    # V27 (lead decision 2026-11-22, D-4.12): the sha256 of the clause ledger beside
    # each rules file of the run (<stem>-clause-ledger.csv), keyed by that rules
    # input's path. A recorded input, not in run_hash: the ledger changes no number,
    # it only says which clauses each rule models. publish ships ledger.json only when
    # every ledger it finds has the sha recorded here. None (left out of the file)
    # when no rules file of the run has a ledger, and in runs made before V27.
    ledgers: dict[str, Hex64] | None = None

    @model_validator(mode="before")
    @classmethod
    def _one_rule_ref_is_version_one(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        rules = data.get("rules")
        if isinstance(rules, dict):
            if data.get("manifest_version", 1) != 1:
                raise ValueError("manifest_version 2 holds rules as a list")
            return {**data, "manifest_version": 1, "rules": [rules]}
        if isinstance(rules, list):
            if data.get("manifest_version", 2) != 2:
                raise ValueError("a rules list needs manifest_version 2")
            return {**data, "manifest_version": 2}
        return data

    @model_validator(mode="after")
    def _methods_ref_matches(self) -> "RunManifest":
        if self.methods_ref is not None and (
            self.methods is None or _methods_ref(self.methods) != self.methods_ref
        ):
            raise ValueError("methods_ref must be the sha of the methods map")
        return self


def load_run_manifest(path: Path) -> RunManifest:
    """Read and validate one run manifest; raise YamlError or ValidationError."""
    return RunManifest.model_validate(read_yaml(path))


def footer_line(m: RunManifest) -> str:
    """Return the one-line provenance footer printed under every published result."""
    a = m.assumptions
    rules = " + ".join(f"{r.id} {r.version} ({r.hash[:7]})" for r in m.rules)
    return (
        f"engine {m.engine_version} · rules {rules} · "
        f"assumptions {a.id} {a.version} ({a.hash[:7]}) · "
        f"data {m.data_snapshot_date.isoformat()} · seed {m.seed} · "
        f"{m.draws:,} draws · run {m.run_id}"
    )


class Level(BaseModel):
    """The median and 80% interval of one side's level (bill or today) at the
    horizon end, kept beside the bill minus today outcome (lead ruling 9)."""

    model_config = _STRICT

    median: float
    p10: float
    p90: float

    @model_validator(mode="after")
    def _ordered(self) -> "Level":
        _check_interval(self.p10, self.median, self.p90)
        return self


class DemandFields(BaseModel):
    """The demand-limited fields of a 2.x headline row (team lead decision
    2026-11-22): the share of draws where the BEBR demand ceiling binds on the bill
    side, demand_limited when that share is at least demand_limited_binding_share
    (an estimate) with its label, and the uncapped supply potential: each side's
    five-year units before the ceiling and bill minus today paired by draw. Every
    field is None on a 1.x row and on a row with no estimate."""

    model_config = _STRICT

    ceiling_binds_share: float | None = Field(default=None, ge=0.0, le=1.0)
    demand_limited: bool | None = None
    demand_limited_label: str | None = None
    uncapped_today: Level | None = None
    uncapped_bill: Level | None = None
    uncapped_delta: Level | None = None

    @model_validator(mode="after")
    def _label_fits_flag(self) -> "DemandFields":
        if (self.demand_limited is True) != (self.demand_limited_label is not None):
            raise ValueError("a demand-limited row has its label, any other row none")
        if (self.demand_limited is None) != (self.ceiling_binds_share is None):
            raise ValueError("demand_limited and ceiling_binds_share come together")
        return self


class DemandLimitedSummary(BaseModel):
    """One scenario's demand-limited summary in a 2.x run manifest (team lead
    decision 2026-11-22): the state share of draws where the ceiling binds, the flag
    and its label, the threshold read and the threshold's label (None when the
    assumption set registers demand_limited_binding_share)."""

    model_config = _STRICT

    ceiling_binds_share: float = Field(ge=0.0, le=1.0)
    demand_limited: bool
    demand_limited_label: str | None
    threshold: float = Field(gt=0.0, le=1.0)
    threshold_label: str | None


class BuilderFloor(BaseModel):
    """The builder-response floor of a 2.x run (lead F1, 2026-11-22, D-1.39 (d)): the
    run's option rule, its registered mechanical response e0 (protocol.yaml
    beta_floor), the top of the fitted file's e range (its e_to_beta, written from the
    e prior high) and the floor label; e0 is above that top, so every study value
    sits below the floor."""

    model_config = _STRICT

    option_rule: str = Field(min_length=1)
    e0: float
    e_high: float
    label: str = Field(min_length=1)

    @model_validator(mode="after")
    def _above(self) -> "BuilderFloor":
        if not self.e0 > self.e_high:
            raise ValueError("a builder floor needs e0 above the top of the e range")
        return self


RunManifest.model_rebuild()  # demand_limited and builder_floor name later models


class CoverageShares(BaseModel):
    """V26-sobol (worklist row 2, D-3.18): the shares of a county's residential parcels
    whose zoning dimensions (z), impact fees (f) and parking minimum (p) come from the
    jurisdiction's own code; the tier is computed from them with the protocol cuts."""

    model_config = _STRICT

    z: float = Field(ge=0.0, le=1.0)
    f: float = Field(ge=0.0, le=1.0)
    p: float = Field(ge=0.0, le=1.0)


class CountyResult(BaseModel):
    model_config = _STRICT

    scenario: str
    county_fips: CountyFips
    median: float | None
    p10: float | None
    p90: float | None
    bill: Level | None = None
    today: Level | None = None
    parcels_affected: int = Field(ge=0)
    newly_feasible: int = Field(ge=0)
    proxy_zoning: bool
    no_estimate_reason: str | None
    # Session V09 gate fields (ARCH-17, read by ARCH-20 (e)); required keys, so a row
    # without them is refused. residential_parcels: the county's parcels whose use
    # code is in the assumption set's residential_use_codes (the FDOR Residential
    # heading, V29 AR9), the parcel count D-3.14 and D-3.18 shares use.
    # backtest_pass: None until a backtest with a pass rule exists (V26); never a
    # pass the engine did not test.
    residential_parcels: int = Field(ge=0)
    backtest_pass: bool | None
    coverage_tier: CoverageTier
    # V26-sobol (D-3.18): the three shares the tier is computed from; None when the
    # run holds none (written before them) or the county is excluded.
    coverage_shares: CoverageShares | None = None

    @model_serializer(mode="wrap")
    def _drop_no_shares(self, handler: Any) -> Any:
        """A row without shares leaves the key out, so older runs keep their bytes."""
        out = handler(self)
        if isinstance(out, dict) and out.get("coverage_shares") is None:
            out.pop("coverage_shares", None)
        return out

    @model_validator(mode="after")
    def _numbers_fit_reason(self) -> "CountyResult":
        numbers = (self.median, self.p10, self.p90)
        if self.no_estimate_reason is not None:
            if any(n is not None for n in numbers):
                raise ValueError("with no_estimate_reason, median, p10, p90 are None")
            if self.bill is not None or self.today is not None:
                raise ValueError("with no_estimate_reason, bill and today are None")
            if self.coverage_tier != "excluded" or self.backtest_pass is not None:
                raise ValueError(
                    "with no_estimate_reason, coverage_tier is excluded and "
                    "backtest_pass is None"
                )
            return self
        if self.coverage_tier == "excluded":
            raise ValueError("an excluded county needs its no_estimate_reason")
        if self.median is None or self.p10 is None or self.p90 is None:
            raise ValueError("without no_estimate_reason, median, p10, p90 are set")
        _check_interval(self.p10, self.median, self.p90)
        return self


class AduResult(BaseModel):
    """One county and scenario's ADU class on the 2.x path (V21 WP2, D-1.41): the
    bill minus today expected five-year ADUs (median, p10, p90 of the per-draw
    difference) and each side's level. ADUs are never part of the BPS permits.
    no_estimate_reason (for example adu_rate NOT FOUND) leaves every number None."""

    model_config = _STRICT

    scenario: str
    county_fips: CountyFips
    median: float | None
    p10: float | None
    p90: float | None
    bill: Level | None = None
    today: Level | None = None
    units_basis: Literal["ADUs built (most are not counted in Census permits)"]
    label: Literal["ADU response: estimate, not backtested"]
    badge: Literal["adu_response_estimate"] = "adu_response_estimate"
    no_estimate_reason: str | None

    @model_validator(mode="after")
    def _numbers_fit_reason(self) -> "AduResult":
        numbers = (self.median, self.p10, self.p90, self.bill, self.today)
        if self.no_estimate_reason is not None:
            if any(n is not None for n in numbers):
                raise ValueError("with no_estimate_reason, every ADU number is None")
            return self
        if any(n is None for n in numbers):
            raise ValueError("without no_estimate_reason, every ADU number is set")
        _check_interval(self.p10, self.median, self.p90)  # type: ignore[arg-type]
        return self


# V21 WP2: the labels of a new-plat row where the demand ceiling binds.
CeilingNote = Literal[
    "demand ceiling binds (new plats included, D-1.14)",
    "new plats alone exceed the demand ceiling; parcel part 0 (D-1.14)",
]


class NewPlatResult(BaseModel):
    """One county and scenario's new-plat line on the 2.x path (V21 WP2, D-1.42):
    five-year units on newly platted land per class (fit-year BPS x (1 - s_exist),
    held fixed), already inside each side's level; its bill minus today is 0 (no
    rule targets subdivision). no_estimate_reason leaves the numbers None."""

    model_config = _STRICT

    scenario: str
    county_fips: CountyFips
    units_by_class: dict[str, float] | None
    units: float | None
    bill_minus_today: float | None
    units_basis: Literal[
        "homes on newly platted land: trend held fixed; the bill's parcel rules do "
        "not change it"
    ]
    label: str
    # the share of draws where the demand ceiling (new plats included, D-1.14)
    # bound on the bill or today side, and the label when it did
    ceiling_binds_share: float | None = Field(default=None, ge=0.0, le=1.0)
    ceiling_note: CeilingNote | None = None
    no_estimate_reason: str | None

    @model_validator(mode="after")
    def _numbers_fit_reason(self) -> "NewPlatResult":
        numbers = (
            self.units_by_class, self.units, self.bill_minus_today,
            self.ceiling_binds_share,
        )  # fmt: skip
        if self.no_estimate_reason is not None:
            if any(n is not None for n in numbers):
                raise ValueError(
                    "with no_estimate_reason, every new-plat number is None"
                )
            return self
        if any(n is None for n in numbers):
            raise ValueError("without no_estimate_reason, every new-plat number is set")
        return self


class BetaSweepRow(DemandFields):
    """One sweep beta's bill minus today five-year permits band of a county or the
    state on the 2.x path (V21 3b; team lead "e0 denominator and beta"): the median,
    p10 and p90 over the draws with every draw at that beta and alpha refitted at it.
    note says beta is not identified; label names where the sweep came from."""

    model_config = _STRICT

    scenario: str
    level: Literal["county", "state"]
    county_fips: CountyFips | None
    beta: float = Field(ge=0)
    median: float | None
    p10: float | None
    p90: float | None
    note: str
    label: str
    no_estimate_reason: str | None

    @model_validator(mode="after")
    def _numbers_fit_reason(self) -> "BetaSweepRow":
        if (self.level == "county") != (self.county_fips is not None):
            raise ValueError("a county row names its county; the state row none")
        empty = self.median is None
        if empty != (self.no_estimate_reason is not None):
            raise ValueError("numbers or a no-estimate reason, never both")
        if not empty:
            if self.p10 is None or self.median is None or self.p90 is None:
                raise ValueError("an estimated row has median, p10 and p90")
            _check_interval(self.p10, self.median, self.p90)
        return self


class SeResult(DemandFields):
    """RQMC standard errors of one outcome on the 2.x path (V21 WP2, D-4.7, FI-26):
    the bill minus today five-year permits of a county or the state, pooled over
    every draw, with each SE the SD across the 16 replicate estimates / 4. Quantile
    SEs are approximate (quantile_se_label). p_meaningful is P(effect > T), T per
    draw by D-3.16 (threshold_rule), with its SE beside it (FI-26)."""

    model_config = _STRICT

    scenario: str
    level: Literal["county", "state"]
    county_fips: CountyFips | None
    n_draws: int = Field(gt=0)
    mean: float | None
    se_mean: float | None = Field(ge=0)
    p_gt0: float | None = Field(ge=0, le=1)
    se_p_gt0: float | None = Field(ge=0)
    p_gt0_note: str | None
    se_median: float | None = Field(ge=0)
    se_p10: float | None = Field(ge=0)
    se_p90: float | None = Field(ge=0)
    quantile_se_label: str
    threshold_rule: str | None
    p_meaningful: float | None = Field(ge=0, le=1)
    se_p_meaningful: float | None = Field(ge=0)
    no_estimate_reason: str | None
    # V21 (lead): the run's fit notes of this county (the state row: every county's)
    fit_notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _numbers_fit_reason(self) -> "SeResult":
        if (self.level == "county") != (self.county_fips is not None):
            raise ValueError("a county row names its county; the state row none")
        numbers = (self.mean, self.se_mean, self.p_gt0, self.se_p_gt0)
        if self.no_estimate_reason is not None:
            if any(n is not None for n in numbers):
                raise ValueError("with no_estimate_reason, every SE number is None")
        elif any(n is None for n in numbers):
            raise ValueError("without no_estimate_reason, the mean and P(>0) are set")
        if (self.p_meaningful is None) != (self.se_p_meaningful is None):
            raise ValueError("p_meaningful and its SE come together (FI-26)")
        return self


class FunnelStage(BaseModel):
    model_config = _STRICT

    name: str
    count: int = Field(ge=0)


class YearBand(BaseModel):
    model_config = _STRICT

    year: int = Field(ge=1)
    median: float
    p10: float
    p90: float

    @model_validator(mode="after")
    def _ordered(self) -> "YearBand":
        _check_interval(self.p10, self.median, self.p90)
        return self


class TornadoBar(BaseModel):
    model_config = _STRICT

    assumption_key: str
    low: float
    high: float


class StateResult(DemandFields):
    model_config = _STRICT

    scenario: str
    median: float
    p10: float
    p90: float
    bill: Level | None = None
    today: Level | None = None
    funnel: list[FunnelStage]
    buildout: list[YearBand]
    tornado: list[TornadoBar]
    top_driver: str | None
    # Session V09 gate fields: pooled_gate_passed is False until the pooled backtest
    # gate exists (V26), never a pass the engine did not test; D-3.14: the counties
    # left out (no estimate) and their share of the residential parcels of the run's
    # counties (None when the run's counties hold no residential parcel).
    pooled_gate_passed: bool
    excluded_counties: list[CountyFips]
    excluded_parcel_share: float | None = Field(ge=0, le=1)
    # V21 WP3 part 2 (D-2.6): True when the excluded counties hold more than
    # partial_state_excluded_parcel_share of the state's residential parcels; a
    # stamped result is never a headline (its label says so).
    partial: bool = False
    partial_label: str | None = None

    @model_validator(mode="after")
    def _ordered(self) -> "StateResult":
        _check_interval(self.p10, self.median, self.p90)
        return self


class ParcelResult(BaseModel):
    model_config = _STRICT

    parcel_id: str
    # V13: one of b2p.options.ALL_OPTIONS (keep plus the registry), never a second list.
    option: str = Field(json_schema_extra={"enum": list(ALL_OPTIONS)})
    allowed_today: bool
    allowed_under_bill: bool
    feasible_today: bool
    feasible_under_bill: bool
    p_profit: float = Field(ge=0, le=1)
    breakeven_rent_multiplier: float = Field(gt=0)
    breakeven_cost_multiplier: float = Field(gt=0)
    causing_rules: list[str]
    # V14b WP2 (D-1.18): the option's annual insurance under the bill (USD per year,
    # an operating cost off the NOI; None when the run has no insurance column) and
    # whether it uses a PROXY input (wind, or NFIP for apartments).
    insurance_annual_usd: float | None = Field(default=None, ge=0)
    insurance_proxy: bool = False

    @pydantic.field_validator("option")
    @classmethod
    def _known_option(cls, value: str) -> str:
        if value not in ALL_OPTIONS:
            raise ValueError(f"option must be one of {', '.join(ALL_OPTIONS)}")
        return value
