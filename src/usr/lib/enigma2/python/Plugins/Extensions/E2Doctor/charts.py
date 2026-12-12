# -*- coding: utf-8 -*-
"""Bounded in-memory telemetry and scan history, using native Enigma2 widgets."""
from collections import deque
import math
import time

from . import plugin as p
from . import telemetry
from .dashboard import Worker
from enigma import eTimer

try:
    from Components.Sources.CanvasSource import CanvasSource
    from Components.Renderer.Canvas import Canvas
    from enigma import eCanvas
    if not all(hasattr(CanvasSource, method) for method in ('clear', 'fill', 'flush')):
        CanvasSource = None
except Exception:
    CanvasSource = None
    eCanvas = None


COLORS = (0x4CE5D2, 0x6CB7FF, 0xFFBB65, 0xB99BFF)
PAGES = (('cpu', 'ram', 'temp', 'flash'), ('rx', 'tx', 'snr', 'agc'),
         ('score', 'ram', 'temp', 'flash'))
SAMPLES = 60
SPEEDS = (1, 2, 5)
CARD = 0x102536
GRID = 0x244052


def valid(value):
    return type(value) in (float, int) and 0 <= value < 1e12 and math.isfinite(value)


def show(value, unit=''):
    if not valid(value):
        return '—'
    if unit == ' Mb/s' and 0 < value < 0.01:
        return '<0.01' + unit
    return (('%.2f' if unit == ' Mb/s' and value < 10 else '%.1f') % value).rstrip('0').rstrip('.') + unit


def history_rows(history):
    rows = []
    for item in reversed(history[:50]):
        if not isinstance(item, dict):
            continue
        row = {'score': item.get('score'), 'time': str(item.get('timestamp') or '')[:16]}
        metrics = item.get('metrics')
        if isinstance(metrics, dict):
            for key in ('ram', 'temp', 'flash'):
                row[key] = metrics.get(key)
        rows.append(row)
    return rows


def layout(fhd, canvas):
    # All geometry, including the canvas buffer, uses the same HD design coordinates.
    scale = 1.33 if fhd else 1.0
    def px(value):
        return int(round(value * scale))
    def xy(x, y):
        return '%d,%d' % (px(x), px(y))
    nodes = ['<screen name="E2DoctorCharts" position="center,center" size="%s" '
             'flags="wfNoBorder" backgroundColor="#081621">' % xy(1180, 670)]

    def label(name, x, y, w, h, font=18, color=0xEAF5FF, align='left', bg=None):
        background = ('backgroundColor="#%06X" transparent="0"' % bg
                      if bg is not None else 'transparent="1"')
        nodes.append('<widget name="%s" position="%s" size="%s" font="Regular;%d" '
                     'foregroundColor="#%06X" halign="%s" valign="center" %s />'
                     % (name, xy(x, y), xy(w, h), px(font), color, align, background))

    label('rule', 0, 0, 1180, 5, bg=COLORS[0])
    label('brand', 31, 16, 375, 39, 31)
    label('scope', 31, 55, 1105, 28, 17, 0xA0BECE)
    for i in range(3):
        label('tab%d' % i, 462 + i * 230, 15, 222, 38, 18, 0xD6EAF7, 'center', 0x142E40)
        label('tabline%d' % i, 462 + i * 230, 52, 222, 3, bg=COLORS[0])
    for i, color in enumerate(COLORS):
        x, y = 30 + (i % 2) * 568, 94 + (i // 2) * 248
        suffix = str(i)
        label('card' + suffix, x, y, 552, 232, bg=CARD)
        label('edge' + suffix, x, y, 5, 73, bg=color)
        label('name' + suffix, x + 20, y + 9, 278, 32, 23, color)
        label('value' + suffix, x + 300, y + 5, 232, 46, 34, 0xFFFFFF, 'right')
        label('detail' + suffix, x + 20, y + 45, 514, 28, 17, 0xB6CEDE)
        if canvas:
            nodes.append('<widget source="plot%s" render="Canvas" position="%s" size="%s" />'
                         % (suffix, xy(x + 20, y + 82), xy(512, 106)))
        else:
            nodes.append('<widget name="plot%s" position="%s" size="%s" borderWidth="0" '
                         'backgroundColor="#244052" foregroundColor="#%06X" />'
                         % (suffix, xy(x + 20, y + 122), xy(512, 24), color))
        label('range' + suffix, x + 20, y + 193, 370, 30, 16, 0xA2BDCE)
        label('unit' + suffix, x + 390, y + 193, 142, 30, 16, color, 'right')
    label('status', 30, 583, 1120, 30, 18, 0xAEC8D6, 'center')
    for i, (name, color) in enumerate(zip(('red', 'green', 'yellow', 'blue'),
                                          (0xFF808A, 0x62EDA6, 0xFFCF67, 0x71BFFF))):
        label(name, 30 + i * 280, 619, 276, 38, 19, color, 'center', 0x102536)
    nodes.append('</screen>')
    return '\n'.join(nodes), px(512), px(106)


def plot(canvas, width, height, values, maximum, color, slots):
    """Fill and line operations only. Missing readings leave gaps, including the last one."""
    canvas.clear()
    fill = canvas.fill
    fill(0, 0, width, height, 0x0B1C2A)
    for x in range(0, width, max(1, width // 8)):
        fill(x, 0, 1, height, 0x173244)
    for i in range(5):
        fill(0, (height - 1) * i // 4, width, 1, GRID)
    step = (width - 8) / float(max(1, slots - 1))
    shade = ((color & 0xFCFCFC) >> 2) + 0x091725
    previous = None
    line = getattr(canvas, 'line', None) if hasattr(eCanvas, 'drawLine') else None
    for i, value in enumerate(values):
        if not valid(value):
            previous = None
            continue
        x = width - 5 - int(round((len(values) - 1 - i) * step))
        y = height - 5 - int(round((height - 9) * min(value / maximum, 1.0)))
        bar = max(2, min(12, int(step) - 2))
        left = max(0, x - bar // 2)
        fill(left, y, min(bar, width - left), height - y, shade)
        if previous is not None and line:
            line(previous[0], previous[1], x, y, color)
            line(previous[0], previous[1] + 1, x, y + 1, color)
        fill(x - 2, y - 1, 5, 3, color)
        previous = (x, y)
    if previous:
        x, y = previous
        fill(x - 3, y - 3, 7, 7, color)
        fill(x - 1, y - 1, 3, 3, 0xFFFFFF)
    canvas.flush()


class Charts(p.Screen):
    def __init__(self, session, page=0):
        p.Screen.__init__(self, session)
        self.canvas = CanvasSource is not None
        self.skin, self.width, self.height = layout(p.E2D_FHD, self.canvas)
        self.en = p.is_english()
        self.page = page
        self.speed = 1
        self.paused = False
        self.previous = None
        self.samples = deque(maxlen=SAMPLES)
        self.history = history_rows(p.load_history())
        self.failure = ''
        self.worker = Worker(self)
        self.timer = eTimer()
        self.connection = None
        try:
            self.timer.callback.append(self.tick)
        except AttributeError:
            self.connection = self.timer.timeout.connect(self.tick)
        for key in ('rule', 'brand', 'scope', 'status', 'red', 'green', 'yellow', 'blue'):
            self[key] = p.Label('')
        for i in range(3):
            self['tab%d' % i] = p.Label('')
            self['tabline%d' % i] = p.Label('')
        for i in range(4):
            for name in ('card', 'edge', 'name', 'value', 'detail', 'range', 'unit'):
                self[name + str(i)] = p.Label('')
            self['plot%d' % i] = CanvasSource() if self.canvas else p.ProgressBar()
        self['brand'].setText('E2 Doctor   /   ' + self.tr('Pomiary', 'Metrics'))
        self['red'].setText(self.tr('Wróć', 'Back'))
        self['blue'].setText(self.tr('Następny widok', 'Next view'))
        self['actions'] = p.ActionMap(['OkCancelActions', 'ColorActions', 'DirectionActions'], {
            'cancel': self.close, 'red': self.close, 'ok': self.toggle, 'green': self.toggle,
            'blue': self.next_page, 'right': self.next_page, 'left': self.previous_page,
            'yellow': self.interval,
        }, -1)
        self.onShown.append(self.start)
        self.onClose.append(self.stop)

    def tr(self, pl, en):
        return en if self.en else pl

    def stop(self):
        self.timer.stop()
        self.connection = None

    def start(self):
        self.paint()
        self.tick()

    def tick(self):
        if self.worker.alive and not self.paused and self.page != 2 and not self.worker.busy:
            self.worker.start(telemetry.collect, self.receive)

    def receive(self, sample, error):
        if self.paused or self.page == 2:
            return
        self.failure = error or ''
        if error:
            self.previous = None
            row = {}
        else:
            row = telemetry.rates(self.previous, sample)
            self.previous = sample
        row['time'] = time.strftime('%H:%M:%S')
        row.update(telemetry.frontend(self.session))
        self.samples.append(row)
        self.paint()
        self.timer.start(SPEEDS[self.speed] * 1000, True)

    def switch(self, delta):
        self.timer.stop()
        self.page = (self.page + delta) % len(PAGES)
        if self.page == 2:
            self.previous = None
            self.history = history_rows(p.load_history())
        self.start()

    def next_page(self):
        self.switch(1)

    def previous_page(self):
        self.switch(-1)

    def toggle(self):
        if self.page == 2:
            self.session.open(p.E2DoctorHistoryScreen)
            return
        self.paused = not self.paused
        self.timer.stop()
        self.previous = None
        self.start()

    def interval(self):
        if self.page == 2:
            self.history = history_rows(p.load_history())
            self.paint()
            return
        self.speed = (self.speed + 1) % len(SPEEDS)
        self.timer.stop()
        self.start()

    def paint(self):
        tr = self.tr
        tabs = ('01   ' + tr('System', 'System'), '02   ' + tr('Sieć i DVB', 'Network & DVB'),
                '03   ' + tr('Historia', 'History'))
        for i, tab in enumerate(tabs):
            self['tab%d' % i].setText(tab)
            line = self['tabline%d' % i]
            if hasattr(line, 'hide'):
                line.show() if self.page == i else line.hide()
        history = self.page == 2
        rows = self.history if history else list(self.samples)
        last = rows[-1] if rows else {}
        speed = SPEEDS[self.speed]
        if history:
            scope = tr('Zapisane skany', 'Saved scans') + '  •  %d' % len(rows)
            status = tr('Punkty oznaczają kolejne skany. Przerwa oznacza brak pomiaru.',
                        'Points represent successive scans. Gaps indicate missing readings.')
            self['green'].setText(tr('Szczegóły skanów', 'Scan details'))
            self['yellow'].setText(tr('Odśwież', 'Refresh'))
        else:
            scope = (tr('Pauza', 'Paused') if self.paused else tr('Na żywo', 'Live'))
            scope += tr('  •  próbki %d/%d', '  •  samples %d/%d') % (len(rows), SAMPLES)
            status = tr('Strzałki lewo / prawo zmieniają widok. Kreska oznacza brak pomiaru.',
                        'Left / right to switch views. A dash means no reading.')
            self['green'].setText(tr('Wznów', 'Resume') if self.paused else tr('Pauza', 'Pause'))
            self['yellow'].setText(tr('Odstęp  %d s', 'Interval  %d s') % speed)
        if rows:
            scope += '     ' + rows[0]['time'] + '   —   ' + last['time']
        if not self.canvas:
            scope += tr('  •  tryb pasków', '  •  bar mode')
        self['scope'].setText(scope)
        self['status'].setText(self.failure[:85] if self.failure and not history else status)
        net = last.get('net')
        link = str(net[0]) if net else tr('Brak interfejsu', 'No interface')
        lock = {None: '—', True: tr('tak', 'yes'), False: tr('nie', 'no')}[last.get('lock')]
        units = {'rx': ' Mb/s', 'tx': ' Mb/s', 'temp': ' °C', 'score': '/100'}
        labels = {'cpu': tr('Obciążenie CPU', 'CPU usage'), 'ram': tr('Zajętość RAM', 'RAM usage'),
                  'temp': tr('Temperatura', 'Temperature'), 'flash': tr('Partycja systemu', 'Root filesystem'),
                  'rx': tr('Pobieranie', 'Download'), 'tx': tr('Wysyłanie', 'Upload'),
                  'snr': tr('Jakość sygnału', 'Signal quality'), 'agc': tr('Siła sygnału', 'Signal strength'),
                  'score': tr('Wynik skanu', 'Scan score')}
        details = {'cpu': tr('Wszystkie rdzenie', 'All cores'),
                   'temp': tr('Najcieplejszy czujnik', 'Highest sensor reading'),
                   'score': tr('Ocena na podstawie testów', 'Check-based score'),
                   'rx': 'RX   /   ' + link, 'tx': 'TX   /   ' + link,
                   'snr': 'SNR   ' + show(last.get('db'), ' dB') + '     •     LOCK   ' + lock,
                   'agc': 'AGC     •     BER   ' + show(last.get('ber'))}
        for key in ('ram', 'flash'):
            free = last.get(key + '_free')
            details[key] = (tr('Dostępne   ', 'Available   ') + p.format_bytes(free)
                            if free is not None else tr('Udział zajętej pamięci', 'Used capacity'))
        for i, key in enumerate(PAGES[self.page]):
            values = [r.get(key) for r in rows]
            numbers = [v for v in values if valid(v)]
            high = max(numbers) if numbers else 0
            limit = max(1, math.ceil(high)) if key in ('rx', 'tx') else max(100, math.ceil(high))
            unit = units.get(key, '%')
            suffix = str(i)
            self['name' + suffix].setText(labels[key])
            self['value' + suffix].setText(show(last.get(key), unit))
            self['detail' + suffix].setText(details[key])
            limits = [show(n, unit).split(' ')[0] if unit == ' Mb/s' else show(n)
                      for n in (min(numbers), high)] if numbers else []
            span = 'MIN  %s      MAX  %s' % tuple(limits) if limits else tr('Brak pomiaru', 'No reading')
            if not history and key in ('rx', 'tx', 'cpu') and len(rows) == 1 and not numbers:
                span = tr('Czekam na kolejną próbkę…', 'Waiting for next sample…')
            self['range' + suffix].setText(span)
            self['unit' + suffix].setText('0 – %d%s' % (limit, '' if key == 'score' else unit))
            widget = self['plot' + suffix]
            if self.canvas:
                plot(widget, self.width, self.height, values, limit, COLORS[i], 50 if history else SAMPLES)
            else:
                value = last.get(key)
                widget.setValue(int(100.0 * value / limit) if valid(value) else 0)
