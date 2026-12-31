# Stint driver and engineer guide

Double-click **Start Stint.cmd**. It opens **http://127.0.0.1:8765** in your browser.
Keep the server window running while using the app. Close it or press Ctrl+C to stop.

## Live pitwall

Open **Live** while iRacing is running. Stint connects automatically through the local,
iRacing SDK. Monitoring works without IBT import, disk logging, an AI connection, or internet access. Collection continues while other worksheets are open. A fresh sample
is collected at 20 Hz and browser updates arrive at 10 Hz. Live errors or two seconds
without new data suspend predictions. Replay seeking leaves the live journal alone.
Returning to live timing marks any gap in the observations.

**Pitwall** combines overall/class timing, selected-car lap and pit history, a live
car map, player telemetry, fuel, pit-service selections, incidents, repairs, conditions,
and alerts. Select a timing row or map marker to highlight the same car in both
views. Race classification gaps come from the SDK; track-relative gaps and pit rejoin
are estimates. Observed pit counts do not include stops before collection started.
The map uses exact track/configuration geometry: Indy Road Course, Daytona Road Course and Watkins Glen
Boot are included, and valid GPS
outlines are cached from existing and newly imported recordings. Unknown circuits
show a labeled lap-progress diagram until a matching recording is imported.

A pending field lap displays an ellipsis until the simulator publishes its time.
The [timing reference](OVERVIEW.md#section-2) explains how Stint checks the result
against the observed crossing interval. Check pre-v0.6 field times against recorded
evidence before relying on them.

**Fuel and next stop** shows **Last lap**, **Session average**, and **Last 5 median**
consumption, laps to empty, and estimated pits to end. Last lap and session average
start after one clean complete lap. Session average includes all eligible laps
observed by Stint, including across a collector restart; last 5 median requires at
least three eligible laps. An excluded last lap stays unavailable rather than
silently using an older lap. **Edit race plan → Fuel calculation basis** selects
which row drives fuel reserve, range, finish requirements, and strategy; last lap
is the default. Explicit pace/burn inputs override measured values. Laps to empty
uses all remaining fuel; the range below it retains the selected reserve. Pits to
end expresses additional fuel in tank loads above reserve, with a fuel-only minimum
stop count. Actual feasible stop laps are checked in Strategy. Fuel range works in
testing without a race target; finish fuel and pits to end need a target.

If **Last lap** shows **waiting for simulator timing**, give the collector up to
five seconds of session time. It keeps the fuel reading from the line while it
checks the reported lap time. A mismatch over 0.12 seconds or an interruption
leaves the lap out of the fuel calculation. Check **History** before revising
the plan. When a brief incident is in doubt, review the original IBT because a
20 Hz collector can miss an event between updates.

**If the basis is unavailable** defaults to pausing the calculation. To use a fallback,
choose the session average or last five median. The pitwall labels the actual source.
Check the next-line warning before using the latest safe pit. If retaining reserve
requires saving fuel, Stint shows the maximum average burn for that distance.

### Commit and monitor a strategy

1. Open **Strategy**. Enter a target for testing, or use the SDK race limit.
   The timed finish buffer adds fuel relative to the predicted finish crossing.
   Leaving it blank uses the conservative automatic budget. A value of zero
   removes the extra contingency while keeping the separate reserve.
2. Supply pit-lane loss, refueling rate, tire time and driver-change time where
   applicable. Choose concurrent or sequential service. Missing inputs prevent
   timing and ranking. The model assumes constant pace and consumption.
3. Add the current driver. Link each planned teammate’s numeric iRacing ID to their
   roster slot. Compare observed time with required and projected time.
   Missing history can leave driving-time limits unverified.
4. Save the inputs. Use **Copy to edit** to adjust a suggestion. Save those changes,
   then choose **Commit this plan** on a feasible scenario. The next stop stays
   fixed when pace and consumption change. Look for the decision above the timing
   table. Check **Strategy** for the complete list and current feasibility.
5. A pit entry keeps the stop open until exit. If the car stayed out or coverage
   was interrupted, verify what happened. **Mark serviced** records the service.
   **Skip stop** records that it was omitted. Verify tire work with the driver.
   A confirmed simulator selection alone never counts as a completed stop.
6. To change the stop list, **Release plan** and commit a revised forecast, or
   choose **Replace committed plan** on a different scenario. Check the journal
   for previous decisions. No planned stop runs a command automatically.

The projections exclude weather, tire degradation, rival fuel and rival stops. Driver
time and stint history cover observed running; driving before connection and coverage
gaps are not credited. Tire temperatures and wear are explicitly pit-updated readings,
and cold pressures are garage settings. Real-time tire surface temperatures, pressures,
and rival pedal/fuel data are not fabricated. Sounds start muted; enable **Sound on**
for warning tones. Stint timers start when collection observes the car or driver.

**History** stores lap/fuel summaries, observed field laps, pit visits, stints,
driver changes, condition summaries, alerts, coverage gaps, and plan revisions in
`data/live-sessions`. Atomic checkpoints occur on significant events and every 15
seconds; the race journal retains older entries beyond bounded live-memory windows.
The same unfinished session can resume after restart with its uncovered interval
marked. Browser charts retain 60 seconds and are not saved as full telemetry; continue
using Alt+L and IBT imports for detailed post-session engineering.

If **History** reports an incomplete journal, check the warning count and compare the missing interval with your log or [verified backup](UPGRADE.md). The count covers unreadable rows across event types. It stays visible as you page back. An unreadable checkpoint appears by its short ID. If Stint starts a fresh session after an interrupted plan, check the fuel target, next stop and driver before reauthorizing pit control.

The workspace remains localhost-only. Optional private remote Live access and explicit
engineer pit selections are described below. Scheduled stops never execute automatically.
Live AI and external map services are not included. Windows requires `pyirsdk==1.3.5`
(installed by the launcher). Other platforms can still use recorded-session analysis.

The [release roadmap](ROADMAP.md) lists live, fuel, decision and remote browser
checks, endurance workloads and the separate simulator acceptance procedure.

## Spotter fuel

Open **Spotter** on the computer running iRacing. Confirm the car number and driver beside **Fuel source**. The timing display can fall back to the player car when the camera target is missing. Fuel projections wait for a confirmed target, fresh timing and a car on track. Use the simulator’s live camera at normal speed.

**Manual** is the default. Enter liters remaining and an average burn in liters per lap. Select **Use reading**. Enter a new reading within two minutes. Stint checks your own car’s tank limit when available. For another car you need a trusted amount and burn from the driver.

**HUD capture** is experimental and limited to the team car. On Windows, choose **Share iRacing window**, select the simulator window, and compare its race clock with the live session. Drag across the Fuel heading, remaining fuel and capacity, unit, Usage heading, Last and Session rows. Choose **Use selected area**. Only the cropped image goes to the local OCR endpoint. Automatic refresh runs about every five seconds. **Refresh fuel** requests another check.

Watch the status next to the source. Two readings must show decreasing fuel with advancing lap position. An unchanged amount cannot extend the 18-second validity period. If the clock or widget is frozen, select **Manual** and use a reading confirmed by the driver. Switching sources clears the previous reading. Leaving Spotter, hiding the page, losing timing or changing targets stops capture. Check the camera and share again to restart.

**Pit window** takes a lap to box after and a reserve in laps. The large fuel number is the amount at the displayed reading position. Estimated laps left subtracts the distance driven since then. The pit calculation uses the reading position, your pit lap and the average burn, with last-lap burn as the HUD fallback. A shortfall is shown in liters. The target is remembered for this session, car and stint in the current tab. Fuel readings stay in memory and expire independently.

These are advisory estimates. Confirm fuel in the simulator. Spotter cannot send a pit command.

## Private remote pitwall and pit selections

Remote access starts disabled. Open **Live → Remote pitwall** on the racing PC to
configure allowed Tailscale logins and designate one engineer. Viewers can monitor
Live, strategy, and saved race history; the engineer can also save strategy revisions.
Local and remote edits use revision checks: after a conflict, reload the saved plan
and review it before saving again. Your imported recordings, engineering library,
AI connection, and workspace administration are available only on the racing PC.

1. [Install Tailscale for Windows](https://tailscale.com/download/windows) on both PCs
   and sign in. Each person should use their own Tailscale account.
2. In the [Tailscale machines console](https://login.tailscale.com/admin/machines),
   share the racing PC with the engineer and have them accept the invitation. Add
   viewers in the same way. Keep the racing PC owned by a user: tagged clients do
   not provide the user identity this app requires. See
   [Tailscale sharing](https://tailscale.com/docs/features/sharing) and
   [Serve identity headers](https://tailscale.com/docs/features/tailscale-serve).
3. Restrict the invited users to TCP port **8443** in your tailnet access policy,
   using the example below. Device sharing and Stint's allowlist are separate:
   a person needs both network access and an allowed login.
4. With Stint running, open PowerShell in this project folder and run:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\Setup Remote Pitwall.ps1"
   ```

   Follow Tailscale's HTTPS consent prompt if shown, then rerun the helper. It
   inspects existing Serve configuration, refuses a conflicting 8443 service or
   public Funnel, and adds only `https://your-racing-pc.your-tailnet.ts.net:8443`
   forwarding to `http://127.0.0.1:8766`. It preserves other Serve services.
   [Serve CLI reference](https://tailscale.com/docs/reference/tailscale-cli/serve).
5. In **Live → Remote pitwall**, refresh status, verify the HTTPS address and
   logins, select **Enable private remote access**, and save. Give the engineer
   the displayed link; they open it while connected to Tailscale. Status lists
   recently connected users and their roles. Up to eight remote tabs can stream
   simultaneously; close unused tabs when all streams are occupied.
6. Enter the car and choose **Enable pit control** locally. The engineer edits
   **Fuel**, **Begin fueling**, **Auto Fuel / margin**, individual tires and pressures,
   **compound**, **tear-off**, and **fast repair**, then chooses **Apply to car**.
   **Load next planned stop** fills the draft with the whole liters and tires
   from a feasible committed stop. Review the changes before applying.
   A stale draft is blocked again at dispatch. Reload it or choose **Use as
   manual draft** to make an independent request. **Use actual selections**
   discards the draft. Unchanged fuel quantities keep their actual precision.

Only the dedicated loopback listener trusts Tailscale's authenticated identity
headers. Remote writes require the configured HTTPS origin. Serve supplies the
identity; there is no additional Stint password. Public Funnel, port forwarding,
and exposing the main workspace listener are outside this configuration.

An example network grant for invited users is below. Replace `100.101.102.103`
with this racing PC's Tailscale IPv4 address and merge the entries into your
existing policy. Preserve unrelated rules. Review any other matching grants or
ACLs: access rules are additive, so an existing broad allow can still grant other
ports. If the engineer is a member of your own tailnet, use their login as the
source and review their existing grants as well. Validate the policy in the
Tailscale console. [Grants syntax and shared-user selector](https://tailscale.com/docs/reference/syntax/grants).

```json
{
  "hosts": { "stint-racing-pc": "100.101.102.103" },
  "grants": [
    {
      "src": ["autogroup:shared"],
      "dst": ["stint-racing-pc"],
      "ip": ["tcp:8443"]
    }
  ]
}
```

Pit control resets after server restart, session change, or detected driver change.
**Disable pit control** revokes it immediately; disabling remote access also disarms
it. Disconnection suspends commands and cancels pending requests. After recovery,
the engineer must explicitly apply a new request. Replay, stale data, an absent
driver, missing required channels, and active pit service block commands.

Fuel requests use whole liters within the SDK's permitted capacity. **Begin fueling**
controls the refueling checkbox independently of the saved amount; zero clears
the saved amount and disables refueling using a bounded relative fuel macro. Pressure inputs use
whole kPa; iRacing enforces car limits, and telemetry readback exposes clamping.
Changed pressures appear in blue with **Was … kPa** below, compared with the
current cold-pressure setting. The note survives Apply and clears when the values
match. If cold-pressure telemetry is unavailable, the initial next-stop selection
is used as the comparison for that session.
The compound list comes from the active car; changing compound selects all four
tires. Tear-off and fast-repair selections have separate controls, and remaining
fast repairs are shown when available. Actual selections are shown beside the draft.
Auto Fuel uses iRacing's documented macro and is available only when the SDK
reports fuel data ready in a Race session. Its margin has no SDK readback, so it
is explicitly labeled as sent and requiring a black-box check. A margin is sent
only when edited or when enabling Auto Fuel. Pit-stall and active-service states
block Apply to car. A request
is **Pending** until subsequent telemetry confirms it within two seconds. Results
can be **Confirmed**, **Partially applied**, or **Unconfirmed/failed**. Delivery to
the SDK alone is not confirmation. Stint never retries or rolls back a partial
batch and does not reassert selections after manual changes. Check the actual
values before applying a new request.

Confirmed selections queue a private iRacing message to the current driver's own
SDK car number: `(Stint) Pit selections applied by Race Engineer: ...`. The name comes
from the allowed Tailscale user, never from the command body. Local applications
are attributed to Local driver. Pending, failed, or partially confirmed selections
do not send a success message. Chat delivery is tracked separately from pit
readback, and failure does not repeat or roll back a pit command.

Settings and allowed users persist in `data/remote-settings.json`; control
authorization does not. Race history records local authorization/revocation,
engineer identity, requested selections, observed results, and command failures.
This release supports one racing PC. Team handovers between racing PCs and automatic scheduled pit commands remain
future work. Car-specific pit-stop adjustments are outside the current control scope.

To shut down just Stint's Serve endpoint while preserving other services:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\Setup Remote Pitwall.ps1" -Disable
```

Remote verification: `python tests/browser_remote.py` checks engineer/viewer
workflows, concurrent edits, confirmation, reconnect/revocation, and desktop/mobile
layouts using a local HTTPS identity proxy and fake SDK. It requires Playwright,
Microsoft Edge, and `cryptography`. `python tests/validate_remote_endurance.py`
simulates eight hours at 20 Hz with eight remote streams and checks bounded memory
buffers and a 64-car load. Unit tests include command delivery/readback failures,
security boundaries, and lifecycle changes. Before race use, verify pit commands
and black-box readback in an offline session, then test the complete connection
from the engineer's PC over Tailscale; synthetic tests do not establish those checks.

**Real remote acceptance completed on October 13, 2026:** A teammate accessed Live
telemetry, timing, and the map from his PC over Tailscale and applied fuel/tire
selections. The driver verified the changes in iRacing's black box. The race journal
independently records a confirmed 50-liter request with LF/LR tires selected and
RF/RR unselected in the Corvette at Indianapolis Road Course. See
[simulator acceptance](../REMOTE_ACCEPTANCE.md) for the evidence and tested scope.

## Compare laps from different recordings

Open **Lap comparison** for a separate workspace with independent **Selected** and
**Reference** IBT and lap selectors. Import into either slot or choose an existing
recording. Each defaults to its fastest clean lap; other complete laps remain
selectable with their incident, pit, or exclusion warnings. Both recordings must
use the same track ID and configuration. Different cars are allowed with a warning.
The existing Telemetry lap overlay and setup-focused Compare Stints worksheet remain available.

The segment table starts with the largest time losses. **Selected minus reference**
is the sign convention: positive means time lost, negative means time gained.
Sorting also supports largest gains, absolute difference, and track order. Select
a segment to highlight its map range, zoom the traces, and inspect both laps’
entry/exit and minimum/maximum speeds, maximum brake percentage, and pedal durations.
Measurements use retained original samples. The **Min/max** display preserves peaks at full-lap zoom.
Select a minimum or maximum to inspect the samples around it. **Native** shows each recorded
sample in the visible interval. Select **Full lap** to reset the range.
Comparison charts use the same order and colors as Telemetry: speed blue, throttle
green, brake red, steering cyan, with white reference traces. Each header shows
**▼ minimum / ▲ maximum / ◆ arithmetic average** for the visible range, separately
for each recording and lap. Delta statistics align original selected timestamps
with the original reference recording by lap distance; they exclude extrapolation,
reference gaps, and synthetic finish samples. Map labels stay at a compact screen
size when zooming.
Segment timing uses linearly interpolated original timestamps at shared distance
boundaries, with the imported lap’s first/next-lap timestamps anchored at 0/100%.
Segments cover the lap once and their deltas add to the total. Telemetry gaps or
backward progress prevent alignment. Summary-only sessions need **Attach original IBT**.

Confirmed corner profiles seed a shared, non-overlapping corner/straight map.
Otherwise steering/braking estimates seed editable corner zones; these can include
corner complexes and are not official corner numbers. **Edit segments** lets you
rename, add/delete, or adjust corners numerically or by dragging map handles.
Straights fill the gaps automatically. A start greater than the end crosses the
finish. **Apply draft** recalculates; **Save for track** reuses the boundaries for
that exact configuration across recording pairs. **Reset map** restores the
confirmed profile or automatic detection. Comparison boundaries and their revisions
are stored separately in `data/comparison-segments`; numbered analysis profiles
are unchanged. Recording/lap selections are remembered in this browser.

The map overlays the selected laps’ recorded GPS trajectories at a shared geographic
scale when usable Lat/Lon samples exist. Toggle paths, pan, or zoom to inspect them.
Without lap GPS, a matching saved circuit outline is used when available; otherwise
a labeled lap-progress diagram is shown. The **Driving line close-up** follows corner selection and chart hover, using a shared
meter scale and showing the distance between the two paths at the same lap distance.
Selected is solid blue; reference is solid white. The paths continue through the
close-up frame rather than ending at the selected distance window. Its +/− controls zoom the local
view, and **Whole segment** fits the entire selected segment. **Aerial track** places
both paths over georeferenced photographs of the actual pavement and curbs in the
overview and close-up. The current source is USGS/USDA NAIP imagery for the continental
US. The first load needs internet access; the image is cached by track configuration
in `data/track-imagery` and reused offline. Only the track's geographic bounding box
is requested from the public imagery service; lap samples are not uploaded. The source
and attribution are shown beneath the controls. Unsupported locations or failed
requests retain the GPS view and offer a retry. Real-world imagery can differ from
the simulator's layout or GPS alignment. GPS is a display aid, not a surveyed line
measurement. Review fuel, tire state, traffic, and conditions before interpreting
pace differences. Missing channels display unavailable values.

Checks: `python tests/test_lap_comparison.py` and
`python tests/browser_lap_comparison.py` use isolated synthetic recordings.
`python tests/test_track_imagery.py` checks image georeferencing, caching, offline
fallback, retry, and local image endpoints without external downloads.

## First track test

1. Use one car and track. Record the setup name and actual garage settings. An open-setup test session is required for chassis changes.
2. Press **Alt+L** in iRacing to enable disk telemetry. Drive an outlap and **4–6 clean timed laps**.
3. Press **Alt+L** to stop logging. Wait a few seconds for the file to finish writing.
4. In Stint, click **Import telemetry**, then select the completed `.ibt` from the detected iRacing folder or file picker.
5. Review the **Setup** worksheet, confirm that it matches the run, then open **Engineer** and fill in the engineering brief: objective, vision, corner/phase feedback, and relevant settings. Click **Save brief & update findings**.
6. Inspect laps, pedal and chassis traces, heuristic driving zones, pace variation, and condition timelines. Exclude eligible laps affected by traffic or other issues using the lap table in **Stint**.
7. Apply one human-reviewed change in the iRacing garage. Record the old/new values and repeat a comparable run.
8. Import the new `.ibt`, record the change, then [review the experiment](#review-a-setup-experiment).

### Watch for new recordings

Open **Import telemetry** and turn on **Watch for new recordings**. Stint checks the newest 100 local files about every eight seconds while this page is running. Background tabs can check less often. Closing the dialog keeps the watch active. Reloading the page ends it.

- Already ready files do not trigger an alert when watching begins. A count beside **Import telemetry** shows newly ready files. Choose a file to import or use **Mark seen** to clear the count without changing your sessions.
- **Just modified** files must settle for five seconds. **Incomplete** files lack a usable fixed header or their declared samples. Stop logging and wait for another scan. **Ready** is a preliminary check. The importer still validates channels and timing.
- Stint skips reading headers of files marked online only by Windows. Selecting one can trigger a download. If its version changes, refresh and select it again. The file picker remains available.
- Alerts track local file versions. A renamed or recopied log can trigger another alert. Detection never starts an import or changes the active worksheet.

## Review a setup experiment

1. Open the **test run**. Save the brief in **Engineer** and tire, traffic or weather notes in **Conditions**. Each button saves only its own fields. In **Stint**, check the lap list for flags or exclusions on both runs.
2. In **Compare Stints**, choose the **baseline**. The car, track ID and layout must match. To study driving lines across cars, use **Lap comparison** on the same circuit layout.
3. Read the median change as tested minus baseline. A negative value means the test run was faster. Check how many laps counted, their spread, fuel, track temperature and setup changes. Open **Inspect included laps** for individual times and omissions. A star marks a corrected crossing.
4. In **Matched laps**, check the number of pairs and how the median changes if you remove one pair at a time. Expand the list for each baseline → current lap, both lap times, starting fuel, track temperature, wetness category and unmatched laps. A reversal means even one pair can change which run appears quicker. If there is no overlap, treat the comparison as inconclusive.
5. Record your decision and reasoning. **Keep the change** and **Revert the change** require two separate, identified recordings with eligible laps. Two imports of one recording can illustrate the effect of an exclusion. Choose **Inconclusive** if a repeat is needed.
6. Use **Saved lap selection** or **Setup and warnings at save** to check an earlier decision. If the evidence changes, inspect the new selection before choosing **Use decision with reviewed laps**. Saving again archives the previous decision.

An unsaved brief, map, condition note, verdict or question stays in this browser tab when you switch sessions. Save before closing the tab. If a second window saved different values, open **Compare Stints → Reload saved run**, return to the edited fields, and choose **Keep my draft** or **Use saved value**. A changed map has a similar choice in **Edit map**. Lap comparison keeps separate layout drafts under **Edit segments → Restore draft**.

### Import garage sheets

Open **Import telemetry → Garage sheets** without a recording, or **Setup → Garage sheets** with a recording open. Select **Import setup sheet** and choose an iRacing HTML garage export (`.htm` or `.html`, up to 512 KiB). A second compatible import selects the previous sheet as the baseline. Switch the baseline to the open recording to compare its garage snapshot with a sheet.

Choose changed, identical, unmatched or all fields. Search by section or setting name. Check the internal title when it differs from the filename. A comparison requires matching exported car and track identifiers. Only the section and label are matched, ignoring punctuation and case. Different units stay visible without conversion. Check unmatched fields before interpreting a change.

Stint stores private originals in `data/garage-sheets`, deduplicates by checksum and excludes them from the AI library. Notes are omitted from the comparison. This operation leaves your telemetry, saved decisions and simulator setup files unchanged.

### Review setup history and individual pairs

In **Setup → Show setup history**, expand the candidate changes since the previous recording. Use **Use as baseline** to compare that recording against the current run. The list groups dated originals by car, layout and simulator build. A shared name can hide different values. A saved snapshot may reflect the end of logging.

In **Compare Stints → Check corners, tire history and traffic**, turn the checks on individually or together. **Inspect pair** includes the excluded pairs so you can investigate each reason. When a condition is unknown, a selected check removes the pair. Turning checks off restores the original comparison. These temporary filters do not edit laps or your saved verdict.

### Compare tire condition

In **Compare Stints → Check corners, tire history and traffic**, select a matched pair. Under **Tire condition**, choose start or end pressure, start or end surface temperature, peak surface temperature, or the preceding 30 seconds. Each row shows the baseline and current wheel readings, current minus baseline for the selected pair and the median difference across retained pairs. A filtered-out pair is still visible for inspection.

Surface temperature averages three points across the tread. The prior reading needs continuous pre-lap running. A dash means the measurement is unavailable. Pressure and temperature do not change the match or verdict. The printable report includes each median difference and its contributing count. These readings cannot establish wear, grip or the number of heat cycles.

Choose a measurement under **Across the tread · lap mean** to see the left, middle and right surface channels for the selected pair. **Left − right** is positive when the left edge is hotter. **Middle − shoulders** compares the middle with the average of both edges. **Tread spread** averages the instantaneous hottest-to-coolest difference, so alternating hot edges still register. These are the native channel positions. Check which side faces the car before interpreting camber.

Open **Earlier pit stops** below the wheel readings when Stint finds a complete stall visit before either lap. Each table shows pressure and mean tread temperature just before stall entry and at the last sample in the stall. Compare left and right to spot partial service. **Likely change** requires a reset to zero with a sharp drop in both readings. **Reset only** lacks that corroboration. **Distance drop** ends above zero. **No reset** describes the odometer alone. **Unknown** means the evidence is missing or ambiguous.

**Tread after pit exit** shows whether a tire was requested at stall entry, then its mean surface temperature at pit road exit and 30 and 60 seconds later. **Conflict** means the two available request signals disagreed. **Unknown** means neither supplied a usable selection. Compare these requests with the evidence above. A checked box alone cannot establish service.

Readings stop at the selected lap start. A dash can indicate that the checkpoint hasn't happened yet, the recording was interrupted, another stop began or a wheel reading was unreliable. The printed experiment lists each earlier stop once per recording side across retained pairs, through the latest relevant lap start. A missing stop section can mean the log started too late. No result proves which tires were fitted.

Choose **Thermal history · before lap** in the tire measurement menu to compare prior surface temperatures per wheel. Select **Prior mean**, **Prior peak**, **Since prior peak**, **Largest drop** or **Reheat after drop**. The two tables below the paired differences show the baseline and current readings together.

- **Prior mean** weights the three-point tread average by elapsed time between adjacent off-pit readings. The last included reading precedes lap start. Coverage can be slightly shorter than track time in the wheel history.
- **Since prior peak** measures elapsed seconds from the first occurrence of the highest earlier reading. The clock includes time in the pits.
- **Largest drop** finds the greatest fall from a high to a later low. A steadily rising tread has zero drop. **Reheat after drop** measures the largest subsequent rise from that low, which can exceed the initial drop. A dash indicates missing evidence or no later reading.
- Pit samples are excluded. A high before a stop and a low after it can belong to the same wheel history when that wheel stays on the car. Check the **Since** column before comparing histories of different durations.
- The experiment export includes the original sample indices, temperatures and coverage of retained laps. Consecutive laps can share one earlier event. Raw surface extremes can be brief and cannot establish a heat cycle, wear or available grip.

For longer changes, choose **Drops** or **Reheats** under **Sustained surface changes**. Compare 5 s and 15 s holds. Both use a 10 °C separation. These are exploratory settings for reviewing temperatures. They do not establish a physical heat cycle.

- For a drop, every sample of the high window must be at least 10 °C above every sample of a subsequent low window. Both windows must last at least the selected duration. For a reheat, a later high window must clear the same separation above the coolest confirmed low.
- **High** and **Rise to** show the lowest temperature held over their windows. **Low** shows the highest temperature in the coolest qualifying window. The figures describe the most recent confirmed drop and any associated reheat through this lap start.
- A dash in a count indicates insufficient valid continuous history. Zero means no event was detected with that rule. Pit entry and gaps end a sequence. Completed counts remain with the observed wheel through stops without a replacement. A new wheel history starts from zero.
- Under **Latest drop confirmed**, expand a wheel for the start and end of its high, lowest and reheat windows. The marker shows the first sample that confirmed the drop. The low window can move later as the wheel cools. Read the lap number at each endpoint, especially across the timing line. A segment name appears only with a shared comparison map or confirmed profile.
- **All confirmations** counts every drop and reheat by 10% lap-distance band, including multiple changes between reviewed laps. The timing line belongs to 0–10%. Missing or invalid lap numbers or positions count as unknown. A missing endpoint stays blank or shows a dash. Counts measure how often the rule qualified there. Speed, time spent in a section and the selected hold can all move or concentrate confirmations.
- Choose **Drops/min** or **Reheats/min** for either hold. The first table compares the entire observed history of each wheel. Select **LF**, **RF**, **LR** or **RR** to compare the same 10% section of the lap across runs. Each rate has its count and observed seconds underneath. A positive delta means more confirmations per minute in the current run.
- The denominator includes all continuous off-pit observation time before the reviewed lap, including time while a hold builds. Pit transitions, missed samples, duplicate timestamps and elapsed time before a wheel reset contribute no time. Each interval belongs to its ending position. Zero means observed time without a confirmation. A dash means there was no usable time or the detector had insufficient history. The **Unknown** band keeps unlocated intervals separate.
- Treat short exposures cautiously. One drop in 12 observed seconds displays as 5 per minute. The qualifying windows can begin outside the band. Rates do not estimate the chance of cooling on the next pass.
- In **Onset and recovery · wheel medians**, choose **Cooling delay**, **Reheat delay**, **Confirmation gap** or **Drop regained** for a 5 or 15 second hold. Each value summarizes one wheel’s available history. The comparison uses current minus baseline. For drop regained, differences are in percentage points.
- Expand a wheel under **Latest drop confirmed** to see onset, hold start and confirmation side by side for cooling and reheating. The 2 °C onset is retrospective. Starting at the first qualifying window, Stint follows the change back to the last departure at least 2 °C from the earlier sustained level. Brief earlier excursions that returned inside that margin are ignored. This marker is an estimate of surface change.
- **Total delay** measures time from onset to confirmation. **Confirmation gap** runs from confirmed cooling to confirmed reheat. **Drop regained** divides the sustained rise from the coolest level by the preceding sustained fall. A 10 °C reheat after a 15 °C drop regains 66.7%. Overshoot can exceed 100%. A missing or interrupted recovery stays unavailable. Completed earlier events still contribute to the wheel median.
- Each count covers the wheel’s observed history before lap start. Compare similar exposure durations. Do not add counts across laps. The same event can appear at multiple lap starts. The exported report includes each retained wheel's confirmation sample and the inclusive sample ranges for the latest event.

### Compare inputs around a thermal event

In **Compare Stints**, inspect a matched pair. In **Tire condition**, choose a 5 s or 15 s drop or reheat view. Expand a wheel under **Latest drop confirmed** and open **Inputs vs previous lap**. Each run uses its own previous lap, even when the other run is the setup baseline.

1. Stint looks for the closest position on the immediately preceding lap within 0.5 percentage point of lap distance, inside the same wheel history. That pass can also contain a thermal event. Missing or ambiguous matches are skipped.
2. At both positions, Stint averages throttle, brake, absolute steering wheel angle and speed over the preceding two seconds, weighting each reading by its duration. It measures the change in mean tread surface temperature from the anchor to exactly two seconds later. Both windows must be complete, off pit road and free of timing gaps. The two passes cannot overlap.
3. Each difference is the onset lap minus the previous lap. For example, a fall of 8 °C after onset compared with a fall of 5 °C on the previous pass gives −3 °C. Going from 40% throttle to 60% gives +20 percentage points. The inspector shows median differences, counts and the most recent paired positions. The experiment export includes the corresponding sample indices.

**Read ρ as an association.** A positive Spearman rank correlation means larger input differences tend to accompany more warming or less cooling. A negative value indicates the reverse. A dash means fewer than five usable pairs or no variation in at least one quantity. A channel can have fewer pairs than the wheel. Repeated corners and wheels share evidence. Speed and pedals can move together. This comparison cannot isolate a cause or estimate grip.

### Compare thermal inputs by corner

Under **Inputs vs previous lap**, expand a turn in **By corner · Cooling** or **By corner · Reheat**. Check the wheel, run, lap-distance range, pair count and number of distinct onset laps. Use **Lap Comparison** to save a map if the two runs have no common confirmed profile. Both runs use the same map revision.

- Each pair belongs to the corner containing **both** the estimated onset and the previous-lap position. A window can extend beyond the corner. Onsets outside corners and matches across boundaries remain in the whole-wheel comparison. Confirmation can occur farther down the track.
- Each onset lap contributes its median input difference and median surface change difference for that channel. Three events in a single lap count as three pairs and one lap. Each channel needs five usable laps with variation for a rank coefficient. A dash is inconclusive.
- An increase in approach speed can coincide with less braking and more throttle. Check all four channels. A positive speed coefficient tells you how differences moved together among matched events. It cannot predict whether another event will occur.

The printable experiment includes each retained lap's available corner summaries. Repeated snapshots share earlier events. For offline development, add `--corners` to the [original-recording report](#reproduce-comparisons-from-original-recordings) command. The JSON records the built-in map status, revision and segments under `context.corners`. Link a phase's `driver` corner groups to segments by ID. This optional inventory uses validated built-in profiles and ignores workspace edits.

### Test thermal windows

In **Compare Stints → Tire condition**, choose a drop or reheat hold, expand a wheel under **Latest drop confirmed** and open **Time windows and non-event passes**. Select a mapped turn and direction. The panel covers confirmed events before the reviewed lap. It requires recorded inputs and a shared corner map.

Read across **1 s**, **2 s** and **3 s**. Each column averages the inputs before the estimated onset and measures the surface change from onset to that many seconds afterward. Each cell shows the median difference, event minus reference. Under the input difference, ρ shows its rank correlation with the difference in surface change. Throttle and brake use percentage points, steering uses absolute wheel angle and speed uses km/h.

- **Previous lap** uses the immediately preceding lap in the same wheel history. That pass may also have an event. The same pairs must work at all widths, so the two-second column can differ from the standalone two-second inspector.
- **Non-event** searches backward up to five laps, nearest first. Both positions must be in the same turn and within 0.5 percentage point of lap distance. A control lap cannot have a confirmed cooling or reheat onset in this turn for the selected hold. Its three-second window on either side also needs one extra hold of uninterrupted off-pit observations on both sides, free of overlapping onset-to-confirmation intervals. A five-second hold therefore requires eight seconds either side. The first eligible match uses that event lap and reference lap once per wheel history, turn, hold and direction. Unmatched counts explain the remaining events.
- **Check coverage first.** Within a comparison, each input uses the same observations at every width. Multiple events on a previous-lap comparison contribute a single median per onset lap. A dash means fewer than five usable laps or insufficient variation. The two references can use different event sets. Compare the sign and size across windows before interpreting a large coefficient.

A non-event pass can still show temperature movement. These rules describe what the detector confirmed within the available history. They do not estimate event probability or establish a driving cause. The experiment export includes retained comparisons, window order, counts and last sample indices. The private `--corners` inventory exposes the same groups under each hold's `windows` field.

### Match initial tire state

In **Time windows and non-event passes**, open **Initial tire state** and choose a turn and direction. Compare the last event and control laps, then read the median absolute gaps across all their matches. For example, a small gap on the latest lap can hide larger differences earlier in the run.

The comparison starts three seconds before each pass, before the widest input window. Stint takes the last tread surface reading strictly before that boundary, the time-weighted mean over the preceding ten seconds and the wheel odometer. It requires continuous off-pit observations within the wheel history. These are surface and distance observations. They cannot establish carcass temperature, remaining grip or tire identity.

The search uses the same five earlier laps and non-event exclusions as above. It allows at most **3 °C** difference in each temperature measure and **10 km** in wheel distance. Among eligible passes it minimizes the sum of squared gaps divided by their respective squared limits. A tie goes to the most recent pass. The selection uses neither driver inputs nor the subsequent temperature change. Each event lap and each control lap can contribute once per history, corner, direction and hold, independently of the original comparison.

Check unmatched counts for missing history, readings outside the limits, repeated laps or unavailable passes. Five usable laps and variation in both quantities are still required for a rank correlation. These limits are exploratory. Keep the previous-lap and nearest non-event results alongside this one to see how coverage changes. The experiment export includes the matching rules, last lap numbers, median gaps and unmatched counts for retained comparisons.

### Validate thermal sessions

Under **Tire condition**, expand **Session check** for the selected pair and hold. Stint requires distinct positive iRacing session IDs, matching car and build, and a shared corner map. Each lap-start history needs three distinct state-matched event laps on the same wheel, turn and direction. **Base** and **Current** show median surface change over two seconds after onset minus change on the matched pass, in °C. **Δ** is current minus baseline. A missing row means insufficient comparable evidence. Several selected pairs can share the same history, so avoid counting rows as independent trials.

For a local session-level check, build a corner inventory from development files only. Choose new filenames for each run.

```powershell
python calibration.py --corners dev1.ibt dev2.ibt --output output/dev.json
python thermal_validation.py output/dev.json --output output/baseline.json
```

The retrospective check holds out the latest known session as a whole. It also freezes a separate reference using **all** identified development sessions for later testing. To evaluate previously unseen recordings, keep that file unchanged and run

```powershell
python calibration.py --corners new1.ibt new2.ibt --output output/new.json
python thermal_validation.py output/new.json --reference output/baseline.json --output output/holdout.json
```

The validator excludes unknown session IDs, rejects reused recordings or sessions across inventories and checks the protocol. It takes the last cumulative snapshot for each wheel history, then combines eligible histories within a recording, recordings within a session and development sessions using medians at each step. The comparison requires identical car, build, track configuration, map revision, turn boundaries and labels, wheel, direction and hold. Review coverage and setup differences separately.

For each test session, compare `mae_c` with `zero_mae_c` on the same overlapping groups. The first gives the mean absolute error from carrying forward the development contrasts. The second assumes no event versus control difference. Lower is better. No overlap yields null errors. A retrospective split can expose poor transfer even when data have already informed development. Reserve fresh sessions before choosing thresholds for a prospective test.

### Document tire service and reuse

In **Compare Stints**, inspect the matched pairs and open **Tire service log** below **Tire condition**. The table describes the wheels at the selected lap start. **New** and **Reused** describe the tire when fitted. The number reused counts wheel positions across both runs, so it can include the same physical tire twice. Expand **Earlier pit stops** for telemetry evidence.

1. Download the baseline or current template. Its filename and `recording_sha256` identify the original recording. It includes the start and every complete stall visit. Remove all rows without documentation.
2. Keep the supplied sample and wheel. Sample zero describes the tires already fitted at recording start. A positive sample identifies entry to the stall. Use a unique physical tire ID for each wheel, a source reference and one of the states below.
3. Save the UTF-8 JSON with the original filename in `data/tire-service/` under Stint's workspace. Create the directory if needed. Reopen the comparison. Keep this file private. Experiment exports include the retained pairs' tire IDs and source references.

Example entry inside the template's `entries` list

```json
{"sample":0,"wheel":"RF","tire":"RF-018","state":"reused","source":"Crew log 4","prior_use":"Practice 2, stint 1"}
```

- **new** records a first fit. The same ID cannot be new twice on one sheet.
- **reused** records a previously run tire. A prior-use reference is required. Stint relies on the supplied record and cannot authenticate the referenced log or establish total heat cycles.
- **retained** records the same documented tire remaining on the wheel at a stop with no distance reset. The original installation state carries forward.

For later installations Stint requires a distance drop during the recorded stop. It can only attach the installation to a matching continuous wheel history. A gap, an intervening undocumented stop or another reset can leave identity unknown. A conflicting sheet is rejected as a whole. The original telemetry evidence stays available.

### Check setup and service comparability

**Session check → Changed setup values** shows both recorded values for each differing candidate field. Stint uses the recorded setup snapshot, excluding the fields already classified as fuel load or readouts. Some candidate values can depend on the car's condition. A difference does not prove a deliberate garage edit. A matching snapshot cannot prove that settings stayed unchanged throughout a run.

The session table keeps exploratory rows visible. **Tires** gives the common installation state, *different* for mixed states or *unknown* for missing evidence. The count above the table requires matching setup candidates and the same documented installation state. A match does not require the same physical tire ID across sessions.

Add `--match-setup` to the [session validation](#validate-thermal-sessions) commands to compare only identical nonempty candidate sets and values. Add `--service-dir data/tire-service` to require documented installation states. Both options work independently. Use the same options for development and evaluation, retaining the original service sheets with the inventories.

```powershell
python thermal_validation.py output/dev.json --match-setup --service-dir data/tire-service --output output/strict.json
python thermal_validation.py output/new.json --match-setup --service-dir data/tire-service --reference output/strict.json --output output/strict-test.json
```

These checks split groups before aggregation. Fewer shared groups or no score can be the correct result. Keep the exploratory baseline separate.

### Review tire changes

Check **Tire changes at lap start** for each run. A stop label groups the wheels still on the car that likely changed together. **Four together** means all four trace to one visit. **Split changes** means all four trace to multiple visits. **Partial change** leaves some wheels with only log-start evidence. **Unresolved** marks at least one wheel with a gap, an unexplained reset or missing history. The largest gap compares wheel odometers at lap start, in kilometers.

Select **Matching observed changes + compound and distance** to require at least one observed change in each run, the same wheel groups in the same order, a stable matching compound and a distance gap no greater than 1 km at every wheel. For example, a left-side change at Stop 1 can match one at Stop 3 if both right sides trace continuously to recording start. Two recordings with only log-start evidence fail this check. Leave it off to inspect those laps. A match cannot confirm identical physical tires, total age or heat cycles.

Open **Wheel history at lap start** for both laps in the selected pair. Each row shows the distance observed since the start of that wheel’s continuous history, the minutes outside pit road and the highest mean tread temperature before lap start. Use the **Since** column to interpret the figures.

- **Log start** means the tire was already present at the first sample. Earlier use is unknown.
- **Stop 1**, for example, means the wheel shows a likely change at the first recorded complete stop. Another stop without a distance drop preserves that history.
- **Reset** or **Distance drop** means the wheel distance fell without enough evidence to attribute it to service. **After break** starts a new history after a session or data interruption.
- **Unknown** means the necessary readings are unavailable. A dash in the peak column means no reliable earlier tread peak was available.

Distance includes pit road. Track minutes exclude pit road but can include time stopped elsewhere. The experiment report lists each retained pair with the original first sample for each wheel history. Use these as observation windows. The car may have reused a tire, and the recording cannot establish its total age or heat cycles.

### Compare matched corners and export an experiment

Under **Where did the time change?**, pick a segment or open **All segments in lap order**. Stint uses your saved Lap Comparison segments first, then a common confirmed profile. For an unmapped circuit, save boundaries in Lap Comparison and reopen Compare Stints.

**Base** and **Current** are the selected pair. **Median Δ** compares the same segment across pairs passing the active checks. A negative time means the current run was quicker. An excluded pair stays available for inspection. Where a channel is missing, the smaller count appears in parentheses. Brake time uses more than 5% pedal, full gas more than 95% throttle and coast less than 2% on both pedals. Inspect entries, minimum speeds and exits before attributing a change to a setting.

Choose **Export experiment report** to save a standalone, printable HTML file. It includes the active filters, paired and omitted laps, setup changes, segment medians, map revision and recording checksums. The file contains setup information. Review it before sharing. Notes and saved decisions stay in the workspace.

### Plan a controlled setup test

Open **Compare Stints → Plan a controlled test** with the original recordings attached. A uses the baseline's recorded setup candidates. Choose one changed candidate to copy into B. Check that it is an adjustable garage setting, that the value is legal and that making the change leaves other recorded candidates unchanged. Calculated readouts can still appear among the candidates. When the setup changes several dependent values, plan a different test. Stint does not edit the car.

- **Repeat baseline** uses two A runs in each session. Measure second-run drift before interpreting a small setup difference.
- **One change** uses A then B in the first session and B then A in the second, or the reverse. Choose the starting order before recording. Keep the same driver, warm-up, starting fuel target, weather, time of day and service procedure. Give each session a distinct positive iRacing SubSessionID and record two separate IBTs per session.

Set the minimum usable pairs **per session**. Three is an exploratory default. Plan extra laps for out-laps, traffic and other exclusions. Choose **Build test plan**, name the experiment and choose **Save to library**. Use **Download plan** for a separate copy. Editing a control clears the prior preview. The local JSON records the schedule, both candidate sets, matching rules, library recording hashes and known session groups. Keep the original file. Its fingerprint detects accidental edits. Library counts indicate whether the runs are present by setup alone. Resolve skipped imports first.

The two sessions serve as blocks, following the [NIST discussion of blocking](https://www.itl.nist.gov/div898/handbook/pri/section3/pri332.htm). The schedule is counterbalanced. It does not randomize the starting order or remove carryover, driver learning or changing track effects.

### Use the experiment library

Open **Compare Stints → Experiment library**. The library is local to this Stint workspace. You can return to saved tests without rebuilding the original comparison.

1. Choose a saved plan or use **Import plan** with a previously downloaded Stint plan JSON. The plan fingerprint identifies it. Saving the same plan again keeps its original name and results. A modified schedule or changed pair threshold requires a new plan.
2. Import your four new IBTs normally. Choose **Refresh**, open **Score four new recordings** and select two recordings from each session. The list checks recording date, car, track, configuration and simulator build. It hides duplicate files. Scoring also checks the original files, session IDs, exact setup values, analysis version and order.
3. Choose **Score selected runs**. Stint uses the same scoring rules as the offline workflow. It reads the retained originals and any [service sheets](#document-tire-service-and-reuse), independently of worksheet exclusions. Keep the recordings and sheets unchanged while scoring.
4. Compare **Telemetry checks** with **With tire records**. Open each session to see run filenames, lap numbers, paired changes, tire matches and exclusions. A direction warning means one session favored A and the other B. For A/A it means the drift reversed. Read the individual medians before acting on the combined value.
5. Choose a prior result in **Saved results**. Scoring identical evidence reopens the same result. A changed service sheet or a new set of runs can add a result without overwriting earlier scores. **Download plan** retrieves the frozen plan. **Export result** saves the selected evidence, including recording names and fingerprints. Keep exports private.

Plans and scored snapshots live in `data/setup-experiments/`. The saved results describe the files at scoring time. A later change to the evidence does not silently update those snapshots. Refresh and score again to check the new evidence. A damaged record is skipped and counted in the library. Preserve the local file for investigation.

#### Run pre-session checks

Open a saved plan under **Compare Stints → Experiment library → Pre-session checks** before collecting new test data. Read the run order and setting values. The target adds one usable lap per run above the required pair count so a removal check may be possible. Include extra margin for traffic, out-laps, unmatched conditions and exclusions.

1. Select an original from the frozen history and choose **Check recording**. Only previously recorded files listed in the plan are available. New validation runs remain outside the rehearsal. The A and B labels compare all candidate setup values. Other means neither target matches.
2. Check the historical session ID, setup and channel warnings. Stint verifies the retained IBT, reanalyzes it independently of manual exclusions and applies the existing condition and single-lap evidence checks. Usable laps have sufficient fuel, temperature, wetness, wheel distance, settings, continuity and traffic data. Tire records additionally require documented use on all wheels. Several reasons can apply to the same lap. No pace comparison is calculated.
3. Confirm each checklist item manually at the simulator. Detected folders only show that a search location exists. They cannot establish active logging, current setup or future recording quality. Inspect a newly closed IBT after each run.
4. **Export run sheet** saves private JSON with the plan ID, four ordered slots, tolerances, current confirmations and the optional rehearsal. These notes are separate from scoring and do not modify the plan. Changing the rehearsal selection clears its report. Reloading the plan clears the checklist.

A successful historical check cannot guarantee valid pairs across files. After collecting two fresh sessions, score the recordings and check the exclusions.

#### Verify runs and resume an experiment

After logging stops, import each completed IBT. Open **Compare Stints → Experiment library**, choose the frozen plan and select **Refresh**. Open **Post-run checks**. Verification is optional and does not reveal pace differences or change the saved plan.

1. Select all recordings collected so far, starting with session 1, run 1. Choose **Verify and save progress**. Stint orders them by recording time. A setup mismatch, tied timestamp, wrong session or reused file prevents a new snapshot. The previous check remains intact.
2. Review the four slots and the next requested setup. Usable counts are individual laps. Once both recordings of a session exist, Stint matches them under the frozen rules and shows usable pairs and the subset with comparable tire documentation. Expand warnings for exclusion reasons. Four checked files can still yield too few pairs.
3. To continue after reload, choose a saved revision, click **Select saved runs**, add the next recording and verify again. Switching revisions clears the current file selection. Identical evidence reuses its snapshot. **Export check** saves a private JSON record with filenames, recording and service fingerprints, counts and warnings.
4. Review flags on refresh if an original is absent or a service sheet changed. Reverify to check the full file contents and save revised evidence. A stored check describes its original inputs. Missing or damaged records must be restored before they can be relied on.
5. After verifying all four runs, choose **Score selected runs**. To score a previous check, choose that revision and **Select saved runs** first. Stint matches recordings by their contents, so reimporting the same IBT under a new workspace ID still works. Scoring reopens the originals and checks each tire record against the selected revision.
6. If the evidence changed, review the files and choose **Verify and save progress** again before scoring. Earlier checks and results remain available. Changing a checkbox starts a manual selection. Scoring a manual selection uses current evidence without requiring a saved check.

**If a frozen plan fails to import**, use the unchanged JSON from the library. Stint recognizes browser formatting of whole-valued protocol limits and preserves fractional recording timestamps. Both the library and the offline scorer check the original fingerprint and experiment design. If the schedule, pair minimum or setup change needs revision, create a new plan before collecting runs.

#### Check against same-setup drift

Start with two same-setup A/A sessions, then run a separate two-session crossover. Save both plans with the same A configuration, car, layout, simulator build, analysis settings and pair minimum. Aim for at least one more eligible pair per session than the frozen minimum. Document tires for every run.

1. Score each plan in the library. Select the crossover and the result revision you want to review.
2. Open **Check against same-setup drift**, select the earlier A/A result and choose **Check drift**. The menu shows the save time and short result ID. The report shows recording starts. Four distinct sessions and eight distinct files are required, with both A/A sessions first.
3. Read the telemetry and tire-documented panels separately. A/A measures second run minus first. AB and BA both measure B minus A. Opposite signs or a zero median prevent a consistent direction.
4. Compare the smaller absolute crossover median with the larger absolute A/A median. Equality counts as within drift. The removal column gives the minimum and maximum medians across all ways to omit one pair in that session. A dash means the remaining pairs would fall below the frozen minimum.
5. The removal margin uses the weakest crossover change in the original direction minus the largest absolute A/A shift, allowing a deletion in each session. A nonpositive margin means the separation can disappear. **Export drift check** saves a private JSON report with both plan IDs, both result IDs, session IDs, timestamps and per-session summaries.

These are descriptive checks on saved evidence. A positive margin does not establish statistical significance or control for every weather, tire or driver difference. The comparison uses the selected revisions even if newer records exist. Rescore the underlying experiments when evidence changes.

#### Score the four new recordings

For offline scoring, save the downloaded plan as `output/plan.json`. Substitute the paths to your four new recordings below. Use unique output filenames.

```powershell
python calibration.py session1-first.ibt session1-second.ibt session2-first.ibt session2-second.ibt --output output/test.json
python controlled_setup.py output/plan.json output/test.json --output output/result.json
```

Add `--service-dir data/tire-service` to the second command for [documented installation checks](#document-tire-service-and-reuse). The CLI uses the recording timestamps, independent of the order in which files were supplied. It requires a later recording time than the frozen library, new file and session identities, unchanged analysis rules, the same build, car and layout, and the planned order and exact setup values. A build change requires a fresh baseline and plan.

Each session uses the ordinary one-to-one lap match within 1 L fuel and 2 °C track temperature and equal known wetness. The original inventory uses automatic lap eligibility. Temporary worksheet exclusions do not apply. Stint then screens the fixed pairs for continuous observations, compound, wheel distance, controls and traffic. No rematching takes place after screening.

Read `events` for the recording hashes, unmatched laps, exclusions and retained pair IDs. Exclusions can overlap. **Provisional** requires the telemetry checks. **Documented** also requires matching new or reused installation states on each of the four wheels. Missing evidence or too few pairs in either session withholds the corresponding combined score.

The primary result is the median of the two session medians in seconds. Negative favors B, or the second run for A/A. Check the spread and sign reversal alongside it. For a crossover, half the AB minus BA contrast estimates the second-run effect under an additive model. A/A reports the median second-minus-first drift. Two sessions support a repeatability check only. Repeat the experiment before making a general performance claim.

### Check repeatability across events

Open **Compare Stints → Check other events**. Stint searches the saved library for both sets of candidate settings on the same car, track layout, simulator build and analysis rules. It checks the retained originals for an iRacing event ID. A repeated filename alone cannot establish a repeat.

- **Different settings** · Each known event must contain both configurations. Stint pools eligible laps by configuration within that event and matches each lap at most once. Two or more events with matched pairs yield an equally weighted median of event medians. Check how the result changes when one event is removed. A reversal warrants more testing.
- **Identical settings** · Compare each later event with the earliest known eligible event. A shared reference can show drift but cannot supply independent tests of a setup change.
- Open each row to inspect original checksum prefixes, session and lap numbers. The check uses saved exclusions and the usual fuel, temperature and wetness limits. Temporary wheel, cockpit and traffic filters apply only to the selected two-run comparison.
- Choose **Refresh event check** after other imports or edits. Exporting the experiment after this check includes its event summary. Unidentified events are counted separately. Duplicate imports count once, prioritizing the selected runs, then saved IDs in ascending order.

Treat the result as observational. The same event can include different drivers, weather, track states and fuel histories. A distinct event ID alone cannot establish statistical independence.

### Reproduce comparisons from original recordings

From the project folder in PowerShell, create a private report folder and run the offline inventory.

```powershell
New-Item -ItemType Directory -Force output | Out-Null
python calibration.py --retained --track-id 448 --output output/indy.json --markdown output/indy.md
```

Use different output names on each run. Replace `--retained` with paths to finished IBTs to select specific recordings. Omit `--track-id` to include every layout and use `--car-id` to limit the car. The tool reads original bytes and reapplies automatic eligibility. It leaves imports untouched. **Compare Stints** also honors worksheet exclusions, so its sample can be smaller.

Read the Markdown table for overlap and sensitivity. Inspect the JSON for exact checksums, source sample ranges (stop exclusive), signal units, setup fields, omitted laps, session metadata, and brake bias, ABS and traction control events at native sample positions. Unknown session groups cannot establish independence. Treat both reports as private. The repository ignores `output/`.

### Build an offline circuit reference

Choose one car, layout and simulator build. With the retained originals and a fresh inventory from this version, run the following in the project folder. Substitute your IDs and use new filenames for each run.

```powershell
New-Item -ItemType Directory -Force output | Out-Null
python calibration.py --retained --car-id 184 --track-id 448 --output output/indy-sources.json
python circuit_reference.py output/indy-sources.json --output output/indy-path.json
```

The second command checks each checksum and repeats the lap analysis. For a restored set of recordings, pass `--recordings` followed by the directory of checksum-named IBTs. Keep the data private. Mixed builds or a stale inventory require a new selection. Each path includes its source lap ID and original sample interval.

Inspect `grid_checks` first. Compare path lengths, curvature, grade and timing-line closure at three spacings. The 2 m profile has one point per station, with an implicit segment back to the start. Each lap's `offset_m` array uses those same stations. Positive values lie to the left in the direction of travel. Review `omitted` for rejected laps and `repeated_times` for intervals unsuitable for speed reconstruction. The output describes recorded driving. It leaves track limits and a conservative lap time unresolved.

### Replay straight-line maneuvers

Use a current [calibration inventory](#reproduce-comparisons-from-original-recordings) and original recordings. Read the Markdown run table first. The example fits R2 and evaluates R3 and R4, with row numbers local to that inventory.

```powershell
python maneuver_replay.py output/indy.json --fit 2 --evaluate 3 4 --output output/replay.json
```

Choose a new output path. Use `--recordings` to point at another directory with the checksum-named originals. The command verifies the selected recordings, build, car, layout, session grouping and lap selection. It rejects duplicate recordings and a known event shared between fitting and evaluation. Unknown groups stay explicitly unknown. All results are development evidence.

Inspect `fit_counts` for missing maneuver types and `fit_at_grid_edge` for an optimum at a search boundary. In each evaluation, read `summary`, `rejected` and `residual_groups` before interpreting a small median. Each window links to native sample indices, with the last index excluded. Errors are predicted minus recorded. The 10 m/s braking metric measures distance from the start of the window until speed has fallen by 10 m/s. A negative error means the model slowed too early. Missing crossings remain unavailable.

To test the effect of grade, pick another recording of the same car, layout and build. The following example reserves R6 for geometry. Choose row numbers from your own inventory.

```powershell
python maneuver_replay.py output/indy.json --fit 2 --evaluate 3 4 --grade-from 6 --output output/replay-grade.json
```

The command rebuilds the 2 m reference grid from the selected original. It rejects reuse of any fit or evaluation file or known event for geometry. Check `geometry.session_relation` separately from `session_relation`. Unknown event identifiers prevent confirmation of independence.

- `flat_baseline` preserves the flat-road calculation.
- Each evaluation's `fixed_coefficients` applies the grade profile with the flat model held fixed.
- The main evaluation uses the same grade profile with coefficients fitted again on the training file. Compare both versions against flat using their respective `paired_errors`.
- `median_change_abs_error` is the median of the individual changes in absolute error. Negative means smaller error. Check the common count and improvement count too. The difference of two medians can have a different sign.

The replay knows the driver's inputs and measured initial speed. It cannot choose a braking point, establish an ideal setup or simulate a complete lap. Record repeated coast-downs, acceleration and braking at known fuel loads and consistent settings before attempting to isolate resistance or braking behavior.

### Test brake response

Use the same inventory and split as the straight-line replay. Omit `--grade-from` for a flat-road experiment. The example fits R2, uses R6 only for geometry and scores R3 and R4.

```powershell
python brake_response.py output/indy.json --fit 2 --evaluate 3 4 --grade-from 6 --output output/brake-response.json
```

1. Check the event relationships, `fit_windows`, `fit_rejected` and each recording's `rejected` list. Every accepted window needs 0.5 s of continuous earlier pedal data from the same lap.
2. Compare `original`, `instant_refit`, `one_tick` and `response` on the same windows. The last three fit braking gain to the first second. The last also selects a time constant from the training grid. A boundary result warrants extra scrutiny.
3. Inspect `checkpoints` for signed and absolute speed errors in m/s. The clock starts at the selected window, which may already be partway into braking. Unknown ABS samples stay out of the no-intervention subset. Inspect `by_throttle` for in-gear pedal overlap.
4. Check the full-window speed error, final speed and distance error and the distance to lose 10 m/s together. Missing crossings do not count as zero. A better fit at one point can coexist with worse behavior later.

This experiment estimates effective response. It cannot distinguish sensor timing, brake pressure, tire forces and ABS from these recordings alone.

### Test speed-dependent braking

Add `--speed-study` to fit three additional cases on the complete braking windows. As above, substitute recording numbers from your own inventory. Omit `--grade-from` for a flat reference. Use a fresh output path.

```powershell
python brake_response.py output/indy.json --fit 2 --evaluate 3 4 --grade-from 6 --speed-study --output output/brake-limits.json
```

- Compare `full_gain` (pedal gain alone), `constant_limit` (fixed maximum braking acceleration) and `speed_limit` (maximum can rise with speed). Each case can fall back to the simpler one. Check `models` for the actual coefficients and grid warnings.
- Open `speed_study.leave_one_lap_out` to see whether omitting one training lap changes the limit. The time constant and resistance remain fixed. This tests sensitivity within the training data.
- In each evaluation, read `speed_limit.vs_constant_limit` for paired errors. A negative median change favors speed dependence. The median change across pairs can differ from subtracting the two case medians. Check counts for missing crossings.
- Inspect `speed_limit.by_measured_range` for the same comparison split by whether the entire recorded trace stays within training speeds. Each case also counts its own predicted excursions in `outside_fit_speed`. A window’s `limited_s` measures time the model clipped demand. `release_from_peak` is the drop from peak to final effective pedal fraction.

The ceiling is an experimental approximation. It cannot tell you the amount of grip left in a tire. See the [model and research notes](OVERVIEW.md#speed-dependent-braking).

### Diagnose brake channel timing

Use the separate channel study to investigate why a replay drifts under braking. Rebuild older calibration inventories first. Select distinct training, evaluation and optional grade recordings from the same car, circuit layout and build. Use a new output path each time.

```powershell
python brake_response.py output/indy.json --fit 2 --evaluate 3 4 --grade-from 6 --channel-study --output output/brake-channels.json
```

1. Check the session relationship and rejected windows first. This study needs native four-wheel speeds, brake-line pressures, raw and reported pedals, ABS flag and factor, lap position and matching sampling rates. Missing channels stop the study. Unsupported windows are excluded from all cases together.
2. Open `channel_study.alignment` for the training pressure fit. Compare `aligned_pedal` against `pedal` in each evaluation. Both predict from pedal input. The aligned version delays it by the selected number of samples.
3. Treat `line`, `pedal_factor` and `line_factor` as diagnostic replays. They consume recorded pressure, the recorded ABS factor or both. A gain here suggests a useful experiment for the model. It cannot establish predictive accuracy.
4. In `release_groups`, compare the absolute error already present at release with subsequent drift. Windows without a sustained release stay in the main comparison and have no release score.
5. Inspect `overlap_support` and `channel_windows`. Raw throttle and simulator-reported throttle may disagree. A zone with a minority count of zero lacks an opposing condition. A single example is weak evidence. Compare repeated runs in the same braking zone before drawing conclusions about drivetrain torque.

6. Check `rolling_coverage` in the training and evaluation records. It lists fixed-gear coasts and high-power windows separately with their speed ranges and wheel-speed differences. A steady speed under power can mask tire slip. An in-gear coast still includes drivetrain losses.

[Model details and limits](OVERVIEW.md#brake-pressure-and-abs-diagnostics)

### Test predicted wheel speeds

Use the same calibration inventory and channel requirements as the brake channel study. Use fresh output names. This study runs on flat ground, so compare it to the aligned pedal results in the same report.

```powershell
python wheel_study.py output/indy.json --fit 2 --evaluate 3 4 --output output/wheels.json
```

- Check `fit_windows`, `fit_rejected`, each evaluation’s `rejected` list and the session relationship. A window that leaves the 10 m/s minimum speed range in any case stays out of all scores.
- Compare `controlled` with `uncontrolled` and `vs_aligned_pedal`. Check car speed, both axle speed errors, time locked and the distance needed to lose 10 m/s. Wheel RMSE compares simulated peripheral speed with the mean logged speed on the corresponding axle.
- `reduced` counts native samples where the model reduced demand on either axle. `abs_observed` counts logged ABS indications and `both` counts simultaneous indications. Their thresholds can differ. Compare the timing as well as the totals.
- Inspect `finer` and `max_step_change_end_m_s` for numerical sensitivity. Check `lower_mu` and `higher_mu` for sensitivity to assumed grip. The `aero`, `no_transfer` and `aero_no_transfer` cases isolate additional vertical load and load redistribution.

[Equations, research and limitations](OVERVIEW.md#predicted-wheel-speeds-and-brake-modulation)

### Test brake-force distribution

Run the wheel study with the optional balance experiment. The numbers below refer to the order of recordings in your local inventory. Select compatible, distinct training and evaluation files.

```powershell
python wheel_study.py output/indy.json --fit 2 --evaluate 3 4 --balance-study --output output/balance.json
```

1. Read `balance_study.normalized_singular_ratio`. Values near zero mean that the measured front and rear pressures barely varied independently. A larger value alone cannot establish actual brake torque.
2. Inspect `scenarios` for the assumed front-to-rear force gain per unit pressure and resulting front share. Each scenario holds total pedal gain fixed. Compare `gain_*` with `controlled`, then `aero_gain_*` with `aero` on the same windows.
3. Read `static_at_60_m_s_1g` for the friction required at each axle at 1 g and 60 m/s. The front-share interval shows which splits the assumed grip can support. The first limit is the deceleration at which one axle reaches peak friction as demand rises at this speed.
4. Check both axle speed errors, `front_reduced`, `rear_reduced`, `flag_without_reduction` and `reduction_without_flag`. These sample counts measure timing agreement under different definitions. A closer speed trace can conceal a worse intervention prediction.

[Calculation and interpretation](OVERVIEW.md#brake-force-distribution)

### Check wheel-speed references

Use one recording to build references and score the other recordings against them. The examples use one-based numbers from the calibration inventory. Use a fresh output name. The command verifies the original files, rejects known shared events between training and scoring, and keeps unknown event independence visible.

```powershell
python rolling_study.py output/indy.json --fit 2 --evaluate 1 3 4 5 6 7 8 --output output/rolling.json
```

- Start with `fit.coast` and each evaluation’s `coast`. Compare `candidates`, `pressure_affected` and `windows`. A single original window may split into multiple qualifying stretches. Window and segment stops are exclusive native sample indices.
- Check `coast_pressure_sensitivity` for the number, duration and one-second coverage of coasts at four line-pressure cutoffs. Only 0.0001 bar feeds the reference.
- Open `reference` for the training wheel medians and median absolute deviations by gear and speed. A band marked 60 covers 60 m/s up to, but excluding, 65 m/s. Empty wheel statistics mean fewer than three contributing laps.
- Under each phase’s `score`, review `unsupported` before using the reported errors. Each scored row represents one lap, gear and speed band. Multiply `median_absolute_fraction` values by 100 to read percentage points. Compare the raw `deficit`, `constant_residual` after a single offset per wheel, and `residual` after the gear and speed adjustment.
- Treat `powered` as a separate repeatability check. A small predicted wheel-speed error under power cannot validate a coast reference or establish tire slip.

[Wheel-speed calculation and limitations](OVERVIEW.md#rolling-speed-evidence)

### Replay Brush V4

Run the [static bench study](#run-the-tire-bench-study) first for archive requirements. The [example](../examples/brush-step.csv) is a synthetic braking, steering reversal and release maneuver. The specified lengths are illustrative. Replace them with independently identified values for an actual test.

```powershell
python transient_study.py output/kit.tar examples/brush-step.csv --load-n 3500 --lengths-m 0.4 0.6 --output output/brush-step.json
```

Use one constant vertical load per file, within the measured load interval. Each CSV row holds positive duration in seconds, positive forward speed in m/s, signed longitudinal slip as a fraction and signed slip angle in degrees. The columns are `dt_s,speed_mps,kappa,angle_deg`. Add both `fx_n,fy_n` for independent forces in newtons at the **end** of each interval. The report then compares observation errors on those same rows against the instantaneous brush. The RMS weights each sample equally. No automatic fitting occurs.

Each file starts from zero slip. Start with a known lead-in and keep discontinuities, contact loss, stopped wheels and changes of tire out of the trace. No reverse motion, wheel lock, unsupported slip or load extrapolation is accepted. Use a new output path. The two results give the pure calibration runs, fitted parameters, effective slip, accumulated distance, steady and transient forces, sliding fraction and moment per patch length. The archive provides no measured transient maneuver. See [Brush V4 assumptions](TIRE_RESEARCH.md#brush-v4-and-relaxation-length).

### Replay Brush V5

Use the same local archive as V4. [V5](TRANSIENT_TIRE_RESEARCH.md) adds a positive vertical load in newtons to every interval. Try a synthetic braking, reversal and release maneuver with prescribed longitudinal and lateral slip lengths in meters.

```powershell
python dynamic_study.py output/kit.tar examples/brush-load.csv --lengths-m 0.4 0.6 --output output/brush-load.json
```

Use the exact header `dt_s,speed_mps,kappa,angle_deg,load_n` with optional `,fx_n,fy_n` measured at interval end. Follow V4 signs and sampling rules. Stay between 1250 and 6000 N and inside the slip support of each contributing fit. Loads apply immediately. Slip memory survives load changes. A change of tire, contact loss or a gap requires a fresh trace.

With compatible synchronized measurements replace `--lengths-m 0.4 0.6` with `--train long.csv lat.csv`. Both training files require force columns and pure excitation with the other slip channel exactly zero. The evaluation file must be a separate maneuver. Exact input reuse is rejected. The operator must also exclude overlapping windows and repeats from the same trial. Keep the tire and static curves matched.

Each repeat independently searches 101 log-spaced trial lengths from 0.01 to 5 m per axis. Boundary and tied minima fail. Inspect the residual profiles, input hashes and fitted lengths. Only evaluation forces enter the final error scores. A successful fit on synthetic data verifies the procedure. Physical validation is outstanding.

### Replay Brush V6

Use the V5 input columns and the same separately obtained archive. V6 compares instantaneous forces, fixed-length V5 and [nonlinear carcass and patch dynamics](TRANSIENT_TIRE_RESEARCH.md#brush-v6-and-nonlinear-relaxation). The following parameters are illustrative.

```powershell
python nonlinear_study.py output/kit.tar examples/brush-load.csv --half-patch-m 0.08 --stiffness-n-m 300000 180000 --damping-time-s 0.01 --v5-lengths-m 0.4 0.6 --output output/brush-nonlinear.json
```

Supply longitudinal then lateral stiffness in N/m. Damping time is the ratio of damping coefficient to spring stiffness. The two lengths in meters apply to the V5 comparator. Each file starts with zero slip and deflection. Keep a lead-in before the maneuver. Check the force change under step halving for each repeat. The output retains the finer solution, carcass displacements, integration counts and signed forces. Optional observations only score predictions. These inputs do not determine a specific racing tire.

### Identify Brush V7 parameters

[Brush V7](TRANSIENT_TIRE_RESEARCH.md#brush-v7-parameter-identification) fits the V6 half-patch length in meters, longitudinal and lateral carcass stiffness in N/m and damping time in seconds, in that order. Start with the synthetic check using your local KIT archive.

```powershell
python identification_study.py output/kit.tar --demo --initial 0.10 240000 220000 0.014 --output output/brush-fit-demo.json
```

The demo generates pure excitation and a separate combined reversal with the first static repeat. Both sets of static curves see the same observations. For external inputs, replace `--demo` with `--train braking.csv cornering.csv --evaluate reversal.csv`. Use the V5 CSV columns, including both measured forces for every training file. Evaluation forces are optional. Verify wheel coordinates, a relaxed initial state, synchronization and matching static curves first. Keep entire physical runs separate. The program detects exact repeated commands but cannot detect all overlapping windows.

Each parameter can range from its initial guess divided by `--factor` to that guess multiplied by it. The default factor is two. Check both repeats, training error history, rank, sensitivity, bound hits and the separate evaluation scores. A failed or constrained search still reports its candidate for diagnosis. Do not interpret it as a recovered physical parameter. Use a new output path each time.

### Profile Brush V8 timing

Use the same separately obtained KIT archive and four V7 starting parameters. V8 tests a shared offset between the command and force clocks. Positive milliseconds mean the force values were logged late. The [timing study](TRANSIENT_TIRE_RESEARCH.md#brush-v8-timing-and-uncertainty) explains the assumptions and the synthetic challenge.

```powershell
python timing_study.py output/kit.tar --demo --initial 0.10 240000 220000 0.014 --sigma-n 10 --offsets-ms -1 0 1 1.5 2 2.5 3 4 --output output/brush-timing.json
```

For matched external measurements replace `--demo` with `--train braking.csv cornering.csv --evaluate reversal.csv`. Follow the V7 CSV rules. Supply the expected standard deviation in newtons for one force axis and at least three increasing offsets including zero. Use independent measurements to set the noise and search range. All files must share the same time offset. In demo mode the requested noise also controls the generated training noise.

Inspect both static repeats. The training rows stay fixed across the search. Compare `candidate_ms`, `selected_ms`, the fit flags, near offsets and the per-offset standard errors and correlations. A candidate on an edge, a near tie or an unresolved fit leaves the selection empty. Refine the grid near the best candidate before interpreting any apparent precision. Compare the candidate against a separately refitted zero-offset control on the held-out maneuver. Its forces are optional and have no role in offset selection.

### Compare Brush V9 sensors

Use the same archive, four starting parameters and optional bound factor as V8. Read [the experiment and limitations](TRANSIENT_TIRE_RESEARCH.md#brush-v9-sensor-response).

```powershell
python sensor_study.py output/kit.tar --demo --initial 0.10 240000 220000 0.014 --sigma-n 10 --output output/brush-sensors.json
```

For external runs, replace `--demo` with `--train braking.csv cornering.csv --evaluate reversal.csv --starts-s 0 20 30 --instruments sensors.json`. Use V7 CSV columns. Supply elapsed command-clock seconds since synchronization in file order, evaluation last. Every maneuver must begin relaxed with the filter at rest. Use the standard deviation of independent noise added after filtering, in newtons per axis.

Each JSON entry is a named pair of longitudinal then lateral channel settings. Omitted fields default to zero. Positive delay in milliseconds means late logging, positive drift in parts per million means a fast sensor clock and filter time in milliseconds controls smoothing. The raw control is automatic.

```json
{
  "delay": [{"delay_ms": 1}, {"delay_ms": 2}],
  "bench": [{"delay_ms": 1, "filter_ms": 1.5, "drift_ppm": 40}, {"delay_ms": 2, "filter_ms": 3, "drift_ppm": 20}]
}
```

Compare training and evaluation errors separately. V9 withholds selection for a near tie or unresolved winning fit. Standard errors assume the declared instrument is correct. The evaluation force columns are optional and never used to select a candidate.

### Calibrate Brush V10 sensors

Read [the method and mismatch experiment](TRANSIENT_TIRE_RESEARCH.md#brush-v10-sensor-calibration-and-mismatch). The following command uses synthetic observations with the same local KIT archive as V9.

```powershell
python calibration_study.py output/kit.tar --demo --initial 0.10 240000 220000 0.014 --sigma-n 10 --marker-us 15 --step-fraction .01 --axis-n 20 --output output/brush-calibration.json
```

Inspect `bench` for a reusable JSON example. To supply independent observations replace `--demo` with `--train braking.csv cornering.csv --evaluate reversal.csv --starts-s 0 20 30 --bench bench.json`. Follow V9's CSV, epoch and noise conventions. The bench file must contain `fx` and `fy` objects with four arrays of pairs each.

| Array | Units and requirements |
| --- | --- |
| clock_fit | At least three [reference seconds, sensor seconds] markers spanning every maneuver |
| clock_check | At least two other markers inside that span |
| step_fit | At least four [elapsed physical milliseconds, normalized output] points after a known unit step |
| step_check | At least three points from an independent step capture |

Use increasing times and sample on both sides of the expected filter time constant. Choose tolerances from your instrument specifications before analysis. Marker and step checks use peak absolute deviations. The force check uses per-axis RMSE in newtons. Inspect each repeat's top-level status and flags. A blocked calibration skips force fitting. Missing evaluation forces allow predictions only. The nested V9 candidate ranking is diagnostic. Even a passing result applies only to the tested signals.

### Propagate Brush V11 uncertainty

Add `--bench-sd 2 .002` to the V10 demo with a new output path. For external runs supply measured standard deviations for a single marker timestamp in microseconds and a normalized step sample in fractions of full scale. The peak tolerances still apply independently. Changing these uncertainty assumptions leaves the demo's generated signals fixed.

```powershell
python calibration_study.py output/kit.tar --demo --initial 0.10 240000 220000 0.014 --sigma-n 10 --marker-us 15 --step-fraction .01 --axis-n 20 --bench-sd 2 .002 --output output/brush-v11.json
```

Inspect each repeat's `uncertainty.status`, `parameter_sd`, `prediction_sd_n` and per-direction `effects`. Use `evaluation_rows` for prediction alignment. Parameter order follows V7 in native units. The combined standard deviation includes calibration and training-force noise. Look for large midpoint shifts, missing budgets and the original mismatch flags before interpreting any apparent precision. See [the assumptions and experiment](TRANSIENT_TIRE_RESEARCH.md#brush-v11-calibration-uncertainty).

### Check Brush V12 coverage

Add `--shared-clock-sd 50 3` to the V11 command to test an extra common offset in µs and rate error in ppm. Use a new output path. For measured data, use independently established standard deviations. The shared terms describe extra bench timing errors outside the individual marker jitter.

To reproduce the repeated synthetic experiment, run

```powershell
python brush_coverage.py output/kit.tar --trials 96 --workers 6 --shared-clock-sd 50 3 --output output/coverage.json
```

Read `accepted` and `blocked` first. Within each scenario compare `force.independent` and `force.joint` at the same multiplier. Each reports pointwise hit fractions and Monte Carlo standard errors in Fx, Fy order. The same comparison under `parameters` follows `parameter_order`. Widths are frozen before resampling. See [V12 methods and limits](TRANSIENT_TIRE_RESEARCH.md#brush-v12-shared-clocks-and-coverage).

### Check Brush V13 convergence

Run the [V13 diagnostic study](TRANSIENT_TIRE_RESEARCH.md#brush-v13-convergence-and-nonlinear-uncertainty) with the same KIT archive. Use a new output file.

```powershell
python brush_convergence.py output/kit.tar --trials 96 --workers 6 --output output/convergence.json
```

Read `calibration.failures` and `evaluation.failures` for the seed child index, original trace and numerical retries. Compare the empirical and local limits under `comparison` on the same accepted evaluation trials. Both coverage and mean width matter. Bands are unavailable below 39 accepted calibration trials or two evaluation trials. The [thermal prototype](TIRE_HEAT.md) is a separate offline energy check.

### Check Brush V14 transfer and T2 cooling

```powershell
python brush_transfer.py output/kit.tar --workers 6 --trials 96 --output output/transfer.json
python tire_cooling.py --demo --output output/cooling.json
```

Use new output paths. [Brush V14](TRANSIENT_TIRE_RESEARCH.md#brush-v14-maneuver-transfer-and-discrepancy) freezes peak error limits before testing three unseen commands. Check blocked counts first. Read `scores` for each axis's whole-trace coverage, RMSE and residual decomposition under both static references.

[T2](TIRE_HEAT.md#t2-cooling-identification) reports the fitted scales and nine time constants per evaluation capture. For measured tests copy just the demo output's `inputs` object into a new JSON file and replace all fixtures with independently measured values. Use `--input captures.json` instead of `--demo`. Follow `nodes` and `edges` order. Supply elapsed seconds, absolute temperatures in K, capacities in J/K, conductances in W/K and three skin temperatures per time. Only mark `unpowered` true when the experiment satisfies the cooling assumptions. Supply disjoint training and evaluation group IDs.

### Diagnose Brush V15 and estimate T3 starting temperatures

```powershell
python brush_discrepancy.py output/kit.tar --output output/discrepancy.json
python tire_observer.py --demo --output output/observer.json
```

Supply the separately obtained KIT archive and unused output names. [V15](TRANSIENT_TIRE_RESEARCH.md#brush-v15-longitudinal-discrepancy) lists force differences by parameter family, direction and load. Read the paired differences separately from V14 prediction errors.

For [T3](TIRE_HEAT.md#t3-hidden-initial-temperatures), copy the demo's `inputs` object and use `--input captures.json` in place of `--demo`. Keep full starts for T2 training only. Evaluation requires `initial_skin_k` (three known skin temperatures), `hidden_mean_k` and `hidden_sd_k` (three tread bands, carcass, gas and rim). Use kelvin. Set `sensor_sd_k`, increasing `cutoffs_s` and a later common `forecast_s` before inspecting the forecast. Compare prior and forecast errors alongside the posterior standard deviations. Use unpowered captures with fixed boundaries only.

### Check Brush V16 and T4 pressure sensitivity

```powershell
python brush_stiffness.py output/kit.tar --output output/stiffness.json
python tire_pressure.py --demo --output output/pressure.json
```

Use new output paths. [V16](TRANSIENT_TIRE_RESEARCH.md#brush-v16-low-slip-sensitivity) requires the original KIT archive. Inspect the opposite-repeat errors, point leverage and deletion slopes before reading the synthetic corner-exit gaps.

For [T4](TIRE_HEAT.md#t4-pressure-and-thermal-capacity), replace the demo's `inputs` with controlled measurements and use `--input captures.json`. Follow T3 conventions. Each evaluation capture needs a `pressure` object with independent `reference_abs_kpa`, `reference_gas_k`, fixed `volume_over_reference`, positive `noise_sd_kpa` and `bias_sd_kpa`, and `absolute_kpa` aligned to the skin sample times. Use null for missing readings. Only set `sealed` and `constant_volume` true when verified. Earlier windows without readings report `no_pressure`. Require pressure by the last cutoff and in the forecast interval. Check the delay and capacity probes before interpreting uncertainty.

### Check Brush V17 and T5 uncertainty

```powershell
python brush_combined.py output/kit.tar --output output/combined-transfer.json
python tire_uncertainty.py --demo --output output/thermal-uncertainty.json
```

Use new output paths. [V17](TRANSIENT_TIRE_RESEARCH.md#brush-v17-combined-slip-transfer) needs the original KIT archive. Compare both fit repeats and load groups under `summary`. The full and nonzero low-slip bands share rows.

For [T5](TIRE_HEAT.md#t5-physical-parameter-uncertainty), copy the demo's `inputs` object, supply controlled T4 captures and run with `--input captures.json`. Set `capacity_scope` to `shared` to recalibrate with each capacity assumption or `evaluation_only` for variation after calibration. Give each scenario a distinct name, positive weight and all seven positive multipliers. Weights must sum to one. Include joint changes explicitly to represent dependencies. Check the calibration status, then compare `conditional_sd`, `scenario_sd` and `total_sd`. No probability of model correctness is inferred.

### Diagnose Brush V18 and calibrate T6 bands

```powershell
python brush_residuals.py output/kit.tar --output output/force-errors.json
python thermal_dependencies.py --workers 4 --output output/dependency-test.json
```

Choose new output paths. [V18](TRANSIENT_TIRE_RESEARCH.md#brush-v18-magnitude-and-direction) needs the original KIT archive. Inspect signed magnitude, direction share and predicted sliding region together. [T6](TIRE_HEAT.md#t6-dependency-stress-and-calibration) generates synthetic captures. Use `--calibration`, `--evaluation` and `--seed` to reproduce another split. Compare the frozen multipliers, covered trace counts and half-widths on matched and shifted groups separately.

### Test Brush V19 and Thermal T7

```powershell
python brush_sliding.py output/kit.tar --output output/sliding.json
python thermal_robustness.py --workers 4 --seed 19007 --output output/robustness.json
```

Choose new local output names. [V19](TRANSIENT_TIRE_RESEARCH.md#brush-v19-sliding-force-laws) needs the KIT archive used for V18. Compare `original`, `speed`, `dissipation` and `both` within each group. Inspect `excluded` for the measured rows outside the common support. Region labels come from the original brush.

[T7](TIRE_HEAT.md#t7-independent-shifts-and-robust-bands) needs no files. It generates fresh calibration and test data. Each `rho` pair lists the capacity correlation first and the volume and pressure correlation second. Compare `covered` with `mean_half_width` for the same target and weighting. Use seeds 19007 through 19011 with separate output paths for the five splits. The default counts are per group.

### Compare Brush V20 transitions

```powershell
python brush_transition.py output/kit.tar --output output/transition.json
```

Use the same KIT measurements as V19 and a new output path. In [V20](TRANSIENT_TIRE_RESEARCH.md#brush-v20-continuous-sliding-direction), compare each transition with `speed` in `summary`, then inspect `fold_regions` for reversals by load, direction and repeat. The lateral variant was added after inspecting the first two. All cases preserve the same exclusions.

### Stress Thermal T8 against missing physics

Use a [T7 report](#test-brush-v19-and-thermal-t7) with the original calibration rows. This example uses its 19007 split. Choose fresh paths for each run.

```powershell
python thermal_mismatch.py output/robustness.json --workers 4 --seed 20008 --output output/mismatch-1.json
python thermal_mismatch_summary.py output/mismatch-1.json --output output/mismatch-summary.json
```

For [the five-split study](TIRE_HEAT.md#t8-structural-mismatch), advance both seeds together through 19011 and 20012. Pass all five T8 paths before `--output` in the summary command. Inspect `pressure_trace_kpa` for coverage and half-width, `diagnostics` for control passes lost or gained and `forecast_time_s` for the time axis of the signed mean errors. Positive errors indicate overprediction. Reports include raw synthetic outcomes. Do not use these intervals for real pressure targets.

### Probe Brush V21 braking

```powershell
python brush_braking.py output/kit.tar --output output/braking.json
```

Use the [same KIT archive as V20](TRANSIENT_TIRE_RESEARCH.md#brush-v21-braking-sensitivity). Check `region_disagreement` and `excluded` first. Each fold lists the shared source rows and nine offset comparisons. Negative `delta` favors lateral. The separate `virtual` grid contains predictions only.

### Compare Thermal T9 sensors

```powershell
python brake_observer.py --repeats 256 --output output/observer.json
```

Choose unused paths. In [T9](TIRE_HEAT.md#t9-brake-heat-observability) compare `pressure_kpa` and `brake_k` RMSE under nominal and varied properties. The combined case also reports `scheduled_kpa` when the future cooling change is supplied. All observations are synthetic.

### Compare Brush V22 direction laws

```powershell
python brush_direction.py output/kit.tar --output output/direction.json
```

Use the V21 KIT archive. [V22](TRANSIENT_TIRE_RESEARCH.md#brush-v22-low-angle-direction) reports offset and force errors by fit. Inspect `summary` for the worst low-angle penalty and `transfer` for the law selected at each load. Negative change favors the selected law over speed.

### Compare Thermal T10 forecasts

```powershell
python thermal_coupling.py --repeats 128 --seed 22010 --output output/coupling.json
```

Repeat with seed 22011 and a fresh path. In [T10](TIRE_HEAT.md#t10-heat-path-uncertainty) compare `results` for latent and both-probe layouts, especially pressure and link RMSE under `off_grid`. Effective model count is the mean reciprocal sum of squared weights. All captures are synthetic.

### Inspect Brush V23 sensitivity

```powershell
python brush_sensitivity23.py output/kit.tar --output output/sensitivity23.json
```

Use the same KIT archive as V22. In [V23](TRANSIENT_TIRE_RESEARCH.md#brush-v23-lateral-stiffness-and-peak), compare `summary` at 1° and 5° for isolated and paired property changes. The two `virtual_design` commands are proposals for future testing.

### Compare Thermal T11 cooling runs

```powershell
python thermal_multirun.py --seed 23011 --repeats 32 --output output/multirun.json
```

Repeat with seed 23012 and a new path. In [T11](TIRE_HEAT.md#t11-multi-run-identification), compare `shared` and `shift` for both grids. Read the rejected candidates under `screen` alongside link and pressure errors. The target run uses a separate synthetic capture.

### Check Brush V24 and Thermal T12

Run these offline studies with a local KIT archive as described below and fresh output paths.

```powershell
python brush_robustness24.py output/kit.tar --output output/v24.json
python thermal_adaptive.py --seed 23011 --output output/t12.json
python thermal_adaptive.py --seed 23012 --output output/t12-repeat.json
```

In [V24](TRANSIENT_TIRE_RESEARCH.md#brush-v24-command-robustness), compare the worst joint fractional parameter RMS against the V23 pair for each noise and offset case. In [T12](TIRE_HEAT.md#t12-adaptive-conductance), compare adaptive estimates with target and varied histories across both grids. Read the redraw score alongside held-out pressure error. All simulated test commands and cooling runs are exploratory.

### Check Brush V25 and Thermal T13

Use a local KIT archive and new output paths for each run.

```powershell
python brush_recovery25.py output/kit.tar --seed 2501 --output output/v25.json
python thermal_drift.py --seed 23011 --output output/t13.json
```

Repeat with seeds 2502 and 23012. Compare [V25](TRANSIENT_TIRE_RESEARCH.md#brush-v25-nonlinear-recovery) matched and mismatched laws on both parameter and held force errors. In [T13](TIRE_HEAT.md#t13-gradual-changes-and-sensor-drift), check stable false indications alongside changes in conductance, sensor readings and capacity. Both are offline synthetic experiments.

### Check Brush V26 and Thermal T14

Use the KIT archive below and fresh report paths. Repeat with seeds 2602 and 23012.

```powershell
python brush_identify26.py output/kit.tar --seed 2601 --output output/v26.json
python thermal_reference.py --seed 23011 --output output/t14.json
```

Compare [third-command selection](TRANSIENT_TIRE_RESEARCH.md#brush-v26-third-command-selection) across loads. Take square roots of the stored force and parameter mean squares for RMS. Compare the matched and stale controls in the [rim reference study](TIRE_HEAT.md#t14-independent-rim-reference). The [architecture review](SIMULATION_REVIEW.md) explains the validation limits.

### Check Brush V27 and Thermal T15

Use the KIT archive described below. Supply new report paths for each run. Repeat with seeds 2702 and 23012. The thermal experiment needs no archive.

```powershell
python brush_trajectory27.py output/kit.tar --seed 2701 --output output/v27.json
python thermal_expiry.py --seed 23011 --output output/t15.json
python -m unittest discover -s tests -p test_wheel_work.py
```

Compare [force RMS and signed work](TRANSIENT_TIRE_RESEARCH.md#brush-v27-frozen-trajectory-replay) separately. The [C1 ledger](SIMULATION_REVIEW.md#c1-single-wheel-work) leaves heat unresolved. For [reference expiry](TIRE_HEAT.md#t15-calibration-expiry), inspect both stable and drift under `results.both`. Compare the shared-bias control with the valid control before trusting the rejection count.

### Run the tire bench study

This optional offline experiment is separate from iRacing replay. Read the [research notes and data limitations](TIRE_RESEARCH.md) first. Download the original version 1 BagIt tar archive from the [KIT dataset page](https://radar.kit.edu/radar/en/dataset/p0rr2jc5wmf0drf8) under its [CC BY-NC-SA 4.0 terms](https://creativecommons.org/licenses/by-nc-sa/4.0/). Keep it local. The command below assumes you named the archive `kit.tar` in the existing output directory.

```powershell
python tire_bench.py output/kit.tar --output output/kit-study.json
```

- The reader checks the exact original archive size and SHA-256 before reading the nested ZIP in memory. An unpacked or repackaged copy will fail the check. No download or installation runs in the background.
- The two `folds` swap pure test repeats. Check `repeats` for pure force errors and `combined` for braking and traction with cornering. The combined data is used for scoring only. Both folds score the same zero-based `source_rows`.
- Check `outside_support` and `opposite` for omitted points. No missing low-load case is filled from another coordinate frame. Compare `fx_rmse_n`, `fy_rmse_n` and `vector_rmse_over_load` for each sweep. Lower errors indicate closer force predictions.
- In the `kit-h-4` report, inspect the `by_load` scores as well as the overall median. Each combined row’s `brush` block lists the pure-sweep fit, signed force components in newtons, sliding length fraction and moment per unit patch length. Arrays follow `source_rows`. See [contact-patch mechanics](TIRE_RESEARCH.md#contact-patch-brush-model) for assumptions and units.
- Compare `brush_direction`, `brush_decay` and `brush_v2` against `brush` to separate changes to sliding direction and the force limit. The V2 block records the two pure tail fits. In `residuals` all four variants use the same axes along and across the V1 force. Zero-length references are excluded only from that decomposition. Check `used` before comparing components.
- In [Brush V3](TIRE_RESEARCH.md#brush-v3-and-cross-load-validation), inspect `cross_load` separately from the original `folds`. Each target lists training loads, interpolation or extrapolation, fits, retained source rows and predictions. Compare `proportional`, `peak_only`, `stiffness_only` and `brush_v3` within the same fold. Check pure and combined summaries separately. An empty score means no supported data.
- The report uses a new output path and contains the source, license, inputs and error metrics. These measurements do not set a tire coefficient for any car in Stint.

## AI and your engineering library

Choose **Whole run**, numbered corners or the selected chart region. The selected region uses the eligible primary lap and optional eligible reference lap from Telemetry. A named turn such as T3 limits sample requests to that turn even under Whole run. Check **Include baseline** to send a compatible comparison as well. Submitting saves the brief. Save condition notes separately before asking.

Expand **Inspection coverage** to check the initial context size and omissions, catalog pages, calculated measurements and original samples supplied. Follow a telemetry link to inspect that range. A changed-evidence warning means the run, baseline or corner map has changed since the answer was generated. The previous answer keeps its original coverage. If you switch runs during an investigation, reopen the original run to follow progress or cancel.

The **local analysis engine is deterministic**, not a pretrained proprietary race engineer. It produces measured findings, cautious driver-feedback hypotheses, and controlled test suggestions without internet access.

**ChatGPT subscription is the default connection.** Open **Connect AI**, choose **ChatGPT subscription · local Codex**, and use the existing signed-in account or click **Sign in with ChatGPT**. Finish the official browser flow and click **Use this connection**. This uses your plan's Codex access and limits, not API-key billing. The bridge uses the [official local Codex app-server](https://learn.chatgpt.com/docs/app-server); it is not a commercial/hosted authentication service. Codex owns token storage and refresh; Stint never reads or copies login tokens. An API-authenticated Codex account is not silently accepted as subscription access.

The official Codex CLI or desktop app must be installed. Stint prefers the current desktop app binary to an older npm CLI shim. When signed in, the model selector lists available Codex models; **Use Codex default model** preserves your configured default. The app-server protocol has beta/experimental parts and may need compatibility updates after Codex upgrades.

The engineering process uses an ephemeral Codex thread with an explicit read-only permission profile. Shell execution, connectors, plugins, delegation, memory lookup and web search are disabled, and any executable-tool approval is declined. The model works from supplied measurements and source excerpts. Stint stores its engineering response with the run; it does not create a separate user-visible Codex chat.

For an alternative connection, choose **OpenAI API · separate billing** and enter your API key and a [Responses API](https://developers.openai.com/api/reference/python/resources/responses/methods/create) compatible model (default `gpt-4.1-mini`). The key stays in server memory and is never saved or returned by the app. Alternatively set `OPENAI_API_KEY` and optionally `OPENAI_MODEL` before starting. Switching to the API is explicit; a subscription failure never triggers API billing.

When you ask a question, selected summaries, setup, feedback, condition summaries, recent conversation, and up to five matching private-library excerpts are sent to OpenAI. The complete `.ibt` stays local; requested consecutive sections of original numerical samples can be sent through the read-only evidence tools. ChatGPT-plan usage follows that account's applicable data controls. API requests use `store: false`; this is not a promise of zero retention by the API provider. The UI makes this data flow explicit.

Add engineering notes, manual excerpts, or video transcripts under **Library**. Text and Markdown are supported in the UI. Use `ingest_sources.py` to import the Corvette manual and three video transcripts; see [source provenance](../SOURCES.md). Retrieval preserves PDF page numbers and video timestamps, skips unavailable sources, filters tagged car-specific material when the measured car differs, and uses transparent keyword scoring. It is not a fine-tuned model or an exhaustive source search. Responses and retrieved excerpts are retained with the run.

## Indy 8-hour preparation

The [Indianapolis 8 Hour case study](../examples/indy-8-hour/README.md) documents the Corvette development sessions. Use **Engineer** to record the objective and driver feedback for a new run. An optional local `data/project.json` can seed the objective and vision for matching imports. Weather, stint duration, fuel targets, event BoP, and driver preferences come from your testing or event information.

The manual dates from June 2024. Confirm current garage adjustment limits and simulator behavior. YouTube sources use English auto captions with timestamps; transcription errors are possible, and visual demonstrations are not analyzed. **Inspect imported text** in the library shows the actual material available to the engineer.

To refresh those exact sources, install the optional source dependencies into the project, then run the importer:

```powershell
python -m pip install --target data/source-tools -r requirements-sources.txt
python ingest_sources.py
```

## Data and accuracy

**Changing installations or recovering a session?** See the [upgrade and recovery guide](UPGRADE.md) for a verified private backup, a restore into a new data folder and instructions for rolling back.

- Files are read without modifying the originals. Runs, metadata, notes, and AI responses are stored in `data/` in this project. Saved previews preserve peaks on new imports. Telemetry loads the visible range from the original file for measurements and zoom. Back up `data/` to preserve your work.
- Session YAML provides a single setup snapshot that may reflect the end of the recording. It does not prove each lap used those settings. Garage tire readings, aero calculator outputs, and measured static ride heights are clearly separate from continuously logged channels.
- Complete-lap timing uses consecutive measured start-line sample timestamps and is subject to the original sampling resolution. Partial/outlaps, pit lane, off-track, incident increments, sample gaps, and discontinuities are flagged. Traffic and tire age are not automatically known. Flagged laps cannot be promoted as clean.
- Charts use lap-distance percentage and validated numbered corners for Indy track 448 / Road Course, Daytona track 192 / Road Course and Watkins Glen track 434 / Boot. Unknown configurations retain heuristic zones. Steering demand or coasting is not a diagnosis of understeer by itself.
- TrackTemp and TrackTempCrew are preserved separately. Missing measurements are shown as unavailable. Condition mismatch thresholds flag comparisons; no invented weather correction or tire degradation model is applied.
- Setup advice stays conditional when settings, allowed ranges, adjustment direction, or causal evidence are unknown. No `.sto` writer, automatic garage control, or definitive optimal setup generation is implemented.
- Direct `.ibt` is supported. `.ld` support is on the future backlog. The parser follows the published iRacing SDK disk structure, cross-checked against the [pyirsdk reference](https://github.com/kutu/pyirsdk/blob/master/irsdk.py), and validates file bounds before reading.

## Developer commands

```powershell
python -m pip install -r requirements.txt
python server.py --open
python -m unittest discover -s tests -v
```

Dependencies: Python 3.11+, NumPy, PyYAML. ChatGPT subscription integration additionally requires Codex. No frontend installation or internet-hosted chart assets are required. A custom telemetry folder can be set with `IRACING_TELEMETRY_DIR`. The server binds only to loopback and rejects cross-origin browser requests. Run the launcher under your normal Windows account to access that account's Codex sign-in.

For a full software check, install Node.js and run `python tests/verify_release.py`. The [release roadmap](ROADMAP.md#repeat-the-software-checks) explains the browser and endurance options. See the [development backlog](../FUTURE.md) for later work.


## Inspect a recorded channel

1. In **Telemetry**, choose the selected and reference laps from the same recording. Zoom the worksheet to a corner or leave it at full lap.
2. Open **Channel catalog** above the traces or **Channels → Catalog**. Search by raw name, group or suspension terms such as `left front shock velocity`. The list comes from the verified IBT headers. **Count** means elements per tick. The recording rate describes the file clock.
3. Select one channel. Compare the recorded and display units, conversion factor and type. Shock velocity uses mm/s and deflection and ride height use mm when the corresponding floating-point headers specify m/s or m. Unknown conventions retain their original values. A dash in the list means no unit was declared.
4. Inspect valid and invalid readings by lap. The blue solid trace is selected and white dashed is reference. The numbers after # identify original file samples at the extremes. The mean uses finite samples with equal weight. Boolean and bitfield channels omit it. A time gap marks adjacent original ticks with nonpositive duration or a separation greater than 1.5 nominal intervals. The preview breaks at those gaps, invalid readings and distance reversals. A min/max envelope reduces the drawing only.
5. Close with **Close** or Escape. Change the lap or zoom on the worksheet and reopen to inspect a different window. The catalog leaves the main chart stack unchanged.

A missing header affects both laps in a file. A present channel can still have no samples or no finite readings in one window. Arrays and text show their metadata only. For summary-only runs use **Attach original recording** in the Circuit pane. Restore an unavailable or unverified retained file before inspecting it. The catalog never substitutes cached chart values.

## Inspect four wheels

1. Open **Telemetry → Four wheels** at the desired zoom, or search for `shock velocity` in **Channel catalog**, select a suspension channel and choose **Pin four wheels**. To inspect two separate recordings, select matching layouts in **Lap comparison** and open **Four wheels** from its results.
2. Choose the laps and a corner or zone. **Current range** restores the original worksheet window. **Full lap** widens it. A flagged lap can be reviewed, even if it is excluded from pace comparisons.
3. Read the solid blue selected lap and dashed white reference. Each wheel group shares one vertical scale. Velocity is signed in mm/s and height is in mm. A negative height or sharp spike alone cannot establish floor contact. Check the neighboring wheel traces and driver inputs.
4. Click **Min** or **Max** in either lap's row to jump to the first matching original sample in the visible window. The gold line follows that lap. Click or drag a trace or use the arrow keys to step through recorded ticks. The side panel shows both sample numbers, elapsed lap times and actual measured distances. The marker uses the nearest point on the selected track outline where available.
5. Choose **Event time**. Each lap starts at zero on its own measured tick nearest the chosen distance. Compare the preceding and following 1, 2 or 5 seconds. Only samples from the loaded distance range are shown. Widen the range before selecting a peak near an edge. Switching back to **Distance** keeps the active original sample and matches the other lap again by distance.
6. Toggle velocity, height and driver groups as needed. The browser remembers these groups and the time span. Close or press Escape to return without changing the worksheet.

The nearest reading is measured, with no interpolation. Gaps break the drawing and unavailable signals stay labeled. **Check units** means that the recorded type or unit does not support the requested display. Inspect its raw header in the catalog. Use **Attach original recording** in Telemetry for a summary-only run. For a window above 50,000 samples per lap, choose a shorter range.

## Review platform motion

1. Open **Four wheels** in Telemetry or Lap comparison. Select a peak, then switch from **Wheels** to **Platform**. The lap pair, original sample, map marker and distance or event-time window stay in place.
2. Choose a channel name to see the equation, input heights and result for each lap. The four input columns always follow LF, RF, LR, RR. A missing required wheel disables only the dependent calculations. A dash in a required input marks a nonfinite sample. Gaps interrupt both the native and calculated traces.
3. Compare **Front mean**, **Rear mean** and **Platform mean** on one height scale. The four differences use a common scale centered on zero. Positive **Rear − front** means the rear is higher. Positive **Front R − L** or **Rear R − L** means the right side is higher at that axle. Positive **Diagonal** means the LF/RR pair has the higher mean. See the [equations](VEHICLE_DYNAMICS_08.md#platform-definitions).
4. Click a derived minimum or maximum to inspect its source tick. Return to **Wheels** to examine individual velocities and heights there. Add **Driver inputs** to compare brake, throttle and steering. **Recorded angles** shows native pitch and roll separately in degrees where available.

The calculation uses unrounded simultaneous readings, including negative values. Display rounding can make a hand calculation differ slightly. A single low reading can move several traces together. Check the individual inputs before attributing the change to chassis motion or contact. A ride-height difference alone does not measure body angle or wheel load.

## Compare damper histograms

1. Open **Four wheels** from Telemetry or Lap comparison. Choose a lap and an optional reference. Set a full lap, a corner or the original zoom. For a shorter comparison, select a sample and choose **Event time**. The time window stays inside the chosen distance range.
2. Choose **Dampers**. The four charts share one percentage scale. Blue shows the selected lap and white shows the reference. Each bar represents a percentage of that wheel's usable seconds. The outermost bars show everything below and above the regular range, including the upper edge in overflow.
3. Choose **Fine**, **Standard** or **Wide** for 5, 10 or 25 mm/s steps. Enter a whole width from 1 to 1,000 mm/s to set your own range. Ten bins sit on each side of zero. For example, [0, 10) includes zero and excludes 10. The recording supplies the sign. No bump direction or low-speed threshold is assumed.
4. Select a bar or use left and right arrows while it has focus. All four charts highlight the same range. Read time share and seconds on each lap. The gold difference is selected minus reference in percentage points. Check seconds used, seconds excluded and coverage alongside each result. Hover over the row for invalid and discontinuous time.
5. The strips below the bars mark matches along the current distance or time axis. Select a strip to step to the next contributing interval on that lap. Switch to **Wheels** to examine the original endpoints. The cursor uses a recorded tick inside the window. An interval's mean can differ from both endpoints.

Coverage uses positive elapsed time in the selection. Gaps, session changes, reversals and invalid velocity pairs count toward excluded seconds. A duplicate or reversed clock has no positive duration and is counted separately. There is no extrapolation past the available lap samples. Missing channels remain unavailable. See [calculation and checks](VEHICLE_DYNAMICS_08.md#m4-implementation) for edge handling.

## Review a disturbance

1. Open **Four wheels → Impacts** from Telemetry or Lap comparison. The first opening scans original laps in the selected recording. The review list follows track position and shows the wheel and evidence type within the current distance range. Choose **Full lap** for events outside a corner.
2. Select an entry. The event clock centers on the selected shaft-speed peak or suspect height reading. The reference clock aligns to its nearest measured distance. The blue band marks the selected lap's ±0.25 percentage points of lap distance. A peak outside it can still appear on the chart.
3. Use **Approach**, **Onset**, **Peak**, **Vertical**, **Recovery** and **+250 ms** to jump to original samples when available. Driver changes compare the peak and the tick nearest 250 ms later. Negative brake change means less brake. Pedal changes use percentage points and steering uses degrees. They cannot establish why the driver moved a control.
4. **Compare** selects another eligible lap from the selected recording as the inspector reference. This replaces a cross-file reference inside the inspector. The count includes the selected lap when eligible. Only passes with continuous shaft velocity coverage across the entire band qualify. Each lap counts once per wheel, even with several triggers. **None in band** means that no threshold crossing or flagged height spike was found there. Check missing channels and adjacent motion before drawing conclusions.
5. For an isolated height reading, examine the neighboring samples and shock travel. A single speed tick is labeled separately. **Candidate + vertical** means a nearby vertical reading also exceeded the exploratory threshold. Review [the rules and limitations](VEHICLE_DYNAMICS_08.md#m5-implementation) before inferring curb or floor contact.

## Save views and export evidence

1. Open **Four wheels** from Telemetry or Lap comparison. Choose the lap pair, window, channels and inspector mode. **Views** opens the revision library. The upper selector chooses an existing revision. The lower section edits the current inspector.
2. For trace views, select a channel and use **Up** or **Down**. **Keep current trace scales** freezes the displayed limits. Uncheck it to rescale if a new recording exceeds the saved bounds. The damper grid has fixed wheel positions and recalculates its shared percentage scale.
3. Enter a name and choose **Save revision**. Reusing a name adds a revision. **Apply** reopens the chosen version. A matching recording fingerprint restores the saved lap selection and native cursor. For a different file, first open it in Four wheels. Applying the same revision keeps the current laps and maps the saved anchors by lap distance. Confirm the circuit and configuration yourself. A percentage on a different layout may represent another corner.
4. Missing channels remain labeled. Impacts uses the saved wheel and trigger channel near the saved location on another recording. If no event matches, choose an available candidate or switch to Wheels. Review the status before drawing conclusions.
5. Select **Export JSON** for a local, machine-readable snapshot of the current comparison. Saving a revision is optional. The download contains private telemetry. Share it only with people who should see these measurements.

The [evidence format](VEHICLE_DYNAMICS_08.md#m6-implementation) records original sample IDs, inclusive spans, elapsed seconds, distance, source digests, extrema and the settings used. Cursor differences are selected minus reference in display units. Damper differences are percentage points, with clipped interval endpoints included for auditing. A gap suppresses cursor differences. JSON evidence is a report. Restore the workspace and original recordings to reopen an interactive view.

Named revisions live under `data/wheel_views` and travel with the existing workspace backup. A damaged revision is counted separately. Restore a verified backup before saving additional revisions. Older browser-only visibility and time preferences still initialize the inspector. Save a named view to include them in the workspace.

## Original telemetry and numbered corners (v0.3)
Imports retain a content-addressed, checksum-verified original IBT in `data/recordings`.
Existing runs have an **Attach original recording** action; attachment checks session,
setup, channel metadata, lap boundaries and saved display traces, preserving briefs and history.
The current Corvette Indy recording has been attached and verified.

### Review a saved recording with the current lap rules

1. Open the run and choose **Run info**. Older imports can show an unrecorded analysis version.
2. Select **Preview new analysis**. Compare the best and median times, usable lap count and any corrections near the timing line. Check which exclusions matched. If **Fuel used to the line** appears, check the count and largest change. The current importer includes the last interval up to the crossing. An older import may have stopped one sample earlier.
3. Use **Save as new analysis** to keep both versions. When a manual exclusion has no matching sample range, review it before confirming and reapply it in **Stint** if needed.
4. Check **Stint** for timing-line corrections and other flags. A recovered crossing can still be unrepresentative. Check traffic, incidents, fuel and tires before saving a new verdict.
5. Open **Run info** in the new copy to return to the earlier analysis. Its notes, verdict and AI history remain intact.

### Track profiles

Indy track ID 448 / Road Course uses the versioned T1–T14 profile in `profiles`.
Numbering was matched against the Speedway P150 numbered map, recorded GPS path,
travel direction and steering traces. Reference distances are approximate editable anchors,
not measured apexes. Entry/exit windows can overlap for linked turns. Click a turn to focus
charts; choose **Edit map** to drag handles or edit percentages. Saving keeps a new profile
revision. Geometry mismatches reject numbering; other configurations remain unnumbered
until a sourced profile is confirmed. Track outlines use simplified geometry. Chart measurements come from the recording.

Watkins Glen track ID 434 / Boot uses `profiles/434-boot.json`, with T1–T11
calibrated against original GPS and steering samples and the IMSA event track map.
Lap comparison also includes the **Bus Stop** (Inner Loop) as a separate named
section between T4 and T5. Corners and automatically filled straights cover the
full lap once, and their time differences reconcile to the lap difference. These
boundaries are shared across recordings of the same configuration, including
different cars. Classic Boot, Cup, and legacy configurations retain their separate
identities. **Reset to built-in track map** restores the current circuit's profile;
**Lap comparison → Reset map** restores its comparison sections.

### Daytona Road Course

Track 192 / Road Course uses [T1–T12](../profiles/192-road-course.json) following the [Track Maps road course workbook](https://gettrackmaps.com/files/us/daytona-international-speedway/road-course/daytona-road-course-workbook.pdf?v=61xktnb0b2). T9 and T10 split the Le Mans Chicane (Bus Stop) into entry and exit. Use both to check whether gaining time over the first curbs costs time on exit. The oval and other configurations have separate identities.

New analyses reject sudden forward jumps in lap distance. At Daytona a car can bypass the infield and still cross the timing line. For a saved run, use **Preview new analysis** to inspect the affected laps and save a new copy. Existing summaries keep their original verdicts. Lap comparison checks the original samples even for older imports. Regenerate offline calibration inventories after changing analysis rules.

To repeat the GPS and steering checks, supply the cited v0.8 workbook and at least two original road course files with eligible laps. The check uses temporary copies.

```powershell
python tests/validate_daytona.py workbook.pdf first.ibt second.ibt
```

### Project briefs and validation

Project briefs now match both the car and track configuration. The existing Indy
brief stays with Indy; matching Corvette Boot imports receive the Watkins Glen
brief. Other cars keep their own editable engineering notes.

Real-recording checks: `python tests/validate_watkins.py` validates imported Boot
recordings, corner direction/GPS anchors, source checksum and segment totals.
`python tests/browser_watkins.py` uses isolated copies of the prepared comparison
pair to check the numbered map, Bus Stop selection, GPS close-up, save/reset and
desktop/mobile layouts. The test opens **Run info** to check the circuit and car.
A matching Corvette Z06 shows the supplied project brief. A different car keeps
the circuit map without inheriting the Corvette guidance.

AI questions calculate corner measurements using original samples across eligible laps.
The AI can request native-unit original samples with original indices and timestamps;
returned values retain their original precision. For a whole-run question without named turns,
the model can request a corner with up to two seconds of approach and exit context.
Selected turns and chart regions restrict original samples to those boundaries.
Consecutive pages hold up to 256 rows or 16 KiB. Investigations allow 24 calls and
128 KiB of returned evidence. Exhausted
budgets are disclosed. The whole file stays local, while requested numerical sections
and source excerpts are sent to the explicitly selected OpenAI provider.

Use Whole run, Selected corner(s), or Selected chart region. Corners explicitly named in
a question take priority; conflicting selections are rejected with an explanation.
Progress and cancellation run through background jobs; refreshing resumes status polling.
Cancelled/failed jobs retain partial coverage, and server restart marks unfinished jobs interrupted.
API cancellation stops subsequent requests; an already-dispatched network request may finish.
The installed Codex dynamic-tool round trip was live-tested with ChatGPT Plus.

Every new answer has **Inspection coverage** listing measurements and original sample
pages supplied to the AI, with links to supporting lap/ranges. Calculating measurements
across a run does not mean the model read every original sample. Old answers remain
unchanged and are labeled as predating detailed evidence tracking. Budget-limited or
summary-only answers cannot establish detailed corner behavior.

Additional verification: `python -m unittest discover -s tests -p "test_*.py"` and
`python tests/browser_evidence.py`. The browser test uses temporary recordings and a fake
model; the live Corvette/Plus acceptance test is performed separately.

## Workstation navigation

**Telemetry** fits speed, throttle, brake, an additional channel, and time delta into the desktop window. Select laps in the top toolbar or the **Sessions** browser. Use **Channels** to choose the additional trace. The **Browser** and **Map** buttons toggle panes; drag their dividers or focus a divider and use arrow keys to resize. Pane widths and the active worksheet are remembered locally. On mobile, the browser and map open as toggleable panels.

**Stint** contains lap progression and exclusions. **Engineer** contains the brief, findings, and AI conversation in independently scrolling columns. Supporting evidence links return to **Telemetry** with the cited lap and distance range. **Run info** opens metadata, the development objective, summary measurements, and display-resolution guidance.

To remove an imported session, choose **×** beside its recording in **Telemetry → Sessions** and confirm the filename and import time. Stint removes it from the list and keeps its saved data in `data/removed-runs/<run id>` for recovery. Original telemetry files and recordings shared by another import are preserved. Finish or cancel any investigation using the session before removing it.

To restore the saved run, choose **Removed** above the list or **Import telemetry → Removed sessions**. Check the import time, circuit and car, then select **Restore**. The session ID stays the same so earlier comparison references can resolve again. If the list changed, refresh and check the matching entry again.

Repeated SDK timestamps are preserved as original samples and do not split laps. A backwards clock, session change, lap-counter reset, or interrupted circuit still marks a discontinuity. Complete laps containing pit-lane activity remain visible and are excluded from pace analysis; this does not imply an incident.

Optional browser checks: `python tests/browser_smoke.py`, `python tests/browser_evidence.py`, and `python tests/browser_workstation.py` (the workstation screenshot check uses existing local recordings read-only).

Plot headers show **▼ minimum / ▲ maximum / ◆ arithmetic average** for each displayed lap or channel. Telemetry statistics follow the visible distance range and use finite original samples in displayed units, without synthetic finish-line samples. Cursor values stay separate. Hover a statistics row for sample counts and provenance. Time delta is a derived comparison using original selected timestamps and linear reference-distance interpolation; it excludes extrapolation and reference gaps. Conditions use original session samples; categorical wetness has no average. Stint statistics use eligible lap durations. Missing original channel evidence shows unavailable. Tahoma and true-black surfaces are used throughout.
