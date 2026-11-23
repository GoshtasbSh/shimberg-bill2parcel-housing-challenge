# Clause ledger: Live Local Act, ch. 2023-17 (CS/SB 102), ss. 125.01055(7) and 166.04151(7), F.S. 2023

This ledger lists every statute clause the compiler saw, one row per clause, with the rules proposed from it counted by their review status. A clause is modelled only when an approved or edited rule on a field the engine consumes cites it; a modelled clause still needs a human check that its rules capture the whole clause, and every other clause is not modelled.
Written by b2p compile or b2p clause-ledger (Session V01 made them, AMENDMENT-A2 A2-1); regenerate it, do not edit it by hand.

## Totals

- 10 of 18 clauses modelled (6 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 6 not modelled with rules; 2 with no rule proposed (human check).
- Clauses: 18 (source: the split of the statute texts).
- Rules: 22 rules (8 parameter, 4 principle, 2 exemption, 6 scope, 2 date) in rules/livelocal-sb102-2023.yaml; 0 pending, 22 approved, 0 edited, 0 rejected by the verifier, 0 rejected by the reviewer (source: rule statuses in rules/livelocal-sb102-2023.yaml; a rejection is the verifier's when the compile rejected the rule, else the reviewer's).
- Proposals left out of the draft by the verifier (no quote): 0 (source: the compile log rejections).
- Source: split of the committed statute texts (engine/tests/fixtures/v19/statutes/166.04151-2023.txt sha256 e419318ce0ba7b097165cff7933f3d8d3a7c6e48b0c5c3ac417ed0a0bbabb2d1; engine/tests/fixtures/v19/statutes/125.01055-2023.txt sha256 14199078c20b9663a6da09829d4cabbeb3d82ba6195e915fe572f6749e1a188f), no compile, zero model calls, joined to rules/livelocal-sb102-2023.yaml statuses by rule id.
- Input sha256: e419318ce0ba7b097165cff7933f3d8d3a7c6e48b0c5c3ac417ed0a0bbabb2d1, 14199078c20b9663a6da09829d4cabbeb3d82ba6195e915fe572f6749e1a188f.
- Rules file content hash: f7a3edf228c3c885ce90c1c8ea9391345d1592bf559a1c9edd9ef4473ba29489.
- Regenerate: from the repo root, `uv run b2p clause-ledger rules/livelocal-sb102-2023.yaml --statutes engine/tests/fixtures/v19/statutes/166.04151-2023.txt engine/tests/fixtures/v19/statutes/125.01055-2023.txt --subsection 7 --force` (no compile, zero model calls).

## Clauses

| clause_id | citation | rule_ids | rules_proposed | pending | rejected_by_verifier | approved | edited | rejected_by_reviewer | status |
|---|---|---|---|---|---|---|---|---|---|
| 166.04151(7)(a) | s. 166.04151(7)(a), text lines 93-93 | d001 d003 d005 | 3 | 0 | 0 | 3 | 0 | 0 | modelled by d005; modelled by d003, data NOT FOUND: utility allowance (0 used, the upper bound of the cap rent) |
| 166.04151(7)(b) | s. 166.04151(7)(b), text lines 94-94 | d007 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d007, data NOT FOUND: table livelocal-max-density 2023-07-01 vintage (current value used) |
| 166.04151(7)(c) | s. 166.04151(7)(c), text lines 95-95 | d009 d011 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by d009; modelled by d011, data NOT FOUND: table livelocal-max-height |
| 166.04151(7)(d) | s. 166.04151(7)(d), text lines 96-96 | d013 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d013 |
| 166.04151(7)(e) | s. 166.04151(7)(e), text lines 97-97 | d015 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: parking_reduction_considered_major_transit_stop_mi (d015) |
| 166.04151(7)(f) | s. 166.04151(7)(f), text lines 98-98 | d017 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: mixed_use_only_below_commercial_industrial_land_share (d017) |
| 166.04151(7)(g) | s. 166.04151(7)(g), text lines 99-99 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(h) | s. 166.04151(7)(h), text lines 100-100 | d019 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_working_waterfront_industrial (d019) |
| 166.04151(7)(i) | s. 166.04151(7)(i), text lines 101-101 | d021 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d021 |
| 125.01055(7)(a) | s. 125.01055(7)(a), text lines 93-93 | d002 d004 d006 | 3 | 0 | 0 | 3 | 0 | 0 | modelled by d006; modelled by d004, data NOT FOUND: utility allowance (0 used, the upper bound of the cap rent) |
| 125.01055(7)(b) | s. 125.01055(7)(b), text lines 94-94 | d008 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d008, data NOT FOUND: table livelocal-max-density 2023-07-01 vintage (current value used) |
| 125.01055(7)(c) | s. 125.01055(7)(c), text lines 95-95 | d010 d012 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by d010; modelled by d012, data NOT FOUND: table livelocal-max-height |
| 125.01055(7)(d) | s. 125.01055(7)(d), text lines 96-96 | d014 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d014 |
| 125.01055(7)(e) | s. 125.01055(7)(e), text lines 97-97 | d016 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: parking_reduction_considered_major_transit_stop_mi (d016) |
| 125.01055(7)(f) | s. 125.01055(7)(f), text lines 98-98 | d018 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: mixed_use_only_below_commercial_industrial_land_share (d018) |
| 125.01055(7)(g) | s. 125.01055(7)(g), text lines 99-99 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(h) | s. 125.01055(7)(h), text lines 100-100 | d020 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_working_waterfront_industrial (d020) |
| 125.01055(7)(i) | s. 125.01055(7)(i), text lines 101-101 | d022 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by d022 |
