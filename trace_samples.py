"""Screen-oriented reductions. Select original indices in acquisition order."""
from __future__ import annotations

import numpy as np


def extrema_indices(distance, series, limit, *, bounds=None, breaks=None):
    """Select low/high values per distance bucket, preserving gaps and endpoints.

    Aligned cached traces share indices across channels. On-demand plots request
    one channel at a time and size the buckets to their horizontal pixel count.
    """
    x = np.asarray(distance)
    count = len(x)
    if count <= limit or not series: return np.arange(count)
    bins = max(1, (limit-2)//(2*len(series)))
    lo, hi = bounds if bounds else (x[0], x[-1])
    if hi > lo and np.all(np.diff(x) >= 0):
        groups = np.clip(((x-lo)*bins/(hi-lo)).astype(int), 0, bins-1)
    else:
        groups = np.arange(count)*bins//count
    offsets = np.r_[0, np.flatnonzero(np.diff(groups))+1]
    lengths = np.diff(np.r_[offsets, count])
    chosen = [np.array([0, count-1])]
    if breaks is not None: chosen.append(np.flatnonzero(breaks))
    for channel in series:
        a = np.asarray(channel, dtype=float)
        finite = np.isfinite(a)
        if not finite.all():
            # Keep an invalid sample at every gap and both finite edges.
            edges = np.flatnonzero(np.diff(finite))
            chosen.extend((edges, edges+1))
        for sign in (1,-1):
            values = np.where(finite, sign*a, np.inf)
            minima = np.minimum.reduceat(values, offsets)
            # First extreme within each bucket, including ties on a plateau.
            is_extreme = values == np.repeat(minima, lengths)
            ids = np.minimum.reduceat(np.where(is_extreme, np.arange(count), count), offsets)
            chosen.append(ids)
    indexes = np.unique(np.concatenate(chosen))
    if len(indexes) < limit:
        remaining = np.setdiff1d(np.arange(count), indexes, assume_unique=True)
        indexes = np.sort(np.r_[indexes, remaining[np.linspace(0,len(remaining)-1,limit-len(indexes),dtype=int)]])
    return indexes
