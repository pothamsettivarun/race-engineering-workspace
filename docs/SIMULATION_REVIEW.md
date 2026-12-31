# Simulation architecture and validation review · V26 / T14

**Decision proposed for the next research cycle.** Keep the current experiments reproducible. Build a small, independently testable wheel replay that passes force, slip work and heat through one explicit interface before expanding to a vehicle solver. Use one iRacing car and circuit with several setups. Treat iRacing as the prediction target and physical consistency as a separate requirement.

## What runs today

Reviewed the top-level Python import graph, numerical entry points, development reports and the two-seed V26 and T14 outputs. Static imports show dependencies. They cannot establish which model was executed. In particular, V26 reaches older transient studies through its baseline imports but uses the steady direction-law predictor for its force grid.

| Path | Working capability | Blocking evidence or interface |
| --- | --- | --- |
| [Calibration inventory](../calibration.py) → [circuit reference](../circuit_reference.py) | Source grouping, local 3D paths, closure, alternative grids and offsets | A driven path does not establish all legal boundaries, banking, curb geometry or the fastest line. Unknown session groups compromise independence. |
| [Maneuver replay](../maneuver_replay.py) | Recorded controls, straight segments, grade and braking residuals | Sparse coast windows confound resistance and drive gain. The [development comparisons](ROADMAP.md#setup-development-and-simulation-evidence) show mixed grade transfer across setups. |
| [Wheel dynamics](../wheel_dynamics.py) | Two-axle longitudinal integration with illustrative inertia, friction and brake modulation | Its forces are normalized by vehicle mass. It has its own friction curve. It cannot consume the brush's wheel forces in newtons directly. The 51-window brake comparison favored the simpler pedal baseline. |
| [Steady brush](../brush_tire.py), [relaxation](../brush_nonlinear.py) and [direction study](../brush_identify26.py) | Combined slip, transient response experiments, fitted pure sweeps and synthetic inversion | KIT road-tire fits do not calibrate an iRacing tire. A steady force fit cannot establish a transient heat source. The V26 generator is inside the candidate family. |
| [Thermal update](../tire_heat.py), [cooling](../tire_cooling.py) and [reference test](../thermal_reference.py) | Nine thermal nodes, optional brake reservoir in cooling, latent initial state estimates and pressure forecasts | The driven heat update takes imposed slip, flex and hub power. T14 tests unpowered synthetic cooling. The caller still owes a contact power budget, independent calibration and a validated temperature-to-force relation. |
| [Stint inspector](../wheel_inspection.py) and [disturbance review](../disturbances.py) | Native measurements, timed changes, missing data and pass comparisons | Shaft motion alone cannot identify contact load or grip. No offline tire model is in the server's current Python import path. |

## Findings that change priorities

1. **Model ambiguity dominates the next decision.** In [V26](TRANSIENT_TIRE_RESEARCH.md#brush-v26-third-command-selection), the extra command reduced held force error across the transfer checks. Correct law selection still ranged from 40.19% to 53.12%. Even a known family is difficult to identify. Preserve predictions from multiple plausible laws and show their spread on unseen maneuvers. Do not choose a universal law from this ranking.
2. **Calibration transfer is a first-class uncertainty.** [T14](TIRE_HEAT.md#t14-independent-rim-reference) largely removed a matched mock sensor ramp. Swapping the calibration condition restored much of the error. Require a calibration identity, date, range and a repeat reference check. A sensor used as the scoring reference cannot independently calibrate itself.
3. **Observability is the bottleneck for Tire Use.** The next useful evidence is independently synchronized wheel speed, ground-relative velocity at the wheel, steering geometry, normal load, force and tire state. Inventory each channel as measured, inferred or missing. Without independent force or load evidence, report an envelope of possible demand and clearly state the unsupported regions. Keep physical saturation separate from time loss.
4. **Lap time can hide opposing errors.** A good sector time can coexist with a wrong speed trace, brake timing or tire state. Keep Perfect Lap separate from Tire Use and block setup search from exploiting unvalidated regions.

## Integration options

| Option | Benefit | Cost and decision |
| --- | --- | --- |
| Keep adding isolated studies | Cheap replication and controlled ablations | Leaves work, units and state transfer untested. Retain for baselines only. |
| Couple all four wheels and a lap optimizer immediately | Fast route to a demo | Too many free parameters can compensate for one another. Defer. |
| One-way wheel replay, then closed-loop feedback | Localizes sign, timing and energy errors before adding controllers | Requires an adapter, synthetic fixtures and explicit unsupported states. Recommended. |

## Proposed wheel replay contract

- Each interval carries source digest, session group, setup and tire state IDs, wheel, coordinate convention, time bounds in seconds, actual sample numbers, quality mask and parameter revision. Break state at gaps or service changes unless a separately justified restart state exists.
- Accept wheel-frame velocities in m/s, angular speed in rad/s, effective radius in m, load in N and boundary temperatures in K. State whether each is measured or simulated. Apply vehicle mass normalization only at the vehicle boundary. Define the sign of shaft velocity separately from tire slip.
- Return forces in N, moments in N·m only where a measured length scale exists, mechanical work and stored energy change in J, plus uncertainty and support flags. Use a named road-on-tire force convention. Audit relative slip work, elastic storage, dissipated work and heat split separately. Never feed total braking work into both the brake reservoir and tire friction source.
- Start with prescribed motion and fixed thermal properties. Verify zero input, pure rolling, pure braking, lateral reversal, unloading, gap restart and changes in step size. Validate heat conservation against an independent interval ledger before allowing thermal feedback. Check that equivalent finite sampling grids converge.
- Retain the existing offline scripts as frozen controls. Separate prediction functions from dataset scanning and report generation. A new study should accept a saved fit and a held-out manifest without replaying the entire historical experiment chain.

## Validation gates in priority order

| Gate | Required comparison | What remains blocked |
| --- | --- | --- |
| 0 · Evidence | Freeze original checksums, session identity, car build, setup, tire service, weather, sensor calibration and split assignments before fitting. Keep related laps and repeats in one group. Quarantine unknown identities. | Independence claims |
| 1 · Numerical | Hand cases, dimensional checks, conservation residuals and step refinement. Declare tolerance from precision and convergence before scoring. | Feedback coupling |
| 2 · Component | Independent combined-slip and transient maneuvers, calibrated cooling and driven heating. Report force vector errors normalized by load, lag, temperature, pressure, bias, missing coverage and uncertainty coverage by regime. | Physical tire accuracy |
| 3 · Vehicle | Compare coasts, brake ramps, steering buildup and combined maneuvers on untouched sessions and setups against simple baselines. Score speed, yaw, wheel speed, distance and control timing separately. | Whole-lap extrapolation |
| 4 · Lap | Run independent forward replay of optimized controls. Check legal limits, start/finish state continuity, controls, sector residuals and sensitivity to alternative models. Compare fixed vs optional in-car optimization, matched vs standardized conditions and conservative vs permissive boundaries separately. | Perfect Lap and setup recommendations |

**99.99% remains an ambition for the whole simulation.** No common denominator or independent data currently supports that number. Predeclare absolute and normalized tolerances per channel, avoid relative error near zero, and report held-out tail error, confidence intervals by session and unsupported fractions. A repeated random seed tests random variation. New recordings from independent sessions test predictive validity. Keep the design set, calibration set and untouched evaluation set distinct.

## C1 single-wheel work

**First implementation.** [V27](TRANSIENT_TIRE_RESEARCH.md#brush-v27-frozen-trajectory-replay) now drives the [single-wheel ledger](../wheel_work.py) with prescribed motion. Each endpoint identifies the source, session, setup, tire, wheel, model revision, motion and force provenance, sample, quality and time. Road force acts on the tire. Forward is +x, left is +y and positive angular speed rolls forward. The synthetic LF designation is a coordinate label. The KIT archive fingerprint identifies the pure curves only.

Integrate endpoint powers by the trapezoid rule at the recorded time steps. Translation uses `Fx vx + Fy vy`, rotation uses `−Fx ω R`, and relative slip uses `−Fx (vx − ω R) − Fy vy`. The three works must sum to zero within roundoff (absolute residual at most 10⁻⁸ J per V27 interval). The cancellation checks bookkeeping. It cannot verify a tire's force response. Given endpoint elastic energies, subtract their change from slip work. Keep signed results for diagnosis. Without storage evidence, dissipation stays unknown. No brake energy or thermal source is injected.

[Hand cases](../tests/test_wheel_work.py) cover pure rolling, drive, braking, lateral reversal, elastic return, unloading and restart. The one-joule quadratic case reduces integration error fourfold at each rate doubling. [Trajectory checks](../tests/test_trajectory27.py) compare with a direct force integral. Across eight V27 reference paths, the maximum absolute change was 0.1104 J from 100 to 200 Hz and 0.0277 J or less from 200 to 400 Hz. The largest 100 to 400 Hz difference was 0.138 J on paths spanning 15.1–25.1 kJ. These are numerical checks on smooth prescribed inputs.

C1 remains open. Invalid quality, lost samples, time gaps, unloading and identity changes break the interval. State reconstruction after a break, force uncertainty, transient elastic storage, road and air boundaries and the heat partition still need independent checks. Keep thermal feedback off.

## Next work

- **V28** cross generator direction and force lag independently on the same frozen commands. Compare ramp and release residuals against the V27 controls.
- **T16** challenge [T15](TIRE_HEAT.md#t15-calibration-expiry) with a separately traceable reference, incomplete checks and a shared systematic error.
- **C1 → C2** close the elastic storage and restart cases first. Then compare a prescribed heat partition with a separate interval balance before enabling feedback.
- **Data collection** prioritize paired coasts, progressive braking, steady cornering and combined transitions with repeated baselines across sessions. Publish only aggregate results. Where iRacing lacks an observable, record the limitation and avoid treating a fitted estimate as ground truth.
