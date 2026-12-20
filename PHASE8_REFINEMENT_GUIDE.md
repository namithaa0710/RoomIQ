# Phase 8 — offline placement refinement

## Changes
- Product image bytes cached by approved Amazon CDN URL hash. Both the
  operator setting and request permission are required for a download.
  Cached images can be used without downloads.
- Default bundle selection checks clean cutouts and ranks by aspect-preserving
  visible region coverage, then minimum visible pixels. Preserves the
  existing region gate and requires at least 32 visible pixels per side
  on normal-sized photos (8 on existing small test fixtures).
- Existing strict background rejection is unchanged. No automatic background
  removal model was downloaded. LANCZOS resampling preserves edges;
  subtle approximate floor contact shadow stays inside the product box.
- Empty or unavailable selections return the original image unchanged,
  with explicit explanations and cached product links where available.
  A failed download does not cancel other eligible placements.
- Real photo/scene alignment remains mandatory. No perspective, physical fit,
  hidden background reconstruction, or new 360 capability is claimed.
- Catalog snapshots still expire normally. No prices or products invented.

## Offline evidence
111 unittest-based regression tests passed (16 of them shopping/preview tests);
includes original regression tests discoverable by unittest, ranking,
no-network cache, original-photo fallback, invalid cutout, and image permission.
Full pytest could not run here: pytest/respx unavailable and package installation
unsuccessful. Updated JSX parsed successfully with the supplied Babel parser;
a fresh production frontend build remains required on Windows.
The offline geometry script checked all three supplied photos against their
own scenes: living room 1/6 usable regions, bedroom 5/5, study room 6/6.
All three returned identical before/after PNG when there were no safe selections.
Synthetic shape aspect scores were computed, not fake Amazon listings.
Results: test_results/phase_8_refinement/offline_geometry.json.
No actual new product composite is claimed: no downloaded clean product
images are included in the input cache, and no bedroom/study design plans
or catalog searches are supplied.

## Next local test (no live calls)
Follow README.md. Open the shopping panel, choose the original living-room
photo, matching phase_3 spatial result, and phase_5 initial design JSON.
Keep all live and image-download checkboxes unchecked. Auto-select and
show the original room. If search snapshots have expired or images are
not cached, the explicit skip reason is expected.
Run the whole regression suite and frontend build. Stop for approval.
Phase 9 and AWS integration remain separate future work.
