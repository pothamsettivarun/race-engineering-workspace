# Stint release roadmap

[Project home](../README.md) · [Application overview](OVERVIEW.md) · [Operating guide](GUIDE.md) · [Longer-term backlog](../FUTURE.md)

## v0.6 · Reliability and data correctness

The release goal is to make a race call or setup conclusion traceable to its evidence. Each milestone on `main` updates this page and the affected sections of the [full overview](OVERVIEW.md). Simulator acceptance is tracked separately from the software checks.

| Priority | Milestone | Status | Exit criteria |
| --- | --- | --- | --- |
| 1 | [Live race decisions](OVERVIEW.md#section-4) | Implemented, simulator checks pending | Fixed stop targets, reviewed missed stops, bounded fuel windows, field timing, driver identity, replay isolation, usable history and validated pit drafts |
| 2 | [Recording integrity](OVERVIEW.md#section-8) | Implemented | Verify near-zero timing-line crossings, version analyses, preserve historical decisions and recover transient telemetry events |
| 3 | [Spectator fuel](OVERVIEW.md#section-7) | Implemented, simulator checks pending | Separate manual and HUD sources, detect suspect captures, reset after changes of car or stint, verify freshness |
| 4 | [Engineering evidence](OVERVIEW.md#section-15) | Implemented | Compare compatible evidence, bound AI context and tool scope, protect edits and avoid stale results |
| 5 | [Release checks](#upgrade-and-recovery-checks) | Offline checks passed, simulator acceptance pending | Repeat software checks, validate saved examples, document upgrade and recovery, record the outstanding simulator tests |

### Repeat the software checks

Run these commands from the project root with Python 3.11 or newer and Node.js. Use a virtual environment as described in [Get started](../README.md#get-started). The [check runner](../tests/verify_release.py) uses the current Python interpreter, identifies each step and stops on the first failure.

```sh
python -m pip install -r requirements.txt
python tests/verify_release.py
```

The core run checks Python, the published Indianapolis data, Spotter logic and the syntax of every browser script. Add `--endurance` for both accelerated eight-hour workloads. Add `--browser` on Windows for sixteen Edge checks. These need Microsoft Edge, Windows OCR, Playwright, cryptography and an available loopback port 8443.

```powershell
python -m pip install playwright cryptography
python tests/verify_release.py --browser --endurance
```

The combined run uses generated inputs, temporary workspaces and local connections. Screenshots go in `test-results/`. It requires no saved telemetry, signed-in AI provider, screen sharing or simulator. Private recording checks and simulator acceptance stay separate. The following sections give the individual commands for diagnosing a failed step.

### Live decision checks

These checks use local temporary data and synthetic inputs. The browser checks require Playwright and Edge. The remote browser test also needs cryptography and a free loopback port 8443.

```sh
python -m unittest discover -s tests -v
python examples/indy-8-hour/summarize.py
python tests/browser_live.py
python tests/browser_fuel.py
python tests/browser_decisions.py
python tests/browser_remote.py
python tests/validate_live_endurance.py
python tests/validate_remote_endurance.py
```

- The [race decision tests](../tests/test_race_decisions.py) exercise closure of the fuel window, interrupted stops, service readback, driver linkage, delayed timing and a plan revised between submission and dispatch.
- The [browser test](../tests/browser_decisions.py) checks a stale draft, an explicit manual change, stop review and 2,003 field laps. It verifies a damaged journal warning on desktop and phone, then opens an unreadable checkpoint and switches back. It issues no simulator command.
- The [player timing tests](../tests/test_player_timing.py) cover delayed, repeated, conflicting and unavailable simulator times. An interrupted confirmation stays out of fuel totals, including after a hard restart.
- The [restart tests](../tests/test_live_recovery.py) cover partial writes, damaged neighboring records, mismatched identities, invalid plans and filtered journal pages. A recoverable restart keeps its saved decisions and records a gap. An unusable plan cannot take over a fresh session.
- The [stream test](../tests/test_live_stream.py) reconstructs the original state, including dropped updates, a reorder, a session change and replay. With 64 cars and 20 stored laps each, 30 synthetic frames measured about 5.15 MB in full versus 0.59 MB in compact mode. These are serialized event bytes before network overhead.

### Recording checks

The [recording tests](../tests/test_recording_quality.py) build temporary IBTs with delayed timing, repeated timestamps, single-sample timing-line undershoots and overshoots, discontinuities, flag changes and a one-tick suspension event. They also verify that a preview leaves the original file unchanged and that manual exclusions follow exact sample spans. The [browser check](../tests/browser_recordings.py) opens an older import, reviews a copy, follows a transient event in both worksheets and returns to the previous analysis.

```sh
python tests/browser_recordings.py
python tests/browser_lap_comparison.py
python tests/browser_evidence.py
```

An offline cross-check on 18 local recordings reopened all 293 eligible laps against their original timestamps, including three confirmed timing-line corrections. All 3,516 tested channel ranges preserved their extrema in the saved previews. All 879 tested chart ranges at 320 pixels retained both extrema. These recordings are private and are separate from the public synthetic fixtures.

For an optional private check, play a completed player IBT through the 20 Hz collector. The [playback script](../tests/validate_recorded_live.py) reads the input, stores its journal in a temporary folder and verifies the file checksum afterward. It never starts the SDK. Use `--retained` in place of `--files` to read all files in `data/recordings/`. The recording must contain player fuel, track status, incident, lap and timing channels at a whole multiple of 20 Hz.

```sh
python tests/validate_recorded_live.py --files "path/to/recording.ibt"
```

### Spectator fuel checks

[Collector and OCR tests](../tests/test_spotter.py) cover replay, pit visits, camera changes between updates, fuel units and column selection. [Source and projection tests](../tests/spotter.test.js) exercise delayed recognition, stale clocks, duplicate readings and invalid targets. The [Windows browser check](../tests/browser_spotter.py) feeds a generated video stream to Edge and passes its selected crop through the local Windows OCR engine. It does not share the desktop or require a driver.

```sh
node --test tests/spotter.test.js
python tests/browser_spotter.py
```

### Engineering evidence checks

[Review tests](../tests/test_engineering_review.py) cover recording identity, incompatible comparisons, changed exclusions, saved decisions, conflicting map edits and scoped native samples. The context test builds a pair of 115-lap runs with long multilingual notes and paged setup fields. It verifies that the measured prompt stays within its UTF-8 budget and the manifest counts only delivered pages.

[Two-window browser checks](../tests/browser_review.py) delay the earlier comparison and a pending save, switch sessions, change the baseline during a decision, and confirm the next question survives a late response. The browser tests use isolated data and offline responses. They exercise the investigation workflow without sending a question to a provider.

```sh
python tests/browser_smoke.py
python tests/browser_review.py
python tests/browser_response_formatting.py
python tests/browser_evidence.py
python tests/browser_lap_comparison.py
```

### Upgrade and recovery checks

Follow the [upgrade guide](UPGRADE.md) to back up an existing installation. The [session tests](../tests/test_recovery.py) restore exact saved run bytes and check linked decisions, a lost index, missing telemetry, simultaneous requests and interrupted writes. The [backup tests](../tests/test_workspace_backup.py) include a complete move to a new installation and verify that corrupt or changing files never become a published restore.

```sh
python -m unittest discover -s tests -p "test_recovery.py" -v
python -m unittest discover -s tests -p "test_workspace_backup.py" -v
python tests/browser_recovery.py
```

The [browser test](../tests/browser_recovery.py) starts without an active recording, checks desktop and phone layouts, restores a session, reopens the app and restores the session again. It uses a temporary data folder.

### Offline acceptance record

The following checks were run during the v0.6 development milestones. Private recordings and workspaces stay local.

| Check | Evidence |
| --- | --- |
| Installation and recovery | Clean Windows environments on Python 3.11 and 3.14 started with an empty library. A backup rehearsal restored an active run, a removed run and their recordings in a separate workspace. Both originals reopened. |
| Browser and endurance | Twelve generated Edge workflows, three browser checks with local recordings and two accelerated eight-hour workloads. Each endurance workload processed 576,001 frames and 480 laps. The remote workload maintained eight streams. |
| Native timing | All 287 eligible laps across 16 retained recordings reopened in lap comparison and reached their recorded finish time. Four additional eligible laps had single-sample finish overshoots corroborated by simulator timing. |
| Player-only playback | From 2,220,116 raw samples, 740,043 frames entered the collector. All 272 laps accepted by both paths agreed with the corresponding sampled crossings. The largest differences from native timing and burn were 0.03333 s and 0.00164 L. |

**Why the counts differ.** Fourteen recorded laps had no positive fuel use. One had no confirming simulator result. Live excluded these from the fuel estimate. Four laps accepted by Live had a one-sample track-surface flag between collector updates. Review the original recording for short events. The playback checks player channels only. It cannot validate opposition timing, pit commands, actual screen capture or black-box settings.

## Simulator acceptance

Use an isolated test session with a driver and a second engineer. Compare observations with the actual black box and saved telemetry. The [previous Practice test](../REMOTE_ACCEPTANCE.md) predates these changes.

Record the build, car, circuit, session time, expected result and observed result for each check. Keep the supporting journal, recording or screenshot locally.

### Practice and pit service

- [ ] Drive through at least three normal laps and one invalid lap. Compare timing and last-lap burn against the logged crossings. Watch for delayed confirmation and check that each crossing counts just once.
- [ ] Commit a stop and change consumption. Verify a fixed lap, warning and draft invalidation. Stay out on purpose with sufficient fuel. Resolve the missed stop and check the journal.
- [ ] Verify a fuel-only stop, a drive-through and an actual tire change. Compare service and selection readback separately. Check behavior after a driver swap.
- [ ] Change one service in a controlled session. Confirm unrelated amounts and flags stay unchanged. Verify dispatch is blocked during service, inside the stall, in replay and after revocation.

### Race finish and fuel

- [ ] Observe a timed finish and checkered flag. Check the line estimate, fuel contingency, actual leader timing and stopped countdown.
- [ ] Verify Race Auto Fuel activation and its margin directly in the black box. The SDK cannot confirm that margin.

### Spectator session

- [ ] Compare Spotter captures against the current fuel and advancing race clock in the intended display mode. Check liters and US gallons. Include a frozen capture, camera switch, pit visit, refill, driver change and Manual override during recognition. Verify that each invalid reading clears the projection.

## Setup development and simulation evidence

**v0.7 remains in development.** The [release candidate audit](RELEASE_CANDIDATE_07.md) records the offline results, fixes and outstanding simulator evidence.

Setup development is available alongside v0.6 acceptance. [Matched laps](OVERVIEW.md#matched-laps) and the [offline inventory](GUIDE.md#reproduce-comparisons-from-original-recordings) link setup snapshots, build, source checksums, sample ranges, lap eligibility and pairing decisions. Name-based grouping of candidate adjustments, fuel and readouts is provisional. An identical setup filename does not guarantee identical settings. All inventoried sessions count as development evidence.

A local rehearsal reproduced the same 230 automatically eligible laps from eight recordings, with identical reports for all 28 comparisons after restoring the originals to a separate directory. Two recordings shared one known event. Five had no usable session identifier. The dataset remains private.

Setup history now compares dated snapshots and flags reused labels. The optional pair inspector checks wheel distances, compound, cockpit settings and traffic on the original samples. Independent screening keeps the original assignments intact. The local inventory also records pit exits and per-wheel odometer resets.

The [garage sheet viewer](GUIDE.md#import-garage-sheets) imports iRacing HTML exports, compares revisions and checks values against the open recording.

[Matched corner analysis and experiment export](GUIDE.md#compare-matched-corners-and-export-an-experiment) connect setup changes to segment timing, speed and pedal use on the same pairs. In two local Indy comparisons, 21 of 21 segment partitions reconciled to stored lap changes within 0.1 ms. This checks the calculation, not the accuracy of a setup prediction.

[Recording detection](GUIDE.md#watch-for-new-recordings) now flags newly ready local logs while the workspace is open. The [browser check](../tests/browser_detection.py) covers a recording arriving during Live, intentional import, dismissal and narrow displays.

[Cross-event repeatability](GUIDE.md#check-repeatability-across-events) now measures repeated setup comparisons and same-setting drift. All 28 original Indy comparisons were reproduced. No exact candidate signature recurred across two known events, so independent confirmation remains open.

[Daytona Road Course](GUIDE.md#daytona-road-course) passed 420 steering and GPS anchor checks on 35 eligible laps from five recordings across three cars. Four comparisons reconciled. The new progress check rejected four laps that skipped the infield. The eight-recording Indy inventory retained all 230 eligible laps and all 28 comparison results. The [restore test](../tests/test_workspace_backup.py) now reproduces cross-event pairs and checks that restoring a removed run only changes the destination library.

[Per-wheel tire readings](GUIDE.md#compare-tire-condition) now cover pressure, surface temperature and recent running history in the matched inspector and experiment export. The Indy inventory had full four-wheel pressure and surface data on 230 eligible laps and uninterrupted prior history on 206. All 28 existing comparison results were unchanged.

- [x] Show completed stall visits before each pair, wheel-specific distance resets and corroborating pressure and tread changes in the app and reports.

[Tire requests and pit exit temperatures](GUIDE.md#compare-tire-condition) now accompany earlier stops. All 16 wheel selections across four complete Indy stops agreed with the observed change or no-reset evidence. Each wheel had valid exit, 30-second and 60-second temperatures. All 28 setup comparisons were unchanged. Agreement with a request does not prove a replacement.

The [tread profile](GUIDE.md#compare-tire-condition) adds three surface positions, signed edge and center differences and time-averaged spread. All four wheels had complete readings on 230 eligible Indy laps. All 28 comparison results stayed unchanged.

The [wheel history inspector](GUIDE.md#compare-tire-condition) now traces distance, time outside pit road and prior peak tread temperature independently at each wheel. Across 920 Indy wheel histories, 140 began with likely service, 44 with an uncorroborated reset and 736 at recording start. All 28 comparisons reproduced. History is limited to the observable portion of the current recording.

The optional [tire change check](GUIDE.md#compare-tire-condition) now compares the current wheel groups and change order alongside compound and wheel distance. The Indy replay preserved all 79 matched pairs across 28 comparisons. Distance and compound agreed for 59 pairs. None had matching observed installations on both sides. The eight recordings held the tire-use counts at one even through likely changes. The [thermal history comparison](GUIDE.md#compare-tire-condition) adds earlier mean and peak surface temperatures, peak age, the largest observed fall and subsequent rise. Independent checks reproduced all 920 Indy wheel histories. Of these, 851 had a reading after the low. Several lap starts may share one event. The [sustained surface detector](GUIDE.md#compare-tire-condition) now compares 5 and 15 second holds at a 10 °C separation. Across the same Indy histories, counting each wheel’s events once through its last eligible lap yielded 2,051 shorter drops and one longer drop. Treat both rules as exploratory. [Track position](GUIDE.md#compare-tire-condition) now links the latest event to its recorded windows and counts all confirmations by lap-distance band. The Indy replay located 2,048 of 2,051 short drops. The 40–50% band contained 854 confirmations. A hold delays detection, so this is a sample location distribution. [Exposure-normalized rates](GUIDE.md#compare-tire-condition) now compare drops and reheats per observed minute. The 40–50% band led the five-second drop rate in all eight development recordings, with 854 confirmations in 103.29 observed wheel-minutes overall. The mechanism is unresolved. [Onset and recovery](GUIDE.md#compare-tire-condition) now separate estimated departures from the hold and confirmation samples. Of 854 shorter drops confirmed at 40–50%, all departed earlier using 1, 2 and 3 °C margins. At 2 °C the median lead was about 8.4 s for this group. [Inputs vs previous lap](GUIDE.md#compare-inputs-around-a-thermal-event) paired 1,963 of 2,051 five-second drops and 1,907 of 1,956 reheats. The median within-history rank correlation between approach speed difference and subsequent surface change difference was +0.62 for reheats across 36 wheel histories. Brake and throttle also varied. These histories share laps. [Corner comparisons](GUIDE.md#compare-thermal-inputs-by-corner) retained 1,946 cooling pairs and 1,907 reheat pairs within matching corners. Median speed correlations for reheating were positive in all eight recordings at T1 and T7 and in seven at T12. Five recordings lack confirmed session grouping. [Timing sensitivity and non-event comparisons](GUIDE.md#test-thermal-windows) now cover 3,817 previous-lap and 543 non-event matches across three widths. The median T11 steering coefficient during cooling varied from −0.04 at one second to −0.81 at three. T1 had only one wheel history with enough non-event matches for speed correlations.

[Initial tire state](GUIDE.md#match-initial-tire-state) retained 214 Indy comparisons, 97 cooling and 117 reheating. The nearest non-event analysis still has 543. Of 3,977 mapped events, 3,042 lacked an eligible pass, 651 exceeded the state limits and 70 lacked history. [Session validation](GUIDE.md#validate-thermal-sessions) found only four comparable groups across two confirmed sessions. Five files lacked session IDs. The earlier session's contrasts gave 2.08 °C mean absolute error against 1.27 °C for zero difference. This retrospective test gives no support for predictive use.

[Service history and reuse](GUIDE.md#document-tire-service-and-reuse) now accept a recording-specific crew log. Four complete Indy stops contained four likely wheel changes and twelve wheel observations without a reset. No prior use was documented. [Setup and service screening](GUIDE.md#check-setup-and-service-comparability) found differences in all 28 recording pairs, including three pairs with the same setup label. The earlier four cross-session comparisons have no exact setup overlap.

[Controlled setup tests](GUIDE.md#plan-a-controlled-setup-test) now export same-setup and one-change crossover plans. The scorer requires two fresh sessions in the frozen order, screens matched laps and reports tire documentation separately. The [experiment library](GUIDE.md#use-the-experiment-library) now stores frozen plans, scores four original recordings inside Stint and preserves results across service-record revisions. The [same-setup drift check](GUIDE.md#check-against-same-setup-drift) links two pinned results across four sessions. A generated IBT example detected a reversal (−0.300 and +0.100 s) against 0.040 s maximum absolute A/A drift. [Pre-session checks](GUIDE.md#run-pre-session-checks) now test a historical original, flag acquisition gaps and export a run sheet. Generated IBTs exercised missing channels, unknown session IDs, changed files and incomplete tire records. [Post-run checks](GUIDE.md#verify-runs-and-resume-an-experiment) verify one to four imported originals, count matched pairs for completed sessions and resume saved progress without revealing pace. No prospective Indy test is complete. Next, collect two A/A sessions and two crossover sessions with documented tires. Target one more matched pair per session than the frozen minimum so the removal check is available. Review drift, reversal and pair sensitivity before interpreting pace. Score the frozen thermal reference separately. Record dependencies and reserve fresh sessions before fitting any physics model. These tasks leave the seven live acceptance checks above unchanged.

The [end-to-end rehearsal](../tests/test_experiment_rehearsal.py) uses ten generated IBTs. Two establish the plans, four measure same-setup drift and four test the crossover. It restores a backup at three crossover runs and another after scoring. The restored result kept the same ID and flagged a reversal despite a mean advantage of 0.100 s against 0.040 s maximum same-setup drift. Editing a tire sheet blocked the saved check until reverification. Both result revisions remained available.

Run `python -B -m unittest discover -s tests -p test_experiment_rehearsal.py` for this rehearsal alone. The [browser check](../tests/browser_experiments.py) also exercises reimport under a different workspace ID and rejection of changed evidence on desktop and phone. The remote endurance test checks for reader errors through shutdown.

The physics work proceeds separately, starting with one car and circuit across multiple setups. The [offline circuit reference](GUIDE.md#build-an-offline-circuit-reference) now projects native GPS samples and tests timing-line closure, grid sensitivity and signed offsets. A local Indy rehearsal recovered all 230 eligible laps and checked the 1, 2 and 5 m grids. Synthetic checks cover a circle, straight, timing-line shifts and restrictions between boundary nodes.

A [straight-line development replay](GUIDE.md#replay-straight-line-maneuvers) now fits one recording and scores separate files with recorded controls. It reports endpoint drift, braking distance, resistance sensitivity and unsupported windows. Initial development runs show a systematic braking-distance error and insufficient coast-down coverage. Unknown event identities prevent claims of independent validation.

Optional grade replay now compares a separate driven path against flat ground, both with fixed coefficients and with a new training fit. Two different path recordings reproduced the same mixed result on 137 common development windows. Power predictions improved on one setup and worsened on the other by median absolute final speed error. Both braking sets still reached a 10 m/s reduction about 1.1 m early. Flat ground remains the default.

The [brake-response experiment](GUIDE.md#test-brake-response) compares gain, delay and first-order response against the original model. On 51 previously used braking windows, a first-order fit reduced median absolute distance error at a 10 m/s speed drop by over half in both recordings. Median absolute final speed error increased in both. The baseline remains unchanged.

The [speed-dependent braking study](GUIDE.md#test-speed-dependent-braking) compares full-window gain, a fixed ceiling and a speed-dependent ceiling. Against the fixed ceiling, speed dependence improved 30 of 51 trace errors, worsened 15 and tied 6. Both recordings had higher median trace and final speed errors. A second grade reference reproduced the result. Speed dependence remains experimental.

The [brake channel study](GUIDE.md#diagnose-brake-channel-timing) found a one-sample pressure alignment on the development Corvette data. Using that delay improved 38 of 51 speed traces against a full-window pedal gain with no delay. A second grade reference reproduced the count. Recorded ABS information improved many traces further, but a forward model must generate intervention from its own state. The two braking locations had almost no within-zone variation in raw throttle overlap.

The rolling-speed check found only two half-second or longer straight coasts in three development recordings. Both came from one setup in fifth gear. Only one lasted a second. Powered windows cannot replace coast-down measurements.

The [two-axle experiment](GUIDE.md#test-predicted-wheel-speeds) uses only predicted wheel states for brake modulation. It prevented simulated lockup on 51 development windows but lost every speed-trace comparison to the aligned pedal control. Illustrative downforce improved speed prediction, yet the pedal control still won 48 of 51. The wheel model remains offline and uncalibrated.

The [brake distribution study](GUIDE.md#test-brake-force-distribution) found nearly proportional front and rear pressures in 2,110 training samples. Across the same 51 development windows, two more front-heavy scenarios with assumed downforce improved predicted car speed while missing all 1,822 recorded ABS samples. No new split was adopted. Static loads and friction demand matched three worked points from Gillespie’s braking example within the printed rounding.

The [rolling study](GUIDE.md#check-wheel-speed-references) screened all eight Indy recordings. After splitting at residual brake pressure, seven coasts qualified and only two lasted a second. The training file had no qualifying coasts. Five powered gear and speed bands covered 1,040 of 1,075 evaluation lap bands. Both rear wheels improved against a constant per-wheel offset in all seven comparison recordings, with mixed results at the front. This tests repeatability under power. Event independence remains unknown.

The [tire bench study](TIRE_RESEARCH.md) now evaluates seven steady-state force predictions using a separately obtained KIT road-tire archive. Two sets of pure sweeps predict the same eight combined tests. The model ranking changes with load. No road-tire values enter the iRacing solver. The [first contact-patch brush model](TIRE_RESEARCH.md#contact-patch-brush-model) separates sticking and sliding forces and reports the aligning moment per unit length. It improved on independent forces in seven of eight sweeps with each repeat. Its ranking against smooth weighting changed across repeats. [Brush V2](TIRE_RESEARCH.md#brush-v2) now isolates sliding direction and post-peak force decay. Direction contributed most of the improvement over V1 on the same development sweeps. [Brush V3](TIRE_RESEARCH.md#brush-v3-and-cross-load-validation) now withholds entire loads. Stiffness-only transfer led both 4 kN combined-slip comparisons. Full transfer favored pure tests there and was inconsistent at low load. [Brush V4](TIRE_RESEARCH.md#brush-v4-and-relaxation-length) adds distance-based effective slip and step, reversal and release checks. [Brush V5](TRANSIENT_TIRE_RESEARCH.md) now handles changing wheel loads and independent pure-axis length fitting. Recovery is verified on synthetic forces. [Brush V6](TRANSIENT_TIRE_RESEARCH.md#brush-v6-and-nonlinear-relaxation) couples carcass deflection to contact slip and checks step convergence against a finer integration. [Brush V7](TRANSIENT_TIRE_RESEARCH.md#brush-v7-parameter-identification) fits four parameters and tests local sensitivity. Synthetic recovery required both axes in the demo and was vulnerable to timing offset. [Brush V8](TRANSIENT_TIRE_RESEARCH.md#brush-v8-timing-and-uncertainty) profiles a common force clock offset and conditional parameter uncertainty. Four tested delays fit nearly equally well on the matched synthetic case. [Brush V9](TRANSIENT_TIRE_RESEARCH.md#brush-v9-sensor-response) compares separate force delays, causal filters and clock drift. The injected model won both synthetic training comparisons. Only matched curves reduced reversal error to 3.15 N. [Brush V10](TRANSIENT_TIRE_RESEARCH.md#brush-v10-sensor-calibration-and-mismatch) fits clocks and filters on separate bench signals. The matched synthetic reversal gave 3.61 N vector RMSE. The second curve repeat failed both axis limits. [Brush V11](TRANSIENT_TIRE_RESEARCH.md#brush-v11-calibration-uncertainty) now propagates marker and step uncertainty through tire refits and predicted forces. The second curve bank's mismatch remained much larger than the modeled uncertainty. [Brush V12](TRANSIENT_TIRE_RESEARCH.md#brush-v12-shared-clocks-and-coverage) tested 192 synthetic fits. Accounting for the shared clock raised nominal 95% force coverage to 90.2% longitudinally and 94.4% laterally in 93 accepted stress trials. Three stalled. [Brush V13](TRANSIENT_TIRE_RESEARCH.md#brush-v13-convergence-and-nonlinear-uncertainty) reproduced the stalls and compared signed error bands on fresh noise draws. All six diagnostic retries reached stationarity with both refinements. The [first thermal network](TIRE_HEAT.md) balances energy across nine nodes per wheel. [V14](TRANSIENT_TIRE_RESEARCH.md#brush-v14-maneuver-transfer-and-discrepancy) checked three held-out commands with both curve repeats. [T2](TIRE_HEAT.md#t2-cooling-identification) recovered cooling scales on synthetic tests. [V15](TRANSIENT_TIRE_RESEARCH.md#brush-v15-longitudinal-discrepancy) traced most of the corner-exit gap to one 4 kN traction fit. [T3](TIRE_HEAT.md#t3-hidden-initial-temperatures) forecasts separate cooling samples while exposing weak gas observability. [V16](TRANSIENT_TIRE_RESEARCH.md#brush-v16-low-slip-sensitivity) tested six stiffness hypotheses across the pure repeats. [T4](TIRE_HEAT.md#t4-pressure-and-thermal-capacity) shows how early pressure, bias and assumed capacity affect gas estimates. [V17](TRANSIENT_TIRE_RESEARCH.md#brush-v17-combined-slip-transfer) found different stiffness preferences across loads and slip bands. [T5](TIRE_HEAT.md#t5-physical-parameter-uncertainty) separates within-scenario uncertainty from between-scenario disagreement. [V18](TRANSIENT_TIRE_RESEARCH.md#brush-v18-magnitude-and-direction) isolated excess force during predicted full sliding. [T6](TIRE_HEAT.md#t6-dependency-stress-and-calibration) found that calibrated bands lost coverage when correlations changed. [V19](TRANSIENT_TIRE_RESEARCH.md#brush-v19-sliding-force-laws) reduced 5° partial-slip error with a different sliding direction but increased full-sliding braking error. [T7](TIRE_HEAT.md#t7-independent-shifts-and-robust-bands) tests the width required to retain coverage under independent correlation shifts. [V20](TRANSIENT_TIRE_RESEARCH.md#brush-v20-continuous-sliding-direction) keeps full-sliding braking unchanged and exposes regressions at small slip angles. [T8](TIRE_HEAT.md#t8-structural-mismatch) tests omitted brake-side heat and an unobserved change in cooling. [V21](TRANSIENT_TIRE_RESEARCH.md#brush-v21-braking-sensitivity) found braking reversals in five of eight comparisons. [T9](TIRE_HEAT.md#t9-brake-heat-observability) separates pressure prediction from recovery of stored brake heat. [V22](TRANSIENT_TIRE_RESEARCH.md#brush-v22-low-angle-direction) reduced the worst low-angle penalty but left a small mean regression. [T10](TIRE_HEAT.md#t10-heat-path-uncertainty) improved synthetic pressure forecasts while exposing weak coupling identification. [V23](TRANSIENT_TIRE_RESEARCH.md#brush-v23-lateral-stiffness-and-peak) separated stiffness and peak sensitivity and proposed two intermediate commands. [T11](TIRE_HEAT.md#t11-multi-run-identification) tested shared and changed coupling across cooling runs. [V24](TRANSIENT_TIRE_RESEARCH.md#brush-v24-command-robustness) ranked pairs with force noise and common offsets. [T12](TIRE_HEAT.md#t12-adaptive-conductance) tested adaptive reuse of heat transfer. [V25](TRANSIENT_TIRE_RESEARCH.md#brush-v25-nonlinear-recovery) separated nonlinear recovery from held-command prediction. [T13](TIRE_HEAT.md#t13-gradual-changes-and-sensor-drift) exposed confusion between sensor drift and gradual changes. [V26 and T14](GUIDE.md#check-brush-v26-and-thermal-t14) tested a third command across loads and a separate rim calibration. [V27 and T15](GUIDE.md#check-brush-v27-and-thermal-t15) tested trajectory mismatch and reference expiry. The first [C1 wheel replay](SIMULATION_REVIEW.md#c1-single-wheel-work) checks signed work. Next separate direction from lag, challenge shared reference bias and verify elastic storage. Obtain independently synchronized wheel speed, angle and force traces at intermediate angles and loads for a matched specimen. Freeze the fits for separate maneuvers and check sensitivity to load, speed and slip. Additional intermediate loads, sliding-tail checks and competition-tire data remain open.

For the iRacing track, collect overlapping coast speeds in adjacent gears with clear brake lines, then evaluate a frozen rolling reference on a separate event. Collect controlled changes in brake bias at comparable speeds with verified settings. Separate axle torque calibration from total braking response and constrain speed-dependent vertical load before fitting the controller. Collect repeated braking with and without overlap at the same location. Freeze the model before fresh-event scoring. Check independent geometry, legal edge coverage and corner alignment. Gather controlled coast-downs and braking data, test gear coverage and validate against fresh sessions before advancing to transient vehicle and tire-state estimates. Publish errors, uncertainty and unsupported conditions by channel. **Tire Use** will distinguish physical saturation from time consequences. **Perfect Lap** will compare session-specific and standardized scenarios with conservative and exploratory boundaries, using fixed cockpit settings before optional adjustment optimization. Both require independent validation. Automatic garage optimization remains a research idea.

## v0.8 · Vehicle dynamics

The [v0.8 plan](VEHICLE_DYNAMICS_08.md) starts with original-sample channel access and four-wheel inspection. A local inventory across 16 IBTs found all four shock velocities, deflections and ride heights in every file. The proposed sequence then adds derived platform channels, time-weighted damper distributions, disturbance review with driver inputs and saved views. **M1 implemented.** The [channel catalog](GUIDE.md#inspect-a-recorded-channel) reads verified headers and previews one channel for two laps with sample quality and original indices. **M2 implemented.** [Four wheels](GUIDE.md#inspect-four-wheels) synchronizes 11 original signals with a corner, track marker and sample cursor across distance and event time. **M3 implemented.** [Platform](GUIDE.md#review-platform-motion) shows seven height calculations, original inputs, sign conventions and recorded angles. **M4 implemented.** [Dampers](GUIDE.md#compare-damper-histograms) compares time-weighted velocity bins and traces their intervals back to the selected laps. **M5 implemented.** [Impacts](GUIDE.md#review-a-disturbance) links wheel disturbances to acceleration, driver inputs and other eligible passes. **M6 implemented.** [Named revisions and JSON evidence](GUIDE.md#save-views-and-export-evidence) support older layouts, backup recovery and comparisons across recordings. **Release held.** The [v0.8 audit](RELEASE_CANDIDATE_08.md) covers numeric replay, event review, saved-view fixes and paired plot timing. Independent contact labels and the prior simulator checks remain open.

## Later releases

| Version | Focus | Intended outcome |
| --- | --- | --- |
| 0.7 | Setup development | Detect recordings, import setup sheets, track revisions and in-car changes, match laps, estimate repeatability and export an experiment report. Validate a Daytona profile against evidence. |
| 0.8 | [Vehicle dynamics](VEHICLE_DYNAMICS_08.md) | Explore native and calculated channels, platform and damper motion, curb events and driver inputs in configurable views. |
| 0.9 | Endurance engineering | Hand over race state, estimate fuel-saving and traffic effects, measure pit loss and communicate strategy uncertainty. |
| 1.0 | Complete workstation | Validate AI experiment planning, replay synchronization, knowledge ingestion, reporting, updates and recovery. |

Future rows describe intended work. The [current limitations](OVERVIEW.md#section-23) identify what is available today.
