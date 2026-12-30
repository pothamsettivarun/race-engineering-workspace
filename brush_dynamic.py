"""Brush V5. Load-dependent force replay and independent pure-axis identification."""
from dataclasses import dataclass

import numpy as np

from brush_transient import Relaxation, State, _integrate, _response, _validate_pair
from transient_study import INPUTS, FORCES, fit


COLUMNS = INPUTS + ['load_n']


@dataclass(frozen=True)
class Bank:
    pairs: tuple

    def __post_init__(self):
        previous = 0
        for braking, traction in self.pairs:
            _validate_pair(braking, traction)
            if braking.load_n <= previous:
                raise ValueError('Expected strictly increasing anchor loads.')
            previous = braking.load_n
        if len(self.pairs) < 2:
            raise ValueError('At least two static anchor loads required.')

    @classmethod
    def from_sweeps(cls, sweeps, repeat):
        loads = sorted({s.load_n for s in sweeps if s.kind == 'LONG' and not s.camber_deg})
        pairs, runs = [], []
        for load in loads:
            pair, source = fit(sweeps, load, repeat)
            pairs.append(tuple(pair))
            runs.extend(source)
        return cls(tuple(pairs)), runs

    def replay(self, lengths, inputs, *, initial=State()):
        """Blend signed responses, preserving slip memory across load changes."""
        _, response = self.prepare(inputs)
        return _integrate(response, lengths, *(inputs[k] for k in INPUTS), initial)

    def prepare(self, inputs):
        """Load weights and vector force evaluator shared by both transient models."""
        load = np.asarray(inputs['load_n'], float)
        nodes = np.array([b.load_n for b, _ in self.pairs])
        if (load.ndim != 1 or load.shape != np.shape(inputs['dt_s'])
                or not np.isfinite(load).all() or np.any(load < nodes[0]) or np.any(load > nodes[-1])):
            raise ValueError('Supply one supported vertical load per interval. No extrapolation.')
        hi = np.searchsorted(nodes, load).clip(1, len(nodes)-1)
        share = (load-nodes[hi-1])/(nodes[hi]-nodes[hi-1])
        weights = [np.where(hi == j, share, np.where(hi == j+1, 1-share, 0.))
                   for j in range(len(nodes))]

        def response(x, y, start=False):
            values = {}
            for pair, weight in zip(self.pairs, weights):
                w = weight[:1] if start else weight
                use = w > 0
                if use.any():
                    for name, data in _response(*pair, x[use], y[use]).items():
                        if name not in values:
                            values[name] = np.zeros((len(x), *data.shape[1:]))
                        values[name][use] += data * (w[use, None] if data.ndim == 2 else w[use])
            return values

        return weights, response


def identify(bank, training, axis, candidates):
    """Profile the measured force residual for one pure maneuver, starting relaxed."""
    if axis not in (0, 1) or not all(key in training for key in FORCES):
        raise ValueError('Require pure longitudinal or lateral inputs and both observed forces.')
    command = np.asarray(training[INPUTS[axis+2]], float)
    observed = np.asarray(training[FORCES[axis]], float)
    if (command.ndim != 1 or len(command) < 3 or command.shape != observed.shape
            or not np.isfinite(observed).all() or np.ptp(observed) == 0
            or np.any(np.asarray(training[INPUTS[3-axis]]) != 0)
            or not np.any(command != 0)):
        raise ValueError('Need a pure excited maneuver with varying measured force.')
    grid = np.asarray(candidates, float)
    if (grid.ndim != 1 or len(grid) < 3 or not np.isfinite(grid).all()
            or grid[0] <= 0 or np.any(np.diff(grid) <= 0)):
        raise ValueError('Use at least three increasing positive length candidates.')
    errors = []
    for length in grid:
        # The inactive axis stays exactly zero throughout a pure run.
        trace, _ = bank.replay(Relaxation(length, length), training)
        errors.append(float(np.sqrt(np.mean((trace['force_n'][:, axis]-observed)**2))))
    best = int(np.argmin(errors))
    if (best in (0, len(grid)-1) or not np.isfinite(errors).all()
            or np.count_nonzero(np.isclose(errors, errors[best], rtol=1e-8, atol=1e-9)) != 1):
        raise ValueError('Length unresolved or on search boundary. Review excitation and grid.')
    return dict(length_m=float(grid[best]), rmse_n=errors[best], grid_m=grid.tolist(),
                profile_rmse_n=errors, intervals=len(command))
