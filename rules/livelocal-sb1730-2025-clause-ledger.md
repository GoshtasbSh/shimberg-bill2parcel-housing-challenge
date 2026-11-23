# Clause ledger: Live Local Act as amended by ch. 2025-172 (CS/CS/SB 1730), ss. 125.01055(7) and 166.04151(7), F.S. 2025

This ledger lists every statute clause the compiler saw, one row per clause, with the rules proposed from it counted by their review status. A clause is modelled only when an approved or edited rule on a field the engine consumes cites it; a modelled clause still needs a human check that its rules capture the whole clause, and every other clause is not modelled.
Written by b2p compile or b2p clause-ledger (Session V01 made them, AMENDMENT-A2 A2-1); regenerate it, do not edit it by hand.

## Totals

- 22 of 68 clauses modelled (12 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 6 not modelled with rules; 40 with no rule proposed (human check).
- Clauses: 68 (source: the split of the statute texts).
- Rules: 36 rules (14 parameter, 4 principle, 2 exemption, 14 scope, 2 date) in rules/livelocal-sb1730-2025.yaml; 0 pending, 36 approved, 0 edited, 0 rejected by the verifier, 0 rejected by the reviewer (source: rule statuses in rules/livelocal-sb1730-2025.yaml; a rejection is the verifier's when the compile rejected the rule, else the reviewer's).
- Proposals left out of the draft by the verifier (no quote): 0 (source: the compile log rejections).
- Source: split of the committed statute texts (engine/tests/fixtures/v19/statutes/166.04151-2025.txt sha256 57b514723d230764482e47389cde9cf9721abf7bcf88dd8a4ccd6ad71925736b; engine/tests/fixtures/v19/statutes/125.01055-2025.txt sha256 fa7bfe8288e1fa49f4b18b75df6889b0c22019d1d9bb77b05a4c1656118247e2), no compile, zero model calls, joined to rules/livelocal-sb1730-2025.yaml statuses by rule id.
- Input sha256: 57b514723d230764482e47389cde9cf9721abf7bcf88dd8a4ccd6ad71925736b, fa7bfe8288e1fa49f4b18b75df6889b0c22019d1d9bb77b05a4c1656118247e2.
- Rules file content hash: 8496940f2842f0f8934bc375563528b5dfefeab7fe46ebc3cda1f673e2ad4b54.
- Regenerate: from the repo root, `uv run b2p clause-ledger rules/livelocal-sb1730-2025.yaml --statutes engine/tests/fixtures/v19/statutes/166.04151-2025.txt engine/tests/fixtures/v19/statutes/125.01055-2025.txt --subsection 7 --force` (no compile, zero model calls).

## Clauses

| clause_id | citation | rule_ids | rules_proposed | pending | rejected_by_verifier | approved | edited | rejected_by_reviewer | status |
|---|---|---|---|---|---|---|---|---|---|
| 166.04151(7)(a) | s. 166.04151(7)(a), text lines 93-93 | d001 d003 d005 | 3 | 0 | 0 | 3 | 0 | 0 | modelled by d005; modelled by d003, data NOT FOUND: utility allowance (0 used, the upper bound of the cap rent) |
| 166.04151(7)(b) | s. 166.04151(7)(b), text lines 94-94 | d007 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d007, data NOT FOUND: table livelocal-max-density 2023-07-01 vintage (current value used) |
| 166.04151(7)(c) | s. 166.04151(7)(c), text lines 95-95 | d015 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: floor_area_ratio (d015) |
| 166.04151(7)(d)1. | s. 166.04151(7)(d)1., text lines 96-96 | d009 d011 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by d009; modelled by d011, data NOT FOUND: table livelocal-max-height |
| 166.04151(7)(d)2. | s. 166.04151(7)(d)2., text lines 97-97 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(d)3. | s. 166.04151(7)(d)3., text lines 98-98 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(e)1. | s. 166.04151(7)(e)1., text lines 99-99 | d013 d017 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by d013 |
| 166.04151(7)(e)2. | s. 166.04151(7)(e)2., text lines 100-100 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(e)3. | s. 166.04151(7)(e)3., text lines 101-101 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(f)1. | s. 166.04151(7)(f)1., text lines 102-102 | d019 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d019 |
| 166.04151(7)(f)1.a. | s. 166.04151(7)(f)1.a., text lines 103-103 | d021 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d021 |
| 166.04151(7)(f)1.b. | s. 166.04151(7)(f)1.b., text lines 104-104 | d023 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d023 |
| 166.04151(7)(f)1.c. | s. 166.04151(7)(f)1.c., text lines 105-105 | d025 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d025, data NOT FOUND: column available_parking_dist_m |
| 166.04151(7)(f)2. | s. 166.04151(7)(f)2., text lines 106-106 | d027 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d027, data NOT FOUND: column in_tod_area |
| 166.04151(7)(f)3. | s. 166.04151(7)(f)3., text lines 107-107 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(g) | s. 166.04151(7)(g), text lines 108-108 | d031 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: mixed_use_only_below_commercial_industrial_land_share (d031) |
| 166.04151(7)(h) | s. 166.04151(7)(h), text lines 109-109 | d029 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d029, data NOT FOUND: column in_tod_area |
| 166.04151(7)(i) | s. 166.04151(7)(i), text lines 110-110 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(j)1. | s. 166.04151(7)(j)1., text lines 111-111 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(j)2. | s. 166.04151(7)(j)2., text lines 112-112 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(k) | s. 166.04151(7)(k), text lines 113-113 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(l) | s. 166.04151(7)(l), text lines 114-114 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(m) | s. 166.04151(7)(m), text lines 115-115 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n) | s. 166.04151(7)(n), text lines 116-116 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)1. | s. 166.04151(7)(n)1., text lines 117-117 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)2. | s. 166.04151(7)(n)2., text lines 118-118 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)3. | s. 166.04151(7)(n)3., text lines 119-119 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)4. | s. 166.04151(7)(n)4., text lines 120-120 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o) | s. 166.04151(7)(o), text lines 121-121 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o)1. | s. 166.04151(7)(o)1., text lines 122-122 | d033 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_airport_impacted_area (d033) |
| 166.04151(7)(o)2. | s. 166.04151(7)(o)2., text lines 123-123 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o)3. | s. 166.04151(7)(o)3., text lines 124-124 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o)4. | s. 166.04151(7)(o)4., text lines 125-125 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(p) | s. 166.04151(7)(p), text lines 126-126 | d035 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d035 |
| 125.01055(7)(a) | s. 125.01055(7)(a), text lines 93-93 | d002 d004 d006 | 3 | 0 | 0 | 3 | 0 | 0 | modelled by d006; modelled by d004, data NOT FOUND: utility allowance (0 used, the upper bound of the cap rent) |
| 125.01055(7)(b) | s. 125.01055(7)(b), text lines 94-94 | d008 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d008, data NOT FOUND: table livelocal-max-density 2023-07-01 vintage (current value used) |
| 125.01055(7)(c) | s. 125.01055(7)(c), text lines 95-95 | d016 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: floor_area_ratio (d016) |
| 125.01055(7)(d)1. | s. 125.01055(7)(d)1., text lines 96-96 | d010 d012 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by d010; modelled by d012, data NOT FOUND: table livelocal-max-height |
| 125.01055(7)(d)2. | s. 125.01055(7)(d)2., text lines 97-97 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(d)3. | s. 125.01055(7)(d)3., text lines 98-98 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(e)1. | s. 125.01055(7)(e)1., text lines 99-99 | d014 d018 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by d014 |
| 125.01055(7)(e)2. | s. 125.01055(7)(e)2., text lines 100-100 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(e)3. | s. 125.01055(7)(e)3., text lines 101-101 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(f)1. | s. 125.01055(7)(f)1., text lines 102-102 | d020 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d020 |
| 125.01055(7)(f)1.a. | s. 125.01055(7)(f)1.a., text lines 103-103 | d022 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d022 |
| 125.01055(7)(f)1.b. | s. 125.01055(7)(f)1.b., text lines 104-104 | d024 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d024 |
| 125.01055(7)(f)1.c. | s. 125.01055(7)(f)1.c., text lines 105-105 | d026 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d026, data NOT FOUND: column available_parking_dist_m |
| 125.01055(7)(f)2. | s. 125.01055(7)(f)2., text lines 106-106 | d028 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d028, data NOT FOUND: column in_tod_area |
| 125.01055(7)(f)3. | s. 125.01055(7)(f)3., text lines 107-107 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(g) | s. 125.01055(7)(g), text lines 108-108 | d032 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: mixed_use_only_below_commercial_industrial_land_share (d032) |
| 125.01055(7)(h) | s. 125.01055(7)(h), text lines 109-109 | d030 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d030, data NOT FOUND: column in_tod_area |
| 125.01055(7)(i) | s. 125.01055(7)(i), text lines 110-110 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(j)1. | s. 125.01055(7)(j)1., text lines 111-111 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(j)2. | s. 125.01055(7)(j)2., text lines 112-112 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(k) | s. 125.01055(7)(k), text lines 113-113 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(l) | s. 125.01055(7)(l), text lines 114-114 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(m) | s. 125.01055(7)(m), text lines 115-115 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n) | s. 125.01055(7)(n), text lines 116-116 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)1. | s. 125.01055(7)(n)1., text lines 117-117 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)2. | s. 125.01055(7)(n)2., text lines 118-118 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)3. | s. 125.01055(7)(n)3., text lines 119-119 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)4. | s. 125.01055(7)(n)4., text lines 120-120 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o) | s. 125.01055(7)(o), text lines 121-121 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o)1. | s. 125.01055(7)(o)1., text lines 122-122 | d034 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_airport_impacted_area (d034) |
| 125.01055(7)(o)2. | s. 125.01055(7)(o)2., text lines 123-123 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o)3. | s. 125.01055(7)(o)3., text lines 124-124 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o)4. | s. 125.01055(7)(o)4., text lines 125-125 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(p) | s. 125.01055(7)(p), text lines 126-126 | d036 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d036 |
