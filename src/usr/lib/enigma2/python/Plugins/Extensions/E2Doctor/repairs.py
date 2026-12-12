# -*- coding: utf-8 -*-
"""Plan and verify only known repairs. No shell, GUI or service control here."""
import hashlib
import importlib.util
import os
import re
import stat
import sys
import tempfile

from . import runtime

BASE = '/etc/enigma2'
INDEXES = ('bouquets.tv', 'bouquets.radio')
ROOTS = ('/usr/lib/enigma2/python/Plugins/Extensions', '/usr/lib/enigma2/python/Plugins/SystemPlugins')
INDEX_LIMIT = 2 * 1024 * 1024
REF = re.compile(r'^#SERVICE[ \t]+[^"\r\n]*\bFROM BOUQUET[ \t]+"([^"\r\n]+)"', re.I)
LOCAL = re.compile(r'^userbouquet\.[^/\\\x00-\x1f"]+\.(?:tv|radio)$', re.I)


def identity(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def regular(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('Not a single regular file: ' + path)
    return info


def index_text(path):
    info = regular(path)
    if info.st_size > INDEX_LIMIT:
        raise ValueError('Index too large: ' + path)
    with open(path, 'rb') as f:
        if identity(info) != identity(os.fstat(f.fileno())):
            raise ValueError('Index changed: ' + path)
        raw = f.read(INDEX_LIMIT + 1)
    if b'\x00' in raw or len(raw) != info.st_size:
        raise ValueError('Incomplete index: ' + path)
    return raw.decode('utf-8')


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def bouquet_plan():
    """Never infer an empty list or a removal from an inaccessible or linked file."""
    if not os.path.isdir(BASE):
        return []
    names = {}
    for name in os.listdir(BASE):
        if LOCAL.fullmatch(name):
            names.setdefault(name.casefold(), []).append(name)
    plan = []
    for index in INDEXES:
        path = os.path.join(BASE, index)
        try:
            before = index_text(path)
        except FileNotFoundError:
            continue
        after, edits, kept = [], [], 0
        lines = before.splitlines(True)
        for position, line in enumerate(lines):
            match = REF.match(line)
            if not match or not LOCAL.fullmatch(match.group(1)):
                after.append(line)
                continue
            name = match.group(1)
            if not name.lower().endswith(os.path.splitext(index)[1]):
                after.append(line)
                continue
            target = os.path.join(BASE, name)
            try:
                info = os.lstat(target)
            except FileNotFoundError:
                options = names.get(name.casefold(), [])
                if not options:
                    if position + 1 < len(lines) and lines[position + 1].upper().startswith('#DESCRIPTION'):
                        # Removing just the service would attach its description to another entry.
                        after.append(line)
                        continue
                    edits.append((name, None))
                    continue
                if len(options) == 1:
                    candidate = options[0]
                    item = os.lstat(os.path.join(BASE, candidate))
                    if stat.S_ISREG(item.st_mode) and item.st_size:
                        line = line[:match.start(1)] + candidate + line[match.end(1):]
                        edits.append((name, candidate))
                        kept += 1
            else:
                if stat.S_ISREG(info.st_mode) and info.st_size:
                    kept += 1
            after.append(line)
        if edits and kept:
            plan.append({'path': path, 'before': before, 'after': ''.join(after), 'edits': edits})
    return plan


def _replace(changes):
    # Revalidate the whole group, then check each file immediately before replacing it.
    for path, old, new in changes:
        if index_text(path) != old:
            raise ValueError('Changed since preview: ' + path)
    done = []
    try:
        for path, old, new in changes:
            if index_text(path) != old:
                raise ValueError('Index changed: ' + path)
            runtime.atomic_write(path, new)
            done.append((path, old, new))
            if index_text(path) != new:
                raise IOError('Verification failed: ' + path)
    except Exception as error:
        failed = []
        for path, old, new in reversed(done):
            try:
                if index_text(path) != new:
                    raise ValueError('Index changed during repair')
                runtime.atomic_write(path, old)
            except Exception:
                failed.append(path)
        if failed:
            raise RuntimeError('%s. Check backup for: %s' % (error, ', '.join(failed)))
        raise


def apply_bouquets(plan, backup, record):
    if not plan or bouquet_plan() != plan:
        raise ValueError('Lista zmieniła się od podglądu / Channel list changed since preview')
    directory, files = backup([item['path'] for item in plan], 'bukiety')
    changes = []
    for item, entry in zip(plan, files):
        if item['path'] != entry['original'] or index_text(entry['backup']) != item['before']:
            raise ValueError('Backup verification failed')
        entry['old_sha256'] = digest(item['before'])
        entry['new_sha256'] = digest(item['after'])
        changes.append((item['path'], item['before'], item['after']))
    if len(changes) != len(plan) or bouquet_plan() != plan:
        raise ValueError('Backup incomplete or list changed')
    _replace(changes)
    try:
        record('Naprawa indeksów bukietów', 'restore_files',
               {'backup_dir': directory, 'files': files, 'reload_bouquets': True}, True)
    except Exception:
        _replace([(path, new, old) for path, old, new in changes])
        raise
    return sum(len(x['edits']) for x in plan), directory


def restore_bouquets(files, backup_dir):
    changes = []
    allowed = {os.path.join(BASE, name) for name in INDEXES}
    for entry in files:
        target = entry.get('original')
        source = entry.get('backup')
        if target not in allowed or not source or not os.path.realpath(source).startswith(
                os.path.realpath(backup_dir) + os.sep):
            raise ValueError('Invalid backup path')
        allowed.remove(target)
        current, previous = index_text(target), index_text(source)
        if 'new_sha256' in entry and (digest(current) != entry['new_sha256']
                                      or digest(previous) != entry.get('old_sha256')):
            raise ValueError('Lista lub kopia uległa zmianie / List or backup changed')
        changes.append((target, current, previous))
    if not changes:
        raise ValueError('Empty backup')
    _replace(changes)
    return len(changes)


def cache_candidate(source):
    """Only this interpreter's cache, with matching regular source, never sourceless plug-ins."""
    path = importlib.util.cache_from_source(source)
    if os.path.islink(os.path.dirname(path)):
        return None
    try:
        cached, original = regular(path), regular(source)
        if not 0 < original.st_size <= 1024 * 1024:
            return None
        header = 16 if sys.version_info >= (3, 7) else 12
        with open(path, 'rb') as stream:
            magic = stream.read(4)
        if magic != importlib.util.MAGIC_NUMBER or cached.st_size <= header:
            return source, identity(original), path, identity(cached)
    except (OSError, ValueError):
        pass
    return None


def cache_plan():
    """Bound the walk to the top level of installed extension and system plug-ins."""
    bad = []
    remaining = 4096
    for root in ROOTS:
        if not os.path.isdir(root):
            continue
        for directory in sorted(os.listdir(root))[:1024]:
            folder = os.path.join(root, directory)
            if os.path.islink(folder) or not os.path.isdir(os.path.join(folder, '__pycache__')):
                continue
            for name in sorted(os.listdir(folder)):
                if not name.endswith('.py'):
                    continue
                item = cache_candidate(os.path.join(folder, name))
                if item:
                    bad.append(item)
                remaining -= 1
                if remaining <= 0 or len(bad) >= 50:
                    return bad
    return bad


def rebuild_cache(item):
    import py_compile
    source, _, path, _ = item
    directory = os.path.dirname(source)
    if (os.path.dirname(directory) not in ROOTS or os.path.islink(directory)
            or not source.endswith('.py') or cache_candidate(source) != item):
        raise ValueError('Cache changed since preview')
    old = regular(path)
    # Compilation parses the source without importing it. Replace only after success.
    with tempfile.TemporaryDirectory(prefix='.e2doctor-', dir=os.path.dirname(path)) as staging:
        new = os.path.join(staging, 'check.pyc')
        py_compile.compile(source, cfile=new, doraise=True)
        with open(new, 'rb') as f:
            if f.read(4) != importlib.util.MAGIC_NUMBER:
                raise ValueError('Invalid generated cache')
        os.chown(new, old.st_uid, old.st_gid)
        os.chmod(new, old.st_mode & 0o666)
        if cache_candidate(source) != item:
            raise ValueError('Source or cache changed during compilation')
        os.replace(new, path)
        if cache_candidate(source) is not None:
            raise IOError('Failed to verify cache')
