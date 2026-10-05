# Live Local gold labels: spot-check list

Ten rules picked from `livelocal.gold.yaml` so that every kind appears (scope, parameter, principle, exemption, date). For each one, open the statute text fixture, find the quote, and tick the box if clause, field, value and unit are right.

Sources: `engine/tests/fixtures/compiler/statutes/166.04151-2026.txt` (municipalities) and `125.01055-2026.txt` (counties), subsection (7) only.

- [ ] 1. scope | clause `166.04151(7)(a)1.` | field `eligible_flexibly_zoned_area` | value `true` | unit none
  Quote: "in portions of any flexibly zoned area such as a planned unit development permitted for commercial, industrial, or mixed use"

- [ ] 2. parameter (threshold) | clause `166.04151(7)(a)1.` | field `affordability_share` (registry) | value `0.4` | unit ratio
  Quote: "if at least 40 percent of the residential units in a proposed multifamily development are rental units that, for a period of at least 30 years, are affordable as defined in s. 420.0004"

- [ ] 3. parameter (threshold) | clause `125.01055(7)(a)1.` | field `affordability_term_years` (registry) | value `30` | unit years
  Quote: same sentence as item 2, in the county section.

- [ ] 4. principle | clause `166.04151(7)(b)` | field `max_density_du_per_acre` (registry) | value null | unit du per acre | lookup_table `livelocal-max-density`
  Quote: "A municipality may not restrict the density of a proposed development authorized under this subsection below the highest currently allowed, or allowed on July 1, 2023, density on any land in the municipality where residential development is allowed under the municipality’s land development regulations."

- [ ] 5. principle | clause `125.01055(7)(d)1.` | field `height_max_stories` (registry) | value null | unit stories | lookup_table `livelocal-max-height`
  Quote: "A county may not restrict the height of a proposed development authorized under this subsection below the highest currently allowed, or allowed on July 1, 2023, height for a commercial or residential building located in its jurisdiction within 1 mile of the proposed development or three stories, whichever is higher."

- [ ] 6. parameter | clause `166.04151(7)(e)1.` | field `approval_by_right` (registry) | value `true` | unit none
  Quote: "A proposed development authorized under this subsection must be administratively approved without further action by the governing body of the municipality or any quasi-judicial or administrative board or reviewing body"

- [ ] 7. parameter (parking near transit) | clause `166.04151(7)(f)1.a.` | field `parking_reduction_transit_stop_distance_mi` (not in registry) | value `0.25` | unit mi
  Quote: "Is located within one-quarter mile of a transit stop, as defined in the municipality’s land development code, and the transit stop is accessible from the development"

- [ ] 8. exemption (carve-out) | clause `166.04151(7)(g)` | field `mixed_use_only_below_commercial_industrial_land_share` (not in registry) | value `0.2` | unit ratio
  Quote: "A municipality that designates less than 20 percent of the land area within its jurisdiction for commercial or industrial use must authorize a proposed multifamily development as provided in this subsection in areas zoned for commercial or industrial use only if the proposed multifamily development is mixed-use residential."

- [ ] 9. exemption | clause `125.01055(7)(o)2.` | field `exempt_working_waterfront_industrial` (not in registry) | value `true` | unit none
  Quote: "Property defined as recreational and commercial working waterfront in s. 342.201(2)(b) in any area zoned as industrial."

- [ ] 10. date | clause `166.04151(7)(p)` | field `sunset_date` (registry) | value `2033-10-01` | unit none
  Quote: "This subsection expires October 1, 2033."

Judgment calls worth a look while checking: percents stored as ratios; distances kept in miles and feet (not converted to meters); historic parcels treated as a height narrowing, not an exemption; the county version of (7)(g) applies only inside a multicounty independent special district. The full list is in the `notes` field of the gold file.
