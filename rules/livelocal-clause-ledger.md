# Clause ledger: Live Local Act, ss. 125.01055(7) and 166.04151(7), F.S. 2026

This ledger lists every statute clause the compiler saw, one row per clause, with the rules proposed from it counted by their review status. A clause is modelled only when an approved or edited rule on a field the engine consumes cites it; a modelled clause still needs a human check that its rules capture the whole clause, and every other clause is not modelled.
Written by b2p compile or b2p clause-ledger (Session V01 made them, AMENDMENT-A2 A2-1); regenerate it, do not edit it by hand.

## Totals

- 0 of 76 clauses modelled; 55 not modelled with rules; 21 with no rule proposed (human check).
- Clauses: 76 (source: the split step of the compile log).
- Rules: 95 rules (42 parameter, 9 principle, 19 exemption, 20 scope, 5 date) in rules/livelocal.yaml; 91 pending, 0 approved, 0 edited, 4 rejected by the verifier, 0 rejected by the reviewer (source: rule statuses in rules/livelocal.yaml; a rejection is the verifier's when the compile rejected the rule, else the reviewer's).
- Proposals left out of the draft by the verifier (no quote): 0 (source: the compile log rejections).
- Source: replayed compile log (recordings, zero live calls) joined to rules/livelocal.yaml statuses by rule id.
- Input sha256: a52d67b02df076372a8e2f222bb7fa29bc29bd2908f928961af8b230157545bc, 5f51797d5b6373b8c1be0a89e7f56aa711fa32b66ded02dfe3cd51a73a9cc738.
- Rules file content hash: 5eac4d0c571feb1f96ed1c7ec0fffbf3d873c1600230f7b4f44caeb96eeb371e.
- Regenerate: `uv run b2p clause-ledger rules/livelocal.yaml --log <compile log> --force`, with the log of a replay (`b2p compile ... --provider fake --recordings ...`, zero live calls).

## Clauses

| clause_id | citation | rule_ids | rules_proposed | pending | rejected_by_verifier | approved | edited | rejected_by_reviewer | status |
|---|---|---|---|---|---|---|---|---|---|
| 166.04151(7)(a)1. | s. 166.04151(7)(a)1., text lines 94-94 | r001 r002 r028 r029 r030 r031 | 6 | 6 | 0 | 0 | 0 | 0 | not modelled: pending review: r001, r002, r028, r029, r030, r031 |
| 166.04151(7)(a)2. | s. 166.04151(7)(a)2., text lines 95-95 | r032 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r032 |
| 166.04151(7)(b) | s. 166.04151(7)(b), text lines 96-96 | r033 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r033 |
| 166.04151(7)(c) | s. 166.04151(7)(c), text lines 97-97 | r034 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r034 |
| 166.04151(7)(d)1. | s. 166.04151(7)(d)1., text lines 98-98 | r035 r036 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r035, r036 |
| 166.04151(7)(d)2. | s. 166.04151(7)(d)2., text lines 99-99 | r003 r037 r038 r039 r040 r092 | 6 | 5 | 1 | 0 | 0 | 0 | not modelled: pending review: r003, r037, r038, r039, r040; rejected by the verifier: wrong_type, wrong_unit |
| 166.04151(7)(d)3. | s. 166.04151(7)(d)3., text lines 100-100 | r041 r042 r043 | 3 | 3 | 0 | 0 | 0 | 0 | not modelled: pending review: r041, r042, r043 |
| 166.04151(7)(e)1. | s. 166.04151(7)(e)1., text lines 101-101 | r004 r044 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r004, r044 |
| 166.04151(7)(e)2. | s. 166.04151(7)(e)2., text lines 102-102 | r045 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r045 |
| 166.04151(7)(e)3. | s. 166.04151(7)(e)3., text lines 103-103 | r046 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r046 |
| 166.04151(7)(f)1. | s. 166.04151(7)(f)1., text lines 104-104 | r093 | 1 | 0 | 1 | 0 | 0 | 0 | not modelled: rejected by the verifier: wrong_unit |
| 166.04151(7)(f)1.a. | s. 166.04151(7)(f)1.a., text lines 105-105 | r005 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r005 |
| 166.04151(7)(f)1.b. | s. 166.04151(7)(f)1.b., text lines 106-106 | r006 r007 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r006, r007 |
| 166.04151(7)(f)1.c. | s. 166.04151(7)(f)1.c., text lines 107-107 | r008 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r008 |
| 166.04151(7)(f)2. | s. 166.04151(7)(f)2., text lines 108-108 | r009 r047 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r009, r047 |
| 166.04151(7)(f)3. | s. 166.04151(7)(f)3., text lines 109-109 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(g) | s. 166.04151(7)(g), text lines 110-110 | r010 r048 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r010, r048 |
| 166.04151(7)(h) | s. 166.04151(7)(h), text lines 111-111 | r011 r049 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r011, r049 |
| 166.04151(7)(i) | s. 166.04151(7)(i), text lines 112-112 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(j)1. | s. 166.04151(7)(j)1., text lines 113-113 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(j)2. | s. 166.04151(7)(j)2., text lines 114-114 | r012 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r012 |
| 166.04151(7)(k) | s. 166.04151(7)(k), text lines 115-115 | r013 r050 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r013, r050 |
| 166.04151(7)(l) | s. 166.04151(7)(l), text lines 116-116 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(m) | s. 166.04151(7)(m), text lines 117-117 | r051 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r051 |
| 166.04151(7)(n) | s. 166.04151(7)(n), text lines 118-118 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)1. | s. 166.04151(7)(n)1., text lines 119-119 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)2. | s. 166.04151(7)(n)2., text lines 120-120 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)3. | s. 166.04151(7)(n)3., text lines 121-121 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(n)4. | s. 166.04151(7)(n)4., text lines 122-122 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o) | s. 166.04151(7)(o), text lines 123-123 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 166.04151(7)(o)1. | s. 166.04151(7)(o)1., text lines 124-124 | r052 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r052 |
| 166.04151(7)(o)2. | s. 166.04151(7)(o)2., text lines 125-125 | r053 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r053 |
| 166.04151(7)(o)3. | s. 166.04151(7)(o)3., text lines 126-126 | r054 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r054 |
| 166.04151(7)(o)4. | s. 166.04151(7)(o)4., text lines 127-127 | r055 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r055 |
| 166.04151(7)(o)5. | s. 166.04151(7)(o)5., text lines 128-128 | r056 r057 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r056, r057 |
| 166.04151(7)(o)6. | s. 166.04151(7)(o)6., text lines 129-129 | r058 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r058 |
| 166.04151(7)(o)7. | s. 166.04151(7)(o)7., text lines 130-130 | r059 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r059 |
| 166.04151(7)(p) | s. 166.04151(7)(p), text lines 131-131 | r060 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r060 |
| 125.01055(7)(a)1. | s. 125.01055(7)(a)1., text lines 94-94 | r014 r015 r061 r062 r063 r064 | 6 | 6 | 0 | 0 | 0 | 0 | not modelled: pending review: r014, r015, r061, r062, r063, r064 |
| 125.01055(7)(a)2. | s. 125.01055(7)(a)2., text lines 95-95 | r016 r065 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r016, r065 |
| 125.01055(7)(b) | s. 125.01055(7)(b), text lines 96-96 | r066 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r066 |
| 125.01055(7)(c) | s. 125.01055(7)(c), text lines 97-97 | r067 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r067 |
| 125.01055(7)(d)1. | s. 125.01055(7)(d)1., text lines 98-98 | r017 r068 r069 | 3 | 3 | 0 | 0 | 0 | 0 | not modelled: pending review: r017, r068, r069 |
| 125.01055(7)(d)2. | s. 125.01055(7)(d)2., text lines 99-99 | r018 r070 r071 r072 r073 | 5 | 5 | 0 | 0 | 0 | 0 | not modelled: pending review: r018, r070, r071, r072, r073 |
| 125.01055(7)(d)3. | s. 125.01055(7)(d)3., text lines 100-100 | r074 r075 r076 | 3 | 3 | 0 | 0 | 0 | 0 | not modelled: pending review: r074, r075, r076 |
| 125.01055(7)(e)1. | s. 125.01055(7)(e)1., text lines 101-101 | r077 r078 | 2 | 2 | 0 | 0 | 0 | 0 | not modelled: pending review: r077, r078 |
| 125.01055(7)(e)2. | s. 125.01055(7)(e)2., text lines 102-102 | r079 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r079 |
| 125.01055(7)(e)3. | s. 125.01055(7)(e)3., text lines 103-103 | r080 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r080 |
| 125.01055(7)(f)1. | s. 125.01055(7)(f)1., text lines 104-104 | r094 | 1 | 0 | 1 | 0 | 0 | 0 | not modelled: rejected by the verifier: wrong_unit |
| 125.01055(7)(f)1.a. | s. 125.01055(7)(f)1.a., text lines 105-105 | r019 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r019 |
| 125.01055(7)(f)1.b. | s. 125.01055(7)(f)1.b., text lines 106-106 | r020 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r020 |
| 125.01055(7)(f)1.c. | s. 125.01055(7)(f)1.c., text lines 107-107 | r095 | 1 | 0 | 1 | 0 | 0 | 0 | not modelled: rejected by the verifier: wrong_unit |
| 125.01055(7)(f)2. | s. 125.01055(7)(f)2., text lines 108-108 | r021 r022 r023 r081 | 4 | 4 | 0 | 0 | 0 | 0 | not modelled: pending review: r021, r022, r023, r081 |
| 125.01055(7)(f)3. | s. 125.01055(7)(f)3., text lines 109-109 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(g) | s. 125.01055(7)(g), text lines 110-110 | r024 r025 r082 | 3 | 3 | 0 | 0 | 0 | 0 | not modelled: pending review: r024, r025, r082 |
| 125.01055(7)(h) | s. 125.01055(7)(h), text lines 111-111 | r026 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r026 |
| 125.01055(7)(i) | s. 125.01055(7)(i), text lines 112-112 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(j)1. | s. 125.01055(7)(j)1., text lines 113-113 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(j)2. | s. 125.01055(7)(j)2., text lines 114-114 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(k) | s. 125.01055(7)(k), text lines 115-115 | r027 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r027 |
| 125.01055(7)(l) | s. 125.01055(7)(l), text lines 116-116 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(m) | s. 125.01055(7)(m), text lines 117-117 | r083 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r083 |
| 125.01055(7)(n) | s. 125.01055(7)(n), text lines 118-118 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)1. | s. 125.01055(7)(n)1., text lines 119-119 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)2. | s. 125.01055(7)(n)2., text lines 120-120 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)3. | s. 125.01055(7)(n)3., text lines 121-121 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(n)4. | s. 125.01055(7)(n)4., text lines 122-122 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o) | s. 125.01055(7)(o), text lines 123-123 |  | 0 | 0 | 0 | 0 | 0 | 0 | no rule proposed: human check |
| 125.01055(7)(o)1. | s. 125.01055(7)(o)1., text lines 124-124 | r084 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r084 |
| 125.01055(7)(o)2. | s. 125.01055(7)(o)2., text lines 125-125 | r085 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r085 |
| 125.01055(7)(o)3. | s. 125.01055(7)(o)3., text lines 126-126 | r086 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r086 |
| 125.01055(7)(o)4. | s. 125.01055(7)(o)4., text lines 127-127 | r087 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r087 |
| 125.01055(7)(o)5. | s. 125.01055(7)(o)5., text lines 128-128 | r088 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r088 |
| 125.01055(7)(o)6. | s. 125.01055(7)(o)6., text lines 129-129 | r089 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r089 |
| 125.01055(7)(o)7. | s. 125.01055(7)(o)7., text lines 130-130 | r090 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r090 |
| 125.01055(7)(p) | s. 125.01055(7)(p), text lines 131-131 | r091 | 1 | 1 | 0 | 0 | 0 | 0 | not modelled: pending review: r091 |
