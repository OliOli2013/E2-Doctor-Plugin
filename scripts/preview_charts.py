#!/usr/bin/env python3
"""Render the plugin skin and native Canvas commands to PNG using labelled test readings."""
import datetime
from pathlib import Path
import math
import random
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_e2doctor import p, Session
from E2Doctor.charts import Charts

FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'


def draw(screen):
    root = ET.fromstring(screen.skin)
    def pair(values):
        return tuple(map(int, values.split(',')))
    image = Image.new('RGB', pair(root.attrib['size']), root.attrib['backgroundColor'])
    draw = ImageDraw.Draw(image)
    for node in root:
        cfg = node.attrib
        name = cfg.get('name') or cfg.get('source')
        x, y = pair(cfg['position'])
        w, h = pair(cfg['size'])
        component = screen[name]
        if not getattr(component, 'visible', True):
            continue
        if 'backgroundColor' in cfg:
            draw.rectangle((x, y, x + w - 1, y + h - 1), fill=cfg['backgroundColor'])
        if name.startswith('plot'):
            for op, (a, b, c, d, color) in component.draws:
                if op == 'fill':
                    draw.rectangle((x+a, y+b, x+a+c-1, y+b+d-1), fill='#%06x' % color)
                else:
                    draw.line((x+a, y+b, x+c, y+d), fill='#%06x' % color)
        elif component.getText():
            font = ImageFont.truetype(FONT, int(cfg['font'].split(';')[1]))
            text = component.getText()
            length = draw.textlength(text, font)
            if length > w:
                raise ValueError('Overflow %s: %s (%d > %d)' % (name, text, length, w))
            x += int({'left': 0, 'center': .5, 'right': 1}[cfg['halign']] * (w - length))
            draw.text((x, y + h // 2), text, font=font, anchor='lm', fill=cfg['foregroundColor'])
    return image


def examples():
    rng = random.Random(12)
    start = datetime.datetime(2026, 12, 12, 19, 20)
    samples = []
    for i in range(60):
        load = 17 + 9 * math.sin(i / 4) + rng.randint(-7, 7)
        if i in (12, 13, 30, 31, 32, 46, 47):
            load += 53
        samples.append(dict(
            time=(start + datetime.timedelta(seconds=i * 2)).strftime('%H:%M:%S'),
            cpu=load, ram=43 + 0.2*i + 4*math.sin(i / 6) + rng.random()*2, ram_free=424*1024**2,
            temp=52 + int(i/8) + rng.randint(-1, 1), flash=37.6, flash_free=1206*1024**2,
            net=('eth0', 0, 0), rx=3 + (i % 7)**2 * 0.4 + rng.random()*4,
            tx=0.16 + rng.random()*0.35 + (0.32 if i % 12 == 0 else 0),
            snr=84 + rng.randint(-3, 3) - max(0, 15-abs(28-i)*3), db=13.7,
            agc=72 + rng.randint(-2, 2), lock=True, ber=0))
    return samples


if __name__ == '__main__':
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'docs'
    screen = Charts(Session())
    screen.samples.extend(examples())
    for i, name in enumerate(('system', 'network')):
        screen.page = i
        screen.paint()
        screen['scope'].setText('Dane przykładowe     /     ' + screen['scope'].getText())
        draw(screen).save(out / ('charts-%s-3.1.0.png' % name))
    screen.close()
