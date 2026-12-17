#!/bin/sh
set -eu
command -v python3 >/dev/null 2>&1 || { echo 'E2 Doctor wymaga Python 3.'; exit 1; }
python3 - <<'E2DOCTOR_PY'
# -*- coding: utf-8 -*-
"""Bounded I/O helpers; no Enigma2 dependencies. Python 3.5+."""
import ast
import hashlib
import json
import os
import re
import signal
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import tarfile
import io
from urllib.parse import urlparse
try:
    import ssl
    from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
except ImportError:
    ssl = None
    HTTPRedirectHandler = object

MAX_IPK = 32 * 1024 * 1024
ALLOWED_HOSTS = {'raw.githubusercontent.com', 'github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com'}


RELEASE_BASE = 'https://raw.githubusercontent.com/OliOli2013/E2-Doctor-Plugin/main/releases/'
PACKAGE = 'enigma2-plugin-extensions-e2doctor'


def python_command():
    # In embedded Python sys.executable may name the receiver application.
    interpreter = shutil.which('python3')
    if not interpreter:
        raise RuntimeError('Brak programu python3 / python3 executable missing')
    return interpreter


def package_kind():
    if shutil.which('opkg'):
        return 'ipk'
    if shutil.which('dpkg'):
        return 'deb'
    return None


def select_package(manifest, kind):
    if kind not in ('ipk', 'deb'):
        raise ValueError('Brak OPKG lub dpkg / No supported package manager')
    if not isinstance(manifest, dict):
        raise ValueError('Invalid manifest')
    if sys.version_info[:2] < (int(manifest.get('min_python', 3)), int(manifest.get('min_python_minor', 5))):
        raise ValueError('Unsupported Python version')
    selected = dict(manifest)
    if kind == 'deb':
        selected['download_url'] = manifest.get('deb_url')
        selected['sha256'] = manifest.get('deb_sha256')
    for key in ('version', 'build', 'download_url', 'sha256'):
        if not isinstance(selected.get(key), str) or not selected[key].strip():
            raise ValueError('Missing field for %s: %s' % (kind, key))
    if not re.fullmatch(r'\d+(?:\.\d+)*(?:-r?\d+)?', selected['version']):
        raise ValueError('Invalid update version')
    expected = RELEASE_BASE + PACKAGE + '_' + selected['version'] + '_all.' + kind
    if selected['download_url'] != expected or not re.fullmatch(r'[0-9a-fA-F]{64}', selected['sha256']):
        raise ValueError('Invalid package URL or SHA-256')
    selected['kind'] = kind
    return selected


def install_command(kind, path):
    if kind != package_kind() or not path.endswith('.' + kind):
        raise ValueError('Package manager mismatch')
    return ['dpkg', '-i', path] if kind == 'deb' else ['opkg', 'install', path]



def installed_identity(plugin_path, kind=None):
    """Read installed source metadata and exact package state without importing cached code."""
    try:
        with open(os.path.join(plugin_path, '__init__.py'), encoding='utf-8') as source:
            tree = ast.parse(source.read(32768))
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in ('PLUGIN_VERSION', 'PLUGIN_BUILD'):
                        values[target.id] = ast.literal_eval(node.value)
        version, build = values.get('PLUGIN_VERSION'), values.get('PLUGIN_BUILD')
        if not isinstance(version, str) or not isinstance(build, str):
            return None
        kind = kind or package_kind()
        if kind not in ('ipk', 'deb'):
            return None
        query = ['dpkg', '-s', PACKAGE] if kind == 'deb' else ['opkg', 'status', PACKAGE]
        code, result, _ = run_command(query, timeout=5)
        if code:
            return None
        for record in re.split(r'\n\s*\n', result.strip()):
            fields = {}
            for line in record.splitlines():
                if ':' in line and not line.startswith((' ', '\t')):
                    key, val = line.split(':', 1)
                    fields[key.lower()] = val.strip()
            state = fields.get('status', '').split()
            if (fields.get('package') == PACKAGE and fields.get('version') == version and
                    len(state) == 3 and state[0] in ('install', 'hold') and
                    state[1] in ('ok', 'user') and state[2] == 'installed'):
                return (version, build)
    except (OSError, ValueError, SyntaxError, TypeError):
        pass
    return None


def atomic_write(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix='.e2doctor-', dir=parent)
    try:
        if os.path.exists(path):
            info = os.stat(path)
            os.fchmod(fd, stat.S_IMODE(info.st_mode))
            try:
                os.fchown(fd, info.st_uid, info.st_gid)
            except PermissionError:
                pass
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            fd = None
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        if fd is not None:
            os.close(fd)
        if os.path.exists(temporary):
            os.unlink(temporary)


def run_command(command, timeout=8):
    # Temporary files avoid unbounded PIPE buffering from verbose commands.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = None
        try:
            process = subprocess.Popen(command, shell=isinstance(command, str), stdout=out, stderr=err,
                                       start_new_session=True, close_fds=True)
            process.wait(timeout=timeout)
            code = process.returncode
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass
            process.wait()
            return 124, '', 'Timeout / przekroczono limit czasu'
        except Exception as error:
            return 255, '', str(error)
        values = []
        for handle in (out, err):
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 256 * 1024))
            values.append(handle.read().decode('utf-8', 'replace').strip())
        return code, values[0], values[1]


def broken_package_status(value):
    parts = value.split()
    if len(parts) != 3:
        return True
    want, flag, state = parts
    return flag != 'ok' or state not in ('installed', 'not-installed', 'config-files') or (want == 'install' and state != 'installed')


def installed_names(packages):
    names = set()
    for item in packages:
        if item.get('status', '').split()[-1:] != ['installed']:
            continue
        if item.get('package'):
            names.add(item['package'])
        for provided in item.get('provides', '').split(','):
            name = re.sub(r'\([^)]*\)', '', provided).strip()
            if name:
                names.add(name)
    return names


def read_ar_members(path):
    if os.path.getsize(path) > MAX_IPK:
        raise ValueError('IPK exceeds 32 MiB analysis limit')
    result = {}
    with open(path, 'rb') as stream:
        if stream.read(8) != b'!<arch>\n':
            raise ValueError('Invalid IPK/ar header')
        while True:
            header = stream.read(60)
            if not header:
                break
            if len(header) != 60 or header[58:] != b'`\n':
                raise ValueError('Truncated IPK member header')
            size = int(header[48:58].strip())
            if size < 0 or size > MAX_IPK:
                raise ValueError('Invalid IPK member size')
            name = header[:16].decode('ascii').strip().rstrip('/')
            if name in result:
                raise ValueError('Duplicate IPK member')
            data = stream.read(size)
            if len(data) != size or (size % 2 and len(stream.read(1)) != 1):
                raise ValueError('Truncated IPK member')
            result[name] = data
            if len(result) > 8:
                raise ValueError('Too many IPK members')
    if result.get('debian-binary') != b'2.0\n':
        raise ValueError('Unsupported IPK format')
    return result


def tar_members(archive):
    members = []
    total = 0
    for member in archive:
        total += member.size
        if len(members) >= 10000 or total > 128 * 1024 * 1024:
            raise ValueError('Archive exceeds analysis limit (10000 entries / 128 MiB)')
        if member.name.startswith('/') or '..' in member.name.split('/'):
            raise ValueError('Unsafe archive path: ' + member.name)
        if member.isdev() or member.isfifo():
            raise ValueError('Unsupported special file: ' + member.name)
        if member.islnk() or member.issym():
            if member.linkname.startswith('/') or '..' in member.linkname.split('/'):
                raise ValueError('External archive link: ' + member.name)
        members.append(member)
    return members


def valid_url(url):
    try:
        parsed = urlparse(url)
        return parsed.scheme == 'https' and parsed.hostname in ALLOWED_HOSTS and parsed.port in (None, 443) and not parsed.username and not parsed.password
    except (ValueError, TypeError):
        return False


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not valid_url(newurl):
            raise ValueError('Unsafe update redirect')
        return HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)


def download(url, path, limit=MAX_IPK):
    if ssl is None:
        raise RuntimeError('HTTPS support unavailable')
    if not valid_url(url):
        raise ValueError('Invalid update URL')
    opener = build_opener(HTTPSHandler(context=ssl.create_default_context()), SafeRedirect())
    req = Request(url, headers={'User-Agent': 'E2Doctor/3.1.0', 'Cache-Control': 'no-cache'})
    with opener.open(req, timeout=15) as response, open(path, 'wb') as output:
        total = 0
        while True:
            block = response.read(65536)
            if not block:
                break
            total += len(block)
            if total > limit:
                raise ValueError('Download exceeds size limit')
            output.write(block)


def verify_ipk(path, manifest):
    if os.path.islink(path):
        raise ValueError('IPK must not be a symlink')
    with open(path, 'rb') as stream:
        actual = hashlib.sha256(stream.read(MAX_IPK + 1)).hexdigest()
    if actual != str(manifest.get('sha256', '')).strip().lower():
        raise ValueError('SHA-256 mismatch')
    members = read_ar_members(path)
    control_name = next((x for x in members if x.startswith('control.tar')), None)
    if control_name is None or not any(x.startswith('data.tar') for x in members):
        raise ValueError('Missing IPK archives')
    with tarfile.open(fileobj=io.BytesIO(members[control_name]), mode='r:*') as archive:
        controls = [x for x in tar_members(archive) if x.name in ('control', './control') and x.isfile()]
        if len(controls) != 1 or controls[0].size > 65536:
            raise ValueError('Invalid package control')
        fields = dict(line.split(':', 1) for line in archive.extractfile(controls[0]).read().decode('utf-8').splitlines() if ':' in line and not line.startswith(' '))
    if fields.get('Package', '').strip() != 'enigma2-plugin-extensions-e2doctor':
        raise ValueError('Wrong update package name')
    if fields.get('Version', '').strip() != str(manifest['version']):
        raise ValueError('Package and manifest version mismatch')
    if fields.get('Architecture', '').strip() != 'all':
        raise ValueError('Unexpected update architecture')
    return True


def redact(text):
    text = re.sub(r'(?i)(https?://)[^/\s:@]+:[^/\s@]+@', r'\1[REDACTED]@', text)
    keys = 'password|pass' + 'wd|token|api_key|apikey|secret|authorization'
    text = re.sub(r'(?i)((?:%s)\s*[=:]\s*)[^\s&;,]+' % keys, r'\1[REDACTED]', text)
    text = re.sub(r'(?i)https?%3a(?:%2f|/){2}\S+', '[REDACTED]', text)
    text = re.sub(r'(?i)(https?://[^/\s]+/(?:live|movie|series)/)[^/\s]+/[^/\s]+/', r'\1[REDACTED]/[REDACTED]/', text)
    return text


# Appended to the shared runtime by scripts/build_ipk.py for standalone installation.
def install():
    kind = package_kind()
    if not kind:
        raise RuntimeError('Nie znaleziono OPKG ani dpkg.')
    signal.alarm(90)
    with tempfile.TemporaryDirectory(prefix='e2doctor-installer-') as directory:
        manifest_path = os.path.join(directory, 'update.json')
        download(RELEASE_BASE.rsplit('releases/', 1)[0] + 'update.json', manifest_path, 131072)
        with open(manifest_path, encoding='utf-8') as source:
            manifest = select_package(json.load(source), kind)
        path = os.path.join(directory, 'update.' + kind)
        print('Pobieranie E2 Doctor %s (%s)' % (manifest['version'], kind.upper()), flush=True)
        download(manifest['download_url'], path)
        verify_ipk(path, manifest)
        signal.alarm(0)
        print('Potwierdzono sumę SHA-256, nazwę i wersję paczki. Instaluję…', flush=True)
        # Never kill a running package transaction on a fixed download deadline.
        code, out, err = run_command(install_command(kind, path), timeout=None)
        if out:
            print(redact(out), flush=True)
        if err:
            sys.stderr.write(redact(err) + '\n')
        query = ['dpkg', '-s', PACKAGE] if kind == 'deb' else ['opkg', 'status', PACKAGE]
        status_code, status, status_err = run_command(query, timeout=20)
        fields = {}
        for line in status.splitlines():
            if ':' in line and not line.startswith(' '):
                key, value = line.split(':', 1)
                fields[key.lower()] = value.strip()
        if (status_code or fields.get('package') != PACKAGE or fields.get('version') != manifest['version']
                or fields.get('status') not in ('install ok installed', 'hold ok installed')):
            raise RuntimeError('Nie potwierdzono instalacji. Kod %s. %s' %
                               (code, redact(status_err or err or status or out)))
        if code:
            print('Instalator zwrócił kod %s. Wersja E2 Doctor jest poprawna. Sprawdź komunikaty menedżera pakietów.' % code)
        print('Zainstalowano E2 Doctor %s. Uruchom ponownie GUI Enigma2.' % manifest['version'])


if __name__ == '__main__':
    try:
        install()
    except Exception as error:
        sys.stderr.write('BŁĄD  ' + str(error) + '\n')
        sys.exit(1)
E2DOCTOR_PY
