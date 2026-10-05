# Compiler fixture sources

Every fetched file below was downloaded with curl on 2026-10-04 and saved as raw bytes. The sha256 and byte count are of the file as it sits in this folder.

## Statutes

statutes/166.04151-2026.html was fetched from https://www.flsenate.gov/Laws/Statutes/2026/166.04151 on 2026-10-04. Its sha256 is a52d67b02df076372a8e2f222bb7fa29bc29bd2908f928961af8b230157545bc and it is 75204 bytes.

statutes/125.01055-2026.html was fetched from https://www.flsenate.gov/Laws/Statutes/2026/125.01055 on 2026-10-04. Its sha256 is 5f51797d5b6373b8c1be0a89e7f56aa711fa32b66ded02dfe3cd51a73a9cc738 and it is 74436 bytes.

statutes/166.04151-2026.txt is derived from statutes/166.04151-2026.html, not fetched. Its sha256 is 2406d7f1afab49a4d0222a87da44ceea2b467a561d2406bc38848c0ddde6c186 and it is 24320 bytes.

statutes/125.01055-2026.txt is derived from statutes/125.01055-2026.html, not fetched. Its sha256 is c94f76a8a800a36a5f3ab12391fb39a4f417779a2f1c5142e1c3211aaf17c486 and it is 23555 bytes.

The two text files were produced with the Python standard library html.parser from the `<div class="Section">` block of each page. Each numbered unit (Subsection, Paragraph, SubParagraph, SubSubParagraph), the History line and the Note are one line each, with the site's own number markers kept at the line start exactly as the page prints them (for example "(7)(a)1."). Runs of whitespace, including the em space after each marker, are collapsed to one space. The page's separator span (class "EmDash", an em dash after the catchline, "History." and "Note.") is written as " - " because of the project's no em dash rule; no em dash appears inside the statute body text itself. The footnote reference before paragraph (7)(n) is written as "[1]" on its own line, and the Note line starts with "[1]". A word-level comparison against the tag-stripped page text found no dropped or changed words.

## Bills

bills/hb1389-2026-er.pdf is the enrolled version of CS/CS/HB 1389 (2026), fetched from https://www.flsenate.gov/Session/Bill/2026/1389/BillText/er/PDF on 2026-10-04. Its sha256 is b3d7445dfd582bd68a52c9211c69952f3da12f45f8a8c62a613bd2c3395aa671 and it is 166225 bytes. It has 23 pages (pdfinfo and pypdf agree).

No HTML version of HB 1389 exists on flsenate.gov. The BillText tab at https://www.flsenate.gov/Session/Bill/2026/1389/?Tab=BillText lists only PDF links for the Filed, c1, c2, e1 and er versions. Requests to /Session/Bill/2026/1389/BillText/<version>/HTML for each of those versions returned a page saying "The requested document was not found for this bill." So bills/hb1389-2026-er.html was not saved.

## Session 07 Task 0 verification (2026-10-04)

The sections below were appended by the Session 07 Task 0 builder. Nothing above this line was changed.

### Fetched files re-checked (Step 0.1)

The sha256 and byte count of each fetched or derived file were recomputed with `shasum -a 256` and `wc -c`. All five match the values above: statutes/166.04151-2026.html (a52d67b0..., 75204 bytes), statutes/125.01055-2026.html (5f51797d..., 74436 bytes), statutes/166.04151-2026.txt (2406d7f1..., 24320 bytes), statutes/125.01055-2026.txt (c94f76a8..., 23555 bytes), bills/hb1389-2026-er.pdf (b3d7445d..., 166225 bytes).

### Observed layout of the HB 1389 enrolled PDF text (Step 0.2)

Text was extracted in a scratch shell with pypdf 6.10.2 (`PdfReader(...).pages[i].extract_text()` for all 23 pages); no project code was written. What the extracted text shows:

- Page header. Every page starts with a line of spaces, then `ENROLLED`, `CS/CS/HB 1389, Engrossed 1  2026 Legislature`, three blank lines, `CODING: Words stricken are deletions; words underlined are additions.`, `hb1389 -03-er`, `Page N of 23`, the spaced-out line `F L O R I D A  H O U S E  O F  R E P R E S E N T A T I V E S`, then three blank lines. In the extracted text this block sits at the top of each page (on the printed page the CODING and Page lines are a footer). There is no other footer text.
- Line-number column. Each text line ends with a space, the bill line number (1 to 554, running across pages) and a trailing space, for example `(7) of section 125.01055, Florida Statutes, are amended to read: 56 `. Page 1 has a line holding only the number 1. When a word is hyphenated across lines, the number is glued to the hyphen with no space, for example ` (a)  A proposed development near a runway within one-477 ` followed by `quarter of a mile ...`. Line numbers are never at the line start in the pypdf text.
- Section headers. A bill section starts on a new line with one leading space, `Section N.`, two spaces, then text, for example ` Section 1.  Paragraphs (a), (d), (n), and (o) of subsection 55 `. Sections 1 to 13 appear in order.
- Amend lines. The amending instruction wraps across lines and its end appears as `... Florida Statutes, are amended to read: 56 ` or `Statutes, is amended to read: 472 `. In Section 9 the phrase itself wraps: ` Section 9.  Section 760.26, Florida Statutes, is amended to 500 ` then, after a page header, `read: 501 `.
- Statute text inside a bill section. The catchline follows the instruction on its own line, for example ` 125.01055  Affordable housing.` followed by an em dash character (U+2014) and the line number. Numbered units start a line with one leading space, the marker as printed and two spaces, for example ` (7)(a)1.  A county must authorize ...`, ` (d)1.  ...`, ` (n)  As used in this subsection, the term: 140 `. Only the amended paragraphs (a), (d), (n) and (o) of subsection (7) are printed; the unchanged paragraphs are not shown and no `* * *` marker appears in the text.
- Strike-through. The PDF text layer does not show strike-through or underlining: struck and underlined words both appear as plain text. Example from Section 1, (7)(a)1.: `industrial, or mixed use;, and in portions of any flexibly zoned`, where the struck `, and` and the added `;` both remain.

OCR check (for Task 1.3, not a fixture): `tesseract 5.2.0` run on the 300 dpi PNG of page 1 reads the header as `FLORIDA H O US E O F REP RES EN TAT IVE S`, `ENROLLED`, `CS/CS/HB 1389, Engrossed 1 2026 Legislature`, and puts each line number at the start of the line (for example `2 An act relating to affordable housing; amending ss.`), the opposite of the pypdf text.

### Observed layout of the synthetic bills (Step 0.2)

Line 1 is `SYNTHETIC TEST BILL (not a real Florida bill)`. Every later line starts with a right-aligned line number (width 5) or is blank after the number. Lines 1 to 6 are the title, line 8 is `Be It Enacted by the Legislature of the State of Florida:`. Line 10 reads `Section 1. Section 163.990N, Florida Statutes, is created to` and line 11 reads `read:`. Line 12 is the catchline `163.990N <title>.--` (two hyphens, no em dash). Numbered units follow, one per line, with markers `(1)`, `(2)`, `(a)`; some units wrap onto a following line that has no marker (for example synthetic-adu.txt lines 14 to 15). The last line is `Section 2. This act shall take effect upon becoming a law.` with no dated effective-date clause. synthetic-missing-middle.txt line 16 contains `2–6` with an en dash (U+2013).

### Statute text fixtures re-checked (Step 0.3)

Both `.txt` files were read against the description above. Counts by a scratch Python one-liner: U+2003 occurs 0 times, U+2014 0 times and U+2013 0 times in each file. The catchline (line 1), the History line (line 59) and the Note line (line 60) use " - " where the page has its EmDash span. Line 35 of each file is `[1]` on its own line, directly before `(n) As used in this subsection, the term:`; line 60 starts with `[1] Note.`. Each numbered unit is one line starting with its marker as printed (`(7)(a)1.`, `(b)`, `(d)1.`, `a.`). Neither file was regenerated.

### Synthetic benchmark bills re-checked (Step 0.4)

All six existing synthetic bills have `SYNTHETIC TEST BILL (not a real Florida bill)` on line 1. Numbers stated as rule values in each bill against the matching rules file:

- synthetic-adu.txt: 600 (square feet) is `adu_min_size_sqft: 600` in rules/adu-benchmark.yaml, inside its quote. No numeral for parking (0 comes from "no additional parking").
- synthetic-missing-middle.txt: 2, 6 (`2–6`) and "three stories" are in the rules/missing-middle-benchmark.yaml quote; values 6 and 3.
- synthetic-transit.txt: 800 meters, 6 dwelling units, 3 stories match values 800, 6 and 3 in rules/transit-benchmark.yaml. Mismatch noted for the lead: in the rules file these three numbers are values only (basis `assumption`, team-defined); its quote holds no number. The synthetic bill states them as bill text, as its gold notes say.
- synthetic-parking.txt: no numeral; 0 comes from the wording.
- synthetic-fees.txt: 50% and $50,000 are both in the rules/fees-benchmark.yaml quotes.
- synthetic-contradiction.txt has no benchmark file; 750 is labeled invented in its gold notes.

The bills were kept as they are.

### New fixtures (Steps 0.5 and 0.6)

All five are hand-made or derived test fixtures, not fetched. Commands ran on macOS 26.6.2 from `engine/tests/fixtures/compiler/`.

- bills/synthetic-hallucination.txt: hand-written synthetic bill in the same layout, creating s. 163.9907 (not used by the other synthetic bills), with no rule and no number other than section and line numbers. sha256 3445ecdd1cdcfe839b2e16e0d1d0909dd2f36702e21c22a85dae3496135d91c5, 1092 bytes. Gold: gold/synthetic-hallucination.gold.yaml with `rules: []`.
- bills/synthetic-struck.html: hand-written page whose visible text says `SYNTHETIC TEST FIXTURE (not a real Florida bill)`. Line-numbered lines inside `<pre>` hold one phrase each inside `<s>` (duplex), `<strike>` (sixty), `<del>` (annual), `<u>` (townhouse) and `<ins>` (quarterly), and line 8 ends with a `<sup><a href="#1">1</a></sup>` footnote marker. sha256 22a5f19a0dd463544a9ebe6e3915a9bf8c60327255d2517fb4d641a977abadfd, 1098 bytes.
- bills/scanned-page.pdf: `pdftoppm -r 300 -png -f 1 -l 1 bills/hb1389-2026-er.pdf <scratch>/scanned` (pdftoppm 26.06.0, which wrote `<scratch>/scanned-01.png`), then `sips -s format pdf <scratch>/scanned-01.png --out bills/scanned-page.pdf`. One page, letter size, no text layer (pypdf extracts an empty string). sha256 f267807a1df5773991abd6387b2bec8ea2421f96b5fa3183ab2485b27a1f79e3, 803496 bytes.
- bills/broken.pdf: `head -c 2000 bills/hb1389-2026-er.pdf > bills/broken.pdf`. pypdf warns "EOF marker not found" and raises PdfStreamError ("Stream has ended unexpectedly") on reading page 1. sha256 79d033c2c418cea5a53d4f7f1741ff5ce00b8613799e7a085a20c5e5c0fc0eca, 2000 bytes.
- bills/empty.txt: `printf '   \n\t\n  \n' > bills/empty.txt` (whitespace only). sha256 d3fc4500327202de9fd3571f7d1ac8c62570d53903d87aba481e6b95f1ef3444, 9 bytes.
- gold/synthetic-hallucination.gold.yaml: hand-written alongside the bill, `rules: []`. sha256 78e9788b71db1b604bd0fba623ff8f8cf2e819311bc427b6d5ee93d55c723051, 746 bytes.

### Gold labels re-checked (Step 0.7)

A throwaway scratch script (not committed) loaded every gold file with PyYAML, split each `source_fixture` and `also_source_fixture` into clauses under the clause id convention (markers kept as printed, `Section N, <statute>` prefix for created sections), checked that every gold `clause` id exists, and checked that every `evidence_quote` is a substring of its clause text after collapsing whitespace runs. Output:

```
livelocal.gold.yaml: loaded, 119 rules, 112 clauses parsed
synthetic-adu.gold.yaml: loaded, 3 rules, 5 clauses parsed
synthetic-contradiction.gold.yaml: loaded, 2 rules, 5 clauses parsed
synthetic-fees.gold.yaml: loaded, 2 rules, 5 clauses parsed
synthetic-hallucination.gold.yaml: loaded, 0 rules, 4 clauses parsed
synthetic-missing-middle.gold.yaml: loaded, 2 rules, 5 clauses parsed
synthetic-parking.gold.yaml: loaded, 1 rules, 4 clauses parsed
synthetic-transit.gold.yaml: loaded, 3 rules, 4 clauses parsed
TOTAL 132 gold rules checked, 0 problems
```

(112 clauses for livelocal is the whole of both statute files; only subsection (7) carries gold rules.) Principle rule field names were not renamed: lead ruling R3 (2026-10-04) keeps registry field names, so gold/livelocal.gold.yaml and gold/livelocal-spotcheck.md are unchanged.

### Hand counts (Step 0.9)

Counted by reading the files; a scratch parse agreed.

- Subsection (7) of statutes/166.04151-2026.txt: 38 clauses, `166.04151(7)(a)1.` to `166.04151(7)(p)` (lines 11 to 49 minus the `[1]` line 35). (7) and (7)(a) have no own text and are not clauses.
- Subsection (7) of statutes/125.01055-2026.txt: 38 clauses, same markers, same lines.
- Synthetic bills, counting each numbered unit of the created section plus the effective-date section, and not counting the Section 1 instruction or the catchline:
  - synthetic-adu.txt: 5 (`Section 1, 163.9901(1)`, `(2)`, `(2)(a)`, `(2)(b)`, `Section 2`)
  - synthetic-missing-middle.txt: 5 (163.9902: (1), (2), (2)(a), (2)(b), Section 2)
  - synthetic-transit.txt: 4 (163.9903: (1), (2), (3), Section 2)
  - synthetic-parking.txt: 4 (163.9904: (1), (2), (3), Section 2)
  - synthetic-fees.txt: 5 (163.9905: (1), (2), (3), (4), Section 2)
  - synthetic-contradiction.txt: 5 (163.9906: (1), (2), (3), (4), Section 2)
  - synthetic-hallucination.txt: 4 (163.9907: (1), (2), (3), Section 2)
- bills/hb1389-2026-er.pdf, pypdf text: 13 bill sections. 8 sections are "amended to read:" sections: Section 1 (s. 125.01055, paragraphs (a), (d), (n), (o) of subsection (7)), Section 2 (s. 166.04151, paragraphs (a), (d), (n), (o) of subsection (7)), Section 5 (s. 196.1978, paragraphs (a) and (o) of subsection (3)), Section 7 (s. 333.03, subsection (5)), Section 8 (s. 760.22, subsection (8)), Section 9 (s. 760.26, whole section), Section 10 (s. 760.35, subsection (4)), Section 11 (s. 420.615, subsection (1)). Sections 3, 4, 6, 12 and 13 amend no statute; Section 13 reads "This act shall take effect July 1, 2026."

### Corrections to the layout notes (Task 0 fix, 2026-10-04)

Appended after independent checks of the Step 0.2 notes; the text above is unchanged.

- HB 1389 pypdf text: blank bill lines appear as a line holding only the line number, not only on page 1. pypdf 6.10.2 gives three such lines: ` 1 ` padded with spaces on page 1, and ` 52 ` and ` 54 ` on page 3 around `Be It Enacted by the Legislature of the State of Florida:`. A text line can begin with a numeral that belongs to the text, for example `10 feet from finished floor to the top plate. 294 ` on page 12, wrapped lines such as `373.4592(2). 201 ` and `2026, and are intended ... 204 `, catchlines such as ` 125.01055  Affordable housing.` and markers such as ` 2.  `. So only the trailing number on a line is the bill line number; a leading number is never one.
- Synthetic bills: in the note above, `Line 1` means file line 1, the `SYNTHETIC TEST BILL` header, which has no printed number. Every other line number in that note (lines 1 to 6 title, 8, 10, 11, 12, synthetic-adu.txt lines 14 to 15, synthetic-missing-middle.txt line 16) is the printed bill line number. File line = printed number + 1, because of the header line.

## Session 07 WP2 fix: Florida Senate bill fixtures (2026-10-04)

Appended by the Session 07 WP2 fix builder. Nothing above this line was changed. Each file was downloaded with curl on 2026-10-04 and saved as raw bytes; a WP2 checker had fetched the two SB 1730 files the same day and its copies have the same sha256.

- bills/sb1730-2025-er.pdf is the enrolled version of CS/CS/SB 1730 (2025), fetched from https://www.flsenate.gov/Session/Bill/2025/1730/BillText/er/PDF . Its sha256 is 4d05df896d574c474aa66d74280181f5b64f5db8970baa5aaa2faf198ec9aaa6 and it is 200840 bytes, 26 pages (pypdf).
- bills/sb1730-2025-er.html is the same enrolled version as HTML, fetched from https://www.flsenate.gov/Session/Bill/2025/1730/BillText/er/HTML . Its sha256 is 4d30afa6ce2ebb37591d9a05bb9220566807c1d95addffc7fbfb98d616c73680 and it is 63175 bytes. It is a byte copy of the page, so the em dashes the page prints are kept.
- bills/sb962-2026-filed.pdf is the filed version of SB 962 (2026), fetched from https://www.flsenate.gov/Session/Bill/2026/962/BillText/Filed/PDF . Its sha256 is a5967b7ad59244033af3f34913be04bf5a028e1833a1a509c4216a1e38c4d38f and it is 108285 bytes, 5 pages (pypdf). It was chosen over the 117 page SB 104 (2026) filed PDF because it shows the same filed Senate page header in far fewer bytes.

Observed layout (pypdf 6.10.2 text and the html_to_text output, read in a scratch shell):

- Senate PDF text puts the bill line number at the end of each line, like the House PDF, but every line, unit lines and `Section N.` lines included, starts flush with no leading space.
- Enrolled Senate page header lines: `ENROLLED`, `2025 Legislature CS for CS for SB 1730, 2nd Engrossed`, `20251730er`, `Page N of 26`, the CODING line. In the HTML text the line numbers lead each line and the `2025 Legislature ...` header is kept once at the top.
- Filed Senate page header lines: `Florida Senate - 2026 SB 962`, `By Senator Bradley` (page 1 only), `6-01401A-26 2026962__`, `Page N of 5`, the CODING line.

Hand counts, read from the files:

- SB 1730 enrolled (PDF and HTML): 5 bill sections. Section 1 amends s. 125.01055 (its instruction ends "are added to that section, to read:"), Section 2 amends s. 166.04151 the same way, Section 3 amends no statute, Section 4 creates s. 420.5098, Section 5 reads "This act shall take effect July 1, 2025." The `(7)(a)` unit of Section 1 starts on bill line 99.
- SB 962 filed: 3 bill sections and 11 clauses. Section 1 amends paragraph (n) of subsection (7) of s. 125.01055: `(7)(n)` and its subparagraphs `1.` to `4.` (5 clauses; the `(7)` line has no own text). Section 2 does the same for s. 166.04151 (5 clauses). Section 3 reads "This act shall take effect July 1, 2026."
