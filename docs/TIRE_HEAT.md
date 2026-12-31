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
