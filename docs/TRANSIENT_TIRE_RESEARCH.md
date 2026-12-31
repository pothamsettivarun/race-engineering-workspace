# Transient tire tests and Brush V5–V8

**The missing experiment is a synchronized force history for the same tire as the static curves.** We can test the algorithm and the direction of load effects today. We cannot say how quickly an iRacing tire builds force. The [KIT archive](https://radar.kit.edu/radar/en/dataset/p0rr2jc5wmf0drf8) supplies steady characteristics. A simulated slalom cannot serve as independent measured truth.

## What the measurements tell us

| Evidence | What we can use | What is still missing |
| --- | --- | --- |
| [TU Eindhoven, op het Veld, table 4.5](https://pure.tue.nl/ws/files/46975582/674114-1.pdf#page=44) | A small lateral step, three vertical loads and five pressures. Enough reported distances to test interpolation below. | Force-response summaries on another tire. The [high-load caveat](https://pure.tue.nl/ws/files/46975582/674114-1.pdf#page=105) matters because the run ended before a clear plateau. |
| [TU Eindhoven, Besselink et al., Fig. 7](https://pure.tue.nl/ws/portalfiles/portal/351497023/978-3-031-66968-2_18.pdf#page=9) | A driven wheel and moving plank allow longitudinal slip steps. At low speed the measured length falls as longitudinal slip increases. Test multiple amplitudes before extending a small-signal fit to braking. | The figure does not supply paired time histories for our tire or establish the same law at racing speed. |
| [Málaga, Sensors 2022](https://www.mdpi.com/1424-8220/22/17/6380) | Sinusoidal slip angle, a load and speed matrix and a frequency sweep. Compare gain and phase, including repeatability. High-rate force channels and slow thermal readings require different handling. | No linked raw trace in the data statement. Temperature cannot be treated as an independent high-rate measurement. |
| [Machines 2022, slip angle and vertical load variations](https://www.mdpi.com/2075-1702/10/7/527) | Excite load separately at fixed sideslip before changing both. A force map evaluated at the current load can miss phase lag from vertical excitation. | No linked raw trace in the data statement. V5 prescribes load and has no vertical force state. |
| [KU Leuven, LMSD Concept Car, Lommel 2023](https://doi.org/10.48804/PHMF9D) | Promising vehicle check with two front wheel-force transducers and optical speed. Prioritize straight-line events and low-camber turns. | Access redirected to institution sign-in during review. Verify terms, actual channels, clocks, coordinate frames, rolling radius and wheel-angle coverage before use. Vehicle response includes chassis effects and uses a different tire. |
| [Formula SAE Tire Test Consortium](https://www.millikenresearch.com/fsaettc.html) | A route to competition-tire testing under program terms. Confirm available transient runs for the chosen construction before planning fits. | Restricted access. No member files, coefficients or third-party mirrors used. |

## A measured check we can reproduce

For each pressure in [table 4.5](https://pure.tue.nl/ws/files/46975582/674114-1.pdf#page=44), hide the 5 kN result. Call the 3 and 7 kN distances A and B. Predict the hidden value three ways. Compute absolute errors in meters within each pressure and then take their median. All five rows stay at their original pressure.

| Prediction | Median absolute error | Mean absolute error |
| --- | ---: | ---: |
| Carry A forward | 0.260 m | 0.250 m |
| Linear, (A + B) / 2 | 0.065 m | 0.057 m |
| Power, A × (5/3) ^ (log(B/A) / log(7/3)) | 0.055 m | 0.048 m |

All three methods underpredict in every row. The apparent linear-to-power gain is about one table increment. The endpoint uncertainty, rounding and shared specimen make a winner premature. The test measured distance to about 63% of the lateral **force** change at a one-degree step. V5 relaxes **slip** before the nonlinear force law. Those distances coincide only in the linear limit for a first-order response. This comparison motivates a load sweep. It supplies no fitted V5 coefficient.

## Brush V5 experiment

[Run the example](GUIDE.md#replay-brush-v5) or inspect the [implementation](../brush_dynamic.py). Each pure repeat supplies its own bank of static braking, drive and cornering curves. For each interval V5 advances the [V4 effective slips](TIRE_RESEARCH.md#brush-v4-and-relaxation-length) once. At that state it evaluates the two adjacent load fits and linearly blends signed forces, sliding fraction and moment per unit length by load. The instantaneous comparator uses the same blend at commanded slip. At an exact anchor only that fit contributes. This avoids switching abruptly between post-peak tails at a midpoint. It leaves slope changes at the anchors and does not validate the intermediate curve. A new load changes the force immediately even when slip is unchanged.

[Tests](../tests/test_brush_dynamic.py) compare V4 at the anchors, hand-weighted responses between them, state across chunks and recovery of known lengths from synthetic forces. The search scores each axis separately against measured force with a frozen static model. The full error profile exposes shallow minima. A distinct numerical minimum can still be physically ambiguous, especially with delay, filtering or static bias.

## Brush V6 and nonlinear relaxation

[Run the V6 study](GUIDE.md#replay-brush-v6) · [Model](../brush_nonlinear.py) · [Verification](../tests/test_brush_nonlinear.py)

The [nonlinear transient section of Besselink et al.](https://pure.tue.nl/ws/files/3139490/Metis245615.pdf#page=11) places a damped carcass spring in series with a relaxing contact patch. The [TU Eindhoven flat-plank study, chapter 7](https://pure.tue.nl/ws/portalfiles/portal/296854625/1007369_Flat_Plank_Tire_Tester_Enhancements_for_Transient_Measurements_and_Model_Parametrization.pdf#page=69) investigates changes with load, pressure and lateral slip. V6 uses that series structure with Stint's own signed combined-slip brush and variable-load interpolation. No coefficients were transferred from the papers.

Let q be the two effective slips (longitudinal ratio and lateral tangent), r the commands, u the carcass displacement along each positive slip direction, v the forward speed, a the half-patch length, C the two carcass stiffnesses and τ the damping time. The brush returns (Fx, Fy), so in these slip coordinates F = (Fx, −Fy). Each axis obeys

```text
du/dt = (F(q, load) / C − u) / τ
dq/dt = (v (r − q) − du/dt) / a
```

Carcass force balance and slip evolution are solved together. Both axes share the nonlinear contact force, which can saturate or decline. At equilibrium q = r and u = F/C. Near zero slip the low-frequency distance scale is a + K/C for local brush stiffness K. A damped two-state transient generally has more than one time scale. The distance to 63% of final force is a separate measurement.

For each constant input interval the fourth-order Runge–Kutta step count depends on the speed and a small-slip estimate of the fastest mode. The study halves the integration step and reports the largest Euclidean force change at interval ends. Check this value independently of measured error. Refinement agreement cannot establish model accuracy. Unsupported intermediate slip stops the replay.

### What changed in the experiment

For the [example settings](GUIDE.md#replay-brush-v6), both static repeats changed by less than 0.002 N at the sampled endpoints under step halving on the changing-load reversal. A separate synthetic sweep held 4 kN and 20 m/s, starting relaxed, with a 0.25 ms interval. Using the first repeat, linear interpolation to the first 63.2% crossing gave the following approximate distances.

| Pure step | V5 force response | V6 force response |
| --- | ---: | ---: |
| Lateral 0.5° | 0.574 m | 0.495 m |
| Lateral 3° | 0.430 m | 0.260 m |
| Lateral 6° | 0.261 m | 0.078 m |
| Braking 0.5% | 0.388 m | 0.471 m |
| Braking 4% | 0.281 m | 0.230 m |
| Braking 10% | 0.122 m | 0.037 m |

V5 already has an amplitude-dependent force response through static saturation. V6 also changes the evolution of effective slip. Larger commands shorten the modeled force response in this sweep. Neither model has been validated against a matched transient force trace. The constant half-patch, stiffnesses and common damping time remain assumptions. Check measured release, reversal, overshoot and load steps before treating any apparently fast response as physical.

## Brush V7 parameter identification

[Run the study](GUIDE.md#identify-brush-v7-parameters) · [Fit and sensitivity code](../brush_identification.py) · [Tests](../tests/test_brush_identification.py)

V7 estimates the four V6 inputs while holding the static bank fixed. It minimizes the average of the per-maneuver mean squared force-vector errors. Runs have equal weight. Each interval within one run has equal weight, so keep sampling uniform when elapsed-time weighting matters. Predictions start relaxed in every run. Evaluation forces never enter the objective.

The solver uses damped least squares on log parameter ratios. It accepts only lower training error and rejects candidates outside the brush's slip support. The reported force change per 1% parameter increase is a local approximation from central differences at ±0.001 in log space, using a shared fine integration grid. Singular values describe independent directions of force response. Rank counts values above one millionth of the largest. A missing direction stops the fit. The weakest direction is a joint perturbation in the reported parameter order, with arbitrary overall sign. A large condition number warns that some combinations are harder to separate than others.

An interior solution only reports how this bounded search ended. As discussed in this [review of parameter identifiability](https://www.sciencedirect.com/science/article/pii/S245231002100007X), the ability to recover parameters from real observations is a separate issue from uniqueness in an ideal model. Local sensitivity provides neither a confidence interval nor a global uniqueness test. Inspect clock offsets, noise, multiple starts and the sensitivity to repeat selection.

### Synthetic challenge

The demo generated forces with a half-patch of 0.08 m, stiffnesses of 300 and 180 kN/m, and a damping time of 10 ms. Pure longitudinal and lateral commands at 15 and 30 m/s each supplied three observable directions. Together they supplied four. At the matched solution, a 1% change in half-patch length, longitudinal stiffness, lateral stiffness and damping time respectively changed the predicted force by about 1.41, 2.79, 2.68 and 3.00 N RMS.

| Challenge | Combined reversal vector RMSE | Interpretation |
| --- | ---: | --- |
| Same static curves, clean commands and observations | Below 0.001 N | Recovery check with synthetic truth and finer integration in the generator |
| Other static repeat, same observations | 91.28 N | Apparent half-patch shifts from 80 to 69.3 mm |
| Training force noise, 10 N standard deviation per axis | Median 7.76 N | Twelve independent noise draws on the same two maneuvers, evaluated against clean forces |
| Training forces delayed one 2 ms sample | 212.83 N | Half-patch hits the 200 mm bound and search reaches the iteration limit |

The two extra challenges use the matched bank and example initial guess. For noise, use NumPy default RNG seed 310 and draw independent normal samples for Fx then Fy in training order for each trial. For delay, shift both force columns one row later with an initial zero. Two additional clean starts converged to the same local solution. These are synthetic tests of the estimator. The near-perfect clean result says nothing about absolute tire accuracy. Obtain independently synchronized traces and challenge the model at new speeds and loads before interpreting fitted parameters physically.

## Brush V8 timing and uncertainty

[Run the study](GUIDE.md#profile-brush-v8-timing) · [Clock and uncertainty code](../brush_timing.py) · [Verification](../tests/test_brush_timing.py)

V7's delay challenge showed why synchronization matters. V8 fits a single constant clock offset across training maneuvers. At offset d a force observed at t is compared to the model at t − d. The command trace starts relaxed and retains its full lead-in. For fractional delays the solver splits held-command intervals at the required instants. At a boundary it uses the interval just completed. It never interpolates force measurements or extrapolates beyond the command trace.

Each offset uses exactly the same original force rows, restricted to the common time support of the grid. Changing the extremes can therefore change the data in the fit. For a fixed grid, V8 refits the four V6 parameters at each candidate. Under the supplied equal force noise it weights each sample equally. V7's standalone command retains equal weight per maneuver. Evaluation uses the same proposed offset and a separately fitted zero-offset control. Evaluation forces cannot pick the delay.

### Reading uncertainty

For independent Gaussian force errors with supplied standard deviation σ in newtons, the score difference is the excess sum of squared component errors divided by σ². The study lists all tested offsets within one score unit of the minimum and the parameter range across these candidates. This is a diagnostic grid rule. It gives no coverage guarantee. An unresolved optimum, edge minimum or multiple near offsets blocks automatic selection. Inspect failed neighboring trials and refine the grid before relying on a minimum.

At each full-rank interior solution the local log-parameter covariance is approximated by σ² times the inverse of JᵀJ using singular values of the unweighted force Jacobian. The output provides log correlations and first-order standard errors in physical units. As in the [nonlinear fitting guidance on covariance](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.curve_fit.html), the estimate depends on local linearity. These errors condition on a single delay, fixed static curves and the noise assumption. They exclude clock drift, sensor filtering, correlated errors and model mismatch. Verify actual clock offsets independently.

### Synthetic timing challenge

The demo shifts V7 training forces by 2 ms and adds independent 10 N standard deviation noise with seed 310. A separate changing-load reversal has the same delay and clean forces. The guide's coarse grid with matched curves reduced held-out vector RMSE from 113.84 N at zero offset to 8.53 N at 2 ms. The zero-offset fit hit a parameter bound, so this comparison includes constrained fitting error.

Repeat with `--offsets-ms -1 0 1.95 2 2.05 2.1 2.2 2.3 2.4 2.5 4` and a new output file. The best matched candidate stayed at 2 ms, but 2.05, 2.1 and 2.2 ms were within one score unit. The half-patch estimates across those four fits spanned 72.2–81.6 mm, compared with a conditional standard error of 1.32 mm at 2 ms. The second static repeat preferred a constrained 2.5 ms candidate and did worse on evaluation than its zero-offset control. The fine search withheld selection on both repeats. A single coarse minimum would conceal this uncertainty.

## Brush V9 sensor response

V9 asks how much apparent tire response comes from the measuring instrument. It ranks **declared hypotheses**. The demonstration includes the generating one. It cannot recover arbitrary unknown electronics from forces alone.

For each channel use `logged = (1 + ppm × 10⁻⁶) × physical + delay`, with both clocks measured since synchronization. Invert that relation for every force timestamp before integrating the tire. One state trajectory covers the union of acquisition times and held-command boundaries. At each channel sample, update the predicted reading by a fraction `1 − exp(−Δt/τ)` of the difference between instantaneous force and the previous reading. Zero filter time bypasses smoothing. This is a causal digital one-pole model. The first update uses time since maneuver start, bounded below by zero. The tire and sensor start relaxed at each maneuver. Pre-start samples contribute zero. Earlier samples initialize the filter even if excluded from scoring. No future force or measured-force interpolation enters an update.

The [LSL clock synchronization notes](https://labstreaminglayer.readthedocs.io/info/time_synchronization.html) describe affine correction from clock observations. The [SciPy filter documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.lfilter.html) describes the causal difference equation and initial state. V9 uses these principles with a separate time step per channel. Device-specific transfer functions, jitter, resets, command sensor latency and noise before filtering remain outside this model.

Four synthetic pure probes begin 0, 1, 20 and 21 seconds after synchronization. The independent combined reversal starts at 30 seconds. Longitudinal and lateral channels have delays of 1 and 2 ms, filter times of 1.5 and 3 ms and clock rates of +40 and +20 ppm. At 30 seconds that drift alone adds 1.2 and 0.6 ms to the logged timestamps. Training adds 10 N independent Gaussian noise per axis after filtering (seed 311). Evaluation is clean.

| Instrument hypothesis | Matched training RMSE, N | Matched reversal RMSE, N | Other static repeat reversal RMSE, N |
| --- | ---: | ---: | ---: |
| Raw | 222.00 | 151.21 | 143.56 |
| Shared 1.5 ms | 124.24 | 300.55 | 223.33 |
| Separate delays | 85.48 | 273.53 | 230.23 |
| Separate delays and filters | 62.38 | 47.71 | 102.35 |
| Separate delays, filters and drift | 14.27 | 3.15 | 107.37 |

On matched curves, adding drift moved the estimated half-patch from 123.09 to 78.92 mm against 80 mm truth. The first three candidates reached parameter bounds. On the second repeat, the filter-only fit reached its iteration limit. The complete instrument won training on both repeats, yet its held-out error on the second exceeded the filter-only result. Independent clock measurements and matched tire curves remain essential. These scores apply to predicted logged forces.

## Brush V10 sensor calibration and mismatch

V9 included the generating instrument among its candidates. V10 estimates the two clocks and filters from separate bench signals before looking at tire force. [LSL's synchronization guidance](https://labstreaminglayer.readthedocs.io/info/time_synchronization.html) motivates fitting a straight line to offsets against reference time. [NIST's model validation guidance](https://www.itl.nist.gov/div898/handbook/pmd/section4/pmd44.htm) motivates retaining the residual sequence to inspect model adequacy.

Fit the clock offset slope and intercept on synchronized, unfiltered marker timestamps. Use markers that traverse the same timestamp path as the force samples. Pure clock markers cannot identify latency elsewhere in the signal path. Fit a normalized response `1 − exp(−t/τ)` independently to an aligned bench step, minimizing squared error in measured amplitude. The supplied step times are physical times after the edge, with transport delay already removed. A second step and separate in-span markers check the fitted responses. A flat step cannot resolve the time constant. The method assumes a single pole, affine clocks and a relaxed starting state.

In the synthetic demo the marker jitter standard deviation is 2 µs and the normalized step noise standard deviation is 0.002 (seed 312). Five fit and four check markers span a 32 s experiment. A peak deviation above 15 µs or 0.01 of full scale blocks the demo calibration. These are engineering choices for this experiment. The injected 200 µs marker error produced a 204 µs peak check residual. Replacing the lateral check response with two cascaded poles produced a 0.362 peak error. Neither check changed the fitted coefficients.

| Channel | Delay estimate, ms | Drift estimate, ppm | Filter estimate, ms | Peak check error, µs |
| --- | ---: | ---: | ---: | ---: |
| Fx | 1.00091 | 39.9599 | 1.49458 | 3.99 |
| Fy | 2.00035 | 19.9904 | 3.00513 | 1.53 |

Use the V9 synthetic force experiment and freeze the independently fitted instrument. Raw and clock-only controls refit the tire on identical samples. The calibrated result retains predicted minus observed logged forces per held-out sample, signed bias and peak absolute error. Its review flag uses a predeclared 20 N RMSE limit per axis. Neither evaluation forces nor the best diagnostic training score may change the instrument.

| Curve bank | Raw vector RMSE | Clock only | Calibrated | Fx / Fy calibrated RMSE | Review |
| --- | ---: | ---: | ---: | ---: | --- |
| Matched | 151.21 N | 400.99 N | 3.61 N | 2.40 / 2.71 N | Within limits |
| Second repeat | 143.56 N | 217.07 N | 107.12 N | 97.84 / 43.60 N | Both axes exceed limits |

Both raw and clock-only controls reached the iteration limit. Both calibrated fits converged. The half-patch estimates were 79.00 and 64.50 mm against 80 mm synthetic truth. A mismatch can reflect the tire curves, dynamics, operating conditions or instrumentation. The residual alone does not distinguish them. Conditional uncertainty still excludes bench error. Physical calibration needs independently captured markers, step responses and force measurements on a matched specimen.

## Brush V11 calibration uncertainty

V11 propagates bench measurement uncertainty into the fitted tire and predicted logged forces. It follows the [NIST first-order propagation rule](https://physics.nist.gov/cuu/Uncertainty/combination.html), including covariance. Supply standard deviations per reading, separately from the V10 peak acceptance limits. The model assumes exact reference times, independent equal-variance marker errors, independent normalized step errors and independent post-filter training force noise. A shared sensor timebase or systematic offset needs a different covariance model.

Each force channel supplies three independent directions. Regress clock offset against centered reference time. The mean offset has standard deviation σ/√n. The slope has standard deviation σ divided by the root sum of squared centered epochs. Perturbing that slope also changes the zero-time offset by minus the mean epoch times the slope change. This preserves the delay and drift covariance. The one-pole filter time uncertainty is the step amplitude standard deviation divided by the norm of the response derivative at the fitted time constant.

Refit all four tire parameters on both sides of each one-standard-deviation direction, preserving nominal observation rows, original initial values and bounds. The half-difference between predictions includes both the instrument change and the refitted tire response. Sum the outer products of parameter shifts and the squared shifts per force sample. Retain midpoint shifts as a nonlinearity diagnostic. Propagate the V10 conditional log-parameter covariance through the evaluation Jacobian separately, then add the independent variance components. A lost observation row or unresolved fit withholds the budget. Evaluation measurements never enter the refits.

### Synthetic results

Use V10's 2 µs marker jitter and 0.002 normalized step noise. Both curve banks completed all 12 perturbation fits. The table gives local standard uncertainties for the matched bank.

| Output | Calibration | Training force noise | Combined |
| --- | ---: | ---: | ---: |
| Half-patch length, mm | 0.191 | 1.172 | 1.188 |
| Longitudinal stiffness, kN/m | 0.170 | 1.588 | 1.597 |
| Lateral stiffness, kN/m | 0.097 | 1.033 | 1.038 |
| Damping time, ms | 0.0063 | 0.0908 | 0.0911 |
| Fx, RMS of sample standard deviations, N | 0.503 | 4.934 | 4.959 |
| Fy, RMS of sample standard deviations, N | 0.503 | 4.360 | 4.389 |

Filter response contributed more than either timing direction on this trace. The largest force midpoint shift was below 0.002 N. The alternate bank's combined RMS uncertainties were 4.38 N longitudinally and 4.27 N laterally, while its actual axis errors were 97.84 N and 43.60 N. Calibration uncertainty under these assumptions cannot explain that discrepancy. Both V10 mismatch flags remain. The estimates exclude model discrepancy, new readout noise, clock resets and changes of specimen. They provide no guarantee of interval coverage or physical tire accuracy.

## Acquisition and acceptance plan

1. **Match the tire first.** Record construction, size, rim, surface, direction, pressure, temperature, camber, conditioning and wear. Repeat steady sweeps on that specimen. Check sign, units, zero offsets and force scale against settled portions before fitting timing.
2. **Measure timing independently.** Synchronize wheel-center ground velocity, wheel speed and effective rolling radius, wheel-plane slip angle, load and hub forces. Resolve wheel coordinates, transducer inertia and filter delay. For a proposed 0.4 m response at 20 m/s the time constant is 20 ms. A 60 Hz trace gives only 1.2 samples per constant. Target at least ten, 500 Hz in this example, and verify bandwidth separately. A 5 ms timing error here corresponds to 0.1 m.
3. **Identify, then freeze.** Start relaxed. Capture isolated longitudinal steps and isolated lateral steps with neutral lead-in, both signs and release, repeated by load, pressure and speed. Split by physical run before tuning. Hold back whole loads, days and specimens. Compare constant lengths against a load law only after each cell is repeatable.
4. **Challenge the assumptions.** Test pure load oscillation at constant slip, frequency sweeps, braking into a turn and combined reversal on fresh runs. Compare signed force bias, per-axis and vector RMSE, rise and release distance, phase, hysteresis and overshoot against instantaneous and constant-length baselines. Check time shifts and uncertainty across runs. Reject improvements smaller than repeat scatter or dependent on one clock offset.
5. **Keep validation separate.** A road-tire bench can establish a method. Independently test vehicle motion, wheel speeds and timing against held-out iRacing sessions across setups. Without wheel-force truth, report those observable errors and keep absolute grip, Tire Use and Perfect Lap uncalibrated.

## Brush V12 shared clocks and coverage

A shared error in the time reference can shift both axes and still pass a check using that reference. V12 adds two independent error sources to V11. The first offsets every marker by the same amount. The second adds a timing error proportional to elapsed time. Each positive and negative perturbation moves both axes in one tire refit, preserving their joint effect. Their variances add to the V11 budget. This assumes the common errors affect the bench reference only and that offset, rate, per-marker noise, response noise and training readout noise are mutually independent.

### Repeated experiment

The experiment uses the [JCGM 101 Monte Carlo guidance](https://www.bipm.org/en/doi/10.59161/jcgm101-2008) as background for sampling shared inputs. The experiment checks fixed local bands by simulation. It does not certify a coverage interval for physical tires.

Freeze one budget on a noise-free calibration and matched repeat 1. Generate independent Gaussian errors per trial, fit the clock and step responses again, refit the tire on four noisy training traces, then compare its blind reversal prediction against 12 clean logged samples per axis. Both scenarios reuse the same per-trial independent draws. The second adds a common Gaussian offset with 50 µs standard deviation and rate error with 3 ppm standard deviation. These are synthetic stress settings. Both use 2 µs marker jitter, 0.002 normalized step noise and 10 N training noise. Seed 12001 starts 96 trials per scenario.

| Actual bench error | Assumed band | Accepted | Fx coverage | Fy coverage |
| --- | --- | ---: | ---: | ---: |
| Independent | Independent | 96/96 | 93.6% | 94.8% |
| Independent | Includes shared clock | 96/96 | 98.0% | 99.1% |
| Shared clock added | Independent | 93/96 | 75.4% | 80.1% |
| Shared clock added | Includes shared clock | 93/96 | 90.2% | 94.4% |

Coverage is the fraction within 1.96 frozen standard deviations, averaged across samples within a trial and then across accepted trials. Three shared-clock fits stalled. Sampling standard errors for the last row were 1.9 and 1.5 percentage points, computed across trials. Parameter coverage in that row was 98.9% for half-patch length, 92.5% and 93.5% for stiffness and 91.4% for damping time. A wider band changes coverage without changing a single fitted value. It can also overstate uncertainty when the assumed common error is absent.

Longitudinal coverage remains low in this stress case. Check the stalled trials, local curvature and sensitivity to timing before treating these widths as reliable. The experiment excludes static curve mismatch, field sensor data, new readout noise and systematic differences between tires.

## Brush V13 convergence and nonlinear uncertainty

V13 reproduces the shared-clock V12 trial sequence, then uses the next 96 independent noise draws on the same synthetic maneuvers and curve bank. The calibration and evaluation batches each accepted 93 of 96. For every blocked fit the report retains its seed child index and reason. Non-interior solves also carry iteration, damping, step, scaled gradient and trial error traces. Three diagnostics retry the training fit from the original start with a tenfold smaller finite-difference step, a fixed finer grid, or both. A common finer grid checks the resulting training errors. The retry code receives no evaluation maneuver and contributes no replacement predictions.

All six stalled solves had full local rank, no active parameter bounds and no rejected out-of-support trials. A smaller probe reached stationarity for five, the fixed grid for three, and the combination for all six. The combined retry changed fine-grid training vector RMSE by less than 0.000001 N in every case. This suggests sensitivity to numerical resolution near convergence. It does not establish parameter uniqueness. The V12 solver and its acceptance rules remain the default.

### Held-out noise draws

Use signed errors (prediction minus synthetic truth) at each force sample and parameter. With n accepted calibration trials, choose rank floor((n+1)/40) from each tail. Subtract the upper error from a prediction for its lower limit and vice versa. The 93 accepted trials give rank two and a continuous exchangeable reference coverage of 90/94, about 95.7%. This interval reflects nonlinear responses of the complete simulation and refit chain. It is specific to this synthetic protocol. The local comparator uses the frozen V12 widths at 1.96 standard deviations.

| Axis | Local coverage | Empirical coverage | Local mean width | Empirical mean width |
| --- | ---: | ---: | ---: | ---: |
| Fx | 97.4% | 99.6% | 23.11 N | 29.75 N |
| Fy | 96.9% | 98.3% | 19.10 N | 20.95 N |

Higher coverage came with wider intervals. Both estimates condition on the original fit being accepted. Sampling errors use whole evaluation trials with calibration limits held fixed. They omit uncertainty from estimating the tails. This tests noise transfer on a repeated maneuver. It provides no physical accuracy score or evidence of transfer between tires. Next, repeat across calibration seeds and maneuver families before selecting a default interval.

## Brush V14 maneuver transfer and discrepancy

The model is fitted only on repeat 1 pure-axis probes. Calibration draws use the V12 shared-clock assumptions and the changing-load reversal. For each axis take the maximum absolute error over its twelve logged points per accepted trial. Freeze the ascending order statistic at rank ceil(0.95 × (n + 1)). This is a whole-trace limit per axis. V13 measured pointwise coverage. The two percentages answer different questions.

Use fresh noise draws for evaluation. Apply one fitted tire per draw to the reversal and three new combined-slip commands at the same 30 s instrument epoch. The new commands approximate trail braking, a slalom and corner exit with twelve fixed 12 ms intervals. They are prescribed inputs, without vehicle dynamics or a driver. No command or evaluation force changes the training fit or the limits. Compare those same predictions with two reference simulations, each using the known synthetic carcass parameters, identical instruments and a finer integration grid. Only the reference static curve repeat changes.

### Reproduction and results

With seed 14001 and 96 trials per batch, one calibration fit and five evaluation fits stalled. The 95 accepted calibration fits gave rank 92 and limits of 42.55 N longitudinally and 24.31 N laterally. The table gives axis RMSE over the same 91 accepted evaluation trials. Values in the last column count alternate-reference traces within the peak limits, separately for each axis.

| Command | Matched Fx / Fy (N) | Alternate Fx / Fy (N) | Alternate passes Fx / Fy |
| --- | ---: | ---: | ---: |
| Reversal | 9.32 / 6.04 | 95.79 / 22.94 | 0 / 0 |
| Trail braking | 2.54 / 1.74 | 38.96 / 5.83 | 0 / 91 |
| Slalom | 1.57 / 3.45 | 136.01 / 5.54 | 0 / 91 |
| Corner exit | 2.11 / 1.85 | 201.61 / 21.40 | 0 / 0 |

The matched reversal passed 90 and 89 times respectively. All new matched traces passed both limits. A threshold derived on a harder reversal can be insensitive on another maneuver. There is no nominal coverage guarantee across changed inputs or tire curves.

At each sample subtract the reference from the prediction. Compute the RMS of the trial mean residual and the RMS scatter about that mean. Their squares sum to the squared total RMSE. The corner-exit alternate Fx residual had 201.60 N systematic RMS and 1.96 N scatter. This identifies sensitivity to the curve choice in this simulation. It cannot distinguish physical specimen variability, static test artifacts or model form error in a real tire. Next isolate longitudinal anchor selection, load interpolation and sign transitions, then repeat with independent force measurements.

## Brush V15 longitudinal discrepancy

V15 replays the V14 reference pair with the same commands, instruments and synthetic carcass. The difference is repeat 2 minus repeat 1, before comparison with noisy predictions. It reproduces all four original reference RMS differences. For example, the corner-exit reference gap of 202.16 N and V14's alternate prediction RMSE of 201.61 N use different baselines.

Replace longitudinal stiffness, longitudinal peak and tail, and lateral properties in all eight combinations. Average the signed force increment from each family over all six replacement orders. These three effects add at each sample. Their RMS magnitudes can cancel or reinforce and must not be summed. The independent branch probes change just one signed stiffness, either introducing it into repeat 1 or restoring repeat 1's value in repeat 2. Every change runs the coupled dynamics again.

| Command | Fx gap (N RMS) | Restore 4 kN traction stiffness | Restore 4 kN braking stiffness | Omit 4 kN from both banks |
| --- | ---: | ---: | ---: | ---: |
| Reversal | 97.16 | 15.66 | 99.49 | 43.14 |
| Trail braking | 39.30 | 39.30 | 3.29 | 40.49 |
| Slalom | 136.36 | 3.14 | 136.36 | 65.15 |
| Corner exit | 202.16 | 1.90 | 202.16 | 90.83 |
| Reversal with braking only | 31.36 | 31.36 | 9.22 | 22.51 |
| Reversal with traction only | 193.06 | 14.55 | 193.06 | 82.84 |

The two 4 kN traction slopes were 187,251 and 144,694 N per unit slip. The gap persists without a sign reversal and at constant 4 kN load (223.54 N for corner exit). Doubling integration refinement changed the paired differences by less than 0.0001 N RMS on either axis. Removing that load changes both references, moving corner-exit Fx by 47.88 and 158.92 N RMS. A smaller gap alone cannot justify removing an anchor.

These are sensitivity experiments. No replacement is promoted to the force model. Next, test sensitivity to the sparse low-slip samples, force zero, fit window and slip origin on both pure repeats. Reserve independent data for accuracy checks. Static measurements by Philipp Bühler, [KIT dry-asphalt tests](https://doi.org/10.35097/p0rr2jc5wmf0drf8), 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived files remain local.

## Brush V16 low-slip sensitivity

Repeat the V15 study with six predetermined hypotheses on each zero-camber longitudinal branch. Fit positive recorded slip magnitudes through 2% by default. Also test 1.2% and 3%, subtract the measured zero-slip force and recompute peak, or shift the branch origin by ±0.001 slip. A positive origin reduces effective magnitude. The original sample selection stays fixed during shifts. These are diagnostic changes, not measured calibration errors. The [rolling-radius discussion in this tire estimation study](https://www.tandfonline.com/doi/full/10.1080/00423114.2026.2730699) motivates testing slip sensitivity. A radius error is not generally a constant slip shift.

The fit regresses inverted brush demand on slip magnitude divided by one plus signed slip. Each point's squared regressor divided by their sum of squares measures leverage. At least two supported samples are required. The 2% point has 72.0% leverage in the 4 kN traction fit. Omitting that point leaves slopes of 172,068 and 135,980 N per unit slip. The discrepancy survives.

| Case | Traction slopes at 4 kN (N) | Predict repeat 2 / repeat 1 RMSE (N) | Simulated corner-exit Fx gap (N RMS) | Mean normalized error |
| --- | ---: | ---: | ---: | ---: |
| Original | 187251 / 144694 | 375.99 / 363.39 | 202.16 | 4.473% |
| 1.2% | 172068 / 135980 | 248.51 / 448.46 | 180.01 | 5.709% |
| 3% | 180842 / 150495 | 322.72 / 310.41 | 144.00 | 3.982% |
| Force zero | 207203 / 166462 | 373.86 / 330.62 | 177.33 | 4.390% |
| Earlier origin | 175222 / 135532 | 382.07 / 394.96 | 196.95 | 4.571% |
| Later origin | 200588 / 154827 | 376.21 / 338.68 | 207.16 | 4.745% |

Predict the opposite repeat at all positive recorded magnitudes through 3%, using only the training offset, peak and origin. Average RMSE divided by nominal load equally across 12 checks (three loads, two directions, two training choices). The wider window improved seven checks. Force zero improved ten but by less on average. Each corner-exit replay changes only the 4 kN traction stiffness in each original bank. It does not apply the offset to the transient trace. No case establishes a preferred correction on unseen tires. Next, test transfer to independent combined-slip sweeps before choosing a fit.

Static inputs by Philipp Bühler, [KIT dry-asphalt tests](https://doi.org/10.35097/p0rr2jc5wmf0drf8), 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived files remain local.

## Brush V17 combined-slip transfer

Apply the six V16 longitudinal stiffness estimates to the existing combined-slip brush. Keep both peaks, lateral stiffness, tails, measured slip and angle fixed for each fit. Origin and force adjustments affect the inferred slope only. No combined force is used in fitting or selecting rows. These KIT sweeps were examined in earlier bench studies, so this is a retrospective transfer check.

The separate H-axis measurements cover 4 and 6 kN, braking and traction, and nominal angles of 1° and 5°. Keep only the intended slip direction and intersect both pure repeats' input support. Across eight sweeps, 171 rows qualify, including 36 in the nonzero band through 3% slip. Within each sweep compute the square root of mean squared vector error divided by nominal vertical load. Average the two fits per target, then weight each sweep equally. The two fits share measurements.

| Slope source | Full range | Low slip | Full sweeps improved under both fits |
| --- | ---: | ---: | ---: |
| Original | 8.474% | 3.974% | — |
| Narrow window | 8.660% | 4.524% | 2 / 8 |
| Wide window | 8.428% | 3.843% | 4 / 8 |
| Force zero | 8.636% | 4.316% | 2 / 8 |
| Earlier origin | 8.405% | 4.075% | 6 / 8 |
| Later origin | 8.647% | 4.222% | 0 / 8 |

The wider window reduced low-slip error from 3.621% to 3.244% at 4 kN and increased it from 4.327% to 4.441% at 6 kN. The earlier origin improved full-range error at 4 kN and degraded it at 6 kN. At 5° all full-range means were close to 10%. Keep the current model. Next separate force magnitude and direction errors by load, slip and saturation before changing the combined-force law. No 1,250 N combined or transient response claim follows.

Static measurements by Philipp Bühler, [KIT dry-asphalt tests](https://doi.org/10.35097/p0rr2jc5wmf0drf8), 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived outputs stay local.

## Brush V18 magnitude and direction

Reconstruct the original V17 fits on their exact supported rows and verify each fold's vector RMSE before decomposing it. For predicted and observed force lengths p and q and unit vectors u and v, squared error equals (p − q)² + pq ‖u − v‖². The first term measures magnitude, the second direction. When either length is zero, all error is magnitude and the angle is undefined. Positive signed magnitude means the model predicts too much force. Signed angle runs from measured to predicted in the Fx/Fy plane.

Average squared errors normalized by load squared first over rows in a region, then over available fits, then over available sweeps. Take the square root last. This preserves the identity across the aggregate. V17 averaged individual RMS values, so its 8.474% and the 8.93% below use different aggregation. The two fits share the same 171 measured samples. Reported region counts include both fits. Full sliding means the model predicts a sliding length fraction of one. No measured saturation labels are available.

| Region | Rows with repeats | Vector RMS / load | Signed magnitude / load | Direction share of squared error |
| --- | ---: | ---: | ---: | ---: |
| All | 342 | 8.93% | +5.81% | 20.30% |
| Partial sliding | 140 | 5.99% | +2.34% | 48.29% |
| Full sliding | 202 | 10.18% | +8.14% | 14.14% |
| 5° partial | 62 | 5.30% | +1.89% | 69.60% |
| 5° full | 114 | 12.00% | +10.06% | 14.86% |
| Traction full | 113 | 12.28% | +11.09% | 10.01% |
| Nonzero through 3% slip | 72 | 4.21% | +0.76% | 55.20% |

A single global force reduction would miss the change in error mechanism. Prioritize a separate test of high-slip traction magnitude and partial-sliding force direction. Preserve the original law until a comparison transfers across loads and directions. These are retrospective static checks on [Philipp Bühler’s KIT measurements](https://doi.org/10.35097/p0rr2jc5wmf0drf8), 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived output stays local.

## Brush V19 sliding force laws

Use [Svendenius’s combined-slip formulation](https://lucris.lub.lu.se/ws/files/4401399/27004.pdf#page=25) as motivation for testing alternative sliding directions on a friction ellipse. Keep the pure fits, adhesion force, sliding fraction and weighting from V18. Two independent changes give four predictions on every retained row.

- **Speed** uses the length of v = (κ, −tan α) to evaluate the longitudinal post-peak curve. This is a normalized sliding speed proxy. The lateral curve keeps its own input. No speed in m/s is inferred.
- **Dissipation** selects the point on the kinetic ellipse maximizing the force projected on v. For diagonal force radii P it is P²v / ‖Pv‖, with zero output at zero slip. The original ray used v / ‖P⁻¹v‖.
- **Both** changes the longitudinal radius first, then selects the maximum-work point. All four cases agree on supported pure axes.

Exclude 12 of the 171 measured rows because the resultant input exceeds at least one pure longitudinal fit's range. All four variants share 159 rows across eight sweeps and two fits per sweep. Recompute the baseline on those rows. All values below are vector RMS error as a percentage of nominal vertical load. Rows are grouped by **predicted** sliding.

| Region | Original | Speed | Dissipation | Both |
| --- | ---: | ---: | ---: | ---: |
| All | 8.56 | 8.36 | 9.17 | 8.82 |
| Full traction | 11.80 | 11.48 | 11.73 | 11.22 |
| Full braking | 7.28 | 7.05 | 10.46 | 9.97 |
| 5° partial | 5.30 | 5.29 | 3.50 | 3.50 |
| 1° partial | 6.61 | 6.61 | 6.86 | 6.86 |

Speed reduced overall vector error on 15 of 16 sweep and fit combinations with one numerical tie. Full traction still overpredicted magnitude by 10.00% of load on average. At 5° partial sliding, dissipation reduced the direction component from 4.42% to 1.47% of load. Vector error there fell at both 4 kN (4.34 to 3.91%) and 6 kN (6.11 to 3.04%). Its braking penalty prevents a global switch.

Keep the current default. Test a continuous transition between the two directions against both loads and signs before extending the transient law. This is a retrospective comparison on [Philipp Bühler’s KIT tests](https://doi.org/10.35097/p0rr2jc5wmf0drf8), 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The archive and derived rows stay local.

## Brush V20 continuous sliding direction

V19 found a tradeoff between the speed law under braking and the maximum-work direction at 5° partial sliding. V20 keeps the speed law's kinetic radii, adhesion boundary and underlying pure fits. The two direction endpoints are the V19 speed and both predictions for the sliding portion, before adding adhesion. This is an experimental interpolation inspired by the alternative [combined-slip directions in Svendenius](https://lucris.lub.lu.se/ws/files/4401399/27004.pdf#page=25). The transition itself is a Stint hypothesis.

Let s be the model's sliding fraction, a the start of the transition, and u = min(1, (1 − s)/(1 − a)). Weight the maximum-work endpoint by u²(3 − 2u) and the speed endpoint by the remaining weight. Project the mixed vector back onto the kinetic ellipse to avoid losing magnitude by interpolating across its interior. The transition has zero end slopes. Full sliding returns the exact speed endpoint. There is no sign switch, angle threshold or fitted combined-force coefficient.

- **Smooth** starts blending at a = 0.
- **Late** starts at a = 0.5.
- **Lateral** is an exploratory follow-up after inspecting those two comparisons. Multiply the late weight by tan²(α) / (κ² + tan²(α)), defined as zero at zero slip. This reduces rotation under longitudinally dominated slip.

### Matched results

All V19 baselines, exclusions and predictions reproduced on 159 distinct measurements from eight sweeps. Each has two fits sharing the same measurements. Vector RMS error is normalized by nominal wheel load and shown in percent. Regions refer to modeled sliding.

| Region | V19 speed | V19 both | Smooth | Late | Lateral |
| --- | ---: | ---: | ---: | ---: | ---: |
| Overall | 8.363 | 8.822 | 8.323 | 8.295 | 8.260 |
| Partial braking | 5.207 | 5.526 | 5.290 | 5.415 | 4.946 |
| Partial traction | 6.673 | 5.357 | 6.400 | 6.088 | 6.380 |
| 1° partial | 6.605 | 6.856 | 6.574 | 6.684 | 6.549 |
| 5° partial | 5.293 | 3.497 | 5.071 | 4.658 | 4.720 |
| Full braking | 7.049 | 9.969 | 7.049 | 7.049 | 7.049 |
| Full traction | 11.480 | 11.223 | 11.480 | 11.480 | 11.480 |

Each transition improved partial sliding on 11 of 16 sweep and fit combinations compared with speed. The lateral taper reduced partial braking error at 6 kN from 4.677% to 4.044%, but increased it at 4 kN from 5.688% to 5.708%. All four 1° partial braking comparisons worsened. The improved mean cannot establish transfer. The full-sliding identity is by construction.

Keep the existing default. Freeze these candidates for a separate check of direction under braking at intermediate angles and loads. The [KIT archive](https://doi.org/10.35097/p0rr2jc5wmf0drf8) has no third load for combined slip. Additional measurements are required for independent validation. Philipp Bühler, KIT, 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived rows stay local.

## Brush V21 braking sensitivity

[Run the diagnostic](GUIDE.md#probe-brush-v21-braking). Keep V20's speed and lateral laws and both pure fits frozen. On the [KIT archive](https://doi.org/10.35097/p0rr2jc5wmf0drf8) (Philipp Bühler, 2025, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)), select braking rows called partial by both fits. One row had conflicting labels. Four more could not retain sign and support across all nine combinations of slip offsets (−0.001, 0, +0.001) and angle offsets (−0.1°, 0, +0.1°). Hold the remaining 33 rows fixed. Only model inputs move. These are hypothetical offsets on previously seen data, with no calibration or probability attached.

| Load and angle | Rows | Nominal change, fit 1 / 2 (percentage points of load) | Lower error with lateral, fit 1 / 2 |
| --- | ---: | ---: | ---: |
| 6 kN, 1° | 9 | +0.002 / +0.281 | 4 of 9 / 3 of 9 |
| 4 kN, 1° | 10 | +0.207 / +0.125 | 0 of 9 / 1 of 9 |
| 6 kN, 5° | 7 | −1.348 / −1.180 | 9 of 9 / 9 of 9 |
| 4 kN, 5° | 7 | −0.320 / −0.210 | 8 of 9 / 8 of 9 |

Change is lateral minus speed in RMS vector error divided by load. Five of eight fits reverse preference within the grid. Each nominal force replays V20. Repeated fits and offsets share the same measurements.

A separate virtual check uses V3 log-load interpolation at 5 kN with the lower anchor's tails. Across 40 commands per fit (1–5° and 1–8% braking slip), both laws passed reflection and dissipative sign checks. Peak predicted disagreement reached 212 and 192 N. No 5 kN observations exist in this archive. Keep both laws experimental and target independent measurements at 2–4° under braking. Derived rows stay local.

## Brush V22 low-angle direction

[Run V22](GUIDE.md#compare-brush-v22-direction-laws). Can the sliding direction depend on how hard the contact patch is loaded laterally? The [Lund brush-model discussion](https://lucris.lub.lu.se/ws/files/4401399/27004.pdf#page=25) gives background on partial sliding and combined forces. The following weights are experimental Stint hypotheses.

Keep the V21 33-row intersection, all nine offset pairs and both pure-curve fits fixed. Replay speed and lateral exactly. For demand, form x and y from the elastic force demands divided by their respective peak forces, then use y²/(x²+y²) as the lateral share (zero at rest). Gated multiplies that share by u²(3−2u), with u = min(1, |y|/1.5). At the threshold, lateral demand alone would slide half the brush. Both keep the V20 transition, return to speed at full sliding and retain the common kinetic ellipse.

| Weight | 1° mean error | 1° worst increase over speed | 5° mean error | 5° wins over speed |
| --- | ---: | ---: | ---: | ---: |
| Speed | 5.689% | — | 5.135% | — |
| Lateral | 5.778% | 0.552 pp | 4.408% | 34/36 |
| Demand | 5.721% | 0.252 pp | 4.512% | 34/36 |
| Gated | 5.693% | 0.043 pp | 4.512% | 34/36 |

Each entry averages per-fit vector RMS divided by load across the two loads, two fits and nine perturbations. The 1° gated law won only 11 of 36 comparisons. The smaller penalty is useful, but the mean still favors speed. At 5° the gate was fully open.

Selecting by mean error across both angles at 4 kN chose gated. At 6 kN it improved on speed by 0.520 percentage points. Selecting at 6 kN chose lateral, improving by just 0.047 points at 4 kN. The rule transfers with target-load pure curves supplied. Selection is retrospective and the perturbed rows share measurements. Keep the default and next test sensitivity to lateral stiffness and peak variation independently at intermediate angles.

Data from [Philipp Bühler, KIT, 2025](https://doi.org/10.35097/p0rr2jc5wmf0drf8), [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived rows stay local.

## Brush V23 lateral stiffness and peak

[Run V23](GUIDE.md#inspect-brush-v23-sensitivity). Apply a 3 × 3 grid of 0.95, 1 and 1.05 multipliers independently to lateral stiffness and lateral peak force. Keep the dimensionless tails, longitudinal fit, V22 row labels, both pure fits and nine offset pairs unchanged. Recompute the adhesion boundary and direction inside each prediction. All nominal errors must replay V22 to within 10⁻¹² of load. These offsets probe sensitivity. They have no assigned calibration probability.

| Perturbation | 1° speed | 1° gated | 5° lateral |
| --- | ---: | ---: | ---: |
| Nominal | 5.689% | 5.693% | 4.408% |
| Stiffness −5% | 5.818% | 5.826% | 3.942% |
| Stiffness +5% | 5.726% | 5.723% | 4.936% |
| Peak −5% | 5.488% | 5.495% | 4.613% |
| Peak +5% | 5.902% | 5.902% | 6.698% |

Values are means of normalized vector RMS over the two loads, repeats and offset pairs for each angle. At 1°, speed won six of nine property combinations, gated won two and demand won one. All three changes of winner occur at +5% stiffness. At 5°, lateral won all nine, yet its error rose to 7.451% when both parameters increased. The ranking alone conceals substantial parameter sensitivity. No adjustment is promoted.

### Virtual test design

At 2°, 3° and 4° with 1–8% braking slip, estimate the derivatives of normalized Fx and Fy against fractional stiffness and peak changes using central ±5% steps. Stack the two 2 × 2 matrices for each command pair. Score the pair by the smallest singular value in the least favorable load, fit and direction law. Equal weight on both force axes and parameters is a design assumption. The best of 276 pairs was **2° at 1% braking and 4° at 6% braking**, scoring 0.362 versus a median 0.129. This is a local sensitivity proposal. Neither command supplies measured intermediate-angle validation. Next check command placement against force noise, angle offsets and smaller derivative steps.

Source [Philipp Bühler, KIT, 2025](https://doi.org/10.35097/p0rr2jc5wmf0drf8), [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived rows stay local.

## Brush V24 command robustness

[V24](../brush_robustness24.py) repeats the V23 virtual design on the same four pure fits. The original weakest-direction winner survives fractional derivative steps of 5%, 2%, 1% and 0.5%. The preferred pair changes when the objective becomes expected squared parameter error under hypothetical measurement noise.

For each pair, stack the four normalized forces, whiten rows by assumed independent force standard deviations and use the local least-squares inverse G. Compute the nonlinear difference d in whitened force at a common command offset applied to both tests. Score the square root of ‖Gd‖² + ‖G‖²_F. This is joint RMS error in fractional lateral stiffness and peak, conditional on the same law generating and fitting the forces. Minimize the worst result over both loads, repeats, four laws and included offsets. Exclude pairs with a smallest singular value at most 10⁻¹⁰ times the largest in any model (15 of 276).

| Assumed noise Fx / Fy as % load | Common offsets | Best angle and braking slip | Joint RMS | V23 pair |
| --- | --- | --- | ---: | ---: |
| 0.5 / 0.5 | None | 2° at 1%, 4° at 5% | 1.57% | 1.57% |
| 0.5 / 0.5 | Angle only | 4° at 1%, 4° at 8% | 4.03% | 6.26% |
| 0.5 / 0.5 | Both | 3° at 1%, 4° at 7% | 6.17% | 7.55% |
| 0.5 / 1.0 | Both | 3° at 1%, 4° at 5% | 9.96% | 11.21% |

Table uses 1% derivative steps. Offset hypotheses are 0 and ±0.1° in angle, 0 and ±0.001 in signed slip. Each row kept its winner across all four steps. These are sensitivity probes with assumed noise, independent force axes and common offsets. Next check held-out nonlinear recovery when the generating and fitted laws disagree. Independent intermediate-angle measurements remain necessary.

Source [Philipp Bühler, KIT, 2025](https://doi.org/10.35097/p0rr2jc5wmf0drf8), [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived results remain local.

## Brush V25 nonlinear recovery

[V25](../brush_recovery25.py) tests the V23 pair and the two V24 combined-offset winners with a nonlinear grid search. Keep the four KIT pure fits fixed. Generate fractional lateral stiffness and peak changes of ±5% and ±3% in all four combinations. Fit over ±20% in 2% steps, so the truths lie between grid points. Use all nine common command offsets and 16 paired Gaussian noise draws per condition. The assumed force standard deviations are 0.5% of load for Fx and either 0.5% or 1% for Fy. Apply offsets only to the generating commands, fit at nominal input and compare all 16 ordered pairs of direction laws.

Score each fitted model on three separate noiseless commands at 2° and 4% braking, 3° and 5%, and 4° and 2%. These test the response surface of the generating law. All rows below use different generating and fitting laws, seed 2501, 27,648 trials each. Joint parameter RMS combines both fractional errors. Held vector RMS uses force divided by load.

| Test pair | Parameter RMS, equal noise | Held RMS, equal | Parameter RMS, higher Fy noise | Held RMS, higher Fy noise |
| --- | ---: | ---: | ---: | ---: |
| V23 · 2° / 1%, 4° / 6% | 5.21% | 2.05% | 6.76% | 2.09% |
| V24 · 3° / 1%, 4° / 7% | 4.04% | 1.87% | 6.21% | 1.91% |
| V24 · 3° / 1%, 4° / 5% | 5.08% | 1.77% | 7.00% | 1.80% |

Both seeds (2501, 2502) favored 7% for recovering parameters and 5% for predicting held forces under mismatch. For the 7% pair and equal noise, matching laws reduced held RMS to 0.87% from 1.87% with mismatched laws. The higher-noise 5% pair hit a parameter bound in 1.05% of mismatched trials on seed 2501. Keep these fits in the score. Next test whether a third command can distinguish the direction law while preserving parameter recovery. Synthetic predictions cannot validate real intermediate-angle response.

Pure fits use [Philipp Bühler, KIT, 2025](https://doi.org/10.35097/p0rr2jc5wmf0drf8), [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Keep derived files local.

## Brush V26 third command selection

[V26](../brush_identify26.py) keeps the 3° at 1% and 4° at 7% braking pair from V25. Exclude V25's three held commands from all selection and fitting. Consider each of the other 19 commands at 2–4° and 1–8% braking. For each generated observation, minimize squared noise-normalized residual over all 441 parameter pairs separately for each of four laws. Count the correct law only if uniquely best within a 10⁻⁸ loss tolerance. Ties use the first minimum for force and parameter reporting. Pick the third command maximizing the lower of the two training noise-profile accuracies, breaking ties by lower mean parameter error. Freeze that choice before reporting performance on the other load.

| Seed 2601 · train → test | Third command | Correct law, pair → triple | Held vector RMS / load | Joint parameter RMS |
| --- | --- | --- | --- | --- |
| 4 → 6 kN, equal noise | 4° at 4% | 33.33 → 52.34% | 2.02 → 1.40% | 3.80 → 3.91% |
| 4 → 6 kN, higher Fy noise | 4° at 4% | 32.90 → 51.52% | 2.25 → 1.45% | 5.81 → 5.65% |
| 6 → 4 kN, equal noise | 3° at 4% | 31.34 → 41.54% | 1.65 → 1.39% | 3.89 → 4.18% |
| 6 → 4 kN, higher Fy noise | 3° at 4% | 30.95 → 41.41% | 1.83 → 1.53% | 5.71 → 6.06% |

Each row has 2,304 paired trials across two pure fits, four generating laws, four off-grid truths, nine offsets and eight noise repeats. Seed 2602 selected 3° at 4% and 4° at 3% respectively. Held error improved in all eight comparisons across both seeds. The command choice and parameter recovery were less consistent. This transfers the design only. Each synthetic fit still uses the target load's own pure axes. Neither randomization nor cross-load selection supplies measured validation.

Pure fits use [Philipp Bühler, KIT, 2025](https://doi.org/10.35097/p0rr2jc5wmf0drf8), [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Derived tables stay local.

## Brush V27 frozen trajectory replay

[Run V27](GUIDE.md#check-brush-v27-and-thermal-t15) · [Fit and replay](../brush_trajectory27.py) · [Wheel ledger](SIMULATION_REVIEW.md#c1-single-wheel-work)

Can four competing steady models anticipate a trajectory when all four miss part of the physics? Use two pure-axis fits at each of 4 and 6 kN from [Philipp Bühler, KIT, 2025](https://doi.org/10.35097/p0rr2jc5wmf0drf8), [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Keep the archive and derived reports local. Only the underlying pure curves come from the bench. All maneuver targets are synthetic.

Freeze V26's two base commands and one of its proposed third commands (1% at 3°, 7% at 4°, 4% at 3°, all braking). Generate static readings using the V19 dissipation direction with a +5% lateral stiffness and −3% lateral peak perturbation. Add independent noise of 0.5% of load per component. Fit the 441-point grid independently for each of the four V22 laws and save the per-law indices and the minimum-loss winner before replay. The arithmetic mean uses equal force weights. No test trajectory selects a law or weight.

Each two-second path runs from 38 to 26 m/s. Braking varies slip with a smooth pulse while angle rises. Turn-in relaxes braking while angle rises and falls. The generator follows its equilibrium force through an illustrative 40 ms lag with linear forcing between ticks. Candidates remain static. This deliberately confounds direction and memory. The generator shares the pure curves and underlying brush structure, so this tests a specific mismatch only.

| Seed 2701, two fits × 32 trials per row | Speed law | Training winner | Equal mean | Mean absolute work error, speed / winner / mean |
| --- | ---: | ---: | ---: | ---: |
| 4 kN braking | 7.10% | 6.58% | 6.86% | 86 / 32 / 40 J |
| 4 kN turn-in | 7.62% | 6.66% | 7.09% | 99 / 72 / 49 J |
| 6 kN braking | 10.29% | 9.60% | 10.00% | 145 / 74 / 33 J |
| 6 kN turn-in | 10.75% | 9.77% | 10.28% | 232 / 176 / 58 J |

Force columns average the per-trial vector RMS divided by load. Seed 2702 repeated the same force ranking and the same split in work winners. The ensemble gave the smallest integrated work error in three of four rows, even though the calibration winner always had lower force RMS. Opposite signed errors can cancel over a whole maneuver. Fewer than 0.2% of samples in each pooled row had both target components inside the four-law ranges. Do not use model spread as a confidence interval. V28 should vary lag and direction separately, then score onset and release as well as total work.
