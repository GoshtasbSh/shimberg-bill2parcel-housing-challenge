# Clause ledger: Live Local Act, ss. 125.01055(7) and 166.04151(7), F.S. 2026

This ledger lists every statute clause the compiler saw, one row per clause, with the rules proposed from it counted by their review status. A clause is modelled only when an approved or edited rule on a field the engine consumes cites it; a modelled clause still needs a human check that its rules capture the whole clause, and every other clause is not modelled.
Written by b2p compile or b2p clause-ledger (Session V01 made them, AMENDMENT-A2 A2-1); regenerate it, do not edit it by hand.

## Totals

- 28 of 76 clauses modelled (12 of them with data NOT FOUND for at least one rule: the rule is wired, its input does not exist yet); 34 not modelled with rules; 14 with no rule proposed (human check).
- Clauses: 76 (source: the split step of the compile log).
- Rules: 128 rules (48 parameter, 10 principle, 14 exemption, 48 scope, 8 date) in rules/livelocal.yaml; 0 pending, 113 approved, 0 edited, 0 rejected by the verifier, 15 rejected by the reviewer (source: rule statuses in rules/livelocal.yaml; a rejection is the verifier's when the compile rejected the rule, else the reviewer's).
- Proposals left out of the draft by the verifier (no quote): 0 (source: the compile log rejections).
- Source: replayed compile log (recordings, zero live calls) joined to rules/livelocal.yaml statuses by rule id, plus 33 rules added in review, joined by the clause they cite.
- Input sha256: a52d67b02df076372a8e2f222bb7fa29bc29bd2908f928961af8b230157545bc, 5f51797d5b6373b8c1be0a89e7f56aa711fa32b66ded02dfe3cd51a73a9cc738.
- Rules file content hash: 2bb52501b66b7d6b248062249d1cef43a2bbf18665efe27f34af110343209b24.
- Regenerate: `uv run b2p clause-ledger rules/livelocal.yaml --log <compile log> --force`, with the log of a replay (`b2p compile ... --provider fake --recordings ...`, zero live calls).

## Clauses

| clause_id | citation | rule_ids | rules_proposed | pending | rejected_by_verifier | approved | edited | rejected_by_reviewer | status |
|---|---|---|---|---|---|---|---|---|---|
| 166.04151(7)(a)1. | s. 166.04151(7)(a)1., text lines 94-94 | r001 r002 r028 r029 r030 r031 r098 r100 r102 | 9 | 0 | 0 | 9 | 0 | 0 | modelled by r028; modelled by r002, data NOT FOUND: utility allowance (0 used, the upper bound of the cap rent) |
| 166.04151(7)(a)2. | s. 166.04151(7)(a)2., text lines 95-95 | r032 r120 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: assemblage_rule_expiration_date (r032), assemblage_max_separation_ft (r120) |
| 166.04151(7)(b) | s. 166.04151(7)(b), text lines 96-96 | r033 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r033, data NOT FOUND: table livelocal-max-density 2023-07-01 vintage (current value used) |
| 166.04151(7)(c) | s. 166.04151(7)(c), text lines 97-97 | r034 r096 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: far_floor_multiplier (r034), far_includes_lot_coverage (r096) |
| 166.04151(7)(d)1. | s. 166.04151(7)(d)1., text lines 98-98 | r035 r036 r125 | 3 | 0 | 0 | 3 | 0 | 0 | modelled by r036; modelled by r035, data NOT FOUND: table livelocal-max-height |
| 166.04151(7)(d)2. | s. 166.04151(7)(d)2., text lines 99-99 | r003 r037 r038 r039 r040 r092 | 6 | 0 | 0 | 6 | 0 | 0 | modelled by r038 |
| 166.04151(7)(d)3. | s. 166.04151(7)(d)3., text lines 100-100 | r041 r042 r043 r123 r127 | 5 | 0 | 0 | 5 | 0 | 0 | modelled by r043 |
| 166.04151(7)(e)1. | s. 166.04151(7)(e)1., text lines 101-101 | r004 r044 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by r044 |
| 166.04151(7)(e)2. | s. 166.04151(7)(e)2., text lines 102-102 | r045 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: demolition_approval_by_right (r045) |
| 166.04151(7)(e)3. | s. 166.04151(7)(e)3., text lines 103-103 | r046 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: historic_architectural_design_rules_allowed (r046) |
| 166.04151(7)(f)1. | s. 166.04151(7)(f)1., text lines 104-104 | r093 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r093 |
| 166.04151(7)(f)1.a. | s. 166.04151(7)(f)1.a., text lines 105-105 | r005 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r005 |
| 166.04151(7)(f)1.b. | s. 166.04151(7)(f)1.b., text lines 106-106 | r006 r007 | 2 | 0 | 0 | 1 | 0 | 1 | modelled by r006 |
| 166.04151(7)(f)1.c. | s. 166.04151(7)(f)1.c., text lines 107-107 | r008 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r008, data NOT FOUND: column available_parking_dist_m |
| 166.04151(7)(f)2. | s. 166.04151(7)(f)2., text lines 108-108 | r009 r047 | 2 | 0 | 0 | 1 | 0 | 1 | modelled by r009, data NOT FOUND: column in_tod_area |
| 166.04151(7)(f)3. | s. 166.04151(7)(f)3., text lines 109-109 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(g) | s. 166.04151(7)(g), text lines 110-110 | r010 r048 | 2 | 0 | 0 | 1 | 0 | 1 | not modelled: field not consumed by the engine: mixed_use_only_below_commercial_industrial_land_share (r010); rejected by the reviewer: r048 |
| 166.04151(7)(h) | s. 166.04151(7)(h), text lines 111-111 | r011 r049 | 2 | 0 | 0 | 1 | 0 | 1 | modelled by r011, data NOT FOUND: column in_tod_area |
| 166.04151(7)(i) | s. 166.04151(7)(i), text lines 112-112 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(j)1. | s. 166.04151(7)(j)1., text lines 113-113 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(j)2. | s. 166.04151(7)(j)2., text lines 114-114 | r012 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: bonus_approval_by_right (r012) |
| 166.04151(7)(k) | s. 166.04151(7)(k), text lines 115-115 | r013 r050 | 2 | 0 | 0 | 0 | 0 | 2 | not modelled: rejected by the reviewer: r013, r050 |
| 166.04151(7)(l) | s. 166.04151(7)(l), text lines 116-116 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(m) | s. 166.04151(7)(m), text lines 117-117 | r051 | 1 | 0 | 0 | 0 | 0 | 1 | not modelled: rejected by the reviewer: r051 |
| 166.04151(7)(n) | s. 166.04151(7)(n), text lines 118-118 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)1. | s. 166.04151(7)(n)1., text lines 119-119 | r104 r108 r114 | 3 | 0 | 0 | 3 | 0 | 0 | not modelled: field not consumed by the engine: commercial_use_by_right_zoning_counts (r104), farms_not_commercial_use (r108), residential_recreational_not_commercial_use (r114) |
| 166.04151(7)(n)2. | s. 166.04151(7)(n)2., text lines 120-120 | r106 r110 r116 | 3 | 0 | 0 | 3 | 0 | 0 | not modelled: field not consumed by the engine: industrial_use_by_right_zoning_counts (r106), farms_not_industrial_use (r110), residential_recreational_not_industrial_use (r116) |
| 166.04151(7)(n)3. | s. 166.04151(7)(n)3., text lines 121-121 | r112 r118 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: farms_not_mixed_use (r112), residential_recreational_not_mixed_use (r118) |
| 166.04151(7)(n)4. | s. 166.04151(7)(n)4., text lines 122-122 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o) | s. 166.04151(7)(o), text lines 123-123 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o)1. | s. 166.04151(7)(o)1., text lines 124-124 | r052 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_airport_impacted_area (r052) |
| 166.04151(7)(o)2. | s. 166.04151(7)(o)2., text lines 125-125 | r053 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_working_waterfront_industrial (r053) |
| 166.04151(7)(o)3. | s. 166.04151(7)(o)3., text lines 126-126 | r054 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_wekiva_study_area (r054) |
| 166.04151(7)(o)4. | s. 166.04151(7)(o)4., text lines 127-127 | r055 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_everglades_protection_area (r055) |
| 166.04151(7)(o)5. | s. 166.04151(7)(o)5., text lines 128-128 | r056 r057 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: exempt_open_space_districts (r056), open_space_ldr_in_existence_before_date (r057) |
| 166.04151(7)(o)6. | s. 166.04151(7)(o)6., text lines 129-129 | r058 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r058 |
| 166.04151(7)(o)7. | s. 166.04151(7)(o)7., text lines 130-130 | r059 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_conservation_easement (r059) |
| 166.04151(7)(p) | s. 166.04151(7)(p), text lines 131-131 | r060 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r060 |
| 125.01055(7)(a)1. | s. 125.01055(7)(a)1., text lines 94-94 | r014 r015 r061 r062 r063 r064 r099 r101 r103 | 9 | 0 | 0 | 9 | 0 | 0 | modelled by r061; modelled by r015, data NOT FOUND: utility allowance (0 used, the upper bound of the cap rent) |
| 125.01055(7)(a)2. | s. 125.01055(7)(a)2., text lines 95-95 | r016 r065 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: assemblage_max_separation_ft (r016), assemblage_rule_expiration_date (r065) |
| 125.01055(7)(b) | s. 125.01055(7)(b), text lines 96-96 | r066 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r066, data NOT FOUND: table livelocal-max-density 2023-07-01 vintage (current value used) |
| 125.01055(7)(c) | s. 125.01055(7)(c), text lines 97-97 | r067 r097 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: far_floor_multiplier (r067), far_includes_lot_coverage (r097) |
| 125.01055(7)(d)1. | s. 125.01055(7)(d)1., text lines 98-98 | r017 r068 r069 r126 | 4 | 0 | 0 | 3 | 0 | 1 | modelled by r069; modelled by r068, data NOT FOUND: table livelocal-max-height |
| 125.01055(7)(d)2. | s. 125.01055(7)(d)2., text lines 99-99 | r018 r070 r071 r072 r073 | 5 | 0 | 0 | 5 | 0 | 0 | modelled by r071 |
| 125.01055(7)(d)3. | s. 125.01055(7)(d)3., text lines 100-100 | r074 r075 r076 r124 r128 | 5 | 0 | 0 | 5 | 0 | 0 | modelled by r076 |
| 125.01055(7)(e)1. | s. 125.01055(7)(e)1., text lines 101-101 | r077 r078 | 2 | 0 | 0 | 2 | 0 | 0 | modelled by r077 |
| 125.01055(7)(e)2. | s. 125.01055(7)(e)2., text lines 102-102 | r079 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: demolition_approval_by_right (r079) |
| 125.01055(7)(e)3. | s. 125.01055(7)(e)3., text lines 103-103 | r080 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: historic_architectural_design_rules_allowed (r080) |
| 125.01055(7)(f)1. | s. 125.01055(7)(f)1., text lines 104-104 | r094 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r094 |
| 125.01055(7)(f)1.a. | s. 125.01055(7)(f)1.a., text lines 105-105 | r019 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r019 |
| 125.01055(7)(f)1.b. | s. 125.01055(7)(f)1.b., text lines 106-106 | r020 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r020 |
| 125.01055(7)(f)1.c. | s. 125.01055(7)(f)1.c., text lines 107-107 | r095 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r095, data NOT FOUND: column available_parking_dist_m |
| 125.01055(7)(f)2. | s. 125.01055(7)(f)2., text lines 108-108 | r021 r022 r023 r081 | 4 | 0 | 0 | 1 | 0 | 3 | modelled by r023, data NOT FOUND: column in_tod_area |
| 125.01055(7)(f)3. | s. 125.01055(7)(f)3., text lines 109-109 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(g) | s. 125.01055(7)(g), text lines 110-110 | r024 r025 r082 | 3 | 0 | 0 | 1 | 0 | 2 | not modelled: field not consumed by the engine: mixed_use_only_below_commercial_industrial_land_share (r025); rejected by the reviewer: r024, r082 |
| 125.01055(7)(h) | s. 125.01055(7)(h), text lines 111-111 | r026 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r026, data NOT FOUND: column in_tod_area |
| 125.01055(7)(i) | s. 125.01055(7)(i), text lines 112-112 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(j)1. | s. 125.01055(7)(j)1., text lines 113-113 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(j)2. | s. 125.01055(7)(j)2., text lines 114-114 | r121 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: bonus_approval_by_right (r121) |
| 125.01055(7)(k) | s. 125.01055(7)(k), text lines 115-115 | r027 | 1 | 0 | 0 | 0 | 0 | 1 | not modelled: rejected by the reviewer: r027 |
| 125.01055(7)(l) | s. 125.01055(7)(l), text lines 116-116 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(m) | s. 125.01055(7)(m), text lines 117-117 | r083 | 1 | 0 | 0 | 0 | 0 | 1 | not modelled: rejected by the reviewer: r083 |
| 125.01055(7)(n) | s. 125.01055(7)(n), text lines 118-118 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)1. | s. 125.01055(7)(n)1., text lines 119-119 | r105 r109 r115 | 3 | 0 | 0 | 3 | 0 | 0 | not modelled: field not consumed by the engine: commercial_use_by_right_zoning_counts (r105), farms_not_commercial_use (r109), residential_recreational_not_commercial_use (r115) |
| 125.01055(7)(n)2. | s. 125.01055(7)(n)2., text lines 120-120 | r107 r111 r117 | 3 | 0 | 0 | 3 | 0 | 0 | not modelled: field not consumed by the engine: industrial_use_by_right_zoning_counts (r107), farms_not_industrial_use (r111), residential_recreational_not_industrial_use (r117) |
| 125.01055(7)(n)3. | s. 125.01055(7)(n)3., text lines 121-121 | r113 r119 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: farms_not_mixed_use (r113), residential_recreational_not_mixed_use (r119) |
| 125.01055(7)(n)4. | s. 125.01055(7)(n)4., text lines 122-122 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o) | s. 125.01055(7)(o), text lines 123-123 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o)1. | s. 125.01055(7)(o)1., text lines 124-124 | r084 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_airport_impacted_area (r084) |
| 125.01055(7)(o)2. | s. 125.01055(7)(o)2., text lines 125-125 | r085 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_working_waterfront_industrial (r085) |
| 125.01055(7)(o)3. | s. 125.01055(7)(o)3., text lines 126-126 | r086 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_wekiva_study_area (r086) |
| 125.01055(7)(o)4. | s. 125.01055(7)(o)4., text lines 127-127 | r087 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_everglades_protection_area (r087) |
| 125.01055(7)(o)5. | s. 125.01055(7)(o)5., text lines 128-128 | r088 r122 | 2 | 0 | 0 | 2 | 0 | 0 | not modelled: field not consumed by the engine: exempt_open_space_districts (r088), open_space_ldr_in_existence_before_date (r122) |
| 125.01055(7)(o)6. | s. 125.01055(7)(o)6., text lines 129-129 | r089 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r089 |
| 125.01055(7)(o)7. | s. 125.01055(7)(o)7., text lines 130-130 | r090 | 1 | 0 | 0 | 1 | 0 | 0 | not modelled: field not consumed by the engine: exempt_conservation_easement (r090) |
| 125.01055(7)(p) | s. 125.01055(7)(p), text lines 131-131 | r091 | 1 | 0 | 0 | 1 | 0 | 0 | modelled by r091 |
