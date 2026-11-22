This file states the exact blocker of session F2 (public shell and static pages), as the project lead asked on 2026-11-08.
Session F2 made it. The full report is docs/reports/v2/session-F2.md.

# F2 blocker
- Pixel gate (B2P_SESSION=F2 FIGMA_REQUIRED=1 make figma-diff, cloud Linux) is red on d1, m1, d6, d7, d10, m12, m15 in light and dark: diff 1.06% to 2.79%, coverage full, colour misses 0.
- Every red is harness-class or approval-class, which the team lead ruled report only: text raster, ink width vs fixed Figma text boxes, textCase UPPER not applied, exact float font-size compare, no tile_baselines for these frames, a11y 1.4.10 action-reach on empty routes.json actions, 6 PENDING masks.
- Needed to unblock: team lead rulings on session-F2.md FOR THE TEAM LEAD items 4 to 7, and the macOS merge check.
- Everything else is green: pnpm -C app test 563 passed, e2e 38 passed, make lint ok, axe 0 violations on all 14 frame runs. pytest has the same 6 cloud-only failures as main.
