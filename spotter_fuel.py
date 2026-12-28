"""Read the cropped iRacing fuel widget with the local Windows OCR engine."""
import base64
import binascii
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading

LITRES_PER_GALLON = 3.785411784
NUMBER = r'[0-9Oo]{1,3}\s*[.,]\s*[0-9Oo]{1,3}'
FUEL_HEADER = re.compile(rf'\bfuel\b\s*:?\s*({NUMBER})\s*/\s*({NUMBER})\s*(gal\b|l\b)', re.I)
DECIMAL = re.compile(rf'(?<![\w.,+\-−])({NUMBER})(?![\dOo.,])')
OCR_SLOT = threading.Lock()


def decimal(text):
    return float(re.sub(r'\s+', '', text).lower().replace('o', '0').replace(',', '.'))


def usage_in_row(lines, name, unit):
    """Pick the Usage column, never the adjacent estimate of remaining laps."""
    rows = [line for line in lines if re.match(rf'^\s*{name}\b', line['text'], re.I)]
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError(f'Multiple {name} readings. Select one Fuel widget.')
    row = rows[0]
    # A line can contain several columns. Word boxes distinguish Usage from Laps.
    def fragments(line):
        return line.get('words') or [line]
    headings = [word for line in lines for word in fragments(line)
                if re.fullmatch(r'\s*usage\s*', word['text'], re.I)]
    along = [line for line in lines if abs(line['y']-row['y']) <= max(line['height'], row['height'])*.65]
    units = {m.lower() for line in along for m in re.findall(r'(?<![a-z])(gal|l)\b', line['text'], re.I)}
    if units - {unit}:
        raise ValueError('Fuel units do not agree. Select one widget and check the units.')
    if len(headings) > 1:
        raise ValueError('Multiple Usage columns. Select one Fuel widget.')
    if headings:
        heading = headings[0]
        center = (heading['left']+heading['right'])/2
        span = max(heading['right']-heading['left'], row['height']*2)
        fields = [w['text'] for line in along for w in fragments(line)
                  if abs((w['left']+w['right'])/2-center) <= span*.65]
        text = ' '.join(fields)
    else:
        # A standalone labeled decimal is readable. A free-standing number or
        # an unlabelled second column cannot safely be interpreted as burn.
        text = row['text']
    if re.search(r'[+\-−]\s*\d+[.,]\s*\d+', text):
        raise ValueError(f'Invalid {name} consumption. Check the usage row.')
    values = DECIMAL.findall(text)
    if len(values) > 1:
        raise ValueError(f'Ambiguous {name} consumption. Include the Usage column heading.')
    if not values:
        return None
    reading = decimal(values[0])
    return reading or None


def parse_fuel_widget(lines):
    if not isinstance(lines, list) or len(lines) > 150:
        raise ValueError('Select only the iRacing Fuel widget.')
    def valid(item, keys):
        return (isinstance(item, dict) and isinstance(item.get('text'), str)
                and all(type(item.get(k)) in (int,float) and math.isfinite(item[k]) for k in keys))
    if not all(valid(line, ('y','height','left','right')) and line['height']>0
               and isinstance(line.get('words', []), list)
               and all(valid(w, ('left','right')) for w in line.get('words', [])) for line in lines):
        raise ValueError('Fuel text is incomplete. Select the widget again.')
    titles = [line for line in lines if re.search(r'\bfuel\b', line['text'], re.I)]
    if not titles:
        raise ValueError('Fuel reading unclear. Select the entire iRacing Fuel widget, including its title.')
    if len(titles) != 1:
        raise ValueError('Multiple Fuel headings. Select one widget.')
    title = titles[0]
    fragments = sorted((line for line in lines if abs(line['y'] - title['y']) <= title['height'] * .7),
                       key=lambda line: line['left'])
    text = ' '.join(line['text'] for line in fragments)
    header = FUEL_HEADER.search(text)
    if header is None or text.count('/') != 1:
        raise ValueError('Fuel reading unclear. Include one remaining amount, tank capacity and unit.')
    unit = header[3].lower()
    scale = LITRES_PER_GALLON if unit == 'gal' else 1
    remaining, capacity = (round(decimal(header[i]) * scale, 3) for i in (1, 2))
    if not 1 <= capacity <= 250 or not 0 <= remaining <= capacity:
        raise ValueError('Fuel reading unclear. Check that the fuel amount and tank capacity are visible.')
    reading = {'remaining_litres': remaining, 'capacity_litres': capacity, 'display_unit': unit}
    for label, key in (('Last', 'last_litres_per_lap'), ('Session', 'session_litres_per_lap')):
        value = usage_in_row(lines, label, unit)
        if value and not .1 <= value * scale <= 50:
            raise ValueError(f'Implausible {label} consumption. Check the widget or use manual fuel.')
        reading[key] = round(value * scale, 3) if value else None
    return reading


def read_fuel_image(request):
    if os.name != 'nt':
        raise ValueError('Fuel widget recognition requires Windows. Enter the fuel reading manually.')
    encoded = request.get('image') if isinstance(request, dict) else None
    if not isinstance(encoded, str) or len(encoded) > 950_000:
        raise ValueError('Choose a smaller crop around the fuel widget.')
    try:
        image = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('The fuel widget image is incomplete.') from None
    if (image[:8] != b'\x89PNG\r\n\x1a\n' or image[12:16] != b'IHDR'
            or not 1 <= int.from_bytes(image[16:20], 'big') <= 1600
            or not 1 <= int.from_bytes(image[20:24], 'big') <= 1024):
        raise ValueError('Capture the fuel widget again.')
    if not OCR_SLOT.acquire(blocking=False):
        raise ValueError('A fuel reading is already in progress.')
    try:
        script = Path(__file__).with_name('spotter_ocr.ps1')
        exe = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        output = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-File', str(script)],
                                input=encoded, capture_output=True, text=True, timeout=8,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=True)
        return parse_fuel_widget(json.loads(output.stdout))
    except subprocess.TimeoutExpired:
        raise ValueError('Fuel recognition timed out. Refresh the reading to try again.') from None
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError):
        raise ValueError('Windows could not read the fuel crop. Adjust the crop or enter fuel manually.') from None
    finally:
        OCR_SLOT.release()
