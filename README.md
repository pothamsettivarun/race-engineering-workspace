# Race Engineering Workspace

[![Tests](https://github.com/pothamsettivarun/race-engineering-workspace/actions/workflows/tests.yml/badge.svg)](https://github.com/pothamsettivarun/race-engineering-workspace/actions/workflows/tests.yml)

**Stint** is my local iRacing workstation for endurance racing and setup development. During a race I can follow the field, estimate how far the fuel will go and plan the next stop. After a run I can open the original recording, find the corners that account for a lap-time change and check how fuel, weather and setup differed.

**[Full application overview · 25 sections](docs/OVERVIEW.md)** &nbsp;·&nbsp; [Install Stint](#run-the-workstation) &nbsp;·&nbsp; [Driver and engineer guide](docs/GUIDE.md) &nbsp;·&nbsp; [Simulator validation](REMOTE_ACCEPTANCE.md)

**[v0.6 roadmap](docs/ROADMAP.md)** · The first reliability milestone fixes moving pit targets, accounts for missed stops, and checks each planned fuel and tire request against the current race plan. The new live behavior is verified with simulated feeds. [See what still needs a simulator](docs/ROADMAP.md#simulator-acceptance).

## Indianapolis 8 Hour setup development

I used the workstation to compare a baseline and five setup revisions for the Corvette Z06 GT3.R at Indianapolis Road Course. The best recorded lap went from **1:25.400 to 1:23.267**, with changes in temperature and fuel across the development sessions. In a closer comparison at **43.89 °C** track temperature and within **0.012 L** of starting fuel, v1 was **0.533 s** quicker than the baseline.

<p align="center">
  <a href="docs/media/indy-gps-map.png"><img src="docs/media/indy-gps-map.png" width="400" alt="Indianapolis Road Course GPS map over aerial imagery with all 14 corners labeled and Turn 11 selected"></a>
  <a href="docs/media/indy-turn-11.png"><img src="docs/media/indy-turn-11.png" width="378" alt="Turn 11 driving lines with blue v5 and white baseline markers at the same lap distance and a five-meter scale"></a>
</p>

**Turn 11** · At 68% of the lap, the two recorded positions are **2.73 m apart**. The blue line is v5 lap 28 and the white line is baseline lap 10. Across the Turn 11 segment, v5 was **0.110 s quicker**. The aerial photo gives context and can differ from the simulator surface.

[Open the full telemetry worksheet at Turn 4](docs/media/indy-best-lap.png) · [Explore the Indianapolis case study and measured data](examples/indy-8-hour/README.md)

*Aerial imagery from [USGS, USDA and The National Map](https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer).*

## Work through a race weekend

Stint has [ten worksheets](docs/OVERVIEW.md#section-1). The links below open the corresponding parts of the full reference.

| Question | Where to look |
| --- | --- |
| Who’s ahead, and how fast are they going? | [Live](docs/OVERVIEW.md#section-2) shows multiclass timing, track position, lap history and player telemetry. [Spotter](docs/OVERVIEW.md#section-7) follows a spectated car. Its optional HUD fuel reader is experimental. |
| Can we make one more lap? | [Fuel](docs/OVERVIEW.md#section-3) estimates range after a reserve. [Strategy](docs/OVERVIEW.md#section-4) compares stops, service times and driver schedules. Commit a plan to hold its lap targets fixed and review any missed stop. |
| Can a teammate run the pitwall? | [Remote access](docs/OVERVIEW.md#section-5) gives a private viewer or engineer access. The driver arms pit control locally. The [journal](docs/OVERVIEW.md#section-6) records events, coverage gaps and command outcomes. |
| Where did the lap time change? | [Import an IBT](docs/OVERVIEW.md#section-8), inspect [Telemetry](docs/OVERVIEW.md#section-9) and use [Lap comparison](docs/OVERVIEW.md#section-11) to reconcile the lap delta against [calibrated corners or distance segments](docs/OVERVIEW.md#section-10). |
| Did the setup help? | Review [Stint](docs/OVERVIEW.md#section-12) and [Conditions](docs/OVERVIEW.md#section-13), inspect the recorded [Setup](docs/OVERVIEW.md#section-14), then [Compare Stints](docs/OVERVIEW.md#section-15) with the differences in fuel, environment and lap quality visible. |
| What should we test next? | [Engineer](docs/OVERVIEW.md#section-16) produces local findings. Optional [AI investigations](docs/OVERVIEW.md#section-17) can use selected evidence and references from the [Library](docs/OVERVIEW.md#section-18). |

For a walkthrough from the first practice run to the debrief, follow [a complete engineering session](docs/OVERVIEW.md#section-25). The reference also covers [controls](docs/OVERVIEW.md#section-19), [reports and storage](docs/OVERVIEW.md#section-20), [the Indianapolis case study](docs/OVERVIEW.md#section-21), [architecture](docs/OVERVIEW.md#section-22), [limitations](docs/OVERVIEW.md#section-23) and [verification](docs/OVERVIEW.md#section-24).

## Run the workstation

Install Python 3.11 or newer. On Windows, clone the repo and double-click **Start Stint.cmd**, or run these PowerShell commands.

```powershell
git clone https://github.com/pothamsettivarun/race-engineering-workspace.git
cd race-engineering-workspace
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --open
```

On macOS or Linux, use `python3` to create the environment and `.venv/bin/python` for the last two commands. Stint opens at [localhost:8765](http://127.0.0.1:8765). Import a completed iRacing `.ibt` under **Import telemetry**, or open **Live** with iRacing running on Windows. Follow the [driver and engineer guide](docs/GUIDE.md) for telemetry logging, race strategy, and private remote access.

### Try it without a simulator

Run `python examples/indy-8-hour/summarize.py` to reproduce the published Indianapolis results from the included CSV files. For the interactive worksheets, import your own completed recording. The repository excludes private recordings, setups and workspace data. Live SDK collection and pit commands require iRacing on Windows.

## How it works

```mermaid
flowchart LR
    SDK["iRacing SDK"] --> Live["Live collector"]
    Live --> Spotter["Spectator timing"]
    Live --> Strategy["Fuel and strategy"]
    Live --> Journal["Race journal"]
    Live -->|"Server-sent events"| Browser["Local pitwall"]
    IBT["Original IBT recordings"] --> Parser["Bounds-checked binary parser"]
    Parser --> Compare["Distance-aligned lap comparison"]
    Compare --> Browser
    Parser --> Analysis["Stint, conditions and setup"]
    Analysis --> Browser
    Analysis --> Brief["Local engineering brief"]
    Brief --> Browser
    Engineer["Remote engineer"] --> Serve["Private Tailscale Serve"]
    Serve --> Gateway["Loopback gateway"]
    Gateway --> Control["Locally armed pit control"]
    Control --> SDK
    Live -->|"Telemetry readback"| Control
```

- **Trace measurements to the original.** Stint identifies recordings by SHA-256. Lap comparisons use native samples and reject invalid gaps or backward progress. Reduced charts can hide brief peaks, so check the underlying measurements for short events.
- **Share live updates efficiently.** The local and remote pitwalls receive a full snapshot at least every 15 messages. In between, each update refers directly to a full snapshot so an omitted update cannot corrupt the next one.
- **Keep the live state bounded.** In-memory traces and event buffers have fixed limits. A local journal and atomic checkpoints support session recovery and mark coverage gaps after a restart.
- **Confirm commands against observed state.** Pit changes require a current driver, fresh data, and local authorization. Later SDK observations distinguish confirmed, partial, and unconfirmed results. Driver and session changes disarm control.

Python and NumPy handle analysis and strategy. A local Python HTTP server serves a vanilla JavaScript interface with SVG and Canvas charts.

Workspace state and recordings are stored under `data/`, which Git ignores. The engineering worksheet can optionally use Codex or the OpenAI API with selected run evidence and library excerpts. See the [data-flow guide](docs/GUIDE.md#ai-and-your-engineering-library) and [source provenance](SOURCES.md).

## Verification

```sh
python -m unittest discover -s tests -v
python examples/indy-8-hour/summarize.py
```

A [two-PC iRacing test](REMOTE_ACCEPTANCE.md) confirmed remote fuel and tire selections in Practice. Race-mode Auto Fuel and live HUD capture still need simulator verification. The [verification guide](docs/OVERVIEW.md#section-24) separates those checks from the automated tests, simulated eight-hour runs and 64-car workload.

## Documentation

The [full overview](docs/OVERVIEW.md) describes the features on `main`. The [operator guide](docs/GUIDE.md) explains how to use them. The [backlog](FUTURE.md) tracks future work. When a milestone changes a workflow, calculation, limit or acceptance result, update the corresponding overview section and guide in the same change. Keep this page focused on the workflows someone can use today.
