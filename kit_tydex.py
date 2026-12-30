"""Read the published KIT dry-asphalt characteristic curves without extracting files."""
from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import re
import tarfile
import zipfile

import numpy as np

DOI = 'https://doi.org/10.35097/p0rr2jc5wmf0drf8'
LICENSE = 'https://creativecommons.org/licenses/by-nc-sa/4.0/'
SHA256 = 'b2f813e137201482978aa4b46ac89c5771b3218f3b2414f89a927bde0a60cdca'
UNITS = {'FXH': 'N', 'FYH': 'N', 'FZH': 'N', 'LONGSLIP': '%', 'SLIPANGL': 'deg'}


@dataclass(frozen=True)
class Sweep:
    run: int
    kind: str
    load_n: int
    direction: int
    angle_deg: int
    camber_deg: int
    slip: np.ndarray
    angle: np.ndarray
    fx: np.ndarray
    fy: np.ndarray


def parse(name, payload):
    """KIT-specific TYDEX H subset. Do not mix the W export or simulation files."""
    match = re.fullmatch(r'KIT_(LONG|SIDE|COMB)_(\d)FZ(\d{3})_2P4_(\d+)A_(-?\d+)G_0206_(\d+)\.(TDA|TDB|TDX)', name)
    if not match:
        raise ValueError('Unknown KIT sweep name.')
    kind, thousands, units, angle, camber, run, ext = match.groups()
    load = int(thousands+units)
    if (kind == 'SIDE') != (ext == 'TDX'):
        raise ValueError('Sweep type differs from file extension.')
    text = payload.decode('latin1').replace('\r', '')
    prefix, _, body = text.partition('**MEASURCHANNELS')
    header, _, body = body.partition('**MEASURDATA')
    values, end, _ = body.partition('**END')
    if not end or 'H-Axis system' not in header or not re.search(r'(?m)^INFLPRES .*bar +2\.4 *$', prefix):
        raise ValueError('Incomplete or unsupported TYDEX H test.')
    fields = [line.split() for line in header.splitlines() if line.strip() and not line.startswith('!')]
    data = np.loadtxt(io.StringIO(values), ndmin=2)
    if data.shape[1] != len(fields) or len(data) < 3:
        raise ValueError('Unexpected TYDEX measurement dimensions.')
    columns = {}
    for i, field in enumerate(fields):
        key = 'SLIPANGL' if field[0] == 'SLIPANG' else field[0]
        if key not in UNITS:
            continue
        scale = float(field[-1])
        if key in columns or field[-2] != UNITS[key] or not 0 < scale < np.inf:
            raise ValueError('Invalid TYDEX units, scale or duplicate column.')
        columns[key] = data[:, i]*scale
    if columns.keys() != UNITS.keys() or not np.isfinite(list(columns.values())).all():
        raise ValueError('Missing or nonfinite TYDEX measurements.')
    if not np.all(columns['FZH'] == load):
        raise ValueError('Expected the nominal normal load for this sweep.')
    slip = columns['LONGSLIP']/100
    alpha = columns['SLIPANGL']
    axis = alpha if kind == 'SIDE' else slip
    if not (np.diff(axis) > 0).all() or not axis[0] < 0 < axis[-1]:
        raise ValueError('Expected a strictly increasing sweep across zero.')
    return Sweep(int(run), kind, load, {'TDA': 1, 'TDB': -1, 'TDX': 0}[ext],
                 int(angle), int(camber), slip, alpha, columns['FXH'], columns['FYH'])


def read_archive(path):
    path = Path(path)
    if path.stat().st_size != 1781248:
        raise ValueError('Expected the original KIT version 1 BagIt tar archive.')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError('KIT archive checksum mismatch.')
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
        member, = [m for m in archive if m.isfile() and m.name.endswith('.zip')]
        nested = archive.extractfile(member).read()
    with zipfile.ZipFile(io.BytesIO(nested)) as archive:
        sweeps = [parse(n.split('/')[-1], archive.read(n)) for n in archive.namelist()
                  if '/TDX H/' in n and n.endswith(('.TDA', '.TDB', '.TDX'))]
    if sorted(s.run for s in sweeps) != list(range(1, 29)):
        raise ValueError('Incomplete KIT H sweep set.')
    return sorted(sweeps, key=lambda s: s.run)
