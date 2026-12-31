# Stint v0.7 release candidate audit

[Roadmap](ROADMAP.md) · [Experiment guide](GUIDE.md#plan-a-controlled-setup-test) · [Simulator checklist](ROADMAP.md#simulator-acceptance)

**Decision — hold the release.** Keep `0.7.0-dev`. The offline checks support continuing controlled testing. The documented A/A and crossover collection and the seven live checks remain open. No test in the release runner drives the simulator or sends pit commands. The Brush and Thermal studies are separate research tools and do not decide this release.

## Findings resolved during the audit

| Finding | Reproduction and change | Regression check |
| --- | --- | --- |
| A valid exported plan could fail import | A browser writes whole-valued protocol thresholds as integers. With a fractional history cutoff, the previous recovery logic rejected the plan. Restore the known protocol formatting, preserve the fractional time and require the original fingerprint. | [Plan round trip](../tests/test_candidate_plans.py) also changes the time by 0.25 s and checks rejection. |
| A consistent fingerprint could describe an invalid comparison | The offline scorer accepted malformed designs including a boolean minimum and duplicate history. Both entry points now check the design, the two orders, scope and history before scoring. The library additionally checks local identifiers. | [Design checks](../tests/test_candidate_plans.py) cover changed settings, duplicate IDs and invalid protocol fields. |
| Startup coverage depended on a browser installation | The core checks now open both local entry points with an empty data directory and request all linked scripts and stylesheets. | [Startup check](../tests/test_candidate_startup.py) compares returned bytes, MIME types and routes. |

## Evidence

| Check | Observed result |
| --- | --- |
| Core checks | The final local run passed 512 Python tests, 8 Spotter tests, the published Indianapolis calculations and syntax checks for all browser scripts. |
| Clean Windows install | Python 3.11.17 and 3.14.4 with isolated dependencies from `requirements.txt`. Both passed fresh startup, the plan tests and the ten-recording recovery rehearsal. |
| Experiment recovery | Restored after three crossover runs and after scoring. The result ID and drift diagnosis survived. A changed service sheet blocked scoring the old check. See the [rehearsal](../tests/test_experiment_rehearsal.py). |
| Browser | Fifteen generated Edge workflows passed. The experiment workflow also passed on desktop and phone after the plan fixes. |
| Private map checks | All 14 Indianapolis corners passed. Two Watkins Glen Boot recordings passed the 11-corner and Bus Stop checks with a reconciled −0.683333 s lap difference. |
| Recorded playback | All 16 retained IBTs passed integrity checks. Of 287 import-eligible laps, 272 qualified in both views and matched the sampled crossings. Maximum difference from native crossings was 0.03333 s and 0.00164 L. |
| Endurance | Each eight-hour workload processed 576,001 samples and 480 simulated laps at 20 Hz with a 1,200-sample trace. All eight remote readers exited cleanly. The 64-car ingest and snapshot averaged 6.66 ms locally and 10.60 ms with remote streams on this machine. |

Fourteen imported laps lacked positive fuel burn, one additional lap qualified only on import and four qualified only in Live. This repeats the [earlier acceptance counts](ROADMAP.md#offline-acceptance-record). Player-only playback cannot verify the full field, HUD freshness or live pit service.

### What the existing Indianapolis data can establish

The saved A/A and left-front camber plans still passed validation after a browser-style JSON round trip. Both shared the same baseline and protocol. A read-only preflight on all eight original recordings recovered 230 eligible laps. Of those, 39 passed individual run screening across three recordings. None had complete tire documentation. Five recordings lacked a confirmed session ID. Every file contained the required channels. One recording matched the exact baseline and none matched the isolated camber change.

The 39 laps are individual candidates before setup and pair matching. These files already belong to plan history and cannot count as fresh tests. Before committing to a full session, check for a positive SubSessionID, record all four tire installations and verify the entire setup snapshot. If the simulator build differs from the frozen scope, establish new history and regenerate both plans.

### Reproduce the offline checks

Use the [release instructions](ROADMAP.md#repeat-the-software-checks) for dependencies. The full command requires Windows. The two focused commands are useful after changes to installation, plan handling or recovery.

```sh
python -B -m unittest discover -s tests -p "test_candidate*.py"
python -B -m unittest discover -s tests -p test_experiment_rehearsal.py
python -B -X utf8 tests/verify_release.py --browser --endurance
```

Optional local checks use `tests/validate_indy.py`, `tests/validate_watkins.py` and `tests/validate_recorded_live.py --retained`. The first two require the original workspace imports and references. The last reads the retained recordings without polling iRacing. Keep all recordings and test outputs private.

## Remaining release evidence

1. Freeze a same-setup control and a single-change crossover with the same baseline, analysis, build, car, layout and minimum pair count. Run [pre-session checks](GUIDE.md#run-pre-session-checks) before driving.
2. Collect two A/A sessions and then two reversed-order crossover sessions. Use eight fresh recordings and four distinct session IDs. Document all four tires and service changes. Aim for one extra matched pair above the frozen minimum in each session.
3. [Verify and resume](GUIDE.md#verify-runs-and-resume-an-experiment) after each recording. Confirm revised sheets trigger a recheck. Compare the [crossover with same-setup drift](GUIDE.md#check-against-same-setup-drift) and reproduce both saved results after restoring to a separate workspace. A reversal or inconclusive result is valid evidence if correctly reported.
4. Complete the [seven simulator checks](ROADMAP.md#simulator-acceptance) in an isolated session. Record expected and actual behavior and investigate discrepancies before tagging a release.
