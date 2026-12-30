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
