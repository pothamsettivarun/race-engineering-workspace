"""Read local iRacing HTML garage exports as data. Never serve the uploaded markup."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from recordings import open_recording
from setup_evidence import snapshot

MAX_BYTES = 512 * 1024


def compact(value):
    return ' '.join(value.split())


def key(value):
    return ''.join(c for c in value.casefold() if c.isalnum())


class SheetText(HTMLParser):
    """Keep heading, label and underlined value boundaries, including continuation lines."""
    def __init__(self):
        super().__init__()
        self.lines = []
        self.heading = self.underline = False
        self.line = []
        self.complete = False

    def flush(self):
        if self.line:
            self.lines.append((self.heading, self.line))
            self.line = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'iframe', 'object', 'embed', 'svg', 'form'):
            raise ValueError('Choose an unmodified iRacing garage export.')
        if tag in ('h2', 'br'):
            self.flush()
        if tag == 'h2':
            self.heading = True
        if tag == 'u':
            self.underline = True

    def handle_endtag(self, tag):
        if tag == 'h2':
            self.flush()
            self.heading = False
        if tag == 'u':
            self.underline = False
        if tag == 'body':
            self.flush()
            self.complete = True

    def handle_data(self, data):
        if data.strip():
            self.line.append((self.underline, data))


def category(section, label):
    if key(section) in ('aerocalculator', 'aerobalancecalc') or key(label).startswith(
            ('lasthot', 'lasttemps', 'treadremaining', 'cornerweight', 'rideheight',
             'crossweight', 'speedin', 'downforcebalance')) or key(label).endswith('defl'):
        return 'readouts'
    return 'load' if key(label) == 'fuellevel' else 'candidates'


def parse_sheet(raw):
    if not 0 < len(raw) <= MAX_BYTES or b'\0' in raw:
        raise ValueError('Choose an iRacing HTML export up to 512 KiB.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1252')
    parser = SheetText()
    parser.feed(text)
    parser.close()
    section = car = track = title = None
    rows, seen = [], set()
    previous = None
    for heading, pieces in parser.lines:
        line = compact(''.join(v for _, v in pieces))
        if heading:
            identity = re.fullmatch(r'(.+?)\s+setup:\s*(.+)', line, re.I)
            if identity:
                car, title = identity.groups()
            elif line.casefold().startswith('track:'):
                track = line.partition(':')[2].strip()
            elif track:
                section = line.rstrip(':').strip()
                if key(section) == 'notes':
                    break
                previous = None
            continue
        if not section:
            continue
        label = compact(''.join(v for under, v in pieces if not under))
        value = compact(''.join(v for under, v in pieces if under))
        if not label or label.casefold() == 'of':
            if not previous or not value:
                raise ValueError('Unexpected continuation in garage export.')
            previous['value'] += (' of ' if label else ', ') + value
            continue
        if not label.endswith(':') or not value:
            raise ValueError('Unrecognized garage row. Check the original export.')
        label = label[:-1].strip()
        identity = (key(section), key(label))
        if not all(identity) or identity in seen:
            raise ValueError('Missing or ambiguous field in garage export.')
        seen.add(identity)
        previous = {'section': section, 'label': label, 'value': value, 'group': category(section, label)}
        rows.append(previous)
    if (not parser.complete or not all((car, track, title, rows))
            or 'iracing.com motorsport simulations' not in text.casefold()):
        raise ValueError('Expected a complete iRacing HTML setup sheet with car, track and values.')
    return {'car': car, 'track': track, 'title': title, 'rows': rows}


def read_sheet(data, identifier):
    if not re.fullmatch('[0-9a-f]{64}', identifier):
        raise ValueError('Invalid garage export identifier.')
    path = data / 'garage-sheets' / (identifier+'.json')
    try:
        doc = json.loads(path.read_text(encoding='utf8'))
        raw = base64.b64decode(doc['original'], validate=True)
        if sha256(raw).hexdigest() != identifier:
            raise ValueError('Checksum mismatch')
        return {**parse_sheet(raw), 'id': identifier, 'filename': str(doc['filename']),
                'imported_at': str(doc['imported_at'])}
    except (KeyError, TypeError, OSError, ValueError) as exc:
        raise ValueError('Cannot verify this garage sheet. Check your backup.') from exc


def store_sheet(data, filename, raw, write):
    filename = Path(filename.replace('\\', '/')).name
    if Path(filename).suffix.lower() not in ('.htm', '.html'):
        raise ValueError('Choose a .htm or .html iRacing export.')
    parse_sheet(raw)
    identifier = sha256(raw).hexdigest()
    path = data / 'garage-sheets' / (identifier+'.json')
    if path.exists():
        read_sheet(data, identifier)
        return {'id': identifier, 'duplicate': True}
    write(path, {'original': base64.b64encode(raw).decode('ascii'), 'filename': filename,
                 'imported_at': datetime.now(timezone.utc).isoformat()})
    return {'id': identifier, 'duplicate': False}


def catalog(data):
    sheets, damaged = [], 0
    for path in (data/'garage-sheets').glob('*.json'):
        try:
            sheet = read_sheet(data, path.stem)
        except ValueError:
            damaged += 1
            continue
        sheet['count'] = len(sheet.pop('rows'))
        sheets.append(sheet)
    return {'sheets': sorted(sheets, key=lambda s: s['imported_at'], reverse=True), 'damaged': damaged}


def recording_sheet(data, run):
    session = open_recording(data, run).session
    info = session.get('DriverInfo') or {}
    player = next((d for d in info.get('Drivers', []) if d.get('CarIdx') == info.get('DriverCarIdx')), {})
    rows = []
    groups = snapshot(run)
    for group in ('candidates', 'load', 'readouts'):
        for field, value in groups[group].items():
            parts = field.split(' / ')
            if len(parts) >= 2:
                rows.append({'section': parts[-2], 'label': parts[-1], 'value': str(value), 'group': group})
    return {'car': player.get('CarPath') or '', 'track': (session.get('WeekendInfo') or {}).get('TrackName') or '',
            'rows': rows, 'title': run['metadata'].get('setup_name') or 'Recorded snapshot'}


def equivalent(a, b):
    if a == b:
        return True
    # Keep the exact strings in the report, but do not call signed zero a change.
    x, y = (re.fullmatch(r'([+-]?\d+(?:\.\d+)?)\s*([a-zA-Z°/%]+)?', v) for v in (a, b))
    return bool(x and y and x[2] == y[2] and Decimal(x[1]) == Decimal(y[1]))


def compare_sheets(current, baseline):
    for field in ('car', 'track'):
        if not compact(baseline[field]) or compact(current[field]).casefold() != compact(baseline[field]).casefold():
            raise ValueError(f'Cannot compare. The {field} identifiers differ or are unavailable.')
    def indexed(sheet):
        result = {}
        for row in sheet['rows']:
            k = key(row['section']), key(row['label'])
            if k in result:
                raise ValueError('Ambiguous section and field in the recorded setup.')
            result[k] = row
        return result
    a, b = indexed(current), indexed(baseline)
    output = []
    for k in dict.fromkeys([*a, *b]):
        row = a.get(k) or b[k]
        before, after = b.get(k, {}).get('value'), a.get(k, {}).get('value')
        status = ('unmatched' if None in (before, after) else 'same' if equivalent(before, after) else 'different')
        output.append({**row, 'before': before, 'after': after, 'status': status})
    return output
