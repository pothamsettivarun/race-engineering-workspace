# Stint application overview

**[Project home](../README.md) · [Driver and engineer guide](GUIDE.md) · [Acceptance record](../REMOTE_ACCEPTANCE.md) · [Release roadmap](ROADMAP.md) · [Backlog](../FUTURE.md)**

This reference follows the application on `main`. It covers the data behind each screen, how calculations work, and where an engineer needs to make a judgment. Section 23 separates future work from implemented features. Section 24 distinguishes software checks from simulator testing.

| Race operations | Engineering analysis | Workspace and evidence |
| --- | --- | --- |
| [1. Worksheets and workflows](#section-1) | [10. Circuit calibration](#section-10) | [19. Workstation controls](#section-19) |
| [2. Live timing and telemetry](#section-2) | [11. Lap comparison](#section-11) | [20. Reports and storage](#section-20) |
| [3. Fuel management](#section-3) | [12. Pace and lap quality](#section-12) | [21. Indianapolis case study](#section-21) |
| [4. Race strategy](#section-4) | [13. Conditions](#section-13) | [22. Architecture](#section-22) |
| [5. Remote pit control](#section-5) | [14. Setup inspection](#section-14) | [23. Limitations and plans](#section-23) |
| [6. Journal and recovery](#section-6) | [15. Compare Stints](#section-15) | [24. Verification](#section-24) |
| [7. Spotter](#section-7) | [16. Local findings](#section-16) | [25. A complete session](#section-25) |
| [8. Recordings and import](#section-8) | [17. AI investigations](#section-17) |   |
| [9. Telemetry charts](#section-9) | [18. Engineering library](#section-18) |   |

<a id="section-1"></a>

## 1. Application overview

Stint has ten primary worksheets, each serving a different part of the engineering process.

| Worksheet | Primary purpose |
|---|---|
| **Live** | Real-time race monitoring, strategy, pit control, and race history |
| **Spotter** | Focused monitoring of a spectated car, including HUD-based fuel recognition |
| **Telemetry** | Detailed analysis of individual laps and driving inputs |
| **Lap comparison** | Corner-by-corner comparison between any two compatible recordings |
| **Stint** | Pace consistency, lap progression, and data-quality management |
| **Conditions** | Environmental conditions and track-state analysis |
| **Compare Stints** | Setup experiment evaluation across separate sessions |
| **Setup** | Inspection of the actual recorded garage configuration |
| **Engineer** | Engineering briefs, automated findings, and AI interpretation |
| **Library** | Private engineering knowledge and reference management |

The application supports three main workflows.

- **During a race**, it functions as a live pitwall and strategy workstation.
- **During setup development**, it functions as a telemetry analysis and controlled experimentation platform.
- **After a session**, it functions as an engineering debrief and knowledge-management system.

[Back to contents](#stint-application-overview)

---

<a id="section-2"></a>

## 2. Live — Real-time race engineering

The Live worksheet is essentially a race engineer's workstation connected directly to iRacing's SDK.

It operates independently of completed telemetry recordings. You can open Stint, enter an iRacing session, and begin monitoring without importing anything.

### 2.1 Live telemetry connection

The application automatically detects and connects to the simulator.

| Capability | Implementation |
|---|---|
| SDK collection frequency | 20 Hz |
| Browser update frequency | 10 Hz |
| Rolling telemetry history | 60 seconds |
| Stale-data threshold | 2 seconds |
| Automatic reconnection | Supported |
| Background collection | Supported |
| Session-change detection | Supported |
| Driver-change detection | Supported |
| Replay detection | Supported |

The connection displays the current session status, circuit, car, session type, elapsed time, remaining time, and age of the latest telemetry.

If the simulator disconnects or stops producing fresh data, Stint suspends predictions and pit commands.

A duplicate simulator tick cannot keep the feed fresh. A collector error immediately suspends predictions. Historical replay and seeking pause pit control without creating or overwriting live sessions. The collector marks the uncovered interval on return. A normal-speed spectator camera near the current race time can still supply field timing.

The pitwall uses server-sent events. The browser asks for compact updates that reference a full snapshot by collector and sequence. A full snapshot starts each connection and follows a session or status change, as well as arriving at least every 15 messages. Clients that omit the compact option receive full snapshots throughout.

### 2.2 Multiclass live timing

The timing tower provides a continuously updated overview of the field.

- Overall position
- Class position
- Car number
- Driver name
- Team or class
- Gap to the leader
- Lap deficit
- Last lap time
- Best lap time
- Current pit-road status
- Number of observed pit visits
- Reason for retirement, when available

You can filter the timing tower by class, which is particularly useful in multiclass endurance racing.

During races, classification gaps come from the simulator. During practice and qualifying, the displayed performance gap is calculated against the fastest recorded lap.

Your own car and the currently selected car receive separate highlighting.

The SDK can publish the last lap time after the completed-lap counter advances. Treat field lap history and derived pace as provisional when the two updates disagree.

### 2.3 Interactive live track map

The live map displays competitors around the circuit using their reported lap progress.

- Numbered car markers
- Player-car highlighting
- Selected-car highlighting
- Pit-road indicators
- Class filtering
- Start/finish reference
- Numbered corner labels where supported
- Synchronized selection between timing and map

Selecting a competitor in the timing tower selects the same competitor on the map, and vice versa.

The map uses recorded GPS geometry from matching telemetry recordings or built-in circuit profiles.

When no suitable geometry exists, Stint falls back to a labeled lap-progress diagram. Importing a matching GPS-enabled recording can populate the circuit outline for future sessions.

Pit-road cars remain projected onto the recorded circuit path. Separate pit-lane geometry is currently unavailable.

### 2.4 Individual competitor monitoring

Selecting another car exposes additional information.

- Current driver and team
- Completed laps
- Track-relative gap
- Lap difference relative to your car
- Four most recently observed laps
- Three most recent observed pit visits
- Pit-entry times
- Pit-road durations
- Partial pit-visit warnings

The application also identifies the six nearest competitors to your car on the circuit.

A new lap can appear before iRacing publishes its time. An ellipsis indicates a pending result. Stint retains the original crossing time and waits for the corresponding SDK result. With a full observed interval, the two must agree within 0.25 seconds. After four seconds, unchanged consecutive times can use the independently observed duration if the SDK agrees. Gaps, jumps and irreconcilable results leave the time unavailable. The journal records the source. Recent pace requires a fully observed interval free of pit road, off-track running and caution flags.

Older journals keep their original entries. Before this change a field lap could contain the previous lap’s time. Cross-check those results against original timing before using them to study pace.

This allows an engineer to distinguish race position from physical proximity, particularly when handling lapped traffic, faster classes, or pit-cycle differences.

Competitor fuel quantities and pedal inputs are unavailable through this implementation.

### 2.5 Live vehicle telemetry

A rolling telemetry dashboard displays the previous 60 seconds of player-car data.

#### Graphs

- Vehicle speed
- Throttle application
- Brake application
- Steering-wheel angle

#### Additional instruments

- Current gear
- Engine RPM
- Delta to best lap
- Brake bias
- Traction control setting
- ABS setting
- Oil temperature
- Water temperature

The graphs continuously scroll as new data arrives, allowing an engineer to investigate a recent mistake, braking inconsistency, unusual steering movement, or unexpected loss of pace.

The underlying collector also reads additional available channels, including oil pressure, fuel pressure, engine warning flags, and pit-speed-limiter state.

### 2.6 Race operations dashboard

The operations panel consolidates information relevant to managing the car during an event.

- Current driver
- Elapsed fuel stint
- Elapsed driver stint
- Pit-lane availability
- Driving or pit-road state
- Pit-stall occupancy
- Active servicing
- Remaining towing time
- Personal incident count
- Team incident count
- Mandatory repair time
- Optional repair time
- Selected pit services
- Selected refueling quantity

Fuel stints and driver stints are tracked independently.

For example, a driver change can begin a new driver stint, while a drive-through without refueling does not reset the fuel stint.

### 2.7 Tire monitoring

The application collects available tire information for all four corners.

| Measurement | Coverage |
|---|---|
| Left-side tire temperature | All four tires |
| Middle tire temperature | All four tires |
| Right-side tire temperature | All four tires |
| Wear measurements | Left, middle, and right channels collected where available |
| Cold tire pressure | All four tires |
| Last observed update | Tracked |

The current dashboard displays a temperature triplet, a remaining-wear reading, and cold pressure for each tire.

Stint explicitly identifies these as **pit-updated readings**. Cold pressure represents the garage setting.

This distinction matters because the dashboard cannot provide continuous on-track tire surface temperatures or instantaneous hot pressures from those channels.

### 2.8 Live weather and track conditions

- Track temperature
- Crew-reported track temperature
- Ambient air temperature
- Wind speed
- Wind direction
- Relative humidity
- Precipitation
- Track wetness

Track wetness is translated into readable categories ranging from dry through extremely wet.

Changes in precipitation and wetness can trigger alerts.

### 2.9 Race flags and warnings

**Recognized race flags**

- Green
- Yellow
- Waving yellow
- Red
- Blue
- White
- Checkered
- Debris
- Full-course caution
- Black flag
- Disqualification
- Repair required
- One lap to green
- Five laps remaining
- Ten laps remaining
- Race-start sequence

Engine-related warnings include water temperature, fuel pressure, oil pressure, oil temperature, and engine stall.

**Other alert types**

- Incident increases
- Low fuel
- Fuel entering reserve
- Upcoming planned pit stops
- Upcoming driver changes
- Driver-change detection
- Pit exit
- Rain changes
- Wetness changes
- Telemetry interruption
- Connection recovery

Alerts are timestamped and categorized by severity.

Sound is initially disabled. Once enabled, warning and critical alerts use different tones.

[Back to contents](#stint-application-overview)

---

<a id="section-3"></a>

## 3. Live fuel management

Fuel management is a substantial subsystem of its own.

It calculates consumption from observed laps, maintains multiple estimation methods, applies reserves, and supplies the strategy simulator.

### 3.1 Three independent consumption models

| Model | Calculation | Minimum evidence |
|---|---|---|
| Last lap | Fuel consumed on the latest completed eligible lap | 1 eligible latest lap |
| Session average | Total eligible fuel consumption divided by eligible lap count | 1 eligible lap |
| Last 5 median | Median consumption of up to five recent eligible laps | 3 eligible laps |

Each method also maintains a corresponding representative lap pace.

You can select which method drives the primary strategy calculations.

The last-lap method is the default.

If the latest lap is excluded, its consumption becomes unavailable. Stint preserves that distinction instead of silently substituting an earlier lap.

### 3.2 Automatic fuel-data filtering

**Reasons to exclude a fuel sample**

- Pit-lane activity
- Refueling
- Off-track excursions
- Incident increases
- Caution or red-flag conditions
- Replay activity
- Missing laps
- Incomplete initial laps
- Telemetry discontinuities
- Missing eligibility channels
- Invalid or nonpositive fuel consumption
- Missing or conflicting confirmation after the simulator has supplied a last-lap timing channel

When **Last lap** says **waiting for simulator timing**, the lap has crossed the line and its burn is still provisional. Stint records time and fuel at the crossing and waits up to five seconds of session time for the simulator result. A new positive time must agree within 0.12 seconds. If the value stays unchanged, Stint waits out the window and applies the same tolerance. This allows equal consecutive times. A gap, replay, restart or switch of session interrupts the check. With no timing channel at either side of the line, the measured interval and ordinary eligibility checks still apply.

This prevents a refueling lap or disrupted lap from corrupting the representative consumption estimate.

Session-average totals persist across collector restarts and extend beyond the live in-memory lap buffer.

### 3.3 Fuel projections

- Fuel remaining
- Permitted tank capacity
- Consumption in liters per lap
- Laps until empty
- Laps available above reserve
- Estimated driving time above reserve
- Latest viable pit lap
- Estimated remaining race distance
- Total fuel required to finish
- Additional fuel required
- Fractional tank loads required
- Minimum fuel-only stop count

The calculations account for the fraction of the current lap already completed.

#### Core calculations

$$
\text{Laps to empty}=\frac{\text{Fuel remaining}}{\text{Fuel consumption per lap}}
$$

$$
\text{Usable range}=\max\left(0,\frac{F}{B}-R\right)
$$

$$
\text{Latest pit lap}=\left\lfloor P+\text{Usable range}\right\rfloor
$$

**Formula inputs**

- $F$ is remaining fuel in liters.
- $B$ is consumption in liters per lap.
- $R$ is the selected reserve in laps.
- $P$ is total completed laps plus current lap progress.

#### Example

| Input | Value |
|---|---:|
| Current progress | 20.4 laps |
| Fuel remaining | 36 L |
| Consumption | 3 L/lap |
| Reserve | 1 lap |
| Laps to empty | 12 |
| Usable range | 11 laps |
| Latest pit target | After lap 31 |

The reserve is configurable, with one lap as the default. The latest safe pit must be ahead of the car. At 7.2 laps with 2.3 L, a burn of 2 L/lap and a one-lap reserve, there would be 0.7 L at lap 8. The pitwall reports a 1.3 L reserve shortfall. A separate warning covers insufficient fuel to reach the line. The calculation uses the timing line and does not model the exact pit-entry distance.

The selected source pauses when its evidence disappears. An engineer can explicitly choose a session-average or rolling-median fallback. Stint identifies that change and labels burn and pace independently when either is overridden.

### 3.4 Race-duration handling

- Fixed-lap races
- Timed races
- Simulator-provided race limits
- Manually specified total race laps
- Manually specified total race duration
- Practice and testing sessions with hypothetical race targets

For timed races the projected finish line is the first crossing after time expires at the representative pace. The default fuel budget rounds remaining time up to laps and adds one lap. An optional **Timed finish buffer** instead sets extra fuel in laps beyond the predicted line. A simultaneous lap limit caps the budget. This extra fuel earns no driving-time credit.

At expiry the collector fixes the finish crossing. A timer held at zero cannot perpetually add another lap. The forecast uses the player’s projected progress. Leader pace, flag timing and traffic can change the actual finish.

The model does not count future pit-stop time as guaranteed fuel savings.

Testing sessions can still display consumption and range without a race target. Finish requirements and stop-count estimates require a target.

Electric cars receive an energy indication where available, while the combustion-engine fuel strategy is suspended.

[Back to contents](#stint-application-overview)

---

<a id="section-4"></a>

## 4. Live strategy simulator

The Strategy workspace allows you to build, compare, and manage multiple race plans.

### 4.1 Configurable race assumptions

**Configurable inputs**

| Parameter | Purpose |
|---|---|
| Fuel calculation basis | Selects the representative consumption model |
| Fuel reserve | Defines minimum desired remaining range |
| Total race laps | Sets a lap-based finish |
| Total race minutes | Sets a time-based finish |
| Representative pace | Overrides observed lap pace |
| Representative fuel burn | Overrides observed consumption |
| Permitted tank capacity | Models fuel-capacity restrictions |
| Pit-lane loss | Time lost entering and exiting the pits |
| Refueling rate | Liters delivered per second |
| Tire-service duration | Time required for tire changes |
| Driver-change duration | Time required for a driver swap |
| Service concurrency | Determines which services overlap |

Manual overrides remain distinguishable from measured values.

The simulator also checks entered fuel capacity against the simulator's permitted maximum.

### 4.2 Automatically generated strategies

Stint generates three categories of candidate strategies where possible.

#### Longest fuel stints

Extends each stint toward its fuel-limited maximum while retaining the selected reserve.

#### Evenly spaced stops

Attempts to distribute the remaining race distance evenly across the required number of stints.

#### One additional stop

Evaluates a strategy with one more stop than the longest-stint candidate.

Each suggestion calculates the fuel required to reach the following stop or finish with the specified reserve.

Suggestions initially retain the current driver and assume no tire service. You can copy them into editable scenarios.

### 4.3 Custom strategy scenarios

You can create, rename, edit, copy, and delete strategy scenarios.

**Stop details**

- Absolute race lap after which to pit
- Fuel quantity to add
- Tire replacement selection
- Driver assignment

| Resource | Maximum |
|---|---:|
| Drivers in roster | 20 |
| Editable scenarios | 12 |
| Stops per scenario | 100 |
| Race duration | 24 hours |
| Race distance | 10,000 laps |

### 4.4 Pit-service time modeling

The application supports concurrent and sequential servicing.

**Concurrent service**

$$
T_{\text{stop}}=T_{\text{lane}}+\max(T_{\text{fuel}},T_{\text{tires}},T_{\text{driver}})
$$

**Sequential service**

$$
T_{\text{stop}}=T_{\text{lane}}+T_{\text{fuel}}+T_{\text{tires}}+T_{\text{driver}}
$$

Fuel-service time is calculated from the requested fuel quantity and refueling rate.

This allows the engineer to evaluate whether taking tires or changing drivers adds time under the applicable service rules.

Missing timing inputs prevent complete timing estimates and ranking.

### 4.5 Driver scheduling

The strategy planner includes a driver roster with individual constraints.

**Driver constraints**

- Name
- Earliest availability
- Latest availability
- Maximum continuous stint duration
- Minimum total driving requirement

You can add the current driver directly from iRacing and assign teammates to upcoming stops. Enter a teammate’s numeric iRacing user ID to link a roster slot to observed time. A missing or unmatched driver cannot satisfy a roster check. The strategy view separates observed, uncovered, required and projected driving time. If a gap prevents verification of driving limits, the affected scenario has no timing rank.

The model combines observed driving time with projected future driving time.

- Driver unavailable when a stint begins
- Driver becoming unavailable before a stint ends
- Excessive continuous driving time
- Insufficient total driving time
- Missing current-driver roster assignment
- Missing service information needed to validate availability

Driving before the collector connected and unobserved intervals are not credited.

### 4.6 Strategy feasibility checks

Every candidate runs through a deterministic simulation.

- Fuel reserve violations
- Tank overfilling
- Invalid fuel capacity
- Duplicate stop laps
- Incorrect stop ordering
- Stops at or beyond the finish
- Driver availability violations
- Driver stint-limit violations
- Missing timing inputs

Each scenario receives a feasibility result, explanatory warnings, and a projected timeline.

### 4.7 Strategy ranking and results

- Remaining number of stops
- Estimated race completion time
- Total projected pit loss
- Fuel remaining at the finish
- Minimum fuel margin above reserve
- Individual stop arrival times
- Fuel before and after each stop
- Service duration
- Assigned drivers
- Tire-service schedule
- Projected driver totals

Feasible scenarios with complete timing inputs are ranked by projected completion time.

### 4.8 Pit-rejoin prediction

Stint estimates where the car may rejoin after its next stop.

It uses observed competitor pace, competitor lap progress, the projected stop arrival, and the expected pit loss.

- Estimated class position after rejoining
- Number of observed class competitors considered
- Nearby competitors
- Estimated time gaps to those competitors

The model assumes rivals continue at representative pace and make no intervening pit stops.

**This is a constant-pace projection.** Weather evolution, tire degradation, safety-car probability, rival strategies, traffic delays, and dynamic pace changes are outside the current model.

### 4.9 Active strategy and reminders

Save your inputs and choose **Commit this plan** on a feasible forecast. Stint stores the absolute stop laps, driver assignments, tires and executable whole-liter additions. Changing a fuel assumption can put a commitment at risk, but cannot move it. **Release plan** removes the commitment and keeps the journal. **Replace committed plan** deliberately adopts another forecast.

| Observed state | What the engineer sees |
| --- | --- |
| Planned or approaching | The fixed lap and expected service. A reminder appears within one lap. |
| Entered or servicing | The stop remains open while the car is on pit road. |
| Completed | Stint observed a matching service and exit, or an engineer explicitly marked the service complete. |
| Missed | A clean on-track crossing passed the target without pit entry. The stop remains visible. |
| Needs review | Interrupted coverage, an unverified driver change, tire service, an unexpected fuel amount or a drive-through requires a decision. |
| At risk or paused | The plan is infeasible or evidence is missing. Planned loading is unavailable. |

**Mark serviced** and **Skip stop** resolve only the displayed unresolved stop. The decision and actor are saved in the plan revision. Selection readback by itself cannot complete the stop. Review all tire changes with the driver because this collector cannot confirm physical tire replacement.

[Back to contents](#stint-application-overview)

---

<a id="section-5"></a>

## 5. Remote pitwall and simulator control

One of Stint's most significant features is its ability to support an engineer operating from a separate computer.

### 5.1 Private remote access

The remote pitwall uses Tailscale Serve and a dedicated local gateway.

| Component | Default configuration |
|---|---|
| Local workstation | `127.0.0.1:8765` |
| Remote gateway | `127.0.0.1:8766` |
| Private HTTPS endpoint | Port `8443` |
| Allowed identities | Up to 32 |
| Designated remote engineers | 1 |
| Simultaneous remote streams | 8 |

Remote access starts disabled.

The local administrator can configure allowed accounts, display names, roles, the HTTPS address, and remote availability.

The application displays recently connected users and their roles.

A supplied PowerShell helper configures the private endpoint, checks for conflicting services, and supports disabling the endpoint while preserving unrelated Serve configurations.

### 5.2 User permissions

| Capability | Local operator | Remote engineer | Remote viewer |
|---|:---:|:---:|:---:|
| Live timing | ✓ | ✓ | ✓ |
| Live telemetry | ✓ | ✓ | ✓ |
| Track map | ✓ | ✓ | ✓ |
| Strategy monitoring | ✓ | ✓ | ✓ |
| Race history | ✓ | ✓ | ✓ |
| Save race strategies | ✓ | ✓ | — |
| Apply authorized pit selections | ✓ | ✓ | — |
| Enable pit-control authority | ✓ | — | — |
| Manage remote users | ✓ | — | — |
| Import recordings | ✓ | — | — |
| Engineering library | ✓ | — | — |
| AI configuration | ✓ | — | — |
| Spotter worksheet | ✓ | — | — |

Remote strategy editing includes revision checks to prevent one engineer or browser from unknowingly overwriting another browser's newer plan.

### 5.3 Actual iRacing pit control

Once enabled locally, Stint can send next-stop selections to iRacing.

#### Fuel controls

- Fuel quantity in whole liters
- Begin fueling checkbox
- Clear previously selected fuel quantity
- Enable or disable Auto Fuel when supported
- Configure Auto Fuel margin
- Display remaining fuel and estimated range

#### Tire controls

- Replace left-front tire
- Replace right-front tire
- Replace left-rear tire
- Replace right-rear tire
- Set individual tire pressures in kPa
- Select an available tire compound
- Display existing cold-pressure settings
- Highlight pressure changes
- Show previous pressure values

Changing tire compound automatically selects all four tires.

#### Additional services

- Windshield tear-off
- Fast repair
- Remaining fast-repair availability
- Load next planned stop
- Restore the draft from actual simulator selections

The model rounds the requested amount up to whole liters, limited to the whole liters that fit at arrival. It recalculates service duration, reserve and feasibility with that amount. Only a feasible, future committed stop can populate the draft.

The draft carries the stop identity, plan revision, lap, fuel and tire choice. Changing the plan, crossing the target or losing feasibility blocks submission. The collector checks the stop again just before dispatch. Use **Use as manual draft** to take explicit responsibility for a different request. The draft preview lists changed services. A repair edit leaves untouched fuel amounts, including fractions, alone. Tire pressure and compound changes may require reapplying tire checkboxes.

The operator must then choose **Apply to car**.

### 5.4 Command confirmation system

Stint compares submitted selections against subsequent simulator telemetry.

Every command progresses through one of the following states.

| Status | Meaning |
|---|---|
| Pending | Waiting for dispatch or simulator feedback |
| Confirmed | Requested observable selections match subsequent SDK data |
| Partially applied | Only part of the request was confirmed |
| Unconfirmed | The request was dispatched without sufficient confirmation |
| Failed | Authorization, dispatch, session, or other requirements failed |

Commands have a two-second confirmation window.

The controller also checks for pressure clamping, changes made manually in the simulator, and outdated drafts.

It does not automatically retry partial commands or overwrite subsequent manual changes.

### 5.5 Pit-control safeguards

**Reasons Stint can block a request**

- Pit control has not been locally authorized.
- The request comes from an unauthorized identity.
- Telemetry is stale.
- The simulator is in replay.
- The driver is absent.
- The car is in its pit stall or its stall state is unknown.
- Active servicing is underway.
- Required channels are unavailable.
- The driver, car, or session has changed.
- Simulator selections changed since the draft was prepared.
- A planned draft is out of date or the committed stop is no longer feasible.
- Another command remains pending.

Authorization is revoked when Stint restarts, the session changes, the driver changes, remote access is disabled, or the designated engineer changes.

### 5.6 In-simulator private confirmation

After confirmation, Stint can send the driver a private iRacing chat message. The message can include these details.

- The identity of the operator
- Fuel quantity
- Tire selections
- Tire pressures
- Compound
- Tear-off selection
- Fast-repair selection

Chat delivery is tracked independently of pit-command confirmation.

### 5.7 Previously completed simulator validation

**Two-PC Practice test**

- Chevrolet Corvette Z06 GT3.R
- Indianapolis Road Course
- Private Tailscale connection
- Remote engineer authorization
- 50 liters of fuel
- Left-front and left-rear tires

Subsequent SDK observations confirmed the selections.

A separate parked-car test covered individual pressures, dry and wet compounds, tear-off, fast repair, and private chat confirmation.

**Race-mode Auto Fuel remains unverified in the simulator.** Its margin macro has no corresponding SDK readback. A reminder persists across subsequent requests and a collector restart until Auto Fuel is switched off in Stint or the session changes. Check the margin in the black box.

[Remote simulator acceptance documentation](../REMOTE_ACCEPTANCE.md)

[Back to contents](#stint-application-overview)

---

<a id="section-6"></a>

## 6. Live race history and recovery

Stint maintains persistent race records so engineers can reconstruct an event after it happens.

### 6.1 Saved race journal

- Player laps
- Player fuel consumption
- Lap eligibility and exclusion reasons
- Competitor laps
- Pit-road visits
- Pit durations
- Fuel stints
- Driver changes
- Environmental conditions
- Alerts
- Strategy revisions
- Connection gaps
- Pit-control authorization
- Pit commands
- Command outcomes
- Private confirmation delivery

### 6.2 History browser

The History worksheet allows you to select previous live sessions and inspect their records.

- Session selection
- Session status
- Saved player-lap table
- Fuel consumption history
- Observed pit counts
- Strategy revision counts
- Event-type filtering
- Chronological journal
- Loading older entries
- Uncovered-interval warnings

### 6.3 Automatic recovery

The collector creates checkpoints every 15 seconds and when significant events occur.

Environmental observations are journaled approximately every ten seconds.

**Recoverable data for a matching unfinished session**

- Previous race plan
- Lap history
- Fuel consumption totals
- Pit history
- Stint history
- Driver-time totals
- Previous alerts

The period between the last saved observation and reconnection is recorded as an uncovered interval. A saved race plan can resume when the checkpoint matches the session, its clock and file identity are consistent, and the plan and remaining stops pass validation. A plan that fails these checks stays in its original file. The collector starts a separate session with pit control off.

**History** lists a damaged checkpoint as **Unreadable session** with its short ID. An interrupted write in an otherwise readable journal produces an **Incomplete journal** warning with a count. Stint keeps readable events on both sides of the gap, preserves the original bytes, and loads up to 500 matching entries per page. The view holds up to 1,500 entries at a time.

Live charts retain a rolling window. Detailed post-session telemetry still requires disk logging and an `.ibt` recording.

[Back to contents](#stint-application-overview)

---

<a id="section-7"></a>

## 7. Spotter — Dedicated spectator workstation

Spotter is a separate worksheet designed around following a single car while spectating an iRacing session.

It addresses a particularly useful endurance-racing problem where the spotter can see information in the simulator's HUD that is unavailable through the normal player telemetry channels.

### 7.1 Camera-based car tracking

Spotter automatically follows the car selected by iRacing's camera.

If the camera target is unavailable, timing can fall back to the player car. Fuel readings wait for a confirmed camera target. A normal-speed spectator camera must be within two seconds of the live session clock.

- Driver name
- Car number
- Vehicle model
- Car class
- Class position
- Current lap
- Gap to the overall leader
- Last lap
- Best lap
- Track or pit status
- Remaining session time
- Recent lap history
- Leader's latest pace
- Most recent complete pit-road duration
- Available player or team incident count

The collector distinguishes a normal-speed spectator camera near live session time from historical replay playback.

### 7.2 Fuel recognition through screen capture

Spotter includes a local optical character recognition system.

1. Select **HUD capture** and then **Share iRacing window**.
2. Choose the simulator window.
3. Draw a rectangle around the fuel widget.
4. Include the fuel heading, remaining quantity, tank capacity, units, Usage heading and both usage rows.
5. Confirm the selected area.
6. Allow automatic recognition or manually refresh it.

Only the selected crop is passed to the local recognition endpoint.

The recognition system uses Windows' OCR engine through PowerShell.

- Remaining fuel
- Tank capacity
- Last-lap consumption
- Session-average consumption
- Displayed measurement unit

Both liters and US gallons are supported, with conversion to liters for calculations.

### 7.3 Frozen-frame and stale-reading detection

Treat the capture as experimental until you have checked it against the simulator clock and fuel display.

- Automatic refresh approximately every five seconds
- Manual refresh
- Fuel-reading age
- Fuel-source identification
- Stale-reading warnings
- Tank-capacity consistency checks
- Camera-target change detection
- Session-change detection
- Rejection of unavailable window frames
- Detection of unchanged fuel readings

For HUD projections the fuel quantity must decrease as the simulation clock and car advance. The collector tracks changes between browser updates. A switch of car, driver, collector, session or stint invalidates the old reading, even if the camera switches back. A refuel, pit visit, timing gap or replay also interrupts the estimate.

Stint checks the Usage column separately from the adjacent laps estimate. Conflicting units, duplicate headers, implausible drops and increases in fuel suspend projections. The time of the last capture attempt is separate from the age of the fuel used for the calculation. Identical images do not trigger another OCR call.

Repeated identical readings do not continually refresh the timestamp.

| Reading source | Validity period |
|---|---:|
| HUD recognition | 18 seconds |
| Manual entry | 120 seconds |

Automatic HUD recognition is restricted to the tracked player/team car. Switching to Manual cancels the request and releases the video track. Leaving the worksheet, hiding the page, losing timing or changing targets also stops sharing. Resume explicitly once the window and car are correct.

This mechanism reduces the risk of relying on a frozen simulator capture. Its actual screen-capture reliability still needs end-to-end verification.

### 7.4 Manual fuel entry

**Manual inputs**

- Fuel remaining
- Average consumption per lap

Manual entry is the default. Stint checks the entered values against the tracked team car’s tank capacity when available. Another car never inherits the team car’s tank size. A late OCR result cannot overwrite manual fuel. Both sources require live lap position.

### 7.5 Spotter pit-window calculator

The spotter can enter a desired pit lap and fuel reserve.

- Laps to empty
- Projected fuel remaining upon pit arrival
- Latest pit lap retaining the reserve
- Required average consumption to reach the selected stop
- Whether projected arrival fuel falls below reserve

The large number is the measured fuel at the displayed lap position. Estimated laps remaining accounts for progress since the reading. Projected arrival fuel uses the distance from that reading to the requested stop. The burn target divides the recorded amount by that distance plus reserve. An expired or suspect reading clears the range and pit estimates.

The current browser tab remembers the selected target lap only for the same collector, session, car, driver and stint. A reload requires a new fuel reading.

This is particularly useful for communicating fuel-saving targets to the driver during an endurance stint.

[Spotter guide](GUIDE.md#spotter-fuel) · [Spotter interface](../web/spotter.js) · [Freshness and calculations](../web/spotter-state.js) · [Fuel recognition implementation](../spotter_fuel.py)

[Back to contents](#stint-application-overview)

---

<a id="section-8"></a>

## 8. Telemetry recording and session management

### 8.1 Native iRacing telemetry import

Stint reads original iRacing `.ibt` files directly.

- Automatic detection of the standard iRacing telemetry directory
- OneDrive Documents telemetry directories
- Custom directories through `IRACING_TELEMETRY_DIR`
- Manual file selection
- Refreshing the available file list
- File-size display
- Modification timestamps
- Sorting by newest recording
- Browser uploads up to 1 GB

The detected-folder list displays up to 100 recent recordings.

The [optional recording watcher](GUIDE.md#watch-for-new-recordings) checks that list about every eight seconds while the page runs. It distinguishes recently modified, incomplete, unavailable, online-only and ready files. Scanning reads only the fixed 144-byte header of settled local candidates, checking it on every scan even when size and timestamps match. Windows files marked for offline recall stay unopened during discovery.

The toolbar counts recordings that become ready after watching starts. Choosing a local file checks its version before and after copying. A changed source requires a new selection. Readiness does not guarantee that all channels are valid. Detection never imports automatically. The file picker remains separate.

### 8.2 Native binary parser

The application has its own iRacing disk-telemetry parser.

- Telemetry file headers
- Recording timestamps
- Sampling frequency
- Channel definitions
- Native data types
- Channel units
- Sample offsets
- Session metadata
- Vehicle information
- Circuit information
- Setup metadata
- Environmental information

It validates file boundaries, sample counts, channel layouts, mandatory channels, and invalid numerical data.

Incomplete or corrupted recordings are rejected when they cannot be interpreted reliably.

### 8.3 Original recording preservation

Imported files are retained using SHA-256 content identifiers.

- Preservation of original numerical values
- Duplicate recording storage reuse
- File-integrity verification
- Reproducible measurements
- Original-sample access for AI
- Accurate cross-recording comparisons

The source `.ibt` file is left untouched.

If a retained recording is unexpectedly modified, original-evidence access is disabled when integrity verification fails.

### 8.4 Attaching older recordings

Older summary-only sessions can be upgraded by attaching their original recording.

**Compatibility checks for attached recordings**

- Car
- Circuit
- Configuration
- Recording time
- Sampling frequency
- Setup
- Simulator build
- Channel metadata
- Lap boundaries
- Existing chart traces

A successful attachment preserves the existing engineering brief and investigation history.

### 8.5 Session browser

**Recording list**

- Circuit name
- Setup label
- Best eligible lap
- Usable lap count
- Recording filename
- Import timestamp

Selecting a recording loads its associated telemetry, setup, conditions, findings, and engineering history.

The browser remembers the previously selected run. If a session index is missing, unreadable or older than its saved run, Stint reads the saved analysis and displays a notice. Listing a session leaves its files alone. Saving an edit refreshes the index.

### 8.6 Recoverable session removal

Imported sessions can be removed through a confirmation dialog.

Stint preserves a recoverable copy of the session and its associated saved data under `data/removed-runs`.

Original telemetry remains preserved, including recordings shared by multiple imports.

Open **Removed** above the session list or choose **Import telemetry → Removed sessions**. The second route also works when no active sessions remain. Restoring the saved analysis reuses its original ID, reconnecting earlier baseline references. A changed archive requires another review, and an existing active run or index with that ID blocks the restore. Missing original telemetry is reported separately so you can still recover notes and attach the matching file.

### 8.7 Reviewing an earlier import

Open **Run info** to see the analysis version, importer, lap rules, sampling rate, recording checksum and the corner profile revision used at import, when available. Unversioned runs keep their saved results. Attaching a recording to an older run checks the original import rules.

The `crossings-4` rules reject a jump within a lap larger than the greater of 3% of a lap or four times the average progress of a 15-second lap during the sample interval, capped at 50%. This screens for gross projection discontinuities. It cannot certify track limits. Older originals can still be reattached under their saved rules.

**Preview new analysis** reads the retained IBT and lists timing-line corrections, changes in eligible laps, the best and median times, and the status of manual exclusions. Starting with importer `ibt-3`, complete laps measure fuel from the opening sample to the next crossing. That closing sample also opens the next lap. The preview compares complete laps with identical sample ranges, shows how many fuel measurements changed and gives the largest absolute difference. Nothing is saved during preview. If the source run or corner profile changes before you save, preview it again.

**Save as new analysis** creates an independent run that shares the same original recording. It copies setup notes, test objectives and feedback. Exclusions transfer only when the recording checksum and exact start and stop sample indices match. You must review exclusions that cannot be matched. The original keeps its verdict, history and answers. The new copy starts untested. Use **Run info** to return to the previous analysis while it is still in the session list.

[Back to contents](#stint-application-overview)

---

<a id="section-9"></a>

## 9. Telemetry — Detailed lap analysis

The Telemetry worksheet is the main post-session data-analysis environment.

Its purpose is to investigate precisely what the car and driver were doing around a lap.

### 9.1 Lap selection and overlays

- A primary lap
- A reference lap
- No reference lap

The fastest eligible lap is selected automatically when loading a run, with another eligible lap chosen as the initial reference when available.

The lap selectors distinguish selected, reference, fastest, flagged, and excluded laps.

Keyboard navigation is supported.

### 9.2 Available telemetry charts

| Channel | Display unit | Application |
|---|---|---|
| Speed | km/h | Corner speed, braking, acceleration |
| Throttle | % | Application timing and modulation |
| Brake | % | Braking points, peak pressure, release |
| Steering-wheel angle | Degrees | Steering demand and corrections |
| Yaw rate | Degrees/s | Vehicle rotation |
| Lateral acceleration | m/s² | Cornering acceleration |
| Longitudinal acceleration | m/s² | Braking and acceleration performance |
| Fuel level | Liters | Fuel progression |
| Ride heights | Millimeters | Platform movement at each corner |
| Time delta | Seconds | Time gained or lost |

Speed, throttle, brake, an additional selectable channel, and time delta form the main chart stack.

The ride-height selection displays four individual traces for the selected lap.

- LF
- RF
- LR
- RR

The [channel catalog](GUIDE.md#inspect-a-recorded-channel) extends this fixed stack with a searchable list of the verified recording's headers. Open it from Telemetry or Channels. Inspect a numeric scalar for the selected and reference laps in the current distance range. The preview reports the recording rate, native type and element count, raw and display units, valid samples, invalid readings, timing gaps and original sample indices at the extremes. It distinguishes arrays, text, missing recordings and empty ranges. Unknown units stay raw. No reimport is required for retained originals.

[Four wheels](GUIDE.md#inspect-four-wheels) opens from Telemetry, a suspension channel in the catalog or an active Lap comparison. Inspect the four signed damper velocities, four ride heights, brake, throttle and steering together. Each lap retains its own sample numbers and clock. Click an extreme to inspect its original tick, switch from distance to event time and step through the motion. The track marker follows the active lap distance on the selected map. The inspector keeps missing channels labeled and leaves the underlying worksheet unchanged.

Switch to [Platform](GUIDE.md#review-platform-motion) without losing the active sample. Seven calculated traces show front, rear and overall mean ride height, rear minus front, right minus left at both axles and the difference between diagonal pairs. Choosing a trace exposes its equation and original inputs on both laps. Only required inputs determine validity. Recorded pitch and roll have separate degree traces. Driver inputs can be added for context.

Switch to [Dampers](GUIDE.md#compare-damper-histograms) for four signed velocity histograms over the same distance or event-time window. Each lap uses its own elapsed seconds and shares the same bins and percentage scale. Choose a bar to see when each wheel was in range, then jump to those intervals. Check excluded time and both tails before comparing laps. [Impacts](GUIDE.md#review-a-disturbance) groups candidate disturbances for each wheel and flags isolated height spikes separately. Choose an event to inspect shaft velocity, shock travel, ride height, vertical acceleration, brake, throttle and steering. Jump from approach to onset, peak and recovery. Compare other eligible passes at the same distance, including those with no trigger inside the band. Driver changes describe timing and do not establish intent. [Views](GUIDE.md#save-views-and-export-evidence) stores named revisions with trace order, scale settings, visible groups, active calculation, bin width, cursor and event context. Matching recordings reopen saved laps. On another file the inspector keeps the current laps and locates the saved position by distance. **Export JSON** captures the active settings, measurements, sample ranges, comparison and supporting evidence. At a gap the exported cursor is null. A mapped impact view keeps the saved wheel traces even if the trigger is absent. See the [v0.8 audit](RELEASE_CANDIDATE_08.md) for verification and remaining checks.

### 9.3 Synchronized chart inspection

Moving the cursor across a chart updates the other linked charts at the same lap-distance percentage.

- Shared crosshair
- Simultaneous channel values
- Selected and reference values
- Circuit-position marker
- Current corner identification
- Distance-percentage readout

For example, you can inspect exactly where reduced braking coincided with increased steering demand and a change in time delta.

### 9.4 Original-sample chart statistics

| Symbol | Measurement |
|---|---|
| ▼ | Minimum |
| ▲ | Maximum |
| ◆ | Arithmetic average |

Statistics update with the visible distance range.

They are calculated independently for the displayed laps or channels using the retained original samples.

- Valid sample count
- Invalid sample count
- Calculation method
- Interpolation details where applicable
- Display units
- Lap eligibility

Telemetry and Lap comparison read the selected distance range from the retained IBT. Check the rate and display mode above the plots.

| Mode | What the line represents |
| --- | --- |
| Min/max | The low and high original samples in each horizontal interval, in acquisition order. Short peaks remain visible. |
| Native | Every recorded sample in the selected range. Time delta still interpolates the reference by distance. |
| Summary only | A saved preview. Attach the matching recording to inspect the originals. |

Select **▼** or **▲** to zoom to roughly one second either side of that reading. The linked cursor shows the original sample index, so you can compare a suspension dip with brake application at the same instant. Missing readings and discontinuities break the recorded line. Choose **Full lap** to return to the whole lap.

The mean, minimum and maximum use all finite samples in the requested range. At full-lap zoom the cursor follows a displayed point. Zoom to Native for readings between displayed points.

### 9.5 Time-delta analysis

The application aligns laps by distance around the track.

$$
\Delta t(d)=t_{\text{selected}}(d)-t_{\text{reference}}(d)
$$

- Positive delta means the selected lap is slower.
- Negative delta means the selected lap is faster.
- A rising delta indicates time loss.
- A falling delta indicates time gain.

Only complete laps support elapsed-time comparison.

### 9.6 Circuit navigation

- Recorded GPS outline
- Start/finish marker
- Numbered corners where validated
- Current chart cursor position
- Selectable corner references
- Zone buttons
- Corner-focused chart zoom
- Full-lap reset

Selecting a corner focuses the telemetry charts on that section.

[Back to contents](#stint-application-overview)

---

<a id="section-10"></a>

## 10. Corner mapping and circuit calibration

Stint contains a configuration-specific corner mapping system.

### 10.1 Built-in validated circuits

| Circuit | Track ID | Configuration | Numbered corners |
|---|---:|---|---|
| Indianapolis Motor Speedway | 448 | Road Course | T1–T14 |
| Watkins Glen International | 434 | Boot | T1–T11 |
| Daytona International Speedway | 192 | Road Course | T1–T12 |

[Daytona](GUIDE.md#daytona-road-course) uses separate T9 and T10 rows for the Le Mans Chicane. The GPS outline is a simplified median of three driven paths. References and section edges are editable.

Watkins Glen additionally includes the Bus Stop as a separate named lap-comparison section.

- Reference map sources
- Source checksums
- GPS geometry
- Travel direction
- Corner numbering
- Entry distances
- Reference distances
- Exit distances
- Revision identifiers

### 10.2 Automatic driving-zone detection

When a validated track profile is unavailable, Stint can generate approximate driving zones.

**Detection inputs**

- Absolute steering-wheel angle above 18 degrees
- Brake application above 10%
- Grouping of nearby active regions
- Minimum zone-length filtering
- Additional approach and exit distance

These regions are labeled as estimated zones.

They allow useful analysis on configurations without a matching profile, without inventing official corner numbers.

### 10.3 Corner-map editor

You can create and revise numbered maps through the interface.

- Entry percentage
- Reference percentage
- Exit percentage

These can be adjusted numerically or by dragging handles on the circuit map.

- Adding corners
- Assigning sequential turn numbers
- Entering a reference-map title
- Supplying a source URL
- Confirming the numbering against the source
- Saving profile revisions
- Resetting to a built-in profile

Corner reference points are approximate navigation anchors. They do not automatically establish the car's physical apex.

The application also checks recorded GPS geometry against existing profiles to detect configuration mismatches.

[Back to contents](#stint-application-overview)

---

<a id="section-11"></a>

## 11. Lap comparison — Cross-recording analysis

This is one of the most technically developed areas of Stint.

It allows you to compare two specific laps from separate recordings, including different setup revisions or drivers.

![Stint comparing Corvette baseline and v5 laps at Indianapolis](media/indy-best-lap.png)

*Recorded Indianapolis comparison. See the [full example](../examples/indy-8-hour/README.md) for the matched laps and CSV measurements.*

### 11.1 Independent recording selection

The comparison contains two independent slots.

- Selected recording and lap
- Reference recording and lap

Each slot supports importing a new recording, selecting an existing recording, or attaching a missing original.

The selections are independent of the main Telemetry worksheet and are remembered locally.

- Car
- Circuit configuration
- Recording date
- Starting fuel
- Track temperature
- Ambient temperature
- Exclusion warnings

### 11.2 Compatibility validation

Both recordings must use the same track ID and configuration.

Different cars are permitted with a warning.

The comparison requires complete laps and original recordings.

It rejects alignment when it detects invalid distance progression, backward movement, large sampling gaps, or invalid lap boundaries.

Complete flagged laps remain available for deliberate inspection.

### 11.3 Automatic corner and straight segmentation

The application divides the entire circuit into non-overlapping corners and straights.

1. A saved comparison map.
2. A confirmed circuit profile.
3. Automatic steering and brake detection.
4. A manually edited draft.

Straights automatically fill the gaps between corner definitions.

Sections that cross the start/finish line can be represented as one combined segment.

The entire lap is accounted for exactly once.

### 11.4 Time gained and lost by segment

Every segment receives a selected time, reference time, and signed difference.

- Largest time losses
- Largest time gains
- Largest absolute differences
- Circuit order

The segment times must reconcile to the full-lap difference.

$$
\sum_{i=1}^{n}\Delta t_i=\Delta t_{\text{lap}}
$$

The segment calculations use original timestamps aligned at common distance boundaries.

### 11.5 Detailed segment measurements

Selecting an individual segment opens a measurement table.

| Measurement | Selected | Reference | Difference |
|---|:---:|:---:|:---:|
| Segment time | ✓ | ✓ | ✓ |
| Entry speed | ✓ | ✓ | ✓ |
| Exit speed | ✓ | ✓ | ✓ |
| Minimum speed | ✓ | ✓ | ✓ |
| Maximum speed | ✓ | ✓ | ✓ |
| Maximum brake application | ✓ | ✓ | ✓ |
| Braking duration | ✓ | ✓ | ✓ |
| Coasting duration | ✓ | ✓ | ✓ |
| Full-throttle duration | ✓ | ✓ | ✓ |
| Original sample count | ✓ | ✓ | — |

The pedal-duration definitions are explicit.

- Braking requires more than 5% brake.
- Coasting requires both pedals below 2%.
- Full throttle requires more than 95% throttle.

### 11.6 Cross-recording telemetry overlays

- Speed
- Throttle
- Brake
- Steering
- Cumulative time delta

You can zoom into a segment or manually enter a distance-percentage range.

Shared cursor movement updates both laps, the corresponding map locations, and the driving-line close-up.

### 11.7 GPS driving-line comparison

When valid position data is available, both laps are drawn geographically at the same scale.

- Selected driving line
- Reference driving line
- Independent line visibility
- Pan
- Zoom
- Fit circuit
- Highlighted selected segment
- Shared cursor location
- Driving-line close-up
- Distance scale in meters
- Path separation at equal lap progress
- Whole-segment fit

**Differences to investigate**

- Corner-entry positioning
- Turn-in location
- Minimum-speed location
- Corner radius
- Exit positioning
- Use of available track width

At Indianapolis, selecting Turn 11 moves the close-up to 68% of the lap. The blue v5 marker and white baseline marker are **2.73 m apart** at that point. Move the cursor over a trace to follow the two cars through the rest of the corner.

![The recorded driving lines for Indianapolis Turn 11, with markers at the same lap distance](media/indy-turn-11.png)

[View the circuit map](media/indy-gps-map.png) · [Inspect the data for these laps](../examples/indy-8-hour/README.md) · [USGS and USDA aerial imagery](https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer)

GPS separation is a visual engineering aid. It cannot establish surveyed pavement boundaries or exact tire placement.

### 11.8 Aerial photography integration

The application can overlay the recorded driving lines onto georeferenced aerial imagery.

The current implementation uses USGS/USDA NAIP imagery for the continental United States.

- Circuit-wide aerial imagery
- Detailed corner close-ups
- Geographic alignment
- Local image caching
- Offline reuse
- Source attribution
- Retry after failed downloads
- GPS-only fallback

The imagery request uses the circuit's geographic bounding box. Original lap samples are not uploaded to the imagery service.

Real-world pavement and curbs can differ from the simulator's representation.

### 11.9 Editable comparison segments

Engineers can customize the segmentation independently of the numbered analysis map.

- Rename segment
- Add corner
- Delete corner
- Adjust start and end percentages
- Drag boundary handles
- Define finish-crossing sections
- Apply changes temporarily
- Save for the current track configuration
- Reset to the original mapping

Up to 100 corner zones are supported, with overlapping definitions rejected. Stint keeps an unsaved draft per layout in the browser tab. Changing laps shows the saved segmentation first. Choose **Restore draft** to resume your edits. A changed profile or comparison map must be reviewed before saving over a newer revision.

[Back to contents](#stint-application-overview)

---

<a id="section-12"></a>

## 12. Stint — Pace consistency and lap quality

The Stint worksheet evaluates the entire recorded run.

### 12.1 Session summary

- Fastest eligible lap
- Median eligible lap
- Sample standard deviation
- Fastest-to-slowest spread
- Number of usable laps
- Total recorded lap segments
- Initial track temperature
- Best-lap identity

Median pace is especially useful during setup development because a single exceptionally fast or slow lap has less influence on the result.

### 12.2 Lap progression

The progression graph plots eligible lap times throughout the run.

**Patterns worth investigating**

- Warm-up behavior
- Increasing confidence
- Inconsistent pace
- Progressive slowdown
- Potential late-stint performance changes
- Outlier laps

The graph cannot independently establish whether a slowdown came from tires, fuel, traffic, conditions, or driving.

### 12.3 Lap table

- Inclusion checkbox
- Lap number
- Lap time
- Starting fuel
- Track temperature
- Eligibility status
- Exclusion reason

You can manually exclude otherwise eligible laps affected by traffic, mistakes, or unrepresentative conditions.

Changing eligibility updates the run summary, findings, and applicable comparisons.

### 12.4 Automatic lap filtering

**Automatic checks**

- Partial laps
- Outlaps
- Discontinuous laps
- Abnormally short segments
- Telemetry gaps
- Pit-lane activity
- Off-track activity
- Incident-count increases
- Backward clock movement
- Session changes
- Lap-counter resets
- Caution, yellow or red flags when recorded
- Disagreement between the recorded crossing interval and a simulator lap result

Flagged laps cannot be manually promoted into the clean-lap population.

#### Timing-line edge cases

A single `LapDistPct` sample can fall just below 0 on the new lap or reach or slightly exceed 1 on the previous lap. The maximum correction is 0.00005 of a lap on either side. Stint checks the lap increment, completed-lap counter when available, adjacent samples, session and time continuity. A finish overshoot also requires the completed-lap counter and forward travel on both sides. Two out-of-range samples at the same crossing fail this check. Each affected lap must also match its own simulator time. The result may arrive up to five seconds after the line. The tolerance is the larger of 0.12 seconds and two sample intervals.

The derived distance axis places a corrected opening sample at zero and a corrected closing sample just below 100%. The measured finish time stays at 100%. The IBT, original sample indices and numerical evidence rows keep the recorded value. **Stint** marks corrected boundaries. A correction leaves other flags and manual exclusions in place. Gaps longer than the larger of 0.5 seconds and three sample intervals break continuity, including at the finish.

[Back to contents](#stint-application-overview)

---

<a id="section-13"></a>

## 13. Conditions — Environmental analysis

The Conditions worksheet provides historical environmental context for each recording.

### 13.1 Recorded environmental data

| Channel | Information |
|---|---|
| Air temperature | Ambient temperature |
| Track temperature | Recorded track temperature |
| Crew track temperature | Separate crew-reported measurement |
| Wind speed | Wind magnitude |
| Wind direction | Recorded direction |
| Relative humidity | Atmospheric humidity |
| Precipitation | Rain intensity |
| Track wetness | Surface wetness category |

Available channels retain starting, ending, minimum, and maximum measurements.

The interface displays condition cards and identifies unavailable channels explicitly.

### 13.2 Environmental timelines

- Temperature channels over elapsed session time
- Wind speed over elapsed session time
- Track wetness over elapsed session time

These can help determine whether two nominally comparable runs experienced significantly different conditions.

### 13.3 Session metadata

- Sky conditions
- Track rubber state
- Simulator build
- Recorded session weather values
- Session type

Recorded telemetry and session metadata remain separately identified.

### 13.4 Manual context

**Manual condition notes**

- Tire age
- Traffic
- New or used tires
- Track evolution
- Unusual weather
- Driver observations
- Other experimental differences

The comparison engine warns when manual context requires review.

[Back to contents](#stint-application-overview)

---

<a id="section-14"></a>

## 14. Setup — Garage configuration inspection

Stint extracts the car setup stored in the telemetry's session metadata.

This allows you to inspect actual recorded values instead of relying entirely on setup filenames.

The available settings depend on the car. The following groups illustrate the range of recorded fields.

#### Tires and alignment

- Starting pressures
- Hot-pressure readouts
- Temperature readings
- Tread remaining
- Camber
- Toe

#### Suspension and platform

- Spring rates
- Torsion bars
- Pushrod lengths
- Ride heights
- Heave springs
- Anti-roll bars
- Corner weights
- Cross weight
- Suspension deflections

#### Dampers

- Low-speed compression
- Low-speed rebound
- High-speed compression
- High-speed rebound
- Other available damper adjustments

#### Aerodynamics

- Rear wing
- Aero balance
- Aero calculator reference heights
- Lift-to-drag calculations
- Other car-specific aero settings

#### Drivetrain and electronics

- Differential preload
- Differential ramp angles
- Clutch plate settings
- Traction-control adjustments
- ABS adjustments
- Brake bias
- Brake migration
- Fuel load
- Other exposed driver controls

The application dynamically flattens and groups the nested setup structure in the recording. Its coverage depends on the vehicle and simulator metadata.

A setup snapshot may represent the configuration at the end of logging. Stint cannot guarantee that every lap was driven with every value shown in that snapshot.

[Garage sheets](GUIDE.md#import-garage-sheets) imports iRacing HTML exports and compares two revisions or an export against an attached recording. The viewer shows internal titles, filenames, a checksum prefix and exact values. It separates fuel and recognized readouts from candidate settings. Multiple tire readings and deflection ranges stay together. Equivalent numeric strings with identical units, including signed zeros, count as equal. Unmatched fields stay visible separately.

The importer expects standard iRacing headings and underlined values. Repeated section and field combinations are ambiguous and block comparison. The app cannot confirm when settings were applied. Direct `.sto` editing and automatic garage writing remain unavailable.

[Back to contents](#stint-application-overview)

---

<a id="section-15"></a>

## 15. Compare Stints — Setup experiment evaluation

Open the test run and select a baseline. Stint checks both recording IDs, the simulator car and circuit IDs, and the layout before showing a setup delta. A missing car or circuit ID, a different car or configuration, or the same run on both sides blocks the comparison. For different cars on the same layout, use [Lap comparison](#section-11).

Two imports of one recording can show how exclusions or analysis rules affect the result. Stint requires distinct original recording identities and eligible laps on each side before you can save **Keep the change** or **Revert the change**.

### 15.1 Pace comparison

- Best lap
- Median pace
- Best-lap difference
- Median-pace difference
- Sample variation
- Number of eligible laps

The displayed sign convention is current minus baseline. A negative median means the test run was faster. The table includes the median starting fuel and track temperature from eligible laps with recorded values. **Inspect included laps** shows the lap times, manual exclusions, flags, condition notes and timing-line corrections on each side. Hover over a lap for its session, lap ID and original sample range when available.

#### Matched laps

The second comparison uses unique lap pairs. It requires distinct recording checksums, a shared known simulator build and matching analysis, importer and eligibility versions. The worksheet removes flagged and manually excluded laps, then checks three recorded conditions.

- Starting fuel differs by at most 1 L.
- Median track temperature differs by at most 2 °C.
- Both median wetness readings have the same integer category from 1 to 7. A median can hide changes within a lap.

Stint first finds the largest possible set of pairs. Among those sets it minimizes the sum of absolute fuel and temperature gaps divided by their respective tolerances, rounded to millionths per pair. Lap times play no role. Each lap is used at most once per comparison. A lap can therefore miss out even if it has a possible partner. Missing measurements, insufficient overlap and workloads beyond the matching limits have explicit explanations.

The headline above this section compares whole-run medians. **Matched laps** reports the median of the individual paired deltas, the number quicker and, from two pairs onward, the median absolute deviation and range of medians obtained by omitting one pair at a time. This range describes sensitivity to individual pairs. It cannot quantify uncertainty across independent sessions. A single pair has no spread estimate.

Tire history, rubber, air, wind, traffic, cockpit changes and driver adaptation remain uncontrolled. Cross-run traces still use the best eligible laps. Saved decisions retain the existing whole-run evidence. Pairing is recalculated when comparing. The [offline inventory](GUIDE.md#reproduce-comparisons-from-original-recordings) can preserve a separate automatic comparison of original files.

[Matched corner comparisons](GUIDE.md#compare-matched-corners-and-export-an-experiment) measure every matched pair with the original Lap Comparison timing and pedal rules on one common segment map. A saved map takes priority over a profile confirmed for both runs. Without either, the other checks remain available. A discrepancy beyond the stored timing precision or an invalid crossing removes that pair from segment statistics. The full partition reconciles per pair, including sections that wrap through the finish. Individual segment medians can come from different pairs.

The local HTML experiment report records the setup differences, active checks, pair selection, missing evidence, segment changes, boundaries, revision and source identities. It captures the comparison at export time. It does not change a saved decision or establish causation.

[Controlled tests](GUIDE.md#plan-a-controlled-setup-test) use two new sessions with two recordings each. The planner exports either a baseline repeat or one recorded change in reversed order across sessions. The offline scorer checks the frozen settings, evidence and schedule before comparing lap times. It reports provisional and fully documented tire comparisons separately, with session spread, reversal and run-order effects.

[Experiment library](GUIDE.md#use-the-experiment-library) stores plans and scored results locally in Compare Stints. Save from the planner or import a plan. Pick four newer recordings, score from the originals and compare telemetry-only and service-documented pairs. Results show session medians, sensitivity to order, reversals, per-lap differences and exclusions. Previous evidence snapshots stay available for inspection and export. Repeated scoring of identical files and service evidence reuses the existing result.

[Pre-session checks](GUIDE.md#run-pre-session-checks) give each saved experiment a run sheet, acquisition checklist and rehearsal using a historical IBT. Check the channel, setup, session and tire evidence before reserving new recordings for scoring. Manual confirmations are exported on request and reset on reload.

[Post-run verification](GUIDE.md#verify-runs-and-resume-an-experiment) checks one to four new recordings against the frozen run order and keeps progress snapshots separate from scored results. Resume or export a saved revision, review matched pair counts and see which setup comes next without exposing the pace comparison. Stint can find an identical reimport by content. When scoring a verified four-run selection, it requires the original contents and the tire record versions from that check. A manual selection uses current evidence.

[Same-setup drift](GUIDE.md#check-against-same-setup-drift) compares a saved crossover with a matching earlier A/A result. Stint checks eight distinct recordings in four chronological sessions, separates telemetry and tire-documented evidence, and reports how the comparison changes when each session loses one pair. Export retains the selected result IDs.

[Cross-event repeatability](GUIDE.md#check-repeatability-across-events) groups exact candidate signatures by verified original event ID. It pools matched laps within each event and compares the event medians, reporting direction counts, median absolute deviation and sensitivity to removing one event. It requires two events containing both setups with comparable laps. Selecting the same settings instead measures drift against a common earliest reference. The local experiment export includes the last loaded event summary. The automatic inventory also lists repeated settings and recurring comparisons using original lap eligibility.

#### Offline circuit reference

The [circuit reference tool](GUIDE.md#build-an-offline-circuit-reference) uses original latitude, longitude and altitude at simulator distance fractions. It converts GPS to a local metric frame using WGS84 radii at a shared origin. It brackets both timing-line crossings and interpolates the position and time. An isolated equal timestamp inside the lap is retained only if the simulator tick advances by one and distance increases. Clock reversals, unresolved ties, breaks between sessions, excessive gaps and incomplete crossings are excluded.

The reference takes a coordinate median within each known event and then across groups. Each recording with an unknown event forms a separate group for this calculation. These groups cannot establish independence. The tool blends the two crossing endpoints to their midpoint over the 50 m on each side of the line. It records the original gap and maximum applied correction. Spacing is nominal, based on track length. The distance axis sums the actual 3D chord lengths.

Lateral offsets are relative to the local tangent at the same simulator distance fraction. The report measures residual longitudinal misalignment and estimates signed planar curvature and grade with a nominal 10 m half-window. Percentile offsets describe observed paths. They do not identify legal edges, road banking or usable curbs. A separate linear clearance check tests interior boundary knots on supplied geometry. Applying it to a real lap still requires verified bounds and an appropriate car footprint.

#### Straight-line development replay

The [offline replay](GUIDE.md#replay-straight-line-maneuvers) selects continuous, low-lateral-acceleration windows from eligible laps. The prototype uses at least one second of data, initial speed of at least 20 m/s, absolute lateral acceleration at most 1.8 m/s², and either heavy throttle, braking or both pedals released. Invalid intervals, repeated timestamps and gaps split windows.

Fitting uses one recording to estimate loaded RPM per unit speed by gear. The model searches a grid of rolling and quadratic resistance coefficients. At each combination it fits effective specific wheel power and braking response to mean speed change per second, rejecting out-of-bounds results. The flat replay uses only initial speed, elapsed time, recorded gear and pedal inputs. The drive term rises with inferred RPM below an assumed 5,800 RPM knee, then uses constant effective power. Drive is capped at 11 m/s² and interrupted in neutral and under braking. The baseline assumes flat ground, still air and constant effective mass. Actual ABS activity, bias and ABS settings are recorded for diagnosis. The model does not simulate brake modulation, slip, cornering or gear selection.

With `--grade-from`, a third recording supplies a closed path and grade at 2 m nominal intervals. The simulator uses the initial lap fraction once, then looks up grade at the distance it has integrated along the path. An uphill grade of *q* subtracts *gq / √(1 + q²)* from acceleration. The first comparison holds all flat-road coefficients fixed. A second fit removes the time-weighted gravity contribution on the training windows before estimating resistance, power and braking. Only shared windows and available crossings count toward paired errors. The report includes source and profile checksums, geometry coverage, signed gravity contribution and error changes for both comparisons. A driven path includes vehicle motion and line choice, so it can differ from the road surface.

The output records speed drift, integrated distance drift and the location of a 10 m/s speed reduction. Its distance reference integrates recorded speed, so independent position validation remains open. Replays also report the endpoint range across fits within 5% of the best training error. This is a sensitivity check, not a statistical confidence interval. Separate summaries group results by initial speed, starting gear, lap fuel and whether a gear change occurred. No optimizer consumes the prototype.

#### Brake-response experiment

The [offline experiment](GUIDE.md#test-brake-response) reuses the longitudinal model, geometry split and braking selection. It compares the original coefficient with a new instantaneous gain, a one-sample delay and a first-order response over a 0–80 ms grid in 5 ms steps. It integrates effective demand within each sample interval with constant pedal input. A half-second of earlier pedal history initializes the response. Gaps, tied timestamps and missing prior samples exclude a window.

For each candidate, fitting removes the integrated resistance and gravity terms on the training recording and estimates a single gain from speed loss at five fixed times in the first second. Evaluation uses the initial speed and position, elapsed time and pedal history. Recorded ABS activity and in-gear throttle overlap are diagnostic. All four cases assume no drive during these braking windows. A fitted time constant is an effective model parameter. The study does not measure hydraulic delay or determine how much grip remains.

#### Speed-dependent braking

The [USP transient race-car model, Appendix A](https://sites.usp.br/ldsv/wp-content/uploads/sites/1453/2024/07/Douglas-Bonfim-Transient_model_based_laptime_simulation_of_a_race_car-compressed.pdf#page=97) treats pedal-dependent brake torque and aerodynamic forces separately. [Rob Smedley’s explanation of braking in Formula 1](https://www.formula1.com/en/latest/article/rob-smedley-explains-how-the-new-aws-braking-performance-graphic-works-and.3A8cnQLZGXFbMjCR2fFBnB) describes the extra braking capacity available under high downforce. These motivate the experiment. All fitted coefficients come from the training recording.

The [optional study](GUIDE.md#test-speed-dependent-braking) limits the effective braking term to `min(gain × demand, base + extra × (speed / 60)²)`, with speed in m/s and acceleration in m/s². Ground speed stands in for relative airspeed. Rolling resistance, drag and grade act separately. This assumes an empirical ceiling and leaves load transfer, brake balance, tire state and ABS dynamics unresolved.

All three additional models share the early response time constant. For the full braking window, the fitter removes integrated grade and resistance using training measurements. It then minimizes the time-weighted squared error in cumulative brake-induced speed loss, weighting each window equally. The search covers gains of 12–32 and base limits of 8–20 in steps of 0.5, plus 0–12 in steps of 1 for the added limit at 60 m/s. Simpler cases win ties. The report includes grid boundaries and refits after removing each lap where at least three windows remain.

Replay computes the ceiling from predicted speed after initialization. Recorded speeds enter scoring and the subsequent range breakdown. A good fit to integrated training losses can still lead to large endpoint errors during replay. This study stays separate from Tire Use and Perfect Lap.

#### Brake pressure and ABS diagnostics

The [channel study](GUIDE.md#diagnose-brake-channel-timing) fits a shared delay of zero to three native samples and a separate scale in bar for each brake line. Least squares through the origin gives each training window equal weight. The selected lag minimizes combined pressure RMSE. A matching sample interval is required. A one-tick alignment can reflect telemetry timing, so it does not establish hydraulic delay.

Five additional cases fit a single gain to cumulative braking speed loss over the full window. They share resistance, grade and eligible windows. The pedal-only cases use current or lagged input. Three diagnostic cases substitute mean line pressure divided by 200 bar, multiply current pedal demand by the recorded `BrakeABScutPct`, or multiply normalized pressure by that factor. This tests one interpretation of the channel. The 200 bar scale is a normalization and supported input bound. The reported gain absorbs that scale. These cases require measured outputs during replay. The virtual driver cannot use them as predictions.

Release starts at the first drop of at least five percentage points from peak pedal sustained for 100 ms after the peak. The report gives speed error at that point and the change in signed error through the end of the window. Some windows stop before the driver fully releases the pedal. The study still assumes zero drive under braking.

Training start positions form groups spanning at most two percentage points of lap distance. Each window joins the nearest median within two points, otherwise it stays unassigned. These zones describe the selected maneuvers and do not use official turn numbers. Counts separate windows with raw throttle above 1% in a forward gear from those without. The median of `1 − wheel speed / car speed` at each wheel is descriptive. Effective rolling radius, contact-patch slip, individual tire forces and available grip remain unresolved.

To check whether a rolling-speed reference is feasible, the same report scans eligible laps for at least 0.5 s in one forward gear at 30 m/s or faster with absolute lateral acceleration at most 1.8 m/s², both brake inputs at most 1%, positive wheel speeds and no ABS indication. Coasts require both throttle channels at most 1%. Powered intervals require both at least 95%. Lap boundaries, shifts, invalid samples and clock discontinuities split the windows. The report includes the subset lasting at least one second. These are candidate observations, not a fitted rolling radius.

#### Rolling-speed evidence

The [rolling study](GUIDE.md#check-wheel-speed-references) compares recorded wheel speeds to vehicle speed. Gillespie, *Fundamentals of Vehicle Dynamics*, revised edition, chapter 10, p. 282, equation 10.1, uses wheel angular velocity and effective rolling radius to define braking slip. Here the available wheel channels are already in m/s. Stint reports the dimensionless channel difference `1 − wheel speed / vehicle speed`. Positive values mean the wheel channel is slower. This cannot independently recover radius, true slip or tire grip. Coasting in gear can still include engine braking.

The study reuses the straight-window screen above. It splits windows where any absolute brake-line pressure exceeds 0.0001 bar or is invalid, then reapplies the half-second minimum. This provisional numerical tolerance accommodates tiny signed values around zero. A sensitivity table repeats the coast count at 0.01, 0.1 and 0.5 bar. It does not alter which observations enter the analysis.

Each uninterrupted stretch in a 5 m/s band must last at least 0.25 s. Stint computes a median for each wheel in that stretch and takes the median of repeated stretches within one lap, gear and band. Each qualifying lap then gets one vote. The training median and median absolute deviation require three distinct laps. This is a support rule, not a confidence interval. The control uses the median across supported training cells per wheel. Both controls and the band-specific estimate use exactly the same scored lap bands. Missing support stays explicit. Coast and powered data never share estimates. These diagnostics do not feed the forward solver.

#### Combined tire force benchmark

Stint has an optional [offline bench experiment](GUIDE.md#run-the-tire-bench-study) for processed dry-asphalt curves published by Karlsruhe Institute of Technology. It compares independent pure forces, an ellipse cap, smooth weighting and [two generations of contact-patch brush models](TIRE_RESEARCH.md#brush-v2) against withheld combinations of cornering with braking and traction. It isolates sliding direction and post-peak force loss, checks repeat sensitivity and excludes inputs beyond the common measured range. The [research notes](TIRE_RESEARCH.md) explain coordinate checks, data access, force calculations and what is missing for iRacing validation. [Brush V3](TIRE_RESEARCH.md#brush-v3-and-cross-load-validation) withholds a complete load and compares proportional scaling with fitted load sensitivity in peak force, stiffness or both. The benchmark runs independently of the app and contains no preloaded tire data.

[Brush V4](GUIDE.md#replay-brush-v4) replays rolling intervals at a fixed vertical load. Separate longitudinal and lateral effective slip states persist across commands. The signed force, sliding fraction and moment come from the brush at the updated state. A side-by-side instantaneous calculation shows how much the lag changes the result. The optional observation columns affect scoring only. The replay requires externally supplied relaxation lengths and remains outside vehicle predictions.

[Brush V5](GUIDE.md#replay-brush-v5) carries those slip states through changing vertical loads. It blends adjacent static responses and can estimate two constant lengths from independent pure-axis runs before evaluating a separate maneuver. [Published transient experiments](TRANSIENT_TIRE_RESEARCH.md) provide a check on load trends. Physical calibration remains open.

[Brush V6](GUIDE.md#replay-brush-v6) couples two carcass deflections to the contact patch. It compares changing-load forces with V5 and the steady brush and checks numerical convergence. Patch length, stiffnesses and damping remain experimental inputs.

[Brush V7](GUIDE.md#identify-brush-v7-parameters) estimates those four inputs using separate training and evaluation maneuvers. The report includes local sensitivity per parameter, observable directions per run and jointly, fit limits, error history and held-out force errors. Measured transient validation remains outstanding.

[Brush V8](GUIDE.md#profile-brush-v8-timing) refits the four parameters at each proposed clock offset. It reports which delays fit nearly equally well and how the parameters move across those delays. Local standard errors and correlations assume a fixed delay and known independent force noise. A separate maneuver checks predictions against a zero-offset control. The experiment cannot establish sensor latency independently of the tire model.

[Brush V9](GUIDE.md#compare-brush-v9-sensors) compares proposed sensor responses against a raw control. Each force axis can have its own clock drift, delay and digital filter. Each hypothesis refits tire parameters using identical original rows, then predicts an independent maneuver. Reports separate axis errors, unresolved fits and near ties. The ranking depends on the proposed instruments and the underlying static tire curves.

[Brush V10](GUIDE.md#calibrate-brush-v10-sensors) fits sensor timing from independent markers and filter response from bench steps. Separate checks gate the frozen instrument before tire fitting. The study reports held-out force residuals by axis, compares raw and clock-only controls, and distinguishes failed calibration, missing evaluation data and force mismatch. Demo results are synthetic.

[Brush V11](GUIDE.md#propagate-brush-v11-uncertainty) uses centered clock perturbations and step-response uncertainty to refit the tire. It reports the separate contributions of calibration and training-force noise to parameter and prediction uncertainty. The original V10 error checks stay in effect. A failed perturbation leaves the budget unavailable.

[Brush V12](GUIDE.md#check-brush-v12-coverage) moves both force clocks together for common reference errors. A repeated synthetic experiment compares independent and shared-clock uncertainty bands on the same fitted outputs, counts failed fits separately and reports sampling error across trials.

[Brush V13](GUIDE.md#check-brush-v13-convergence) traces failed fits, retries on controlled numerical grids and compares local uncertainty with signed error bands on separate synthetic draws. The [physical tire heat prototype](TIRE_HEAT.md) integrates three surface and tread bands, carcass, cavity gas and rim, with an energy ledger. Both remain offline.

[Brush V14 and Thermal T2](GUIDE.md#check-brush-v14-transfer-and-t2-cooling) add offline checks for held-out command profiles, static curve sensitivity and controlled cooling. V14 separates systematic residuals from trial scatter. T2 identifies three conductance scales, reports network time constants and checks three surface bands on an independent group. Both include synthetic examples.

[Brush V15 and Thermal T3](GUIDE.md#diagnose-brush-v15-and-estimate-t3-starting-temperatures) isolate the effect of each signed stiffness anchor and estimate hidden tire starting temperatures from a short cooling record. Compare predictions on the same withheld interval. Gas temperature remains weakly observed in the synthetic example.

[Brush V16 and Thermal T4](GUIDE.md#check-brush-v16-and-t4-pressure-sensitivity) compare low-slip fits across both static repeats and add pressure-assisted cooling estimates. Check individual point leverage, first pressure time, shared bias and heat capacity sensitivity. Both studies run offline.

[Brush V17 and Thermal T5](GUIDE.md#check-brush-v17-and-t5-uncertainty) compare six stiffness hypotheses with measured combined-slip forces and propagate weighted thermal and pressure-reference assumptions. The reports separate loads, training repeats and slip bands for the brush model, and conditional uncertainty from model disagreement for the thermal network.

[Brush V18 and Thermal T6](GUIDE.md#diagnose-brush-v18-and-calibrate-t6-bands) separate force magnitude from direction errors by sliding region and check calibrated pressure bands under changing thermal parameter dependencies. These are offline research tools.

[Brush V19 and Thermal T7](GUIDE.md#test-brush-v19-and-thermal-t7) compare two changes to sliding force on identical measurements and test how much wider the thermal forecast must become when two input correlations vary independently.

[Brush V20](GUIDE.md#compare-brush-v20-transitions) compares smooth transitions between two predicted sliding directions and exposes braking regressions by load and repeat. [Thermal T8](GUIDE.md#stress-thermal-t8-against-missing-physics) tests the frozen pressure forecast with a hidden heat reservoir and a change in cooling. Results use synthetic measurements.

[Brush V21](GUIDE.md#probe-brush-v21-braking) tests both fits on shared braking rows and compares predictions at a virtual intermediate load. [Thermal T9](GUIDE.md#compare-thermal-t9-sensors) compares simulated rim and brake probes when assumed tire properties or cooling differ from the test.

[Brush V22](GUIDE.md#compare-brush-v22-direction-laws) tests whether reducing force rotation at small lateral demand transfers between braking loads. [Thermal T10](GUIDE.md#compare-thermal-t10-forecasts) compares pressure forecasts and physical parameter errors across 81 synthetic model variants. [Brush V23](GUIDE.md#inspect-brush-v23-sensitivity) varies lateral stiffness and peak force independently. [Thermal T11](GUIDE.md#compare-thermal-t11-cooling-runs) evaluates shared heat-transfer properties across synthetic cooling runs, including a changed target. [V24 and T12](GUIDE.md#check-brush-v24-and-thermal-t12) rank virtual command pairs under force noise and test whether early cooling measurements justify carrying a previous conductance estimate forward. [V25 and T13](GUIDE.md#check-brush-v25-and-thermal-t13) test recovery under a different force law and distinguish gradual thermal changes from sensor drift in synthetic cases. [V26 and T14](GUIDE.md#check-brush-v26-and-thermal-t14) compare cross-load command selection and fresh vs stale sensor calibration. [V27 and T15](GUIDE.md#check-brush-v27-and-thermal-t15) compare synthetic maneuvers and repeat calibration checks. The [C1 wheel replay](SIMULATION_REVIEW.md#c1-single-wheel-work) accounts for translational, rotational and slip work. Its synthetic work values cannot establish tire heating or available grip.

#### Predicted wheel speeds and brake modulation

The experiment follows the separation between wheel torque and vehicle motion in MathWorks’ [Longitudinal Wheel](https://www.mathworks.com/help/vdynblks/ref/longitudinalwheel.html) and [Vehicle Body](https://www.mathworks.com/help/vdynblks/ref/vehiclebody1doflongitudinal.html) references. The [tire-road interaction reference](https://www.mathworks.com/help/sdl/ref/tireroadinteractionmagicformula.html) describes the signed slip convention. The [ABS example](https://www.mathworks.com/help/simulink/slref/modeling-an-anti-lock-braking-system.html) illustrates feedback from predicted slip. The friction curve, controller rates and vehicle assumptions here are illustrative choices. No Corvette coefficients came from those examples.

The [wheel study](GUIDE.md#test-predicted-wheel-speeds) integrates car speed and one peripheral speed per axle. It starts both axles at the measured vehicle speed even when a window begins partway through braking. Training pressure selects the pedal timing offset. Training speed loss sets the aligned pedal gain and resistance estimates. The wheel experiment reuses this effective gain as a brake demand proxy. It has no independently measured conversion from pressure to wheel torque.

For forward speed `v` and axle peripheral speed `u`, signed slip is `u/v − 1`. A locked axle has slip −1. The longitudinal coefficient increases linearly in magnitude to a peak and then falls toward an assumed sliding value. Normal loads and longitudinal forces are solved together under quasi-static load transfer. The wheel equation divides net torque by rotational inertia. In speed units this is `du/dt = (−brake − tire force) / q`, with forces divided by vehicle mass and `q = Σ(I/R²) / vehicle mass` per axle. Brake demand cannot spin a stopped wheel backwards.

The controller reduces demand above 110% of assumed peak braking slip magnitude, recovers below 80% and holds between those thresholds. It reads only simulated axle and vehicle speeds. No recorded ABS, wheel speed or line pressure corrects the predicted trajectory. Scoring still requires recorded channels. Logged intervention flags may have a different definition.

The experiment reports energy lost to brake work, tire sliding and resistance per kilogram and the residual against kinetic energy. It also halves the maximum integration step and changes peak friction by ±10%. The downforce case adds vertical load equal to 30% of vehicle weight at 60 m/s, scaling with speed squared and acting 45% at the front. This tests sensitivity. It does not measure a car’s aero map. Grade, pitch transients, engine torque, lateral load transfer, temperature-dependent force and left/right variation remain outside the experiment.

#### Brake-force distribution

The optional [balance experiment](GUIDE.md#test-brake-force-distribution) follows the force and load transfer calculation in Thomas D. Gillespie, *Fundamentals of Vehicle Dynamics*, revised edition, chapter 3, pp. 52–54 and 63–64. On each axle, brake force equals line pressure times the sum of wheel torque gains divided by the effective rolling radius, assuming a common radius on that axle. The model folds those mechanical terms into an unknown force gain. The pressure share equals the force share only if those gains match.

The study normalizes each training axle's pressure column to unit length, then divides the smaller singular value by the larger. Proportional axle pressures give a zero ratio. Only one combination of gains can then be inferred from aggregate braking response, even with perfect speed measurements and all other forces known. The four scenarios assume front-to-rear gain ratios of 1, 1.25, 1.5 and 1.75. The study uses the training pedal-to-pressure slopes to compute each fixed split before scoring. Evaluation pressures cannot steer the simulated vehicle.

In the static check, let `a` be positive braking deceleration, `h` the CG height divided by wheelbase and `F` and `R` the front and rear normal loads per unit mass before transfer, including any assumed downforce. The transferred loads are `F + h a` and `R − h a`. For front share `b` and peak coefficient `μ`, feasibility requires `b a ≤ μ(F + h a)` and `(1 − b)a ≤ μ(R − h a)`. Solving for `b` gives the interval at a fixed demand. Solving for `a` gives first saturation at a fixed split. The calculation omits wheel inertia, resistance and brake modulation. First saturation does not establish sustained lock or ABS activation. The transient solver retains its own wheel dynamics.

#### Tire history and traffic

Earlier pit stops require both stall transitions on pit road within one session. Adjacent samples may share a timestamp or span up to 2.5 nominal ticks. Each lap links only to already completed visits since the last recording break. At each wheel, one drop from positive distance to zero plus simultaneous drops of at least 5 kPa and 5 °C earns **Likely change**. The comparison spans the sample before the reset through the next in-stall tick where available at 4 Hz or faster. These are provisional thresholds. Slow cooling across the stop alone cannot trigger the label. The table reports stall endpoints separately. Independent service records are needed to measure missed or false detections.

The tread profile integrates the three surface signals over elapsed time from the first to the last included sample, using trapezoids. Tied timestamps add no duration. A clock reversal, nonfinite value, gap over 2.5 nominal ticks or zero total duration prevents reporting the profile. Left minus right and middle minus the two-edge mean retain their signs. Spread averages the instantaneous range across the three points. Range and signed differences answer different questions when the hottest edge changes. The inspector and experiment report keep all three channel positions in their recorded order.

Wheel history links each lap start to the most recent continuous segment of that wheel’s odometer. Negative, missing or decreasing distances interrupt a wheel. Session changes, invalid pit road flags, invalid timestamps, a clock reversal or a gap over 2.5 nominal ticks interrupt the shared timeline. A numbered stop requires a corroborated reset and a completed visit by lap start. The first valid sample after a break establishes a new distance baseline. Track time sums intervals with both endpoints off pit road. Prior peak is the highest instantaneous three-point surface mean outside the pits before the lap. A missing, invalid or fixed tread channel withholds that peak independently of distance. The inspector uses original samples, including running between eligible laps. It leaves pair selection and verdicts alone.

**Thermal history** extends each wheel history with a time-weighted surface mean, elapsed time since the first maximum, the largest fall from a previous high and the highest subsequent rise from that low. An incremental scan preserves the earliest equal extrema. Each interval contributes to the mean only when both endpoints are adjacent and outside pit road. Observed temperatures on opposite sides of a visit may be compared, with no interpolation through the stop. The current lap cannot contribute. Missing or invalid tread data withholds the trace until a new history starts. All three channels must show variation. The paired inspector and export use the active filters. The export preserves peak, drop and reheating sample indices for each retained wheel. The readings describe the tread surface, with no assumption about internal rubber temperature or heat cycling.

**Sustained surface changes** supplement the raw extrema with 5 and 15 second holds. The detector maintains separate counts per wheel for each rule. It compares the highest running window minimum with a later window maximum, then tracks the lowest window maximum until a window minimum clears it by 10 °C. Each change must reach at least 10 °C. The detector re-arms after a rise. A single spike cannot establish a plateau. At least two hold durations of continuous coverage are needed for a zero count. A missed sample, a non-increasing clock, a gap longer than 1.5 ticks or a pit visit interrupts the active sequence. Earlier counts persist only within the wheel history. The inspector exposes the latest levels, and exports retain source sample ranges and the first confirmation sample even if a cooler window follows. Observed event counts depend strongly on the rule and history length.

**Track position** comes from the original lap counter and fractional distance at each evidence sample. Expand a wheel to inspect the first confirmation and the endpoints of the latest high, low and reheat windows. A shared segment map supplies the confirmation label. A separate tally places every confirmation in a tenth of the lap or an unknown group. It includes multiple events between inspected laps. Counts accumulate separately per wheel history, so adding rows across overlapping laps would double-count events. Only retained pairs enter the exported tables. Neither the confirmation point nor the most populated band establishes where a temperature change began or what caused it.

**Exposure-normalized rates** compare 60 times the confirmation count divided by seconds observed, separately for drops and reheats. Each wheel accumulates valid off-pit intervals before the selected lap. Each interval must have two adjacent off-pit endpoints, a positive duration of at most 1.5 nominal ticks and the same wheel history. The ending sample assigns its lap-distance band. Missing positions have a separate denominator. The complete observation time includes the lead-in required to confirm an event. It is not a time-at-risk model.

The main rate comparison uses whole-history rates and the median of retained pair differences. A wheel selector breaks the chosen pair into bands with counts, seconds, rates and current minus baseline differences. The HTML export retains the selected pairs' exposure and rates. When pooling recordings, take the final snapshot of each distinct wheel history and divide summed counts by summed seconds. Averaging rates or summing cumulative lap rows would distort the result.

**Thermal onset and recovery** use the first qualifying hold of a confirmed change. The inspector walks back within the same uninterrupted sequence to the final 2 °C departure from the sustained high for cooling or the coolest sustained low for reheating. The marker can precede confirmation by more than the hold duration. A later, cooler window updates the recovery baseline but cannot move an earlier cooling onset. Onsets and confirmations are counted independently by lap position.

Each wheel reports median onset-to-confirmation delays, time between paired confirmations and the fraction of the preceding drop regained at the first confirmed reheat. Open and interrupted recoveries contribute no zero values. The export retains original sample indices and window positions for the latest change, and median differences across retained pairs. The 2 °C marker is exploratory and cannot establish the physical start of heat loss.

[**Inputs vs previous lap**](GUIDE.md#compare-inputs-around-a-thermal-event) pairs each confirmed onset with the same position on the previous lap within the wheel history. Cooling and reheating have separate counts, median differences, skipped comparisons and Spearman rank correlations. Compare the two seconds of inputs before each position with the two seconds of surface change that follow it. Missing input channels leave the other channels usable. Counts include only events confirmed before the inspected lap. The export preserves each retained wheel's latest paired sample indices. Shared driver inputs and repeated laps limit interpretation.

[**By corner**](GUIDE.md#compare-thermal-inputs-by-corner) uses the same saved comparison map or validated profile as matched segment times. A pair qualifies when both positions belong to one corner. The wheel summary keeps all matches, including those outside corners. The corner table first takes the median within each onset lap for each available channel. Five varying lap observations are needed for a rank coefficient. Each run, wheel, hold duration and direction stays separate. Printing the experiment preserves the included groups. The optional calibration inventory checks built-in profiles against original recordings.

[**Time windows and non-event passes**](GUIDE.md#test-thermal-windows) uses one-, two- and three-second windows before and after each mapped onset. Within each channel and reference, the same passes contribute to all widths. The previous-lap comparison allows another event. The non-event comparison searches the five preceding laps for an unused reference with no confirmed onset in the same turn, excluding interrupted windows and nearby changes in either direction. Controls stay within one wheel history. Both views report counts, median differences and lap-level rank correlations, with separate results for cooling, reheating and each hold.

[**Initial tire state**](GUIDE.md#match-initial-tire-state) adds a third comparison. Stint searches the same earlier non-event passes for similar surface readings, ten-second temperature history and wheel distance before the input window. It shows the latest lap numbers and readings, median absolute gaps, unmatched counts and all three window widths. The original two comparisons keep their own matches.

[**Session check**](GUIDE.md#validate-thermal-sessions) compares two-second event minus control changes across distinct confirmed sessions for the selected lap pair. The private validation tool can freeze a development reference, reject overlapping recordings and sessions, and score new sessions against that reference and a zero-difference baseline. Results describe observed surface temperature. Grip, tire identity and the cause of the change remain unresolved.

**Tire changes at lap start** groups the currently observed wheels by their most recent likely installation in each recording. A wheel retains its prior group across an uneventful stop. A later change removes just that wheel from its previous group. Empty groups disappear. The optional change check compares the surviving groups in chronological order, ignoring the absolute stop numbers. It also requires matching compound and wheel distances within the existing tolerance. Missing history, a reset without corroboration or no observed installation in either recording prevents a match. An observed partial change in both runs can match even though prior use of the remaining wheels is unknown. Identical tire-use counters cannot establish a physical set or rule out reuse.

[**Tire service log**](GUIDE.md#document-tire-service-and-reuse) links a private service sheet to an original recording by fingerprint. The inspector shows each wheel's documented installation state, service references and prior use through the selected lap start. It preserves the separate telemetry assessment. Missing evidence stays unknown. The retained experiment export includes service details.

[**Setup and service comparability**](GUIDE.md#check-setup-and-service-comparability) shows differing setup values and counts cross-session comparisons that match both recorded setup candidates and documented installation state. The offline validator can group by either or both before calculating medians. The original exploratory view remains available.

The request column compares the low four bits of `PitSvFlags` in LF, RF, LR, RR order with each `dp…TireChange` switch on the first in-stall sample. A single usable source suffices. Conflicting values stay visible. Selection can clear before the distance reset. The classification stays independent of those selections.

Exit is the first sample outside pit road after stall departure. Checkpoints use the first native sample at or after each elapsed target. The same session and clock checks apply throughout. Pit re-entry or another stall ends the series. A decreasing or invalid odometer or incomplete tread data blocks the affected wheel. The inventory records actual elapsed times and native indices. Compare Stints only shows checkpoints reached by the selected lap start. Neither surface temperature nor service intent gives a carcass temperature, wear estimate or confirmed tire set identity.

[Tire condition](GUIDE.md#compare-tire-condition) reads pressure in kPa and the three surface channels in °C per wheel. Start and end use the first and last native samples of the lap. Peak uses the maximum of the instantaneous three-point means. A missing, nonfinite or fixed channel withholds its metric. The history metric integrates those means over exactly 30 seconds before lap start, holding each value until the next sample. A session change, missing history, pit sample, odometer drop or interrupted clock blocks that wheel’s history. The check leaves standalone lap readings intact. Carcass and wear values can remain unchanged for an entire recording and are excluded from this display.

Open the optional inspector to read the checksummed original samples. It retains the initial pair assignments and recalculates the median on the surviving subset. Each check is independent. The initial thresholds are exploratory.

- **Tires** requires matching, stable compound IDs and starting odometers within 1 km at every wheel. Missing or decreasing readings during a lap cannot pass. Distance is a proxy for use. Tire temperature, wear and prior heat cycles still matter.
- **Controls** requires stable ABS and traction control settings, plus stable brake bias matching within 0.1 percentage point. These channels describe settings, not actual intervention.
- **Traffic** requires both distances to remain at least 30 m throughout both laps. Negative, absent or nonfinite readings and placeholders of 500,000 m or more leave coverage incomplete. Zero can mean an adjacent car.

The running period counts uninterrupted spans outside pit road within each recording. A clock or session break starts a new period. The offline inventory identifies per-wheel odometer drops and stall status separately. A pit visit, a reset and a tire replacement are different observations. No tire replacement or grip estimate follows automatically.

**Setup → Show setup history** lists distinct original recordings by UTC time with checksum tie-breaking. Candidate changes compare consecutive snapshots within a car, track, layout and build. Renaming the setup does not change the fingerprint. Matching labels with different candidate settings are flagged. The chronology does not establish which setup was copied from which.

### 15.2 Automated condition checks

The comparison looks for factors that could compromise the validity of an experiment.

| Comparison factor | Warning threshold |
|---|---:|
| Track temperature | Difference greater than 2°C |
| Ambient temperature | Difference greater than 2°C |
| Wind speed | Difference greater than 1 m/s |
| Track wetness | Any category difference |
| Median starting lap fuel | Difference greater than 3 L |
| Simulator build | Different build |
| Development objective | Different objective |

Stint also checks for material changes within either session, different lap-analysis rules, missing environmental channels or starting fuel, manual condition notes, and differences in track temperature across the eligible laps.

Traffic, tire age, and driver adaptation remain manual considerations.

### 15.3 Automatic setup differences

Every decoded setup field is compared between recordings.

Changed fields display the full setting path and previous/current values.

The interface separates candidate adjustable settings from recognized garage readouts and calculated values, including tire temperatures, hot pressures, tread readings, corner weights, ride heights, suspension deflections, and aero-calculator outputs.

This is particularly useful when two setups carry identical names but contain different values.

### 15.4 Automated experiment verdict

The local engine applies a simple decision process.

| Situation | Result |
|---|---|
| Insufficient usable data | Cannot compare |
| Fewer than three eligible laps in either run | Preliminary observation |
| Median difference within the larger observed standard deviation | Repeat experiment |
| Faster median beyond that variation | Observed pace improvement |
| Slower median beyond that variation | Observed pace regression |

The variation check is a heuristic. It does not perform a formal statistical significance test or establish causation.

### 15.5 Cross-run speed overlay

The worksheet overlays the fastest eligible lap from each recording.

This provides a quick view of where the new setup may have gained or lost speed.

The separate Lap comparison worksheet provides the deeper corner-level investigation.

### 15.6 Human engineering verdict

The engineer can save an explicit experiment decision.

- Not yet evaluated
- Keep the change
- Revert the change
- Inconclusive — repeat test

A free-text explanation records confidence, compromises, and planned follow-up work.

Each new verdict keeps both recording identities, the setup differences, the lap selections and sample ranges, the pace summaries, comparison warnings and the time of the decision. Replacing a verdict moves the original into **Previous decisions**. Removing a baseline leaves the original snapshot readable. Earlier verdicts without a recorded baseline are identified separately.

If the run, baseline, analysis inputs or reviewed laps change, Stint flags the old decision. A draft belongs to a particular pair of runs. Review changes and choose **Use decision with reviewed laps** before saving it against different evidence. A concurrent edit is checked again on the server at save time.

[Back to contents](#stint-application-overview)

---

<a id="section-16"></a>

## 16. Engineer — Local engineering intelligence

The Engineer worksheet combines the driver's subjective feedback with measured telemetry and documented setup changes.

It functions with or without a connected AI model.

### 16.1 Engineering brief

**Saved brief**

| Field | Purpose |
|---|---|
| Run/setup label | Identifies the experimental configuration |
| Development objective | Defines the intended performance target |
| Setup vision | Describes desired vehicle behavior |
| Driver feedback | Records handling symptoms and confidence |
| Supplemental settings | Captures missing or manually confirmed garage values |
| Baseline changes | Records what was adjusted |

**Development objectives**

- **Endurance** — sustained pace and confidence.
- **Sprint** — pace and confidence over shorter runs.
- **Hotlap** — peak lap performance.

The local findings engine includes specific endurance guidance, while all three objectives are available to the AI interpretation layer.

The brief, condition notes and verdict have separate Save controls. Edits, map drafts and unfinished questions follow the run in the current browser tab. Switching runs or reloading keeps those drafts when session storage is available. A draft is separate from the saved run and the exported report. If the same field changed in another window, reload the saved session, inspect its value and choose which edit to keep. Save before closing the tab.

### 16.2 Project-specific engineering briefs

Stint can automatically populate an objective and setup vision for a matching development project.

**Profile matching**

- Car
- Circuit
- Track configuration

This prevents an Indianapolis Corvette development brief from being automatically applied to an unrelated vehicle or circuit.

### 16.3 Deterministic local findings

Saving the brief recalculates local findings.

These findings use programmed rules and measured data without requiring an AI connection.

#### Insufficient baseline data

Identifies sessions without enough representative clean laps and recommends additional testing.

#### Pace consistency

Calculates the observed median and standard deviation to establish the baseline performance range.

#### Coasting detection

Identifies a lap containing more than two seconds of coasting, defined as both pedals below 2% while traveling above approximately 18 km/h.

#### Driver-reported understeer

**Example feedback**

- Understeer
- Push
- Wash

Where an appropriate adjustable front anti-roll bar is detected, it can suggest a conditional one-increment softer test for sustained midcorner understeer.

#### Driver-reported oversteer

**Example feedback**

- Oversteer
- Loose
- Unstable
- Snap

It recommends isolating the corner and phase before selecting a chassis adjustment.

#### Fixed-setup constraints

Detects fixed-setup sessions and warns that garage adjustments may be locked.

#### Missing setup information

Requests actual settings when the recording contains no usable snapshot and the engineer has supplied no manual settings.

#### Endurance validation

Recommends representative long-run testing after successful short-run experiments.

Every finding is structured around four elements.

1. Evidence
2. Interpretation
3. Next experiment
4. Success criteria

The local engine is deliberately conservative and has a limited catalog of engineering rules.

[Back to contents](#stint-application-overview)

---

<a id="section-17"></a>

## 17. AI race engineer

The optional AI integration substantially expands Stint's interpretation capabilities.

### 17.1 Supported AI connections

| Connection | Authentication |
|---|---|
| ChatGPT subscription | Local Codex app-server |
| OpenAI API | Separately supplied API key |

- ChatGPT browser sign-in
- Existing Codex authentication
- Model discovery and selection
- Default model selection
- Login cancellation
- Connection-status refresh
- API model configuration
- API key entry

The API key is retained in server memory for the current session.

The provider selection is explicit. A failed subscription connection does not automatically switch to separately billed API usage.

### 17.2 Question scopes

The user can ask about three different scopes.

#### Whole run

> What is limiting my sustained pace, and which setup change should I test next?

#### Selected corners

> Compare braking and rotation through T1, T7, and T12 across the clean laps.

Multiple numbered corners and ranges such as T8–T10 are supported when a validated map exists.

#### Selected chart region

Suitable for investigating a specific portion of the selected telemetry lap.

> Why am I losing time through this braking and throttle transition?

A named turn in the question limits original samples to that turn even under Whole run. A selected chart region limits the current run to its selected eligible lap and optional eligible reference, and restricts both recordings to that distance interval. For numbered selections, Stint checks the validated map in each recording. Distance and time requests obey the same boundaries. Conflicting selections are rejected.

A compatible baseline appears as an **Include baseline** option in Engineer. You must check it to include that run. The option clears when you open another run, change the baseline or reload.

### 17.3 Information supplied to the AI

**Potential inputs to an investigation**

- Vehicle information
- Circuit and configuration
- Simulator build
- Recorded setup
- Driver feedback
- Development objectives
- Condition summaries
- Lap metrics
- Pace statistics
- Local findings
- Corner definitions
- Selected baseline comparison
- Recent conversation
- Matching private-library excerpts
- Original numerical telemetry sections requested by the model

The complete `.ibt` file remains local.

### 17.4 Full-resolution telemetry tools

The AI has three dedicated read-only evidence tools.

| Tool | Function |
|---|---|
| `list_evidence` | Pages through eligible laps, scalar channels and units, setup fields, corners or calculated measurements for a selected run |
| `read_samples` | Retrieves consecutive original telemetry samples |
| `read_knowledge` | Retrieves relevant engineering reference excerpts |

The model can request specific laps, channels, corners, distance ranges, and recorded time ranges.

Original numerical samples retain their recorded precision and indices.

This makes it possible to investigate channels beyond the standard dashboard's displayed traces when those channels are present in the IBT.

Potential examples include individual shock velocities, shock deflections, wheel-speed channels, and other supported scalar measurements.

### 17.5 Automated corner measurements

Before answering, the investigation engine calculates original-sample measurements across eligible laps.

- Corner entry
- Minimum-speed location
- Corner exit
- Braking onset
- Peak braking
- Brake release
- Time from peak braking to release
- Throttle pickup after brake peak
- Sustained throttle events
- Sustained near-full-throttle events
- Pedal overlap
- Steering demand
- Yaw rate
- Lateral acceleration
- Longitudinal acceleration
- Fuel at entry and exit
- Telemetry quality warnings

The engine uses explicit event thresholds and can distinguish short transient events from sustained events.

For a whole-run question without a named turn, a tool request for a corner can include up to two seconds on either side. Explicit corner and chart selections stay within the chosen boundaries.

### 17.6 Representative lap selection

**Representative laps**

- First two eligible laps
- Last two eligible laps
- Fastest eligible lap
- Lap closest to median pace
- Explicitly selected eligible lap

The initial request prioritizes these laps within the chosen scope. Reports on a chart region still include whole-run pace summaries for context. The model can request additional pages of eligible lap metrics within scope.

### 17.7 Investigation limits

The current implementation sets explicit evidence budgets.

| Limit | Value |
|---|---:|
| Evidence tool calls | 24 |
| Total returned tool evidence | 128 KiB |
| Maximum page size | 16 KiB |
| Maximum original samples per page | 256 |
| Requested scalar channels per sample request | 16 |
| Question length | 5,000 characters |
| Initial prompt budget | 180,000 bytes |

The initial context budgets notes, setup fields, channels and lap metrics separately for each run. It records shortened notes, omitted fields and the number of entries available in the local catalogs. Only recent answers with matching run evidence, scope and map revisions can be reused. The 180,000-byte limit covers the initial measured context and question in UTF-8. It is separate from the tool budget.

An investigation may calculate measurements across every eligible lap while inspecting only a subset of the underlying raw samples.

### 17.8 Inspection coverage and traceability

Every new AI answer includes an inspection record.

- Original recordings involved
- Recording identifiers
- Corner-map revisions
- Calculated lap coverage
- Measurements supplied to the model
- Original sample pages supplied
- Channels inspected
- Sample counts
- Distance ranges
- Evidence identifiers
- Incomplete pages
- Initial context size, omissions, previous answers and matching source counts
- Catalog pages actually returned and investigation-budget limitations

Supporting telemetry links return you to the appropriate recording, lap, and distance range.

An earlier answer is marked when a source run, baseline or corner map changes or disappears. The saved ranges and original profile revision stay with the answer.

### 17.9 Investigation management

AI questions run as background jobs.

- Progress reporting
- Cancellation
- Status recovery after browser refresh
- Saved investigation history
- Partial coverage retention after failure
- Interrupted-job identification after server restart
- Prevention of duplicate active investigations for the same run

AI responses are retained with the corresponding session, alongside the question, model, timestamp, and retrieved sources. Switching sessions while a job runs leaves the other run's history intact. A completed response leaves a newer draft question in place.

Responses support formatted headings, tables, lists, links, emphasis, and other Markdown elements.

### 17.10 Engineering safeguards

**Topics that require extra evidence**

- Tire wear
- Axle slip
- Bottoming
- Damping adequacy
- Understeer and oversteer causation
- Setup adjustment direction
- Available garage ranges
- Driver variation
- Fuel differences
- Weather differences
- Fixed-setup constraints

The AI is instructed to distinguish measurements, driver reports, hypotheses, and sourced guidance.

The Codex integration creates an ephemeral read-only investigation and restricts ordinary shell, editing, browsing, connector, and delegation capabilities.

[Back to contents](#stint-application-overview)

---

<a id="section-18"></a>

## 18. Library — Private engineering knowledge

The Library worksheet allows you to build a private collection of engineering references that the AI can retrieve during an investigation.

### 18.1 Supported manual ingestion

- Setup notes
- Vehicle manuals
- Engineering explanations
- Driver debriefs
- Technical articles
- Video transcripts
- Personal research
- Team procedures

The interface accepts pasted text, `.txt`, and `.md` files.

**Source information**

- Source title
- Source URL
- Version information
- Timestamp information
- Source text

You can expand imported entries to inspect the actual text available to the engineer.

### 18.2 Dedicated source importer

The project contains a specialized importer for these references.

| Reference | Imported material |
|---|---|
| Chevrolet Corvette Z06 GT3.R manual V2 | Text from 24 PDF pages |
| The Ultimate Car Setup Guide for Beginners | Timestamped automatic captions |
| The Comprehensive Guide to Adjusting Ride Heights on iRacing | Timestamped automatic captions |
| The only iRacing setup guide you will need | Timestamped automatic captions |

The importer preserves provenance, including source URLs, page numbers, timestamps, and relevant caveats.

### 18.3 Knowledge retrieval

**How retrieval works**

- Extracts relevant keywords from the engineering question.
- Incorporates driver feedback and setup vision.
- Expands selected terminology such as ARB.
- Scores matching source excerpts.
- Gives additional weighting to manual material.
- Filters incompatible car-specific sources.
- Excludes unavailable or incomplete source entries.
- Diversifies results across relevant documents.

Up to five initial matching excerpts can accompany a question, with additional focused retrieval available through the AI's knowledge tool.

Manufacturer or vehicle-specific documentation is prioritized over general setup guidance.

The current retrieval system is keyword-based. General-purpose PDF diagram analysis, visual video interpretation, and automatic ingestion of arbitrary research material remain outside the implemented workflow.

[Engineering source documentation](../SOURCES.md)

[Back to contents](#stint-application-overview)

---

<a id="section-19"></a>

## 19. Workstation interface and usability

The application uses a dark race-engineering interface with high-contrast chart colors and a desktop-oriented worksheet layout.

### 19.1 Navigation

- Import telemetry
- Connect AI
- Export report
- Selected lap
- Reference lap
- Full lap
- Browser visibility
- Map visibility
- Run information
- Recording refresh

A bottom status bar communicates the active session, selected lap, distance range, recording status, and AI activity.

### 19.2 Adjustable workspace

- Resizable recording browser
- Resizable circuit-map panel
- Collapsible side panels
- Keyboard-adjustable dividers
- Independent scrolling areas
- Responsive mobile layouts
- Keyboard-accessible lap selectors
- Keyboard-accessible map markers
- Automatic chart resizing

**Preferences remembered in this browser**

- Active worksheet
- Last recording
- Browser width
- Map width
- Collapsed panels
- Lap comparison selections
- Spotter target lap

### 19.3 Run information dialog

- Original filename
- Circuit
- Car
- Configuration
- Recording timestamp
- Development project and setup vision when the car and circuit configuration match
- Best lap
- Median pace
- Lap variation
- Usable lap count
- Track temperature
- Evidence-resolution guidance

[Back to contents](#stint-application-overview)

---

<a id="section-20"></a>

## 20. Reporting and data storage

### 20.1 Export report

Stint can export a structured JSON report for the selected imported session.

- Session metadata
- Setup information
- Lap durations
- Lap metrics
- Eligibility information
- Run summaries
- Environmental information
- Driver notes
- Engineering feedback
- Experiment decisions
- Local findings
- Saved AI history
- Associated investigation records

Dense per-lap chart traces are omitted from the report.

A formatted PDF engineering report and general-purpose CSV export interface are currently absent.

### 20.2 Local storage architecture

The application stores most persistent information under the project's `data` directory.

| Directory | Contents |
|---|---|
| `data/recordings` | Retained original IBT files |
| `data/runs` | Compressed analyzed session records |
| `data/index` | Recording browser summaries |
| `data/removed-runs` | Recoverable removed sessions |
| `data/live-sessions` | Race history, journals, and checkpoints |
| `data/library` | Indexed engineering references |
| `data/sources` | Imported reference material |
| `data/ai-jobs` | Investigation status and coverage |
| `data/track-profiles` | Custom numbered circuit profiles |
| `data/comparison-segments` | Saved comparison boundaries |
| `data/track-outlines` | Cached GPS circuit geometry |
| `data/track-imagery` | Cached aerial photographs |

Other stored configuration includes AI provider preferences, development project definitions, and remote-access settings.

The application uses atomic file replacement for important saved state and keeps bounded live-memory buffers for endurance use.

Restoring an older session also brings back saved engineering answers. Model information, time and source excerpts appear when the original answer includes them. A missing source list does not prevent review.

The [backup utility](../workspace_backup.py) copies the whole local data folder, records SHA-256 checksums and verifies each copy before publishing the destination directory. Recovery writes to a new folder and preserves the backup. The archive includes private sources and access settings. Browser drafts and display preferences stay in the browser. Follow the [upgrade and recovery instructions](UPGRADE.md) before switching installations.

### 20.3 External data dependencies

| Feature | External connection required |
|---|---|
| Completed telemetry analysis | No |
| Local engineering findings | No |
| Live simulator monitoring | No internet connection required by Stint |
| Fuel calculations | No |
| Strategy simulation | No |
| Local Spotter OCR | No |
| Existing cached aerial imagery | No |
| New aerial imagery | Yes |
| Connected AI interpretation | Yes |
| Remote pitwall | Tailscale connectivity |
| Dedicated source downloads | Yes |

The workspace runs locally. A cloud-synced project folder may replicate recordings and settings according to your sync preferences. Keep private data outside public commits.

[Back to contents](#stint-application-overview)

---

<a id="section-21"></a>

## 21. Indianapolis 8 Hour case study

The included engineering case study documents six setup configurations.

| Setup | Eligible laps | Best lap | Median lap |
|---|---:|---:|---:|
| Baseline | 13 | 1:25.400 | 1:26.067 |
| V1 | 9 | 1:25.167 | 1:25.417 |
| V2 | 11 | 1:25.133 | 1:25.283 |
| V3 | 7 | 1:25.017 | 1:25.167 |
| V4 | 16 | 1:24.550 | 1:24.767 |
| V5 | 26 | 1:23.267 | 1:23.867 |

**Observed best-lap improvement — 2.133 seconds.**

**Largest recorded corner gains**

| Corner | Time gained |
|---|---:|
| T4 | 0.224 s |
| T9 | 0.216 s |
| T13 | 0.205 s |

All 17 corner and straight segments reconcile to the total lap difference.

The baseline and final validation sessions had substantially different track temperatures and fuel conditions.

A closer-matched comparison between Baseline and V1 produced the following measurements.

| Measurement | Baseline | V1 |
|---|---:|---:|
| Lap | 7 | 7 |
| Starting fuel | 86.455 L | 86.444 L |
| Track temperature | 43.889°C | 43.889°C |
| Lap time | 1:25.817 | 1:25.283 |

The observed improvement was **0.533 seconds** using the original unrounded times.

Both roll stiffness and rear compression changed in V1. This lap pair cannot isolate what either adjustment contributed.

![Stint comparing lap 7 on the baseline and V1 at matched track temperature and similar starting fuel](media/indy-matched.png)

[Indianapolis engineering case study](../examples/indy-8-hour/README.md)

[Back to contents](#stint-application-overview)

---

<a id="section-22"></a>

## 22. Technical architecture

Stint is built as a local browser-based application.

| Layer | Technology |
|---|---|
| Backend | Python |
| Numerical analysis | NumPy |
| Session metadata | PyYAML |
| Simulator integration | pyirsdk |
| Frontend | Vanilla JavaScript, HTML, CSS |
| Telemetry charts | SVG and Canvas |
| Live streaming | Server-Sent Events |
| Recording storage | Original binary IBT |
| Analyzed session storage | Compressed JSON |
| Race journal | JSON Lines |
| AI integration | Codex app-server and OpenAI Responses API |
| Remote access | Tailscale Serve |
| Screen recognition | Windows OCR and PowerShell |
| Aerial imagery | USGS/USDA NAIP |

The application has no separate frontend build requirement or mandatory cloud-hosted database.

**Source map**

| File | Responsibility |
|---|---|
| [server.py](../server.py) | Application server, API, storage, AI orchestration |
| [session_store.py](../session_store.py) and [workspace_backup.py](../workspace_backup.py) | Recording list, removed sessions, verified data copies and restores |
| [telemetry.py](../telemetry.py) | Native IBT parsing |
| [analysis.py](../analysis.py) | Lap analysis, findings, setup comparisons |
| [experiment.py](../experiment.py) and [web/review.js](../web/review.js) | Comparison identity, verdict history, drafts and concurrent edits |
| [engineer_context.py](../engineer_context.py) | Scoped initial AI context, size limits and omissions |
| [lap_quality.py](../lap_quality.py) | Lap crossings, continuity and timing evidence |
| [analysis_history.py](../analysis_history.py) | Version review and independent copies of earlier imports |
| [plot_stats.py](../plot_stats.py) and [trace_samples.py](../trace_samples.py) | Native range measurements and peak-preserving charts |
| [live.py](../live.py) | Simulator collection, session state and race events |
| [live_history.py](../live_history.py) | Checkpoint validation, restart decisions and paged race journals |
| [live_fuel.py](../live_fuel.py) | Fuel calculations |
| [live_plan.py](../live_plan.py) | Committed stop lifecycle and planned request identity |
| [live_timing.py](../live_timing.py) | Delayed field timing and pace evidence |
| [live_stream.py](../live_stream.py) | Full and compact live updates |
| [live_strategy.py](../live_strategy.py) | Race simulation and strategy ranking |
| [pit_control.py](../pit_control.py) | Simulator selections and confirmation |
| [remote.py](../remote.py) | Remote access and permissions |
| [lap_comparison.py](../lap_comparison.py) | Cross-recording lap measurements |
| [corner_map.py](../corner_map.py) | Circuit calibration and validation |
| [evidence.py](../evidence.py) | Original-sample AI evidence |
| [codex_bridge.py](../codex_bridge.py) | ChatGPT subscription integration |
| [web/app.js](../web/app.js) | Main workstation interface |

[Back to contents](#stint-application-overview)

---

<a id="section-23"></a>

## 23. Current limitations and planned features

The following capabilities are either documented in the backlog or absent from the current implementation.

| Capability | Current status |
|---|---|
| Replay and video synchronization | Planned |
| Automatic telemetry-folder watching | Planned |
| Automatic run bookkeeping | Planned |
| Direct Mu `.ld` ingestion | Planned |
| Direct `.sto` editing and generation | Unavailable |
| Garage sheet import | Standard iRacing HTML exports only |
| Advanced baseline-repeatability modeling | Planned |
| Automated driver-versus-setup hypothesis testing | Planned |
| Setup development branches and rollback | Planned |
| Cross-stint regression detection | Planned |
| Experiment prioritization by benefit and uncertainty | Planned |
| Voice engineering debriefs | Planned |
| Live AI race engineer | Planned |
| Automatic execution of scheduled pit commands | Planned |
| Racing-PC handovers | Planned |
| Individual team-driver preference profiles | Planned |
| General PDF and video visual interpretation | Planned |
| Automatic knowledge freshness checks | Planned |
| AI validation against engineer-reviewed cases | Planned |
| Dynamic tire degradation modeling | Unavailable |
| Weather forecasting | Unavailable |
| Rival fuel and strategy inference | Unavailable |
| Global race-strategy optimization | Unavailable |
| Race-mode Auto Fuel simulator validation | Outstanding |
| Spotter end-to-end capture verification | Outstanding |

[Release roadmap](ROADMAP.md) · [Current development backlog](../FUTURE.md)

[Back to contents](#stint-application-overview)

---

<a id="section-24"></a>

## 24. Verification and simulator acceptance

The [release check command](../tests/verify_release.py) runs the core checks and checks the syntax of every browser script. The [roadmap](ROADMAP.md#repeat-the-software-checks) covers the optional Windows browser checks and both accelerated eight-hour workloads. The [offline acceptance record](ROADMAP.md#offline-acceptance-record) documents where player-only playback and the original recordings differ.

The [v0.7 release candidate audit](RELEASE_CANDIDATE_07.md) separates the clean install and recovery results from the controlled runs and simulator checks still required. Both the experiment library and offline scorer check the frozen schedule, settings, pair minimum and history before computing pace.

The [automated test workflow](../.github/workflows/tests.yml) uses the [core release runner](../tests/verify_release.py) on Windows and Linux for the Python suite, published Indianapolis measurements, Spotter logic and syntax checks on every browser script. These checks work without a simulator. Node.js is needed for JavaScript verification. Running Stint itself requires no Node.js installation.

```sh
python -m unittest discover -s tests -v
python examples/indy-8-hour/summarize.py
node --test tests/spotter.test.js
```

| Check | Evidence | What remains outside the check |
| --- | --- | --- |
| Binary parser and telemetry calculations | Generated recordings, original-sample comparisons and segment sums | A given driver’s lap validity or setup causality |
| Fuel, race strategy and pit control | Controlled SDK frames, numerical scenarios, command and readback tests | Actual simulator service and race-only options |
| Race history | [Restart checks](../tests/test_live_recovery.py) exercise incomplete writes, bad checkpoints, missing stop information and journal paging | Events that were never saved and service performed while disconnected |
| Upgrade and recovery | [Session recovery tests](../tests/test_recovery.py), [verified backups](../tests/test_workspace_backup.py) and [browser restores](../tests/browser_recovery.py) | Whether a particular backup was made from healthy inputs |
| Browser workflows | [Browser checks](../tests) cover desktop, mobile, local and private views | Windows HUD capture under real display modes |
| Long sessions | [Eight-hour collector test](../tests/validate_live_endurance.py) and [remote workload](../tests/validate_remote_endurance.py) | Behavior on a specific racing PC and internet connection |
| Circuit profiles | [Indianapolis](../tests/validate_indy.py), [Watkins Glen](../tests/validate_watkins.py) and [Daytona](../tests/validate_daytona.py) validate against local recordings and reference documents | A fresh clone does not include private IBTs or reference PDFs |

See the [operator guide](GUIDE.md#developer-commands) for extra prerequisites. Only the [simulator acceptance record](../REMOTE_ACCEPTANCE.md) describes an actual two-PC test. The recorded fuel and tire test was in Practice. Race Auto Fuel activation, margin verification in the black box and live HUD capture still need a simulator.

[Back to contents](#stint-application-overview)

---

<a id="section-25"></a>

## 25. A complete engineering session

1. **Establish a baseline.** Choose a car and layout, record the garage settings and note the handling concern. Log a representative run.
2. **Check the evidence.** Import the finished IBT. Review the lap exclusions, fuel and conditions before choosing a reference.
3. **Locate the difference.** Compare two compatible laps, rank segment losses and inspect the corresponding steering, pedal and speed traces. Verify important peaks against original samples.
4. **Choose an experiment.** Use the setup differences and driver feedback to propose one controlled change. Record the expected effect, risks and a measurable success criterion.
5. **Repeat and decide.** Reproduce the conditions, compare the new stint with the baseline, and record whether to keep, revert or repeat the change. Keep uncertainty visible when multiple variables moved.
6. **Prepare the race.** Use representative consumption and measured service times to compare plans. Confirm all simulator selections with the driver and reconcile the actual stop afterward.

Return to the [project home](../README.md) or the [step-by-step guide](GUIDE.md).
