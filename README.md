# Stint

**A race engineering workstation for iRacing.** Follow a multiclass race, call fuel stops with a teammate and compare driving lines after the session. Stint runs locally and opens in your browser.

[Get started](#get-started) · [Try the Indy data](#try-the-indy-data) · [Driver guide](docs/GUIDE.md) · [Full overview · 25 sections](docs/OVERVIEW.md) · [Roadmap](docs/ROADMAP.md)

<p align="center">
  <a href="docs/media/indy-gps-map.png"><img src="docs/media/indy-gps-map.png" width="400" alt="GPS map of Indianapolis Road Course with 14 numbered turns and Turn 11 highlighted"></a>
  <a href="docs/media/indy-turn-11.png"><img src="docs/media/indy-turn-11.png" width="378" alt="Two recorded driving lines through Turn 11 with a five-meter scale, blue for v5 and white for the baseline"></a>
</p>

**Indianapolis · Turn 11**<br>
The blue line is lap 28 on setup v5. The white line is baseline lap 10. At 68% lap distance, the Corvette’s recorded positions are **2.73 m apart**. The blue lap was **0.110 s quicker** through this corner.

<sub>GPS from the two iRacing recordings. [USGS and USDA aerial imagery](https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer) shows the real circuit. Its pavement and curbs can differ from the simulator.</sub>

## Can we stay out another lap?

> **Pit this lap · Lap 14** &nbsp; Add 32 L · Keep tires · 2.0 L on arrival

This call comes from Stint’s live pitwall running a simulated 30-lap race.

![Stint Live during a simulated 12-car race, with the lap 14 pit call, running order, car positions, fuel calculations and driver inputs](docs/media/indy-live-pitwall.png)

**Why now?** The car has 2.86 L left and burns 2.00 L per lap. Set aside one lap of fuel and only 0.86 L remains. That buys 0.43 laps, just enough to finish lap 14.

**Why 32 L?** After the stop, 16 laps remain. At 2.00 L per lap, adding 32 L gets the car to the flag with its reserve intact.

In **Live**, select a car to see its position, lap times and pit visits. [**Spotter**](docs/GUIDE.md#spotter-fuel) follows the camera car and estimates its pit window from a manual fuel reading or the team car’s experimental HUD capture. In **Strategy**, compare pit loss, service times and driver availability. Commit a plan and Stint holds the stop lap, flagging a missed stop for review.

A [teammate on a second PC](docs/GUIDE.md#private-remote-pitwall-and-pit-selections) can follow the race privately over Tailscale. The driver arms pit control locally. An engineer can then review and apply next-stop selections, which Stint checks against simulator readback.

Numbered maps cover Indianapolis Road Course, Watkins Glen Boot and [Daytona Road Course](docs/GUIDE.md#daytona-road-course). Daytona splits the Bus Stop into entry and exit so you can see where a gain starts and whether it survives the exit.

## Where did the lap time go?

For the [Indianapolis 8 Hour](examples/indy-8-hour/README.md), I tested a baseline and five setup revisions on the Chevrolet Corvette Z06 GT3.R. The best lap went from **1:25.400** to **1:23.267**. In **Lap comparison**, selecting a corner zooms all five traces to the same stretch of road.

![Turn 4 selected in Lap comparison, showing speed, throttle, brake, steering and elapsed-time delta beside the GPS map and driving lines](docs/media/indy-best-lap.png)

**Turn 4 was the biggest gain at 0.224 s.** The red brake trace peaks lower on v5, and the car carries an extra 10.4 km/h through the slowest point. [Turns 9 and 13](examples/indy-8-hour/best-lap-segments.csv) account for another 0.421 s together.

| Turn 4 | Baseline | v5 |
| --- | ---: | ---: |
| Peak brake | 47.2% | 26.7% |
| Min speed | 106.0 km/h | 116.4 km/h |
| Elapsed time | 5.085 s | 4.861 s |

**Did the setup help?** The track was cooler on v5 and the fuel loads differed. For a [closer match](docs/media/indy-matched.png), I compared lap 7 from the baseline and v1 runs. The track was 43.89 °C on both laps, and starting fuel differed by less than 0.012 L. The v1 lap was **0.533 s faster**. Two settings changed together, so it would take another test to isolate either one.

[**Compare Stints**](docs/GUIDE.md#review-a-setup-experiment) puts both runs’ pace, variation, fuel and track temperature side by side. [Import iRacing garage sheets](docs/GUIDE.md#import-garage-sheets) to check two exports or compare a sheet with the recorded snapshot. Open **Setup → Show setup history** to follow recorded changes and choose a baseline. In **Compare Stints**, check tire distances, cockpit settings and nearby traffic for each pair. Expand **Matched laps** to see one-to-one pairs with similar fuel, track temperature and wetness. Check how far the median moves when you drop one pair. [Plan a controlled setup test](docs/GUIDE.md#plan-a-controlled-setup-test) with reversed run order or a same-setup repeat. [Rehearse recording checks and export the run order](docs/GUIDE.md#run-pre-session-checks). [Verify each run and resume a saved experiment](docs/GUIDE.md#verify-runs-and-resume-an-experiment). Stint rechecks the recordings and tire records before scoring a saved four-run check. [Save plans and score four recordings](docs/GUIDE.md#use-the-experiment-library) in the experiment library, then inspect each session and its tire evidence. [Check the crossover against earlier same-setup drift](docs/GUIDE.md#check-against-same-setup-drift) and see whether a single pair could change the result. [Check other events](docs/GUIDE.md#check-repeatability-across-events) to see whether a setup advantage repeats or reverses. [Compare tire condition](docs/GUIDE.md#compare-tire-condition) by pressure, cooling, recovery, event rate around the lap and which tires changed together. [Inputs vs previous lap](docs/GUIDE.md#compare-inputs-around-a-thermal-event) shows how pedal use, steering and speed differed before each wheel cooled or reheated. Expand [By corner](docs/GUIDE.md#compare-thermal-inputs-by-corner) to see which relationships repeat on different laps at the same turn. [Compare time windows and non-event passes](docs/GUIDE.md#test-thermal-windows) to check how timing and the choice of reference affect the result. [Match initial tire state](docs/GUIDE.md#match-initial-tire-state) using surface temperature history and wheel distance, then [check whether the difference repeats across sessions](docs/GUIDE.md#validate-thermal-sessions). [Document new, retained and reused tires](docs/GUIDE.md#document-tire-service-and-reuse) and [check setup differences](docs/GUIDE.md#check-setup-and-service-comparability) before interpreting thermal changes. [Inspect corner times, speeds and pedal use](docs/GUIDE.md#compare-matched-corners-and-export-an-experiment) on the same pairs and export a printable experiment report. [Build a local report](docs/GUIDE.md#reproduce-comparisons-from-original-recordings) to trace the evidence back to the original recordings. Save your decision with the setup differences and the exact selection you reviewed. Stint flags it if the evidence changes.

For offline simulation development, [build a circuit reference from original recordings](docs/GUIDE.md#build-an-offline-circuit-reference) and inspect timing-line closure, grade and how far each lap traveled from the observed reference path. [Replay short straight-line maneuvers](docs/GUIDE.md#replay-straight-line-maneuvers) to measure speed and distance drift across recordings and test the effect of grade with a separate path recording. [Test brake response](docs/GUIDE.md#test-brake-response) against recorded braking traces and compare early gains with final speed errors. [Compare braking limits](docs/GUIDE.md#test-speed-dependent-braking) to see whether a speed-dependent ceiling beats a simpler model on the same maneuvers. [Check pressure timing and ABS](docs/GUIDE.md#diagnose-brake-channel-timing) to separate pedal-only predictions from replay using recorded outputs. [Run the experimental wheel model](docs/GUIDE.md#test-predicted-wheel-speeds) to compare axle lockup and brake modulation against the simpler pedal replay. [Test brake-force distribution](docs/GUIDE.md#test-brake-force-distribution) and check whether an improvement in car speed also holds up at the wheels. [Check wheel-speed references](docs/GUIDE.md#check-wheel-speed-references) by gear and speed, with separate results for coasting and full throttle. [Compare tire force models and test Brush V3 at a held-out vertical load](docs/TIRE_RESEARCH.md) using a separately obtained research archive. [Replay transient tire response with Brush V4](docs/GUIDE.md#replay-brush-v4). [Replay changing wheel loads with Brush V5](docs/GUIDE.md#replay-brush-v5), [compare nonlinear relaxation in Brush V6](docs/GUIDE.md#replay-brush-v6), [fit the four parameters with Brush V7](docs/GUIDE.md#identify-brush-v7-parameters), [check clock offsets and uncertainty with Brush V8](docs/GUIDE.md#profile-brush-v8-timing), [compare channel delays, filters and drift with Brush V9](docs/GUIDE.md#compare-brush-v9-sensors), [calibrate sensors and check model mismatch with Brush V10](docs/GUIDE.md#calibrate-brush-v10-sensors), [propagate bench uncertainty through Brush V11](docs/GUIDE.md#propagate-brush-v11-uncertainty), [test common clock errors with Brush V12](docs/GUIDE.md#check-brush-v12-coverage) and [diagnose convergence with Brush V13](docs/GUIDE.md#check-brush-v13-convergence). [Test transfer across maneuvers and fit cooling rates](docs/GUIDE.md#check-brush-v14-transfer-and-t2-cooling). [Isolate tire curve differences and estimate hidden temperatures](docs/GUIDE.md#diagnose-brush-v15-and-estimate-t3-starting-temperatures). [Check low-slip fits and pressure sensitivity](docs/GUIDE.md#check-brush-v16-and-t4-pressure-sensitivity). [Compare combined-slip fits and propagate thermal uncertainty](docs/GUIDE.md#check-brush-v17-and-t5-uncertainty). [Diagnose force errors and calibrate pressure bands](docs/GUIDE.md#diagnose-brush-v18-and-calibrate-t6-bands). [Test sliding laws and pressure bands under independent shifts](docs/GUIDE.md#test-brush-v19-and-thermal-t7). [Compare continuous sliding directions](docs/GUIDE.md#compare-brush-v20-transitions). [Stress pressure forecasts under missing brake heat and changing cooling](docs/GUIDE.md#stress-thermal-t8-against-missing-physics). [Brush V21](docs/GUIDE.md#probe-brush-v21-braking) checks braking sensitivity and [Thermal T9](docs/GUIDE.md#compare-thermal-t9-sensors) tests whether extra sensors reveal stored heat. [V22](docs/GUIDE.md#compare-brush-v22-direction-laws) tests low-angle braking direction and [T10](docs/GUIDE.md#compare-thermal-t10-forecasts) compares forecasts under uncertain heat transfer. [V23](docs/GUIDE.md#inspect-brush-v23-sensitivity) separates lateral stiffness and peak sensitivity. [T11](docs/GUIDE.md#compare-thermal-t11-cooling-runs) tests whether shared thermal properties transfer between cooling runs. [V24 and T12](docs/GUIDE.md#check-brush-v24-and-thermal-t12) test noisy tire commands and adaptive reuse of thermal history. [V25 and T13](docs/GUIDE.md#check-brush-v25-and-thermal-t13) test nonlinear tire fitting and thermal sensor drift. [V26 and T14](docs/GUIDE.md#check-brush-v26-and-thermal-t14) evaluate a third tire test and an independent sensor reference. [V27 and T15](docs/GUIDE.md#check-brush-v27-and-thermal-t15) test unseen maneuvers and sensor calibration expiry. The [C1 wheel ledger](docs/SIMULATION_REVIEW.md#c1-single-wheel-work) checks mechanical work before thermal coupling. Explore the [physical tire heat model](docs/TIRE_HEAT.md) and [review the measured tire response study](docs/TRANSIENT_TIRE_RESEARCH.md). Track limits and simulated lap times remain unverified.

### Try the Indy data

[Download and extract the repository](https://github.com/pothamsettivarun/race-engineering-workspace/archive/refs/heads/main.zip). From the project folder, run this with Python 3.11 or newer. The sample uses the Python standard library and works without iRacing.

```sh
python examples/indy-8-hour/summarize.py
```

The script summarizes [140 lap records](examples/indy-8-hour/setup-laps.csv) and checks that all the segments add up to the full lap difference. A negative delta means v5 was faster.

```text
Segment total (v5 minus baseline): -2.133 s
T4: -0.224 s
T9: -0.216 s
T13: -0.205 s
```

## Get started

1. Install **Python 3.11+** with Python on your PATH. [Download Stint](https://github.com/pothamsettivarun/race-engineering-workspace/archive/refs/heads/main.zip) and extract the ZIP.
2. On Windows, double-click **Start Stint.cmd**. The launcher installs missing packages and opens [Stint](http://127.0.0.1:8765). Keep the terminal open while you work.

Live timing and pit commands need iRacing on Windows. You can analyze a completed `.ibt` recording without a running simulator.

<details>
<summary>Install in a virtual environment with Git</summary>

```sh
git clone https://github.com/pothamsettivarun/race-engineering-workspace.git
cd race-engineering-workspace
```

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --open
```

**macOS or Linux for recorded sessions**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py --open
```

Stop the server with Ctrl+C.

</details>

### Your first session

1. **On track** · Open **Live** on the racing PC. For a recording, press **Alt+L** in iRacing, drive an outlap and several timed laps, then press **Alt+L** again. Let the file finish writing.
2. **After the run** · Choose **Import telemetry** and open the completed `.ibt`. Turn on [Watch for new recordings](docs/GUIDE.md#watch-for-new-recordings) for a toolbar count when another log is ready. In **Stint**, exclude laps affected by traffic. Pick two laps in **Telemetry** or open **Lap comparison** for separate recordings of the same layout.
3. **Before the next run** · Check fuel and **Conditions**, inspect the saved garage values in **Setup**, then use **Compare Stints** to review pace and consistency. Record driver feedback and a test objective in **Engineer**. The **Library** holds your reference material.

**Chasing a brief spike?** Click a chart’s minimum or maximum to zoom to the original sample. Check the brake, steering and ride-height traces at that instant. For an older import, use [Run info → Preview new analysis](docs/GUIDE.md#review-a-saved-recording-with-the-current-lap-rules) to review recovered laps and changes in fuel used between crossings before saving a separate copy.

### What stays on your PC

Use [the backup and upgrade guide](docs/UPGRADE.md) before changing installations. Stint can verify a copy of your entire `data/` folder, including race journals, notes and saved answers. To bring back a single run, choose **Import telemetry → Removed sessions → Restore**.

Git ignores `data/`. The Indianapolis example shares CSVs and screenshots. Import your own recordings for interactive analysis.

Local findings work offline. Loading an aerial photo sends the circuit bounds to the imagery service.

With [optional AI investigations](docs/GUIDE.md#ai-and-your-engineering-library), you can select a corner and ask, *“Did I trade exit speed for that higher minimum speed?”* Choose whether to include the baseline. Stint records which measurements and original samples the model received, and flags answers when the underlying runs or corner map change. The investigation can send selected run data, numerical samples and library excerpts to OpenAI. The original `.ibt` stays local.

## Development and verification

[![Windows and Linux tests](https://github.com/pothamsettivarun/race-engineering-workspace/actions/workflows/tests.yml/badge.svg)](https://github.com/pothamsettivarun/race-engineering-workspace/actions/workflows/tests.yml)

**v0.7 is in development.** The [release candidate audit](docs/RELEASE_CANDIDATE_07.md) lists the offline results and the remaining on-track checks. All six planned [v0.8 milestones](docs/VEHICLE_DYNAMICS_08.md) are available in Telemetry. Search the [channel catalog](docs/GUIDE.md#inspect-a-recorded-channel) or open [Four wheels](docs/GUIDE.md#inspect-four-wheels) to follow a suspension peak across 11 synchronized traces, a track marker and driver inputs. Switch to [Platform](docs/GUIDE.md#review-platform-motion) to see how each wheel contributes to the axle means and height differences, alongside recorded pitch and roll. In [Dampers](docs/GUIDE.md#compare-damper-histograms), select a shaft-speed range and follow the matching intervals back to the recording. [Impacts](docs/GUIDE.md#review-a-disturbance) compares suspension peaks with vertical acceleration and driver inputs, including other passes at the same location. [Views and Export JSON](docs/GUIDE.md#save-views-and-export-evidence) reopen earlier layouts and download the exact samples behind a comparison. The [v0.8 audit](docs/RELEASE_CANDIDATE_08.md) records two fixes, local performance checks and outstanding simulator evidence. The current build shows `0.7.0-dev` in **Import telemetry**. It adds recording detection, setup history, garage sheet comparisons, matched corner analysis and printable experiment reports. Seven v0.6 simulator checks remain open. [Live → History](docs/OVERVIEW.md#section-6) now flags damaged checkpoints and incomplete journals while keeping readable events available. Live fuel checks delayed lap times before counting a clean lap. The [offline acceptance record](docs/ROADMAP.md#offline-acceptance-record) covers recorded playback and the remaining simulator checks.

A [two-PC Practice test](REMOTE_ACCEPTANCE.md) confirmed a 50 L fuel request and both left-side tire selections. The [simulator checklist](docs/ROADMAP.md#simulator-acceptance) covers the latest strategy changes, Race Auto Fuel and experimental HUD fuel capture.

Stint uses Python and NumPy for calculations and JavaScript, SVG and Canvas for the interface. Follow the [live collector](live.py) into [race strategy](live_strategy.py), or the [IBT reader](telemetry.py) into [distance-aligned lap comparison](lap_comparison.py).

[Architecture](docs/OVERVIEW.md#section-22) · [Source credits](SOURCES.md) · [Backlog](FUTURE.md)

<details>
<summary>Run the software checks and contribute</summary>

Use synthetic fixtures for regression tests, keep private recordings out of commits and update the [guide](docs/GUIDE.md) and [overview](docs/OVERVIEW.md) when behavior changes.

```sh
python tests/verify_release.py
```

The core checks require Python and Node.js. See the [release checks](docs/ROADMAP.md#repeat-the-software-checks) to include the Edge workflows and eight-hour simulations.

</details>

<details>
<summary><strong>Browse all 25 sections of the application overview</strong></summary>

**Race operations**

1. [Worksheets and workflows](docs/OVERVIEW.md#section-1)
2. [Live timing and telemetry](docs/OVERVIEW.md#section-2)
3. [Fuel management](docs/OVERVIEW.md#section-3)
4. [Race strategy](docs/OVERVIEW.md#section-4)
5. [Remote pit control](docs/OVERVIEW.md#section-5)
6. [Race journal and recovery](docs/OVERVIEW.md#section-6)
7. [Spotter](docs/OVERVIEW.md#section-7)

**Recordings and setup development**

8. [Recording import](docs/OVERVIEW.md#section-8)
9. [Telemetry charts](docs/OVERVIEW.md#section-9)
10. [Circuit maps and calibration](docs/OVERVIEW.md#section-10)
11. [Lap comparison and GPS driving lines](docs/OVERVIEW.md#section-11)
12. [Pace and lap quality](docs/OVERVIEW.md#section-12)
13. [Conditions](docs/OVERVIEW.md#section-13)
14. [Setup inspection](docs/OVERVIEW.md#section-14)
15. [Compare Stints](docs/OVERVIEW.md#section-15)

**Engineering and workspace**

16. [Local findings](docs/OVERVIEW.md#section-16)
17. [AI investigations](docs/OVERVIEW.md#section-17)
18. [Engineering library](docs/OVERVIEW.md#section-18)
19. [Workstation controls](docs/OVERVIEW.md#section-19)
20. [Reports and storage](docs/OVERVIEW.md#section-20)
21. [Indianapolis case study](docs/OVERVIEW.md#section-21)
22. [System architecture](docs/OVERVIEW.md#section-22)
23. [Limitations and plans](docs/OVERVIEW.md#section-23)
24. [Validation and testing](docs/OVERVIEW.md#section-24)
25. [Complete engineering session](docs/OVERVIEW.md#section-25)

</details>
