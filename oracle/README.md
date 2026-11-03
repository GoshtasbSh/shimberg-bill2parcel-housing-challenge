# V16 independent scalar oracle

Independent reference equations, synthetic fixtures, and pytest checks. Production
code uses Python standard library only. No import from b2p; no input/registry/state
file is read on import. No uv workspace member or mypy target was added.

## Sources and boundary

Read only the V16-permitted excerpts of ROOT/panel/run-2026-10-16:

- `06-DESIGN.md`, model-five-steps; D-1.1, D-1.2, D-1.13, D-1.14, D-1.41.
- `15-amendment-A2/AMENDMENT-A2.md`, A2-M7 and A2-M10.
- `14-amendment-A1/AMENDMENT-A1.md`, A1-5a table row 3.

MNL citation inherited from that VERIFIED row: Train (2009), *Discrete Choice
Methods with Simulation*, eq. 3.6 p.36; Waddell (2003), UrbanSim technical report,
section 5.4 p.39. VERIFIED 2026-10-18. Those original sources were not opened.

`tolerances.yaml` was committed as cdd127b before implementation or fixtures.
Every fixture expected-output name has a frozen policy. Numeric closed-form
budgets are labelled estimate. No policy was changed to accommodate outputs.
Preregistration tests now live in `tests/test_tolerances.py`; only their fixture
path changed during relocation.

## Input contracts

- Every example/fixture input is synthetic and labelled estimate. There are no
  fitted Florida parameters or public-data claims here.
- `Option(g, units, alpha)` is redevelopment only. Input order is the fixed max-g
  tie order. Class is derived from integer units: 1, 2, 3-4, 5+. A 5-6-unit option
  uses caller-supplied 5+ alpha; supplying 3-4 alpha is a separate sensitivity,
  never an automatic primary-class reassignment. ADUs are always separate.
- `evaluate` receives method-specific class alphas and a single draw's persistent
  county+region+state shock. MNL alphas require their own refit; binary-logit
  `fit_alpha` is not an MNL fitter. No MNL registration, backtest claim, or refit
  reuse is implied. All MNL evaluation is dense; no monotonicity proof is claimed.
- MNL utilities are `alpha_i + shock + beta*g_i`; no-development utility is zero
  (normalization/design convention). Option weights and outside mass use a stable
  exponential shift. For outside mass q and annual option probabilities p_i,
  five-year redevelopment units are `sum(units_i*p_i) * (1+q+q²+q³+q⁴)`;
  retained-house probability is q⁵; ADUs are `(1-(1-P_a)^5)*q^5`.
- `pro_forma` scales hard cost times (1+soft share) by the cost multiplier, then
  applies k=1+builder margin to hard+soft, fees, parking and review. Per the
  supplied D-1.17 correction, total is `(hard + fees + parking + review) * k
  + carry + loan_closing_taxes`: neither carry nor loan closing taxes is scaled
  by k. Both are supplied finite nonnegative monetary amounts. D-1.17 cites
  s.201.08(1)(b) and s.199.133(1); no tax rates are computed here. This correction
  came from the task/checker excerpt; no additional source row was opened.
  Insurance is an annual operating expense already deducted from net income.
  `capitalized_value` takes a caller-supplied, millage-correct capitalization
  factor: the detailed correction is outside allowed rows and is not guessed.
  `for_sale_value` multiplies area by sale price per square foot.
- D-1.14 vacancy accepts explicit ACS B25004 suffixes for each sensitivity; old-v
  can be supplied directly to annual_ceiling/demand. `step_length` is projection
  file L, not five. Demand's observed inputs are **five-year totals**, keyed by
  their final calendar year. Caller constructs vintage-correct totals; only keys
  strictly before origin_year enter the floor. Taking maximum supplied vintage
  total is a conservative design convention, not an inferred annual estimator.
  Annual identity may be negative when population declines; applied ceiling is
  floored at zero and supplied observed totals before capping nonnegative units.
- `box_corners` enumerates every supplied axis, including 0/1 switch axes. Caller
  supplies a complete registry-derived box and proves coordinatewise monotonicity;
  this independent package cannot certify registry coverage or real-data signs.
  `settle_bounds` reduces supplied corner g values; alpha bounds must cover all
  reachable class alphas and pick identifiers must include index/class/units.
  Settlement mask -1 means P=0, 0 means dense, +1 means P=1. Both threshold
  comparisons are strict; any corner pick switch forces dense. County units U_c
  includes the full supplied atom population. At U_c=0 threshold uses 37, the
  continuous-limit extension of max(37, log(5*U_c/1e-13)).
- Binary `fit_alpha` fits one county/BPS-class draw at a time, unshrunk. FitAtom
  excludes ADUs and new plats via flags; caller groups classes/counties. Zero and
  full-capacity targets return extended intercepts -inf and +inf. Output is not a
  new fitted Florida model. New-plat trend is supplied outside existing-parcel
  fit; no trend estimator is invented from a cross-reference to unread D-1.42.
- `state_sum` sorts county ids and uses Python sum per draw. Compare state and
  counties using that same declared convention for exact A2-M7 equality.
  `bill_minus_today` subtracts paired draw positions; caller owns draw identity.

## Fixtures and checks

`fixtures/golden_synthetic.json` has 24 expected outputs; `golden_mnl.json` has
six. Rational derivations accompany both. Expected values were written from
hand algebra, not generated by calling this oracle. `synthetic_outputs(inputs)`
evaluates those portable inputs without file I/O. Tests compare each output using
its committed atol/rtol and include independent Decimal sigmoid/MNL/power checks,
planted binary fit recovery, near-zero and saturated probabilities, option ties
and switches, demand vintage exclusion, and import isolation in a fresh process.

Run from repository root:

```sh
uv run pytest oracle
uv run ruff check oracle/
uv run ruff format --check oracle/
```

Full-tree tests remain the team lead's optional pre-merge check and V17's approved
post-merge gate. This sparse checkout intentionally lacks the engine package.
No real Alachua input is present in the permitted read list, so no real Alachua
golden, benchmark or validation result was produced. Any later Alachua golden
run must remain local and must never be committed; provide its path explicitly
under a separate authorization rather than adding it to synthetic fixtures.
