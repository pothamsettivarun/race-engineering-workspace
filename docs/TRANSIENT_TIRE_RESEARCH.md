# Transient tire tests and Brush V5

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

## Acquisition and acceptance plan

1. **Match the tire first.** Record construction, size, rim, surface, direction, pressure, temperature, camber, conditioning and wear. Repeat steady sweeps on that specimen. Check sign, units, zero offsets and force scale against settled portions before fitting timing.
2. **Measure timing independently.** Synchronize wheel-center ground velocity, wheel speed and effective rolling radius, wheel-plane slip angle, load and hub forces. Resolve wheel coordinates, transducer inertia and filter delay. For a proposed 0.4 m response at 20 m/s the time constant is 20 ms. A 60 Hz trace gives only 1.2 samples per constant. Target at least ten, 500 Hz in this example, and verify bandwidth separately. A 5 ms timing error here corresponds to 0.1 m.
3. **Identify, then freeze.** Start relaxed. Capture isolated longitudinal steps and isolated lateral steps with neutral lead-in, both signs and release, repeated by load, pressure and speed. Split by physical run before tuning. Hold back whole loads, days and specimens. Compare constant lengths against a load law only after each cell is repeatable.
4. **Challenge the assumptions.** Test pure load oscillation at constant slip, frequency sweeps, braking into a turn and combined reversal on fresh runs. Compare signed force bias, per-axis and vector RMSE, rise and release distance, phase, hysteresis and overshoot against instantaneous and constant-length baselines. Check time shifts and uncertainty across runs. Reject improvements smaller than repeat scatter or dependent on one clock offset.
5. **Keep validation separate.** A road-tire bench can establish a method. Independently test vehicle motion, wheel speeds and timing against held-out iRacing sessions across setups. Without wheel-force truth, report those observable errors and keep absolute grip, Tire Use and Perfect Lap uncalibrated.
