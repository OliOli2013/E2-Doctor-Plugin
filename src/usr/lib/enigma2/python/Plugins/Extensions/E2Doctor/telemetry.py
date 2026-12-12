# -*- coding: utf-8 -*-
"""Read-only Linux counters. Enigma2 frontend calls belong to the GUI thread."""
import glob
import os
import re
import time


def read(path):
    try:
        # Many drivers do not support seek() on their /proc nodes.
        with open(path, 'rb') as stream:
            return stream.read(65536).decode('ascii', 'replace')
    except OSError:
        return ''


def cpu_ticks(text):
    """guest and guest_nice are already included in user and nice."""
    try:
        fields = text.splitlines()[0].split()
        if fields[0] == 'cpu' and len(fields) >= 5:
            values = [int(x) for x in fields[1:9]]
            if min(values) >= 0:
                return sum(values), sum(values[3:5])
    except (ValueError, IndexError):
        pass
    return None


def cpu_usage(old, new):
    if old and new:
        total, idle = new[0] - old[0], new[1] - old[1]
        if total > 0 and 0 <= idle <= total:
            return 100.0 * (total - idle) / total
    return None


def memory(text):
    fields = {}
    for line in text.splitlines():
        try:
            key, rest = line.split(':', 1)
            fields[key] = int(rest.split()[0]) * 1024
        except (ValueError, IndexError):
            continue
    total = fields.get('MemTotal')
    available = fields.get('MemAvailable')
    if available is None and 'MemFree' in fields:
        available = sum(fields.get(k, 0) for k in ('MemFree', 'Buffers', 'Cached'))
    if total and available is not None and 0 <= available <= total:
        return 100.0 * (total - available) / total, available
    return None, None


def temperatures(reader=read):
    paths = sorted(glob.glob('/sys/class/thermal/thermal_zone*/temp'))[:16]
    paths.extend(('/proc/stb/sensors/temp0/value', '/proc/stb/fp/temp_sensor',
                  '/proc/stb/sensors/temp/value', '/proc/stb/fp/temp_sensor_avs',
                  '/proc/stb/power/temperature', '/proc/stb/fp/temp'))
    if not paths[0].startswith('/sys/'):
        paths.extend(sorted(glob.glob('/sys/class/hwmon/hwmon*/temp*_input'))[:12])
    readings = []
    for path in paths:
        match = re.search(r'-?\d+(?:\.\d+)?', reader(path))
        if not match:
            continue
        value = float(match.group())
        if abs(value) >= 1000:
            value /= 1000.0
        # Some STBs return 0 or a sentinel instead of an actual reading.
        if -20 < value < 150 and value != 0:
            readings.append((path, value))
    return readings


def interface_counters(devices, routes):
    """Prefer one routed interface. Summing tunnels and physical NICs counts traffic twice."""
    pairs = {}
    for line in devices.splitlines():
        if ':' not in line:
            continue
        name, raw = line.rsplit(':', 1)
        name = name.strip()
        if not name or name == 'lo':
            continue
        try:
            fields = raw.split()
            rx, tx = int(fields[0]), int(fields[8])
            if min(rx, tx) >= 0:
                pairs[name] = (rx, tx)
        except (ValueError, IndexError):
            continue
    choices = []
    for line in routes.splitlines():
        fields = line.split()
        try:
            if fields[0] in pairs and fields[1] == '00000000' and int(fields[3], 16) & 1:
                choices.append((int(fields[6]), fields[0]))
        except (IndexError, ValueError):
            continue
    if not pairs:
        return None
    name = min(choices)[1] if choices else max(sorted(pairs), key=lambda k: sum(pairs[k]))
    return (name,) + pairs[name]


def collect(reader=read, disk=os.statvfs, clock=time.monotonic):
    sample = {'ticks': cpu_ticks(reader('/proc/stat')), 'flash': None, 'flash_free': None}
    sample['ram'], sample['ram_free'] = memory(reader('/proc/meminfo'))
    sample['net'] = interface_counters(reader('/proc/net/dev'), reader('/proc/net/route'))
    sample['stamp'] = clock()
    try:
        stats = disk('/')
        if stats.f_blocks > 0 and 0 <= stats.f_bavail <= stats.f_blocks:
            sample['flash'] = 100.0 * (stats.f_blocks - stats.f_bavail) / stats.f_blocks
            sample['flash_free'] = stats.f_bavail * stats.f_frsize
    except OSError:
        pass
    sample['temp'] = max((v for _, v in temperatures(reader)), default=None)
    return sample


def rates(old, new):
    values = dict(new)
    old = old or {}
    values['cpu'] = cpu_usage(old.get('ticks'), new.get('ticks'))
    values.update(rx=None, tx=None)
    a, b = old.get('net'), new.get('net')
    elapsed = new['stamp'] - old.get('stamp', new['stamp'])
    if a and b and a[0] == b[0] and elapsed > 0:
        for i, key in ((1, 'rx'), (2, 'tx')):
            if b[i] >= a[i]:
                values[key] = (b[i] - a[i]) * 8.0 / (1000000 * elapsed)
    return values


def _number(data, names, largest):
    for name in names:
        try:
            number = float(data[name])
            if 0 <= number <= largest:
                return number
        except (KeyError, ValueError, TypeError, OverflowError):
            pass
    return None


def frontend(session):
    """Do not collect service URLs. They may contain plain text or encoded IPTV credentials."""
    try:
        reference = session.nav.getCurrentlyPlayingServiceReference()
        if getattr(reference, 'type', None) in (4097, 5001, 5002, 8193) or reference.getPath():
            # File playback or IPTV may report a stale or all-zero DVB frontend.
            return {}
    except Exception:
        pass
    try:
        service = session.nav.getCurrentService()
        info = service.frontendInfo() if service is not None else None
    except Exception:
        return {}
    if info is None:
        return {}
    data = {}
    for method, args in (('getAll', (True,)), ('getFrontendStatus', ())):
        try:
            status = getattr(info, method)(*args)
            if isinstance(status, dict):
                data.update(status)
        except Exception:
            pass
    if not data:
        return {}
    result = {}
    for key in ('tuner_number', 'frontend_number', 'system', 'tuner_type', 'frequency', 'symbol_rate'):
        if key in data:
            result[key] = data[key]
    lock = data.get('tuner_locked')
    if lock is None:
        lock = data.get('lock')
    result['lock'] = {0: False, 1: True, '0': False, '1': True, 'false': False,
                      'true': True}.get(str(lock).lower() if not isinstance(lock, int) else lock)
    result['ber'] = _number(data, ('tuner_bit_error_rate', 'ber'), 0xfffffffe)
    db = _number(data, ('tuner_signal_quality_db', 'snr_db'), 10000)
    result['db'] = db / 100.0 if db is not None else None
    for key, name in (('snr', 'tuner_signal_quality'), ('agc', 'tuner_signal_power')):
        raw = _number(data, (name, key), 65535)
        result[key] = 100.0 * raw / 65535 if raw is not None else None
    return result
