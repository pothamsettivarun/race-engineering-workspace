# Physical tire temperature model · design 1

**Purpose.** Predict the temperature history of a single rolling wheel, carry it through a pit stop and compare the predictions with independent observations. The current [offline prototype](../tire_heat.py) tests the heat balance only. No parameter set has been identified for an iRacing car.

## Why these states

The University of Naples [TRT work](https://www.iris.unina.it/handle/11588/562754) separates sliding losses and cyclic deformation. Its [experimental development](https://www.fedoa.unina.it/3630/) also highlights the need for independently measured thermal properties. We start with circumferential averages. This sacrifices local flash temperatures, flat spots and patch entry/exit gradients to make conservation and parameter sensitivity easier to test.

One wheel has three surface temperatures and three underlying tread temperatures in sensor left, middle and right order. Each surface conducts to its tread. Adjacent tread bands exchange heat. All three conduct to the same carcass. The carcass exchanges heat with the sealed cavity gas and rim, which also exchange heat with each other. The hub is a signed boundary power into the rim. The model has no direct gas-to-ambient path. Keep wheel orientation explicit when mapping to inside and outside edges.

## Heat accounting

Use SI units and kelvin internally. For each node i, integrate

```text
C_i dT_i/dt = P_i + sum_j G_ij (T_j - T_i)
            + H_road,i (T_road - T_i) + H_air,i (T_air - T_i)
```

Capacities are J/K. Each symmetric conductance is W/K. Use backward Euler with conductances held over a step and solve the nine equations together. Each internal flux cancels in the total energy. The diagnostic compares total stored energy change with the signed power contributions integrated at the same time level. Repeat with half the step to assess discretization error separately.

| Input | Prototype contract | Later identification |
| --- | --- | --- |
| Sliding | Nonnegative dissipated W per surface band, specified tire share from 0 to 1. Remaining energy goes to the road. | Integrate opposing traction times local sliding velocity over sliding patch elements. Separate reversible bristle storage. |
| Flex | Nonnegative loss in W deposited in the carcass. | Measure low-slip rolling loss versus load, speed, pressure and temperature. Separate rolling losses from the modeled contact dissipation. |
| Road | Effective conductance per surface band, averaged over contact duty. | Fit from controlled heating and cooling, varying contact area and time. |
| Air and hub | Node-specific air conductance and signed hub power. | Use coast-down and stationary cooling with independent rim or brake temperatures. |
| Gas | Sealed fixed volume, pressure ratio equals ratio of absolute gas temperatures. | Verify absolute versus gauge pressure and ambient reference. Include volume and gas work before modeling deflection or inflation changes. |

The V13 brush reports net forces. Instantaneous vehicle force times commanded slip velocity can include elastic storage. Do not treat that product as measured frictional heat. Do not infer three band powers from a single resultant without a tested pressure distribution.

## Observation and validation plan

1. Initialize each wheel independently. Record a prior range for hidden temperatures. Require continuous timestamps, known sensor units, track temperature and air temperature. Store sensor latency, sampling, bias and missing intervals separately. Never fill an internal state with the most recent surface observation.
2. Identify cooling time constants first. A cooling trace alone generally constrains ratios of conductance to capacity. Anchor the scale with measured mass and specific heat or a known energy input. Then measure rolling heat and isolated slip heating separately.
3. Check transitions through cool-down laps and stops. For retained tires continue the state through stationary cooling. For a refit, initialize from that tire's own history and elapsed storage conditions. Unknown identity or missing storage conditions widen the prior or end the prediction.
4. Compare predicted band means, edge differences, rise and recovery, peak timing and pressure change against untouched sessions at multiple setups. Check signed bias, RMSE, interval coverage and sensitivity to initial state. Report energy closure and step refinement separately. Keep training and evaluation tire IDs and session IDs explicit.
5. Only after blind thermal tests and independent temperature sweeps should temperature influence brush peak force, stiffness and relaxation. Measure those dependencies independently before enabling feedback. Wear, pressure-volume work, water cooling and grip feedback remain open.

## Verification

Run `python -B -m unittest discover -s tests -p test_tire_heat.py`. Synthetic tests check uniform equilibrium, isolated energy conservation, temperature bounds, slip energy partition, signed environmental exchange, pressure direction, invalid inputs and convergence toward an analytic one-node solution. The test constants are numerical fixtures only.

## T2 cooling identification

The offline [cooling study](../tire_cooling.py) estimates three positive dimensionless multipliers for internal, air and road conductance. Heat capacities, starting temperatures at all nine nodes and relative conductances are independent inputs. No slip, deformation or hub heating is permitted. Constant boundary temperatures and conductances are required over each capture. The [NASCAR thermal management study](https://www.tandfonline.com/doi/full/10.1080/00423114.2024.2342534) provides a useful comparison for thermal paths. T2 omits radiation and changing airflow. Its fitted multipliers are effective values within the supplied conditions.

For capacity matrix C and conductance matrix G including boundary losses, diagonalize the symmetric matrix C^(-1/2) G C^(-1/2). The reciprocal positive eigenvalues give nine time constants in seconds. These modes span the network and can combine several nodes. Solve around the equilibrium set by air and road boundaries. The exact solution at irregular sample times avoids integration-step bias when fitting. A test compares it against refined T1 integration.

Fit the three skin bands by damped steps in log scale with equal weight per training trace. Reject rank-deficient sensitivity, unresolved bounds, duplicated traces, shared training and evaluation groups and disconnected nodes. Report the sensitivity condition and held-out error against the unscaled network. A measured input should identify the test group and any reused tire. A label alone cannot prove independence.

### Synthetic experiment

One free cooling trace and one contact trace, each with 65 samples and independent 0.15 K surface noise, recovered internal, air and road multipliers of 1.2006, 0.8509 and 1.3916. The generator used 1.20, 0.85 and 1.40. The held-out trace changed the starting temperatures and boundary conductances. Skin RMSE was 0.135, 0.164 and 0.163 K versus 1.667, 1.702 and 1.668 K before fitting. The nine time constants ranged from 2.56 to 841.52 seconds for this fixture only.

The generator shares the network equations with the fit. This tests parameter recovery. It does not identify iRacing properties. Live laps are powered, and their hidden initial temperatures and heat capacities are unknown. Next, estimate sensitivity to hidden initial states and validate against separate controlled cool-down measurements before fitting on-track heating.

## T3 hidden initial temperatures

The [SAE thermal observer study](https://tech.jsae.or.jp/paperinfo/en/content/sae2025-01.647/) describes correcting predictions using TPMS information and comparing surface predictions with infrared measurements. T3 asks a narrower question. How much can three skin bands alone tell us about the six hidden starting temperatures during unpowered cooling?

Use T2 calibration captures with known starts to freeze three scales. For a separate capture, specify initial skin temperatures and independent Gaussian priors on the three tread nodes, carcass, gas and rim. At fixed boundaries the skin response is affine in those six unknowns. A unit change in each start gives an exact sensitivity column. Scale columns by the prior standard deviations and divide rows by the independent sensor noise. For each singular value s the standardized posterior variance along that direction is 1 / (1 + s²). Propagate the full covariance to the forecast and add sensor variance. These are conditional uncertainties. They omit uncertainty in fitted scales, starting skin, capacities, boundaries and model structure.

### Synthetic cooling forecast

The T2 demo holdout starts with hidden temperatures of 344, 346, 341, 329, 323 and 316 K. T3 receives only 330 ± 15 K priors and three known skin starts. All windows forecast the same 13 samples from 360 s onward. No forecast samples update the state. The generator and observer share the same network.

| Observation cutoff | Skin forecast RMSE by band (K) | Carcass start SD (K) | Gas start SD (K) | Rim start SD (K) |
| --- | --- | ---: | ---: | ---: |
| Prior | 1.022 / 1.052 / 1.126 | 15 | 15 | 15 |
| 5 s | 1.702 / 1.727 / 1.798 | 10.16 | 15.00 | 15.00 |
| 30 s | 0.914 / 0.943 / 1.016 | 1.03 | 15.00 | 13.20 |
| 120 s | 0.122 / 0.150 / 0.178 | 0.43 | 15.00 | 1.62 |
| 300 s | 0.120 / 0.157 / 0.204 | 0.27 | 15.00 | 0.48 |

The five-second estimate degraded this forecast. More samples reduce conditional variance but cannot guarantee smaller errors on a particular run. The initial gas SD remains 14.998 K after 300 s. A good surface forecast does not establish gas recovery. Future work should compare independent cavity observations and perturb capacities and initial skin before interpreting these uncertainties on real tires.

## T4 pressure and thermal capacity

[Hyttinen et al. (2024)](https://doi.org/10.4271/2024-01-5002) compared pressure with tire temperatures in wind-tunnel and road measurements. T4 uses a sealed cavity and constant test volume during each unpowered trace. It requires an independent gas temperature and absolute pressure reference at known relative volume. Gas pressure in kPa equals reference absolute pressure times gas kelvin divided by reference kelvin and the test-to-reference volume ratio. Gauge readings require local atmospheric pressure before conversion. No tread measurement substitutes for gas temperature.

After the T3 skin update, condition all six correlated hidden starts and one common, zero-mean pressure sensor bias on independent prefix pressure observations. Solve the standardized system by QR with a unit prior. Forecast the measured channel including bias and propagate conditional covariance plus measurement noise. Report the forecast against a skin-only estimate assuming zero bias. Keep the later skin and pressure samples outside the updates. Perturb one solid capacity group at a time by ±15% and the fixed volume ratio by ±1%, holding the T2 conductance fit fixed. Neither sweep represents a probability distribution.

### Synthetic observation timing

The demo uses 270 kPa absolute at 300 K, equal volumes, 0.4 kPa pressure noise, a shared 0.6 kPa offset with a 1 kPa prior SD and a true starting gas temperature of 323 K. Observe through 300 s, then score from 360 s. All three timing cases use the same skin history.

| First pressure sample | Estimated gas start | Conditional SD | Pressure forecast RMSE |
| --- | ---: | ---: | ---: |
| 0.50 s | 323.28 K | 0.27 K | 0.495 kPa |
| 5.00 s | 320.46 K | 2.34 K | 0.472 kPa |
| 34.10 s | 329.97 K | 15.00 K | 0.485 kPa |

Similar pressure forecasts can conceal loss of initial-state information. In the nominal case, skin alone left 15.00 K gas uncertainty. Reducing the assumed skin capacity by 15% moved the pressure-assisted estimate to 324.72 K with a reported SD of just 0.27 K. A 1% volume increase shifted the inferred sensor offset from 0.36 to 3.19 kPa. These examples expose sensitivity to model errors outside the covariance calculation. Next, separate fill, bias and volume errors with independent reference measurements and propagate capacity uncertainty. No live tire pressure source or iRacing gas state is certified here.

## T5 physical parameter uncertainty

T5 takes a finite set of joint scenarios for skin, tread, carcass and rim heat capacities, cavity volume ratio, reference absolute pressure and reference gas temperature. All seven multipliers travel together within each scenario. Supply externally justified weights. The synthetic demo uses 30% nominal and 5% for each of 14 individual low or high perturbations (±15% capacity, ±1% volume, ±0.2% reference pressure or temperature). This is an illustrative sensitivity distribution. It omits simultaneous changes unless explicitly supplied.

Under shared uncertainty, rerun T2 calibration with each set of capacities and apply it to the independent capture. Under evaluation-only uncertainty, retain nominal training capacities. The T4 pressure update uses just the observation prefix. A failed calibration stops aggregation. No scenario is removed or weighted using forecast errors.

For each initial temperature, sensor bias and forecast sensor reading, return the weighted mean and three marginal standard deviations. Combine the weighted average conditional variance with the weighted variance of conditional means, then take the square root. This is fixed-weight propagation. It does not estimate posterior model probabilities or guarantee coverage. The [JCGM guidance on distribution propagation](https://www.bipm.org/en/doi/10.59161/jcgm101-2008) provides background. T5 enumerates the supplied scenarios exactly.

| Synthetic gas start, 300 s prefix | Mean | Within scenarios | Between scenarios | Total SD |
| --- | ---: | ---: | ---: | ---: |
| Shared capacities | 323.252 K | 0.271 K | 0.186 K | 0.329 K |
| Evaluation only | 323.289 K | 0.270 K | 0.610 K | 0.667 K |

With shared capacities, the pressure bias SD rises from 0.141 kPa within scenarios to 0.955 kPa overall. Calibration can absorb some capacity changes. Reference errors can look like sensor offsets. Neither effect is resolved by increasing the sample count alone. The scenarios still assume known initial skin, fixed boundaries, constant gas mass and volume, and unpowered cooling. Independent fill measurements and physical cooling experiments remain necessary.

## T6 dependency stress and calibration

Use the T5 shared-capacity network with 16 joint scenarios. Vary skin and tread capacities by ±15% and the volume ratio and reference absolute pressure by ±1%. Each binary input has equal marginal probabilities. The two pairs are independent of one another. Within each pair the signs have correlation ρ, with joint probability (1 + ρ st) / 4 for signs s and t. Compare weights for ρ = 0 and +0.8 on identical observations. This is a deliberate synthetic stress test. The correlations are hypothetical.

For each capture regenerate two T2 training traces, independent evaluation noise and one instrument bias. Observe through 300 s and forecast from 360 s. Use separate [split conformal calibration](https://aefresearch.site.hw.ac.uk/wp-content/uploads/sites/63/2024/12/AEF_WP_2024-13_Conformal_prediction.pdf) scores for initial gas, bias and the pressure trace. Divide absolute residuals by the corresponding T5 total SD. Take the maximum over the 13 future pressure samples so one trace contributes one score. Freeze the ascending rank ceil(0.90 × (96 + 1)) = 88 per target and weighting scheme. Multiply future SDs by these frozen scores. The three targets do not have simultaneous coverage guarantees. Marginal coverage relies on exchangeability of calibration and future captures and does not guarantee 90% in a finite batch.

At seed 18006 all 96 calibration and 256 evaluation captures completed. A near-stationary T2 fit on calibration capture 35 exposed a numerical stall. Small log steps can now advance through a loss change within 1e-11 K if the next step contracts. The original 1e-7 convergence threshold, bounds and rank checks still apply. No capture was removed.

| Assumed dependence | Target | Matched ρ +0.8 | Shifted ρ −0.8 | Matched mean half-width |
| --- | --- | ---: | ---: | ---: |
| Independent | Initial gas | 120 / 128 | 100 / 128 | 1.018 K |
| Dependent | Initial gas | 121 / 128 | 78 / 128 | 0.850 K |
| Independent | Bias | 122 / 128 | 41 / 128 | 5.442 kPa |
| Dependent | Bias | 122 / 128 | 78 / 128 | 5.686 kPa |
| Independent | Entire pressure trace | 113 / 128 | 78 / 128 | 1.885 kPa |
| Dependent | Entire pressure trace | 108 / 128 | 47 / 128 | 1.762 kPa |

Changing only the dependence structure broke transfer. Even the matched dependent pressure band covered just 84.4% in this batch. Keep the interval study offline. Independent physical evidence is needed for the input distribution.

### Five calibration splits

Seeds 18006 through 18010 each used a separate calibration set of 96 captures and two evaluation sets of 128. All 1,760 synthetic captures completed. Each row pools the five evaluation sets per condition, with the thresholds fitted separately for each seed. Both weighting schemes used the same captures.

| Assumed dependence | Target | Matched | Shifted |
| --- | --- | ---: | ---: |
| Independent | Initial gas | 576 / 640 | 466 / 640 |
| Dependent | Initial gas | 557 / 640 | 338 / 640 |
| Independent | Bias | 592 / 640 | 109 / 640 |
| Dependent | Bias | 592 / 640 | 156 / 640 |
| Independent | Entire pressure trace | 588 / 640 | 482 / 640 |
| Dependent | Entire pressure trace | 565 / 640 | 340 / 640 |

Under dependent weighting, matched pressure coverage ranged from 104 to 123 out of 128 across splits. Shifted coverage ranged from 47 to 78. All five splits lost coverage on all three targets under each weighting scheme. The dependent pressure bands had mean half-widths of 1.85 kPa on matched captures and 1.92 kPa after the shift. The independent bands were wider at 2.06 and 2.24 kPa, respectively. Independent weighting retained more pressure traces after the shift, but gave the worst shifted bias coverage. Check a range of correlation strengths and interval widths before choosing a method. These tests say nothing about the prevalence of those dependencies in real tires.

## T7 independent shifts and robust bands

T6 changed two correlations together. T7 varies the skin–tread capacity correlation and the volume–reference pressure correlation separately, retaining the T6 amplitudes, equal marginal probabilities, independence between pairs, instrument model and frozen inference weights. Each axis ranges from −0.8 to +0.8. Repeating one correlation for both axes reproduces the T6 generator.

For each seed, draw 192 calibration captures at each of the four corners of that rectangle. For each target and weighting scheme, take the [split conformal rank](https://climb.berkeley.edu/wp-content/uploads/2022/11/RyanTibs-NoPause.pdf#page=8) ceil(0.90 × 193) = 174 within each corner. The matched baseline uses the (+0.8, +0.8) multiplier. The robust band uses the largest of the four. Freeze both before scoring 128 independent captures at each of nine combinations of −0.8, 0 and +0.8. Score all 13 future pressure readings together.

**Why the corners matter.** The probability of each discrete scenario is linear in either correlation when the other is fixed. Every interior population is therefore a mixture of the four corner populations. The robust interval contains every corresponding corner interval for every input. Under exchangeability within each corner, its marginal coverage over calibration and new captures transfers to each fixed mixture in this family. This reasoning assumes unchanged conditional measurements and noise. It gives no joint guarantee across targets, no guarantee conditional on a particular calibration set and no guarantee for an actual tire.

### Five-split results

Seeds 19007 through 19011 completed all 9,600 synthetic captures. Each weighting used the same 3,840 calibration and 5,760 evaluation captures. Each grid location has 640 evaluation captures across the five splits. The worst group below is the lowest of those nine pooled rates. Half-width is the average distance from center to one bound.

| Weighting | Target | Matched coverage | Robust coverage | Worst group, matched → robust | Mean half-width, matched → robust |
| --- | --- | ---: | ---: | ---: | ---: |
| Dependent | Initial gas | 73.25% | 96.30% | 55.47 → 91.88% | 0.77 → 1.27 K |
| Dependent | Sensor bias | 53.21% | 95.92% | 13.44 → 90.47% | 2.51 → 6.08 kPa |
| Dependent | Whole pressure trace | 71.20% | 94.60% | 54.69 → 90.63% | 1.90 → 2.38 kPa |
| Independent | Initial gas | 83.37% | 94.88% | 74.53 → 91.56% | 0.96 → 1.22 K |
| Independent | Sensor bias | 53.51% | 96.28% | 12.34 → 90.63% | 2.54 → 6.13 kPa |
| Independent | Whole pressure trace | 77.15% | 94.06% | 67.66 → 90.00% | 2.02 → 2.54 kPa |

With dependent weights and matched calibration, the (+0.8, +0.8) group covered 579 pressure traces. Changing only capacity correlation to −0.8 cut that to 350. Changing only pressure correlation cut it to 548. For sensor bias the respective counts were 573, 565 and 121. These synthetic effects point to different measurement priorities for forecasting and sensor calibration.

The robust dependent band covered 5,449 traces versus 4,101 for the matched calibration. Its mean half-width increased by 0.48 kPa. The bias interval more than doubled in width. These gains use four calibration batches instead of one, and individual splits can fall below 90%. Next introduce model mismatch and check independent physical records before assigning real confidence.

### Equal calibration budget check

A retrospective check reused the exact same 768 calibration captures per seed for both methods. Pooling all four groups for a single rank (693 of 768) gave the dependent pressure forecast 89.18% coverage overall, 82.03% in its weakest group and a 2.20 kPa average half-width. Using the largest corner multiplier gave 94.60%, 90.63% and 2.38 kPa, respectively. The tradeoff persisted with equal data.

Repeating with the first 48 captures at each corner, 192 in total per seed, gave 89.86% pooled versus 96.44% robust coverage at 2.22 versus 2.50 kPa. These are comparisons on the same evaluation draws. They add no independent validation.

To reproduce the pooled comparator for a T7 JSON report loaded as `d`, use the same function for all nine evaluation groups and repeat for each seed. Sum `covered` over seeds for each location before finding the lowest rate.

```python
from thermal_dependencies import calibrate, evaluate

per_corner = 192  # or 48 for the smaller budget
pooled = calibrate([row for group in d["calibration"] for row in group["trials"][:per_corner]])
results = [evaluate(g["trials"], pooled)["dependent"]["pressure_trace_kpa"]
           for g in d["evaluation"]]
```

## T8 structural mismatch

T7 varied correlations within the same physical equations used by the estimator. T8 tests what happens when those equations omit a heat source or the cooling conditions change. The [Chalmers motorsport study](https://publications.lib.chalmers.se/records/fulltext/253961/253961.pdf#page=46) motivates a thermal path from hot brakes through the wheel to the cavity. [TRT EVO](https://journals.sagepub.com/doi/10.1177/0954407018808992) provides context on heat exchange and external thermal effects. The following constants are illustrative stress inputs chosen for Stint. No sensor or tire calibration is inferred from those publications.

### Five paired cases

| Generator | Reservoir at start | Air conductance after 300 s |
| --- | --- | ---: |
| Control | None | Unchanged |
| Warm | Rim +40 K | Unchanged |
| Hot | Rim +100 K | Unchanged |
| Air | None | 75% of initial |
| Combined | Rim +100 K | 75% of initial |

The optional tenth node represents a passive brake-side mass with 3,000 J/K heat capacity. It exchanges heat with the rim at 3 W/K and ambient air at 6 W/K. The rim receives the same power the reservoir loses through that link. No brake power enters after initialization. The cooling change acts on all air conductances, including that extra mass where present. The exact linear solver carries every node through the 300 s boundary even when no sample lands there. There is no modeled relationship between car speed and the size of this change.

Within each group the five cases use identical scenario draws, cooling training data, starting tire state, pressure bias and measurement noise. Only the synthetic evaluation generator changes. The estimator remains the original nine-node network. It sees observations through 300 s, and scores the 13 recorded pressure samples from 387.67 to 1,800 s. There is no sample exactly at the 360 s forecast threshold. A forecast passes only when every sample is inside its band. The pressure error sign is prediction minus observation.

Each run checks the saved T7 calibration against its four batches and takes the frozen robust multipliers. The T8 draws use new random streams. Seeds 20008–20012 correspond in order to T7 seeds 19007–19011. Each split has 32 paired groups at each of nine correlation combinations. This gives 1,440 groups and 7,200 case evaluations. Each split keeps its own thresholds when pooling.

### Results with T7 calibration held fixed

Pressure coverage counts complete traces out of 1,440 per case, using the same captures for both weighting schemes. The last three columns use dependent weights. RMSE pools the signed residuals before taking the root of the mean square. Losses are control passes that became misses. Gains are the reverse.

| Case | Dependent | Independent | Pressure RMSE | Mean half-width | Lost / gained |
| --- | ---: | ---: | ---: | ---: | ---: |
| Control | 1,372 (95.28%) | 1,362 (94.58%) | 1.022 kPa | 2.366 kPa | 0 / 0 |
| Warm | 1,081 (75.07%) | 1,080 (75.00%) | 1.041 kPa | 2.343 kPa | 305 / 14 |
| Hot | 537 (37.29%) | 678 (47.08%) | 2.162 kPa | 2.311 kPa | 848 / 13 |
| Air | 715 (49.65%) | 705 (48.96%) | 1.384 kPa | 2.366 kPa | 669 / 12 |
| Combined | 3 (0.21%) | 22 (1.53%) | 3.432 kPa | 2.311 kPa | 1,369 / 0 |

The combined case had 0, 1, 0, 1 and 1 covered traces in the five dependent splits. Its worst mean underprediction reached 3.775 kPa at 835.35 s. The hot case alone peaked in mean underprediction at 500.73 s, while the air-only case peaked at 1,226.23 s. Warm reservoir coverage dropped by 20 percentage points with little change in RMSE. Whole-trace failures can be easy to miss when reading only an average error.

The future cooling change left the initial gas and pressure bias scores unchanged within numerical tolerance for each paired capture. Under dependent weights, the hot reservoir reduced initial gas coverage from 1,385 to 1,144 and bias coverage from 1,377 to 1,262. The estimator partly absorbed unmodeled heat into its starting conditions. Its intervals did not widen to reflect the missing dynamics.

**Interpretation.** These are deliberate synthetic stress levels. They do not establish real brake heat transfer coefficients or predict iRacing coverage. This experiment changes the evaluation equations and breaks T7's within-family assumption. The result does not measure how often either failure occurs on track.

Next, compare the nominal model with a finite reservoir estimated from pre-cutoff observations. Test whether independent rim or brake temperatures can separate stored heat from gas initialization and pressure bias. A future change in airflow cannot be inferred from two identical observation histories alone. Test observed boundary inputs and explicit cooling scenarios separately.

## T9 brake heat observability

[Run T9](GUIDE.md#compare-thermal-t9-sensors). Can three skin temperatures and pressure identify initial brake-side heat? Add T8's passive reservoir with a 360 ± 60 K prior. Fit the nine-state control or ten-state extension with a separate pressure offset. The linear network gives an affine map from initial states to readings. Whiten by the sensor deviations and solve the Gaussian update by singular value decomposition. Only readings through 300 s enter the estimate. Forecast pressure readings from 360 s onward.

The [NASCAR thermal study](https://www.tandfonline.com/doi/full/10.1080/00423114.2024.2342534) distinguishes tire, wheel and brake measurements and models disc surfaces separately. Here rim and brake probes observe idealized lumped nodes directly. A real disc surface reading would need its own observation model. The assumed sensor deviations (0.15 K per skin, 0.4 kPa pressure, 0.5 K rim, 2 K brake) are illustrative.

One fixed T2 fit, one initial tire condition, seed 21009 and 256 paired noise and pressure-bias draws per property combination. The varied population gives equal weight to all 16 combinations of skin and tread capacity (±15%) and reference pressure and volume ratio (±1%). Inference always assumes nominal properties. T8 used a different estimator. Compare columns within T9.

| Pressure forecast RMSE (kPa) | Nine states | Ten states | Add rim | Add brake | Add both |
| --- | ---: | ---: | ---: | ---: | ---: |
| No reservoir | 0.413 | 0.691 | 0.693 | — | — |
| Hot (+100 K) | 2.153 | 0.473 | 0.422 | 0.414 | 0.410 |
| Hot, half coupling | 1.379 | 0.639 | 0.622 | 0.943 | 0.829 |
| Hot, varied properties | 2.506 | 2.198 | 1.586 | 1.356 | 1.454 |
| Hot, varied properties and reduced airflow | 3.739 | 2.624 | 2.249 | 2.063 | 2.153 |

For hot nominal tests, the hidden brake temperature had 7.92 K initial RMSE. Under varied properties that rose to 88.60 K. Adding rim reduced it to 9.73 K and a direct brake probe alone to 0.41 K. With half coupling at nominal properties the brake probe improved the state estimate from 43.03 to 1.25 K but worsened pressure prediction. A better sensor cannot repair an incorrect heat path.

When the future 25% cooling reduction was supplied explicitly, the last row with both probes improved to 1.429 kPa. The supplied schedule is a scenario. The identical preceding histories cannot reveal that future change. These synthetic results give no vehicle-specific accuracy or pressure targets. Next separate coupling uncertainty from capacity and pressure calibration errors on held-out cooling sequences.

## T10 heat path uncertainty

[Run T10](GUIDE.md#compare-thermal-t10-forecasts). T9 showed that observing brake temperature can worsen predictions when the coupling is wrong. T10 compares five assumptions on each identical synthetic hot-brake capture. Fix all properties, vary the brake-to-rim link alone, vary skin and tread capacities, vary pressure per kelvin, or vary all four jointly. The 81-point joint grid takes the product of three multipliers per axis. The central value is one, bounded by ±50% for coupling, ±15% separately for each capacity and ±1% for pressure gain. Gain represents the combined pressure-reference and volume effect. These are design ranges, without measured prior frequencies.

Each model integrates out T9's uncertain initial temperatures and pressure offset. Given whitened residual r and prior-scaled response H, use C = I + HHᵀ. The [Gaussian marginal likelihood](https://files.is.tue.mpg.de/hjhuang/ebook/Rasmussen_Williams_2006/RW5.pdf#page=8) gives relative log weight −(rᵀC⁻¹r + log det C)/2 within each sensor layout. Use equal prior weights within a family, normalize after subtracting the maximum and average forecasts. Compute the quadratic via the regularized residual and the determinant via singular values. Only observations through 300 s enter weights. Score pressure readings from 360 s onward.

With the fixed T2 fit, generate independent noise and bias for 128 captures at each combination of ±25% coupling, ±10% skin and tread capacity and ±0.7% gain. These 16 combinations fall between candidate parameters. All start with the same tire condition and a brake 100 K warmer than the rim. The table reports pressure RMSE in kPa for seed 22010.

| Available probes | Fixed | Link | Capacity | Gain | Joint |
| --- | ---: | ---: | ---: | ---: | ---: |
| Skin and pressure | 1.516 | 1.271 | 1.035 | 1.506 | 0.842 |
| Also rim and brake | 1.052 | 1.140 | 0.673 | 1.015 | 0.653 |

Seed 22011 repeated the joint results at 0.841 and 0.654 kPa. Both seeds use the same physics. Under nominal properties and the first seed, skin and pressure alone slightly favored the fixed forecast (0.464 vs 0.477 kPa). On the half-link control with both extra probes, joint averaging reduced error from 0.822 to 0.407 kPa.

**Identification remains open.** In the first off-grid run, skin and pressure alone gave coupling RMSE of 1.275 W/K for joint averaging versus 0.750 W/K for fixed nominal coupling. Brake temperature error remained 38.68 K. With both probes the corresponding joint errors were 0.719 W/K and 0.53 K. A better pressure prediction can mask a worse physical parameter estimate. Next, combine multiple starting temperatures with shared properties, then forecast a separate cooling run and check grid resolution. No real brake or tire accuracy is inferred.

## T11 multi-run identification

[Run T11](GUIDE.md#compare-thermal-t11-cooling-runs). Can earlier unpowered cooling runs identify the brake-to-rim heat path for a separate run? Reuse the T10 likelihood, T2 calibration and sensor assumptions. Compare 81 candidates with a nested 135-candidate grid adding conductance factors 0.75 and 1.25. The finer grid also changes the discrete prior mass. Test 16 intermediate combinations of link (0.8 or 1.2 times nominal), capacity (0.9 or 1.1 independently) and pressure gain (0.993 or 1.007). Keep the starting tire temperatures constant and vary brake temperature relative to the rim. There are 32 draws per combination per seed.

Each run has independent sensor noise, pressure bias and inferred initial temperatures. The two training protocols reuse paired noise. The target has a separate noise draw and starts 70 K above the rim. Only readings through 300 s enter inference. Score the target pressure from 360 s onward.

- **Target** uses the target history alone.
- **Repeat** combines two earlier +70 K runs with the target.
- **Frozen** weights properties using +10 K and +130 K runs. Target readings update the local state and screen physical feasibility.
- **Varied** adds target evidence to those two varied histories.

Add log evidence across independent runs for each shared property candidate. Suppress a candidate only where its posterior mean contains a nonpositive absolute temperature. Abort if none remain. This heuristic screen leaves the underlying Gaussian update unconstrained. In the shared fine grid with skin and pressure alone, seed 23011 rejected 384, 0, 33, 39 and 35 out of 69,120 candidate evaluations per respective run (low, hot, two repeats, target). The layout with both extra probes rejected none. Every capture retained support.

| Fine grid, seed 23011 | Target | Repeat | Frozen | Varied |
| --- | ---: | ---: | ---: | ---: |
| Shared link, skin and pressure, link RMSE (W/K) | 0.992 | 1.410 | 1.036 | 1.181 |
| Shared link, both extra probes, link RMSE (W/K) | 0.258 | 0.209 | 0.158 | 0.159 |
| Shared link, both extra probes, pressure RMSE (kPa) | 0.568 | 0.578 | 0.583 | 0.577 |
| Changed link, both extra probes, link RMSE (W/K) | 0.253 | 0.768 | 1.342 | 0.985 |
| Changed link, both extra probes, pressure RMSE (kPa) | 0.567 | 0.596 | 0.675 | 0.613 |

The shift switches target conductance between 0.8 and 1.2 times nominal while preserving training histories and noise. A finer grid with both probes lowered shared-link error for varied histories from 0.619 to 0.159 W/K. Seed 23012 reproduced 0.161 W/K on the shared case and 0.990 W/K after the change. Pressure improvement was inconsistent across seeds. With skin and pressure alone, the shared estimate still confounds properties. Next test partial pooling and an explicit change model against independent cooling sequences before reusing a previous fit. These are synthetic stress tests only.

## T12 adaptive conductance

[T12](../thermal_adaptive.py) replays T11 with two explicit hypotheses. The brake-to-rim conductance persists or is drawn again uniformly from the grid. The second hypothesis preserves the joint training distribution of both capacities and pressure gain. It allows a redraw to the same value. Mix these priors with a 10% or 50% chance of redrawing, apply the first 300 s of target evidence once and average forecasts over both branches. Hold back pressure from 360 s onward for scoring. Neither truth labels nor future pressure choose the branch.

Each row below uses 512 synthetic targets, seed 23011, fine grid and the 10% prior. The last column counts cases where posterior redraw mass exceeded half. It is a diagnostic threshold only.

| Sensors and target | Target alone | Always pool varied starts | Adaptive | Above half |
| --- | ---: | ---: | ---: | ---: |
| Skin and pressure, stable | 0.992 | 1.181 | 1.170 | 0/512 |
| Skin and pressure, changed | 0.987 | 1.273 | 1.253 | 0/512 |
| Add rim and brake, stable | 0.258 | 0.159 | 0.183 | 23/512 |
| Add rim and brake, changed | 0.253 | 0.985 | 0.258 | 512/512 |

Errors are conductance RMSE in W/K. With both extra probes, the changed case recovered close to target-only performance. Seed 23012 gave 0.223 W/K and 511/512 above half. Stable-case error rose relative to unconditional pooling. On the coarse grid, only 24.8% of changed cases crossed half even with both probes. A 50% prior on the fine grid raised stable crossings to 13.1%. Initial-state uncertainty and the T11 admissibility screen still apply.

Changed-case pressure RMSE with both probes and the fine grid was 0.575 vs 0.567 kPa for target alone on seed 23011 and 0.583 vs 0.590 on seed 23012. There is no consistent forecast gain. The shift was large, instantaneous and confined to one property. Test smaller changes and confounding sensor or capacity shifts before treating these scores as change probabilities in service.

## T13 gradual changes and sensor drift

[T13](../thermal_drift.py) reuses the T12 fine grid and 10% redraw prior. Across 16 off-grid configurations and 32 noise replicates per seed, the stable case replayed T12 conductance and held pressure error to within 10⁻¹². Preserve the two training captures. Change only the target, scoring conductance at 300 s and pressure from 360 s onward. The last sensor reading before cutoff is about 264 s.

Change conductance by 0.3 W/K toward nominal, either immediately or over 300 s using 20 midpoint steps carrying all ten temperatures. Separately, drift only the rim sensor by ±1.5 K over 300 s in the same direction, or raise tread heat capacity 10%. For both extra probes, also test a drift-aware variant that averages target likelihoods over equally likely −2, 0 and +2 K drift scenarios. Mix pressure forecasts conditional on each scenario's evidence. The true drift magnitude lies between the hypotheses.

| Target, seed 23011 | Adaptive link RMSE (W/K) | With drift hypotheses | Adaptive redraws above half | With drift hypotheses |
| --- | ---: | ---: | ---: | ---: |
| Stable | 0.183 | 0.412 | 23/512 | 109/512 |
| Immediate change | 0.352 | 0.538 | 193/512 | 209/512 |
| Gradual change | 0.409 | 0.552 | 61/512 | 129/512 |
| Rim sensor drift only | 0.547 | 0.318 | 394/512 | 117/512 |
| Tread capacity only | 0.182 | 0.470 | 23/512 | 159/512 |

On seed 23012 the adaptive model crossed half for 413 drifting sensors and only 39 gradual physical changes. With skin and pressure alone the score never crossed half in either seed. Explicit drift hypotheses helped the drifting sensor but increased stable error in both seeds. Under changed capacity even the original adaptive model had pressure RMSE 0.739 kPa vs 0.581 for the target alone on seed 23011. A good link estimate can coexist with a poor forecast. Keep the diagnostic experimental. Next test independent sensor calibration and tighter drift priors across unseen shifts.

## T14 independent rim reference

[T14](../thermal_reference.py) tests a synthetic calibration performed separately from the run. Eight independent endpoint pairs observe the same 300 s rim drift with 0.5 K noise per reading. Their mean difference has 0.25 K standard deviation. Compare direct subtraction with three equally weighted candidate corrections centered on that estimate and spaced to preserve its variance. Only early target observations determine the conditional weights. A stale control swaps the stable and drifting reference conditions. All prior [T13](#t13-gradual-changes-and-sensor-drift) scores replayed exactly for both seeds.

| Seed 23011, 512 cases per row | Adaptive link RMSE | Direct correction | Constrained correction | Stale constrained |
| --- | ---: | ---: | ---: | ---: |
| Stable | 0.183 | 0.194 | 0.204 | 0.417 |
| ±1.5 K rim drift | 0.547 | 0.194 | 0.204 | 0.483 |
| Step | 0.352 | 0.359 | 0.362 | — |
| Ramp | 0.409 | 0.408 | 0.406 | — |
| Capacity | 0.182 | 0.193 | 0.216 | — |

All errors are W/K. In the drift case the constrained correction reduced redraw indications above half from 394 to 44. Stale calibration yielded 322. Seed 23012 gave 29 vs 335. Stable and matched-drift results coincide after correction because the paired synthetic drift cancels exactly, leaving the same reference noise. That ideal transfer assumption is strong. Pressure RMSE in the drift case stayed near 0.58 kPa on seed 23011. Fresh calibration did little for a real thermal ramp or changed capacity. Test partial transfer and independent rechecks before using this technique outside the study.

## T15 calibration expiry

[Run T15](GUIDE.md#check-brush-v27-and-thermal-t15) · [Experiment](../thermal_expiry.py)

Repeat T14 with a second set of eight independent reference pairs. Compare the two estimated changes over the observation period. Each estimate has a 0.25 K noise scale. A difference above twice the combined standard deviation (0.707 K) expires the first check. This is an experimental discrepancy rule. It gives no time-based lifetime. Missing checks cannot authorize transfer. All simulated replacements use a complete new reference. Compare retaining the first, selectively refreshing and always replacing it with the second. All three use T14's three-point uncertainty treatment.

| Drift case, seed 23011, 512 paired trials | First reference expired | Link RMSE retained → selective refresh → latest (W/K) |
| --- | ---: | ---: |
| Both valid | 16 | 0.204 → 0.202 → 0.201 |
| Half the drift transferred | 247 | 0.323 → 0.237 → 0.201 |
| Stale, no transfer | 507 | 0.483 → 0.208 → 0.201 |
| First reference biased by +1 K | 383 | 0.282 → 0.215 → 0.201 |
| Both biased by +1 K | 16 | 0.282 → 0.286 → 0.294 |

Stable controls reverse the old and current rig conditions. Across stable and drift, seeds 23011 and 23012 expired 504–509 fully stale and 247–304 partially transferred checks per 512. The shared offset cancels exactly, giving the same 16 and 26 expirations as valid controls. Pressure does not reliably expose this failure either. With drift on seed 23011, selective refresh reduced link error for partial transfer while pressure RMSE rose from 0.574 to 0.576 kPa. The second noise draw is independent, but the reference method may share a systematic error. T16 needs an independent physical reference or known input and a way to abstain when that evidence is absent.
