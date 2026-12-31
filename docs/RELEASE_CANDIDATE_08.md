# Stint v0.8 release candidate audit

[Vehicle dynamics](VEHICLE_DYNAMICS_08.md) · [Release roadmap](ROADMAP.md) · [Previous audit](RELEASE_CANDIDATE_07.md)

**Decision — hold the release.** All six vehicle dynamics milestones are available for offline inspection. The workstation remains on `0.7.0-dev`. Keep disturbance labels provisional. The controlled setup sessions and seven live simulator checks from the previous audit are still outstanding. The separate simulation experiments have no bearing on those checks.

## Fixes and regression coverage

| Finding | Correction | Check |
| --- | --- | --- |
| An export could report a neighboring reading when the inspector showed a gap | Retain the nearest sample for navigation and the original trace for inspection. Export a null cursor and difference when unavailable or outside the visible selection. | [Node regression](../tests/damper.test.js) covers gaps, out-of-window readings and missing sample IDs. |
| Applying an impact view to a lap without its trigger replaced the saved wheel's travel and height with unrelated velocities | Keep the saved wheel layout, clear the event and pass evidence and let the user choose another candidate. | [Edge](../tests/browser_wheels.py) maps an LF event to a lap with only other triggers and checks the exported channels and empty event. |

The Edge workflow also holds a real lap-one request until lap three has rendered, releases the older request and verifies both the visible lap and downloaded evidence. Keyboard navigation, a shifted event cursor, earlier browser preferences, custom widths, missing signals and two saved revisions were exercised. [Backup checks](../tests/test_wheel_views.py) restore the library separately and isolate unreadable revisions. A corrupt revision blocks writes until recovery.

## Evidence

The core runner covers Python, the Indianapolis example, Spotter, damper and evidence tests and JavaScript syntax. All 16 generated Edge workflows passed. The expanded wheel workflow passed again after adding the late-response test. The desktop (1440 × 900) and narrow (390 × 844) impact views showed the same selected sample, 1,439, at 39.972% and the same 308.7 mm/s peak. The narrow view scrolls vertically. Saved view controls and histogram tails remained accessible.

The optional read-only checks below used 16 private 60 Hz recordings. Catalog, wheel, damper and export counts represent selected windows on up to two eligible laps per file. Only the disturbance sweep covers all eligible laps.

| Check | Comparison against original samples |
| --- | --- |
| [Catalog](../tests/validate_channel_catalog.py) | 286–293 headers per file. All 384 tested signal windows matched, including minima and maxima. |
| [Wheels and platform](../tests/validate_wheel_inspection.py) | 64 windows, 832 measured and 448 derived series, 2,560 extrema. All seven [platform formulas](../tests/test_platform.py) also matched generated 60 and 120 Hz files at original indices. |
| [Damper histograms](../tests/validate_dampers.py) | 128 windows, 512 distributions and 11,264 bins reconciled. Zero unsupported recordings in this sample. |
| [Disturbances](../tests/validate_disturbances.py) | 287 eligible laps, 41,608 trigger ticks, 4,709 ordinary candidates, 470 with vertical corroboration, 2,249 isolated ticks and 10 height flags. Checked 22,254 driver changes. |
| [Exports](../tests/validate_view_exports.py) | 64 exports, 704 arrays and 1,408 extrema matched at 15–25% distance and the nested time window. |

### Manual signal review

Reviewed nine original samples around each of four flags and a separate quiet 60-sample window. The two-hit LF event crossed −228.2 and −283.8 mm/s. The isolated RF peak reached 257.3 mm/s between 77.1 and 131.3. An LF event reached 511.9 mm/s with vertical acceleration reaching 30.2 m/s² one tick later. The suspect LR height ran 59.6 → 596.6 → 60.1 mm while shock travel stayed between 0.5 and 1.1 mm over those three ticks. The quiet window had no event and all four absolute speeds stayed at or below 32.0 mm/s.

These checks verify the signal descriptions. Establish actual curb contact with synchronized replay or independently recorded observations. Label positive and negative passes before seeing the detector output, group by session and report false alarms, missed contacts and unsupported windows separately.

### Import size and plot latency

The [paired benchmark](../tests/benchmark_candidate08.py) loads the v0.7 code at `47c684c` from a temporary Git archive. It runs the current tree and baseline in separate interpreters on the same Windows machine. Select the smallest, upper-middle and largest recordings by file size. Compare compact analysis JSON byte counts and verify identical serialized plot rows for Speed, Throttle and Brake on two eligible laps at 1,000 pixels. After four warm-ups, alternate request order across 20 pairs. The last column is the median of within-pair differences.

| IBT size | Analysis bytes each | v0.7 median | Candidate median | Paired change |
| --- | ---: | ---: | ---: | ---: |
| 30.0 MiB | 941,849 | 40.22 ms | 35.48 ms | −2.73 ms |
| 98.6 MiB | 3,124,677 | 38.48 ms | 35.00 ms | −3.70 ms |
| 476.1 MiB | 14,447,906 | 48.99 ms | 43.73 ms | −1.49 ms |

The analysis sizes and plot rows matched. Preliminary sequential runs varied in both directions. Treat these as local observations only. Timing includes calculation and JSON serialization. Network, browser paint, cold startup and full-session export remain unmeasured.

## Repeat the audit

Run the software checks from the project root on Windows with Edge and the browser test dependencies installed. The six additional commands require a local workspace with retained recordings. The benchmark also requires Git history containing the baseline.

```powershell
python tests/verify_release.py --browser
python tests/validate_channel_catalog.py data
python tests/validate_wheel_inspection.py data
python tests/validate_dampers.py data
python tests/validate_disturbances.py data
python tests/validate_view_exports.py data
python tests/benchmark_candidate08.py data
```

Keep recordings, saved views and JSON evidence private. Complete the [controlled runs and live checks](RELEASE_CANDIDATE_07.md#remaining-release-evidence) before tagging a workstation release. No live command was sent during this audit.
