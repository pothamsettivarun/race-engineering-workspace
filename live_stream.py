"""Bounded SSE snapshots, with optional changes relative to a recent full frame."""
from __future__ import annotations

import json


class SnapshotStream:
    """Each change applies to a named full frame, never to a chain of deltas.

    If an intermediary drops part of a stream, clients can resume at the next
    matching frame. Older clients keep their original full-snapshot protocol.
    """
    def __init__(self, compact=False, *, include_id=False):
        self.compact = compact
        self.include_id = include_id
        self.base = None
        self.count = 0

    def encode(self, snapshot):
        name = 'snapshot'
        data = snapshot
        prior = self.base
        if self.compact:
            if (not prior or self.count >= 15 or prior.keys() != snapshot.keys()
                    or snapshot['collector_id'] != prior['collector_id']
                    or snapshot['session'].get('id') != prior['session'].get('id')
                    or snapshot['status'] != prior['status']
                    or snapshot['session'].get('replay') != prior['session'].get('replay')):
                self.base = snapshot
                self.count = 0
            else:
                name = 'update'
                changes = {k: v for k, v in snapshot.items() if k != 'cars' and v != prior[k]}
                data = {'base': prior['sequence'], 'collector': prior['collector_id'], 'changes': changes}
                old = {car['car_idx']: car for car in prior['cars']}
                delta = []
                for car in snapshot['cars']:
                    idx = car['car_idx']
                    previous = old.get(idx)
                    if not previous or previous.keys() != car.keys():
                        changes['cars'] = snapshot['cars']
                        break
                    delta.append({k: v for k, v in car.items() if k == 'car_idx' or v != previous[k]})
                else:
                    data['rows'] = delta
            self.count += 1
        prefix = f"id: {snapshot['sequence']}\n" if self.include_id else ''
        content = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        return f'{prefix}event: {name}\ndata: {content}\n\n'.encode('utf-8')
