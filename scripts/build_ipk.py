#!/usr/bin/env python3
"""Build matching IPK / DEB files and standalone installer without receiver commands."""
import ast
import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
PLUGIN = SRC / 'usr/lib/enigma2/python/Plugins/Extensions/E2Doctor'
RELEASES = ROOT / 'releases'
BASE = 'https://raw.githubusercontent.com/OliOli2013/E2-Doctor-Plugin/main/releases/'


def archive(files):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.USTAR_FORMAT) as tar:
        for name, (data, mode) in files.items():
            entry = tarfile.TarInfo('./' + name)
            entry.size = len(data)
            entry.mode = mode
            entry.uid = entry.gid = entry.mtime = 0
            tar.addfile(entry, io.BytesIO(data))
    result = io.BytesIO()
    with gzip.GzipFile(fileobj=result, mode='wb', mtime=0, compresslevel=9) as output:
        output.write(raw.getvalue())
    return result.getvalue()


def ar_member(name, data):
    header = ('%-16s%-12s%-6s%-6s%-8s%-10s' + chr(96) + '\n') % (
        name + '/', 0, 0, 0, '100644', len(data))
    assert len(header) == 60
    return header.encode('ascii') + data + (b'\n' if len(data) % 2 else b'')


def bootstrap():
    common = (PLUGIN / 'runtime.py').read_text(encoding='utf-8').split("if __name__ == '__main__':")[0]
    program = common + (ROOT / 'packaging/installer.py').read_text(encoding='utf-8')
    ast.parse(program, feature_version=(3, 5))
    script = """#!/bin/sh
set -eu
command -v python3 >/dev/null 2>&1 || { echo 'E2 Doctor wymaga Python 3.'; exit 1; }
python3 - <<'E2DOCTOR_PY'
""" + program + 'E2DOCTOR_PY\n'
    (ROOT / 'installer.sh').write_text(script, encoding='utf-8')


def build():
    init = (PLUGIN / '__init__.py').read_text(encoding='utf-8')
    version = re.search(r'PLUGIN_VERSION = "([^"]+)"', init)[1]
    build_id = re.search(r'PLUGIN_BUILD = "([^"]+)"', init)[1]
    date = datetime.datetime.strptime(build_id.split('-')[0], '%Y%m%d').date().isoformat()
    for path in list(SRC.rglob('*.py')) + [SRC / 'usr/bin/e2doctor-report']:
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path), feature_version=(3, 5))
    files = {}
    for path in sorted(SRC.rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.pyo'):
            mode = 0o755 if path.name == 'e2doctor-report' else 0o644
            files[path.relative_to(SRC).as_posix()] = (path.read_bytes(), mode)
    payload = archive(files)
    control = (ROOT / 'packaging/control/control').read_text(encoding='utf-8')
    control = re.sub(r'^Version:.*$', 'Version: ' + version, control, flags=re.M)
    control += 'Installed-Size: %d\n' % ((sum(len(d) for d, mode in files.values()) + 1023) // 1024)
    checks = ''.join(hashlib.md5(data).hexdigest() + '  ' + name + '\n' for name, (data, mode) in files.items())
    RELEASES.mkdir(exist_ok=True)
    manifest = json.loads((ROOT / 'update.json').read_text(encoding='utf-8'))
    manifest.update(version=version, build=build_id, release_date=date, min_python=3, min_python_minor=5)
    products = []
    for kind in ('ipk', 'deb'):
        header = control
        if kind == 'deb':
            header = re.sub(r'^Depends:.*$', 'Depends: python3 (>= 3.5) | python3-core (>= 3.5)', header, flags=re.M)
            header = header.replace('Section: extra', 'Section: utils')
        controls = {'control': (header.encode('utf-8'), 0o644), 'md5sums': (checks.encode('utf-8'), 0o644),
                    'postinst': ((ROOT / 'packaging/control/postinst').read_bytes(), 0o755)}
        members = [('debian-binary', b'2.0\n'), ('control.tar.gz', archive(controls)), ('data.tar.gz', payload)]
        package = b'!<arch>\n' + b''.join(ar_member(name, data) for name, data in members)
        path = RELEASES / ('enigma2-plugin-extensions-e2doctor_%s_all.%s' % (version, kind))
        path.write_bytes(package)
        products.append(path)
        # Keep the top-level IPK fields readable by older versions of the updater.
        manifest['download_url' if kind == 'ipk' else 'deb_url'] = BASE + path.name
        manifest['sha256' if kind == 'ipk' else 'deb_sha256'] = hashlib.sha256(package).hexdigest()
    bootstrap()
    (ROOT / 'update.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    products.extend((ROOT / 'installer.sh', ROOT / 'update.json'))
    sums = ''.join(hashlib.sha256(path.read_bytes()).hexdigest() + '  ' + path.relative_to(ROOT).as_posix() + '\n'
                   for path in products)
    (ROOT / 'SHA256SUMS.txt').write_text(sums, encoding='ascii')
    print(sums, end='')


if __name__ == '__main__':
    build()
