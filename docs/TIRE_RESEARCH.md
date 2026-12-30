# Tire testing and the limits of the evidence

**What Stint can test today.** Given a measured straight-line braking or traction curve and a separate cornering curve, how well can we predict both forces when the tire must do both jobs? The [local bench experiment](GUIDE.md#run-the-tire-bench-study) tests that question without fitting to the combined forces. No test-tire coefficients enter a user’s telemetry analysis, Tire Use, Perfect Lap or the forward wheel solver.

## What we found

| Source | What is available | How it can help Stint | Limit |
| --- | --- | --- | --- |
| Philipp Bühler, [KIT dry-asphalt tire measurements](https://doi.org/10.35097/p0rr2jc5wmf0drf8), 2025 | Processed inner-drum characteristic curves in TYDEX coordinates. The test report identifies a 205/55 R17 summer tire. | Test force signs, scaling, load dependence and joint braking or traction with cornering. The H export is the source for this study. | One tire and nominal pressure, dry asphalt. The separate slalom CSV comes from simulation. |
| [Formula SAE Tire Test Consortium](https://www.millikenresearch.com/fsaettc.html) | A test program covering competition tires, force and moment sweeps, normal load, inclination, pressure and selected transients. | Plan the variables to control in later validation. | Access and reuse follow the consortium’s member terms. Stint contains no TTC files or coefficients. Public mirrors do not establish permission. |
| [Calspan motorsports testing](https://calspan.com/automotive/tire-performance-testing/motorsports-tire-testing) | A description of controlled thermal measurements, infrared sensing and replaying race maneuvers on the rig. | Define the missing measurements and the sequence from bench characterization to repeatable track maneuvers. | The service description supplies no public target-car force measurements. |
| [Pressure and temperature monitoring dataset](https://github.com/kerzeyc/tire-monitoring-dataset) | The repository describes in-cavity readings and speed at 15-second intervals on road tires, including deflation cases. | A possible future check on pressure anomaly detection after verifying provenance and reuse terms. | Gas temperature cannot replace tread temperature. Sampling is too slow for corner or ABS response. No data from this source was imported. |

## Why the KIT importer is selective

The [KIT archive](https://radar.kit.edu/radar/en/dataset/p0rr2jc5wmf0drf8) includes a test report. See pages 4–6 for the tire, matrix and processing, pages 7–12 for curves, and pages 13–16 for file conventions. The plot files contain processed points, including smoothing, coordinate conversion and scaling to nominal vertical load. Neither the row count nor the spacing measures elapsed time.

- **Choose one frame.** In the supplied W lateral export, the force near zero indicated slip angle is large and the zero crossing is displaced relative to the report’s lateral plot. The corresponding H curves cross near zero. Use H for *all* force channels and compare like with like. Do not shift W data to match the chart, mix H and W measurements or count them as independent runs.
- **Check the channels.** Read the declared units and multipliers for longitudinal slip, angle and all three force components. Convert percent slip to a fraction. Use the measured angle for the calculation and retain the nominal angle for grouping. The longitudinal and combined trajectory-speed magnitudes are inconsistent with the lateral files and with the rolling-speed check. The cause is unresolved. No automatic unit conversion or speed inference enters the study.
- **Respect missing tests.** H includes pure curves at 1,250, 4,000 and 6,000 N, but combined curves only at the two higher loads. The W-only low-load combined cases stay excluded. The nominal nonzero-camber sweeps also stay out. Use the test design for camber selection. No continuous camber dependence is inferred.
- **Avoid extrapolation.** Only the intended sign of each longitudinal sweep is used. Both sets of pure curves must cover each combined point. No extra grip is assumed beyond the last measured slip.

Archive source and attribution follow Philipp Bühler, *Tire’s force transmission characteristic on dry asphalt measured at the inner drum test bench of KIT* (2025), [DOI 10.35097/p0rr2jc5wmf0drf8](https://doi.org/10.35097/p0rr2jc5wmf0drf8), published by Matthias Vollat and Miriam Ruf. The archive lists [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The repository contains an independent reader, model code and synthetic tests. Obtain the original separately and review the terms before using or sharing derived material.

## How predictions are tested

Build a piecewise linear curve for each load and braking or traction direction from the first pure repeat. Build the corresponding lateral curve at that load from its first nominal zero-camber repeat. Score the other pure repeat to examine repeatability. Predict the separate combined sweeps, then swap which pure repeats supply the curves. The same combined tests appear twice. This checks dependence on the chosen pure measurement and does not double the evidence.

Let `x` be absolute longitudinal slip as a fraction and `y` the tangent of the positive slip angle. The signed pure forces `X(x)` and `Y(y)` remain in newtons. The peak magnitudes `Px` and `Py` are the largest absolute forces actually observed on the selected branches. A branch ending before its true peak can underestimate capacity.

| Hypothesis | Calculation | What to check |
| --- | --- | --- |
| Independent | Return both pure forces. | Shows the error from ignoring interaction. |
| Friction ellipse | Divide both forces by the larger of 1 and `hypot(X/Px, Y/Py)`. | Caps the normalized vector. It leaves the direction unchanged and cannot redistribute force inside the boundary. |
| Smooth weighting | Scale each coordinate by its pure small-slip secant slope divided by peak force, giving `u` and `v`. Multiply X by `sqrt((1+u²)/(1+u²+v²))` and Y by `sqrt((1+v²)/(1+u²+v²))`. | A Stint hypothesis using 2% longitudinal slip and 1° lateral angle as fixed probes. It has no hard boundary. |
| Contact-patch brush V1 | Integrate elastic and sliding contributions under a parabolic pressure profile. | Resolves the modeled fraction of patch length sliding and the lateral force moment per unit length. |
| Brush direction only | Direct the sliding force along the slip vector with the original ellipse. | Isolate the effect of sliding direction. |
| Brush decay only | Shrink each sliding limit beyond the corresponding pure peak. | Keep the V1 direction to isolate force loss. |
| Brush V2 | Combine both changes on the same sticking region. | Compare each change separately against the complete model. |

The smooth model is an experimental approximation. A more detailed approach is described by [Svendenius and Gäfvert at Lund University](https://www.lunduniversity.lu.se/publication/b68e445a-57d5-419c-946e-c129fec53ec4). Their work motivates estimating combined behavior from pure response curves. The formula above is separate from that method.

For each combined sweep calculate longitudinal and lateral RMS errors in newtons, then the RMS length of the error vector divided by nominal normal load. The headline statistic is the median over sweeps. Give each sweep equal weight. A value of 0.2 means the RMS vector error equals one fifth of normal load. It is not a percentage of accuracy, available grip or lap performance. Inspect individual loads, slip angles, braking and traction before preferring one model. Our two repeats favored different approaches by load. The same tests have now been examined during development. Reserve new data for confirmation.

## Contact-patch brush model

The first brush model uses a rigid carcass, parabolic normal pressure and a common local limit for sticking and sliding. Its foundations are the [Lund brush-model treatment, chapter 4](https://lucris.lub.lu.se/ws/files/4401399/27004.pdf#page=23) and the [Stanford combined-slip formulation, section 2](https://ddl.stanford.edu/sites/g/files/sbiybj25996/files/media/file/2017_thesis_park_optimal_tire_force_allocation_for_autonomous_trajectory_tracking-augmented_0.pdf#page=44). The fit, directional limits, comparisons and diagnostics are local implementation choices.

### Patch mechanics

The rolling wheel has signed slip `k = wheel peripheral speed / forward speed − 1` and angle `α`. The solver requires `k > −1` and excludes reverse travel and locked-wheel dynamics. A positive angle gives negative lateral force. The unconstrained elastic demand in newtons is

```text
D = (Cx k, −Cy tan α) / (1 + k)
r = hypot(Dx / Px, Dy / Py)
s = min(r / 3, 1)
b = 1 − s
```

Measure distance along the footprint from leading edge 0 to trailing edge 1. At coordinate `t`, the normalized pressure is `6t(1−t)` and elastic demand density is `2t D`. The local friction ellipse clips this vector radially. The two densities meet at the end of the sticking region `b`. Integrating them gives

```text
sticking force = b² D
sliding force  = s² (3 − 2s) D / r     (zero at r = 0)
Mz / length    = −Dy b³ / 6
```

The moment is the first moment of the lateral force about the footprint midpoint. Multiplying by a measured patch length in meters would give N·m. Stint has no such measurement for these runs. This quantity omits carcass and residual moments. The sliding fraction measures modeled patch **length**. It cannot establish percent grip used, time lost or whether a driver overreacted.

### Fitting and checks

At each measured load and direction, set the two force scales from pure peaks. For small positive force magnitudes below the peak, invert the partial-slip cubic to obtain demand `3P (1 − cbrt(1 − |F| / P))`. Fit demand through the origin against theoretical slip, using the intended sign up to 2% longitudinal slip or 1° lateral angle. The first model assumes zero force at zero slip and no post-peak friction decay. The combined measurements never enter that fit.

The [mechanics tests](../tests/test_brush_tire.py) compare the integrals to 100,000 independently clipped bristles, recover known stiffnesses and test signs, saturation continuity, moment collapse and independence from the scored forces. The measured comparison keeps the same common rows as the other hypotheses. Both pure repeats favored smooth weighting by median error at 4,000 N and the ellipse at 6,000 N. The brush model remains a development case. V2 tests the first change in sliding behavior below.

### Brush V2

V1 points both force contributions along the elastic demand. Unequal stiffness can rotate this direction away from the actual slip vector. Following the collinear sliding case discussed in [Svendenius, chapter 4](https://lucris.lub.lu.se/ws/files/4401399/27004.pdf#page=25), V2 keeps the static adhesion boundary and directs sliding traction against relative motion. Our kinetic force limits use slip coordinates as proxies because the study does not establish reliable sliding speeds.

At each load and direction, fit the fractional decline after each pure peak separately. For coordinate `x` (absolute longitudinal slip or absolute tangent of slip angle), let `u` run linearly from 0 at the peak to 1 at the last measured point. Regress `1 − |force| / peak` on `u` through the origin. Bound the fitted endpoint loss between zero and the largest observed decline. With fewer than two points beyond the peak the limit stays constant. Reject inputs beyond measured support. The resulting `Qx, Qy` are the original peaks multiplied by `1 − loss × u`, using zero loss before the peak.

```text
V = (k, −tan α)
L = V / hypot(Vx / Qx, Vy / Qy)
sliding force = s² (3 − 2s) L
Mz / length = −Dy b³ / 6 − 1.5 (bs)² (Ly − Dy / r)
```

At zero slip both contributions vanish. The moment correction integrates the changed sliding traction about the same midpoint. This idealization permits a jump in local traction at the adhesion boundary. It does not model velocity-dependent rubber friction, heat, transient relaxation or carcass dynamics.

The [V2 checks](../tests/test_brush_v2.py) integrate local tractions independently and verify support, sparse tails, signs and the separation of fit from scoring. In both pure-repeat comparisons the complete model reduced vector error on every combined sweep relative to V1. Direction accounted for most of the improvement. The same curves informed development, so confirmation needs fresh tests. Check the high-angle traction cases first, then test transfer to unseen loads and competition tires.

### Brush V3 and cross-load validation

The [load study](../brush_load.py) asks whether V2 can predict a vertical load with **all** its calibration curves withheld. The distinction between peak friction and cornering stiffness is motivated by [Kasprzak, Lewis and Milliken](https://www.eng.buffalo.edu/Research/DOES/administrator/components/com_jresearch/files/publications/Kasprzak.SAE.JPC.Inflation.2006.pdf#page=2). The two-anchor power law and controls below are our experimental choices.

For each braking or traction branch, fit a V2 brush at each of the two training loads. For each of the four positive parameters (two peak forces and two stiffnesses), estimate a separate exponent. A proportional baseline uses exponent one throughout. The two intermediate hypotheses vary only the peak exponents or only the stiffness exponents. V3 varies all four.

```text
p = log(parameter_high / parameter_low) / log(load_high / load_low)
parameter_target = parameter_near × (target / load_near)^p
```

The nearest anchor minimizes absolute load difference, preferring the lower load in a tie. All cases reuse that anchor’s V2 tail fits to isolate the four parameters. Neither force values nor peak locations at the held-out load can affect a fit. The scorer intersects the slip and tangent ranges of both anchors and both training repeats. Each repeat predicts the same rows. The pure tests score Fx for braking and traction, Fy for positive cornering. The combined tests score both components. Report the median normalized RMS across sweeps separately by target, input type and repeat. The two repeat scores are dependent.

Only the 4 kN target lies within the training interval. The 1.25 and 6 kN endpoints require explicit diagnostic extrapolation. The low endpoint lacks combined measurements. Scores from the original V2 study use different rows and same-load fitting, so compare V3 with the proportional control on its own rows. At 4 kN the stiffness-only case had the lowest combined median in both fits. Full V3 improved pure response there but lost to the proportional control in combined slip. Additional loads and new tires are required before selecting a general law.

[Tests](../tests/test_brush_load.py) recover synthetic power laws, change every held-out force, check shared support across repeats and withhold unsupported scores.

For changing loads, identification, published response distances and dataset access, see [transient tire testing](TRANSIENT_TIRE_RESEARCH.md). [Brush V6](TRANSIENT_TIRE_RESEARCH.md#brush-v6-and-nonlinear-relaxation) adds carcass deflection and compares the resulting forces with V5.

### Brush V4 and relaxation length

The [rolling relaxation measurements from TU Eindhoven](https://pure.tue.nl/ws/portalfiles/portal/351497023/978-3-031-66968-2_18.pdf#page=7) describe step and sinusoidal identification methods and distinguish longitudinal and lateral response. Our [implementation](../brush_transient.py) applies a first-order approximation to longitudinal slip and the tangent of slip angle before computing combined force. The following update is exact for constant inputs over one rolling interval.

```text
distance = forward speed × elapsed time
gain = 1 − exp(−distance / relaxation length)
effective_next = effective_previous + gain × (command − effective_previous)
```

Each axis has its own positive length. After one length the state has covered about 63.2% of a step. Nonlinear force can follow a different trajectory, including temporary overshoot during combined input. The effective longitudinal sign selects braking or traction even when the command has reversed. The V2 brush is used at a measured load. Between adjacent anchors, the replay uses the full V3 power law and the nearer sliding tails. It assumes mirrored lateral behavior and a fixed normal load. Separate pure repeats expose static fit sensitivity.

[Verification](../tests/test_brush_transient.py) checks analytical distance response, irregular input convolution, reversal, release, state carry, subdivision and isolation from optional measured forces. These are numerical and behavioral tests. The KIT curves contain no usable elapsed-time information. The example lengths have no physical calibration. Large-slip response, rapidly changing loads, contact loss and thermal effects require separate tests. Identify longitudinal and lateral lengths in independent small-slip maneuvers before evaluating combined transients on fresh runs.

## Bridge to Stint

1. **Separate thermal layers.** [Thermo Racing Tyre, University of Naples](https://www.iris.unina.it/handle/11588/562754) describes separate surface, bulk and inner-liner states. The three iRacing surface channels are positions across the tread. They do not measure three depths. Preserve that distinction and the update cadence of carcass snapshots.
2. **Separate measurement and inference.** [MegaRide’s bench and vehicle comparison](https://www.megaride.eu/press/tire-data/) describes checking reconstructed loads against wheel force transducers and considering contact area, pressure and material properties. Stint lacks independent force measurements in its iRacing files. Treat force estimates as model outputs with uncertainty.
3. **Close the control gaps.** Repeat coasts in overlapping gears, isolated braking, constant-radius runs and progressive brake release into controlled turns. Log setup, fuel, conditions, tire history, pressure, temperatures, driver inputs and wheel channels. Vary one factor at a time and keep a separate event for evaluation.
4. **Require a stronger test.** Before using a model for Tire Use, check direction, load response, entry and recovery timing, wheel speeds and vehicle motion. Obtain independent evidence at other loads, pressures, speeds and temperatures. A steady-state road-tire result cannot establish a racing tire’s transient limit, wear law or optimal setup.
