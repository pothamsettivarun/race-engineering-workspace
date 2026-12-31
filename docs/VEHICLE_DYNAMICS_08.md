# Stint v0.8 · Vehicle dynamics

[Roadmap](ROADMAP.md) · [What Telemetry does today](OVERVIEW.md#section-9) · [v0.7 acceptance](RELEASE_CANDIDATE_07.md)

**Proposed scope.** Help an engineer answer one question from a completed recording. When the car reacted at a particular corner, what moved first, how did the driver respond and did it happen again? The first useful delivery is a synchronized view of all four damper velocities, ride heights and driver inputs. Every value must lead back to the original samples.

**M1–M6 are implemented.** [Inspect one original channel](GUIDE.md#inspect-a-recorded-channel), [compare four wheels](GUIDE.md#inspect-four-wheels), [review platform motion](GUIDE.md#review-platform-motion), [compare damper histograms](GUIDE.md#compare-damper-histograms) or [review a disturbance](GUIDE.md#review-a-disturbance). The workspace stays on `0.7.0-dev` during acceptance. [Save a view or export evidence](GUIDE.md#save-views-and-export-evidence). The [release candidate audit](RELEASE_CANDIDATE_08.md) records a hold pending simulator evidence. The offline tire models have separate validation requirements. No grip percentage, perfect lap prediction, damper force estimate or automatic setup adjustment is part of v0.8.

## Evidence behind the priorities

A local read-only inventory covered 16 retained IBTs and 2,220,116 samples. All were recorded at 60 Hz. Each contained 286–293 channel headers. All 16 exposed four corner shock deflections (m), shock velocities (m/s), ride heights (m), pitch, roll, vertical acceleration and the main driver inputs. Only two exposed the additional HF and HR shock channels. These counts describe the local sample, with no guarantee of coverage on other cars or simulator builds.

For the timing check, keep on-track samples outside pit road at 10 m/s or faster. Of 2,135,843 retained samples, 2,135,572 adjacent intervals had both endpoints selected and duration within 1 ms of the nominal tick. Compare change in shock deflection divided by elapsed time against native shock velocity at the start, end and mean of the two endpoints. Across 64 recording and wheel combinations, the median correlations were 0.879, 0.872 and 0.973. The endpoint mean led in all 64. Use it for an interval consistency check. Keep the native velocity at its original timestamp for plotting.

Applying the additional eligible-lap mask left 1,498,943 samples across the 287 eligible laps. At least one ride height was negative on 412 samples and above 300 mm on 67 samples. Several consecutive samples can describe one event. The 300 mm cutoff was an inventory probe only.

| Observation in an eligible lap | Acceptance fixture to build |
| --- | --- |
| Right-front height went from about 61 to 615 and back to 62 mm in three ticks. Shock deflection stayed close to 28 mm. | Preserve the isolated reading and flag the disagreement. A single extreme must not generate a confirmed impact. |
| Right-front height reached −30.77 mm during a multi-sample dip. | Preserve the sign, show neighboring values and distinguish surface-relative height from proof of floor contact. |
| Vertical acceleration reached 201.09 m/s² during rapid shock motion. | Keep the native peak visible when zoomed out. Show corroborating channels and allow review even if the sample is flagged. |

Recreate these patterns with synthetic fixtures. Private recording IDs, telemetry and crew records stay local.

## Delivery order and acceptance

| Priority | Milestone | Outcome and release check |
| --- | --- | --- |
| P0 · M1 | Channel catalog and sample quality | Search the selected file's channels by name and group. Show raw name, recorded unit, display unit, rate, type, count and availability on both laps. Unknown units stay raw. Missing, unsupported array and summary-only states have separate explanations. Read the requested range on demand. |
| P0 · M2 | Four-wheel inspection | Pin four damper velocities and four ride heights with brake, throttle and steering. Link the cursor, corner and track marker. Move between distance comparison and elapsed time around an event. Jumping to an extreme must select the same original index in either mode. |
| P0 · M3 | Derived platform channels | Add axle means, left/right differences, rear minus front height, four-corner mean and diagonal difference. Show equations, inputs and validity beside the channel. Verify symmetric heave, roll-like motion and one missing wheel against hand calculations. |
| P1 · M4 | Damper distributions | Display signed shaft velocity by wheel for the visible range, corner, lap or matched laps. Share bins across comparisons. Show included seconds, excluded time, overflow and coverage. All bins must reconcile to usable duration. Selecting a bin highlights the contributing intervals. |
| P1 · M5 | Impact and driver review | Group candidate disturbances by time and position. Inspect the approach, peak and recovery with wheel motion, acceleration, brake release, steering and throttle. Reopen corresponding passes with and without events. Verify isolated glitches, double hits, gaps and a timing-line crossing. |
| P1 · M6 | Saved views and evidence | Save the channel order, scales, filters, bins and event settings locally. Reopen on another recording with missing channels shown in place. Export the exact sample ranges, settings and comparison results. Test backup recovery and reopening past revisions. |
| P2 | Later extensions | Evaluate custom expressions, advanced spectral analysis, additional vehicle-specific sensors and video synchronization after the core checks. Keep independent evidence for each new measurement or claim. |

**Dependencies.** M1 precedes every query. M2 is the first usable milestone and provides the cursor and time selection for M3–M5. M4 and M5 both require the M3 validity rules. Build saved-view versioning alongside M2 and complete cross-file restoration and export in M6.

## Proposed engineering rules

### Samples, units and timing

- Reuse the header reader and typed range reads in [telemetry.py](../telemetry.py), recording verification in [recordings.py](../recordings.py) and the original-sample paths in [plot_stats.py](../plot_stats.py). Keep the saved import summary small. Resolve supported channels from a catalog shared by the server, browser and exports.
- Separate the 60 Hz samples in these files from the live collector's update rate. Map time to the recording clock and distance to the existing [lap comparison](../lap_comparison.py) alignment. A distance cursor can select different times in two laps. Record each side's timestamp and index independently. Distinguish a nearest measured point from an interpolated comparison value.
- Split calculations at session changes, nonpositive time steps, missing endpoints and recording gaps. Begin with a proposed 1.5 nominal tick limit for motion derivatives and test it against actual timestamp jitter. Do not apply the more permissive lap crossing tolerance to a damper derivative. Never differentiate across a discontinuity.
- Keep unfiltered values accessible. Compute statistics and events before [display reduction](../trace_samples.py). Preserve min/max acquisition order and gaps. Make any smoothing optional and report the filter, phase behavior, window and excluded edge samples.
- A unit label alone does not establish scaling. In this inventory the brake and throttle channels declared percent and stored values from zero to one. Use explicit channel-specific conversion rules. Require checked conventions before assigning bump and rebound labels to signed shaft velocity.

### Platform definitions

Let LF, RF, LR and RR represent simultaneous ride-height readings in mm. These quantities require all listed inputs at that instant. Preserve unavailable values when a required channel is absent.

| Display | Calculation |
| --- | --- |
| Front and rear means | F = (LF + RF) / 2, R = (LR + RR) / 2 |
| Platform mean | (F + R) / 2 |
| Fore-aft difference | R − F |
| Right minus left | RF − LF at the front, RR − LR at the rear |
| Diagonal difference | (LF + RR − RF − LR) / 2 |

Display native pitch and roll as separate channels. A height difference alone cannot establish a body angle or wheel load. Converting shaft travel to wheel travel needs validated geometry and motion ratios. A velocity distribution alone cannot establish damper force, energy dissipation or the correct clicker setting.

### Distributions and event evidence

Use elapsed time for the histogram. Assign each valid interval's duration to the bin containing its mean endpoint velocity. Represent intervals crossing a selected window edge only for the time inside the window. Include underflow and overflow explicitly. Keep a shared zero and bin boundaries when comparing laps. Document exact edge inclusion and verify that doubling the sample rate of a constant-speed segment leaves its time share unchanged.

Start with named presets and configurable bin widths. Leave the low/high-speed split unset until the user supplies a value or a car-specific reference exists. These choices draw on [Racecar Engineering's data acquisition discussion](https://www.racecar-engineering.com/tech-explained/tech-explained-data-acquisition/) and [Racelogic's histogram controls](https://support-centre.racelogic.co.uk/motorsport/software/ct3/ug/toolbar/reports/).

Label events as candidate disturbances. Define thresholds, rearm hysteresis, merge gaps and recovery windows in physical units. Record the triggering channels and samples. Require a second corroborating signal for stronger labels. Flag suspect isolated values separately. Sort by location and wheel before ranking by amplitude. Preserve event-free passes and the number of eligible passes at that location. A driver input after a disturbance is a timing observation only.

## M1 implementation

[Channel catalog](../channel_catalog.py) describes every verified header. The [browser](../web/channel-catalog.js) filters these locally. Selecting a numeric scalar reads the lap timing and distance axes and only the matching spans of that signal. Summary-only, unverified, missing, array, text, absent bounds, empty and invalid outcomes stay distinct. The API carries the source fingerprint and returns each lap's original extrema before display reduction. The catalog is scoped to two laps from one recording. It does not write to the run or cache signal values across openings.

Run `python tests/validate_channel_catalog.py data` for the optional local check. It reanalyzes the originals in memory, takes up to two eligible laps per file (first lap if none qualify) and checks 15–25% distance against direct reads of all twelve corner suspension signals. The development set covered 16 files with 286–293 headers, 384 channel windows and 768 extrema. All checked values and original indices matched. This covers a fixed sample window and does not certify other recordings or M2 interactions.

## M2 implementation

The [native reader](../wheel_inspection.py) uses M1's verified recording, selection rules and conversions. It reads the alignment axes for one lap and the 11 signals in matching spans. The [inspector](../web/wheel-inspection.js) keeps every native tick and both axes together for up to 50,000 samples per lap. Minima and maxima use the first finite occurrence in the visible window. Breaks cover nonpositive or over-1.5-tick intervals, missing positions, distance reversals and session changes. No smoothing, interpolation or automatic impact classification is applied.

The inspector holds up to four reads for the current opening, keyed by source fingerprint, run, lap and distance range. The channel definition and units are fixed. An older response cannot replace a newer selection. Group visibility and time span use a versioned browser preference. M6 adds named revisions and cross-file restoration.

The optional read-only check `python tests/validate_wheel_inspection.py data` compares the first two eligible laps in each retained file at full lap and 15–25% distance. On 16 local files, 64 windows yielded 704 matching signal arrays and 1,408 matching extreme indices after JSON transfer. The separate [Edge check](../tests/browser_wheels.py) uses generated data to check the cursor, both axes, a GPS marker, a missing reference wheel and desktop and phone layouts.

## M3 implementation

The [reader](../wheel_inspection.py) accepts an optional `include_platform` boolean. The inspector requests all seven derived channels plus native Pitch and Roll in its original window. Switching views reuses the same sample arrays. Calculations use finite, simultaneous heights in mm. Each definition declares its own dependencies. A missing or incompatible RR channel leaves both front measurements usable. No smoothing, interpolation or zero fill is applied. Opening the equation shows full input membership and the readings at the active tick. Native pitch and roll use a separate scale in degrees.

[Hand calculations](../tests/test_platform.py) cover symmetric, fore-aft, lateral and diagonal motion, negative readings, missing wheels, unit mismatches and nonfinite samples. The [local validator](../tests/validate_wheel_inspection.py) now checks 13 recorded and seven derived signals. Across 16 retained IBTs and 64 windows, the 832 native and 448 derived arrays matched independent calculations after JSON transfer, including all 896 derived extreme indices. The [browser check](../tests/browser_wheels.py) verifies switching axes and views, sample retention and a missing wheel on another recording.

## M4 implementation

The [inspector](../web/wheel-inspection.js) requests one adjacent sample at each distance edge with `include_edges`. Those extra readings stay outside the trace cursor and extrema. Windows still require an in-range sample. The [histogram](../web/damper.js) intersects each interval with both requested axes, assuming linear progress within the interval for clipping only. Assign the resulting seconds to the signed arithmetic mean of the two original velocity readings. Keep regular bins lower-inclusive and upper-exclusive, plus both tails. Divide by each wheel's usable seconds. No force, shock direction or setup recommendation is inferred.

Use the M2 break criteria. Count excluded positive seconds once, with discontinuities taking precedence over invalid speeds. Nonpositive clock steps have a separate count. Coverage is usable divided by usable plus excluded seconds. This describes recorded support inside the window. The system cannot account for time before the first sample or after the last.

[Node checks](../tests/damper.test.js) cover exact boundaries, different rates, bad clocks, discontinuities and fractional windows. Run `python tests/validate_dampers.py data` for the optional local comparison against independent NumPy binning. It reads the first two eligible laps per recording over the full lap and 15–25% distance, with and without an additional ±1.003 s event window. All 512 histograms across 16 files and 128 windows matched, including 11,264 bin durations and their included and excluded totals to within 10⁻⁸ s. No wheel was unsupported in this sample. [Edge checks](../tests/browser_wheels.py) exercise custom widths, keyboard bin selection, matching intervals, absent reference channels and both layouts.

## M5 implementation

The [detector](../disturbances.py) scans each wheel on each recorded lap when Impacts opens. A speed magnitude of at least 200 mm/s triggers review. Merge active samples until speed stays below 100 mm/s for 120 ms. Use the first threshold tick for onset and the first maximum absolute speed for the signed peak. Report the first quiet tick as recovery only if the hold finishes within one second of the peak. Stop at missing velocity, M2 discontinuities or lap boundaries. A disturbance straddling the timing line can produce two partial groups. No inferred recovery crosses that line.

One trigger tick stays labeled separately. A multi-tick group receives a second signal when absolute recorded vertical acceleration reaches 25 m/s² within 50 ms of the shaft peak. The recorded acceleration is shared across wheels. A height reading differing by at least 100 mm from both neighbors while those neighbors agree within 20 mm is a suspect spike. Display the three-tick shock travel range where available. All thresholds are exploratory.

The review records trigger distances, original sample numbers and changes in each driver control through the nearest tick to +250 ms, within 0.75 nominal tick. A missing control inside the interval suppresses that delta. The pass count uses eligible, non-excluded laps with continuous velocity coverage over the review band. Compare each wheel's actual trigger positions within ±0.25 percentage points, clipped to lap limits. Keep events ordered by distance then wheel. A reference may have a disturbance nearby outside the band.

[Generated cases](../tests/test_disturbances.py) cover isolated glitches, double hits, missing readings, timing-line boundaries, exclusions and quiet passes. The [browser check](../tests/browser_wheels.py) follows recovery and switches reference passes on desktop and phone. Run `python tests/validate_disturbances.py data` for the optional direct IBT comparison. On 16 retained recordings and 287 eligible laps, 41,608 threshold ticks produced 7,428 per-wheel groups. Of these, 2,249 had only one trigger tick and 470 multi-tick groups had nearby vertical evidence. Ten height spikes were flagged separately. All trigger memberships, peak indices and 22,254 available driver deltas matched the originals. This checks extraction. Manual labeling of physical events remains open.

## M6 implementation

The [workspace library](../wheel_views.py) writes a separate validated version 2 file for every save, under the server's write lock. Names are case-insensitive for revision numbering. Source identity uses the recording digest and lap ID. Revisions hold settings and sample references only. Existing version 1 browser preferences continue to supply channel groups and span. Opening a revision does not edit the original run.

Trace views preserve channel order, visibility, native filtering, optional fixed scales, cursor and event zero separately. Platform retains the calculation and angle and driver switches. Dampers retains speed width and selected bin. Impact review retains its M5 rule version and event identity. On different sources the same wheel and channel must match within the location band. Trace comparisons remap the original position to measured ticks on the current laps. A remap does not verify track equivalence.

The [exporter](../web/wheel-views.js) produces `stint-wheel-evidence-v1`. Each lap contains its original sample indices, inclusive uninterrupted spans, elapsed seconds, lap distance in percent, channel status and unrounded display values with conversions and first extrema. Platform adds formula inputs. Dampers adds bin edges, shares, counts of clock failures and contributing intervals with original endpoint velocities, times and clipping fractions. Those endpoints may lie just outside the selection. Impacts adds the selected event, rule values and eligible pass evidence. The summary compares cursor readings or corresponding bin shares. Gaps and out-of-window cursors produce null readings and differences. An unmatched saved disturbance keeps its wheel traces and leaves the event empty. The files contain no rendered chart pixels.

[Backup tests](../tests/test_wheel_views.py) preserve two revisions and isolate corrupt files. [Edge tests](../tests/browser_wheels.py) cover all four modes, older preferences, custom bins, reference changes, missing signals and exact restoration of a shifted cursor. The optional `python tests/validate_view_exports.py data` compares the JavaScript exporter against direct IBT samples at 15–25% distance and a nested ±1 s window. Across 16 files and 64 exports, all 704 checked arrays and 1,408 extrema agreed. This sample does not establish performance on an entire endurance recording.

## Release gates

- Reproduce raw values and conversions for supported scalars, including missing channels, invalid entries, mixed layouts and summary-only runs. No implicit zero fill.
- Verify all formulas and bin totals with synthetic signals at more than one sample rate. Repeat on the local recordings and log unsupported cases separately.
- Check that peak locations, timestamps and original indices agree at wide zoom, native zoom and export. Validate event labels against manually reviewed positives and negatives before claiming curb recognition.
- Test desktop and narrow layouts, keyboard selection, stale requests, saved-view migration and workspace restoration. Compare import size and plot latency against v0.7 on the same files and hardware.
- Repeat the core and browser checks and record the outstanding [v0.7 live evidence](RELEASE_CANDIDATE_07.md) independently. A simulation research milestone cannot clear a workstation acceptance check.
