"""Read the cropped iRacing fuel widget with the local Windows OCR engine."""
import base64
import binascii
import json
import os
from pathlib import Path
import re
import subprocess
import threading

LITRES_PER_GALLON = 3.785411784
FUEL_HEADER = re.compile(r'\b(\d+[.,]\s*\d+)\s*/\s*(\d+[.,]\s*\d+)\s*(gal\b|l\b)', re.I)
DECIMAL = re.compile(r'(?<![\w.,])([0-9Oo]+\s*[.,]\s*[0-9Oo]+)')
OCR_SLOT = threading.Lock()


def decimal(text):
    return float(re.sub(r'\s+', '', text).lower().replace('o', '0').replace(',', '.'))


def usage_in_row(lines, name):
    row = next((line for line in lines if re.match(rf'^{name}\b', line['text'], re.I)), None)
    if row is None:
        return None
    inline = DECIMAL.search(row['text'])
    if inline:
        return decimal(inline[1])
    heading = next((line for line in lines if re.match(r'^usage\b', line['text'], re.I)), None)
    if heading is None:
        return None
    for column in lines:
        if abs(column['y'] - row['y']) > max(column['height'], row['height']) * .7:
            continue
        if not heading['left'] <= (column['left'] + column['right']) / 2 <= heading['right']:
            continue
        match = DECIMAL.search(column['text'])
        if match:
            return decimal(match[1])
    return None


def parse_fuel_widget(lines):
    title = next((line for line in lines if re.search(r'\bfuel\b', line['text'], re.I)), None)
    if title is None:
        raise ValueError('Fuel reading unclear. Select the entire iRacing Fuel widget, including its title.')
    fragments = sorted((line for line in lines if abs(line['y'] - title['y']) <= title['height'] * .7),
                       key=lambda line: line['left'])
    header = FUEL_HEADER.search(' '.join(line['text'] for line in fragments))
    if header is None:
        raise ValueError('Fuel reading unclear. Include the remaining fuel and tank capacity in the crop.')
    scale = LITRES_PER_GALLON if header[3].lower() == 'gal' else 1
    remaining, capacity = (round(decimal(header[i]) * scale, 3) for i in (1, 2))
    if not 1 <= capacity <= 250 or not 0 <= remaining <= capacity:
        raise ValueError('Fuel reading unclear. Check that the fuel amount and tank capacity are visible.')
    reading = {'remaining_litres': remaining, 'capacity_litres': capacity, 'display_unit': header[3].lower()}
    for label, key in (('Last', 'last_litres_per_lap'), ('Session', 'session_litres_per_lap')):
        value = usage_in_row(lines, label)
        reading[key] = round(value * scale, 3) if value and .1 <= value * scale <= 50 else None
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
    if not image.startswith(b'\x89PNG\r\n\x1a\n'):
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
