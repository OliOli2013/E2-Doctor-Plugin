# -*- coding: utf-8 -*-
"""One preview, one confirmation and a verified outcome per repair."""
import os

from . import plugin as p
from . import repairs
from .dashboard import Worker

L = p.L
KEYS = ('bouquets', 'cache', 'logs')


def caption(key):
    return {
        'bouquets': L('Napraw indeksy bukietów TV i radia', 'Repair TV and radio bouquet indexes'),
        'cache': L('Odbuduj uszkodzony cache Python 3', 'Rebuild damaged Python 3 caches'),
        'logs': L('Usuń stare crashlogi Enigma2 z flash', 'Remove old Enigma2 crashlogs from flash'),
    }[key]


def prepare(keys=KEYS):
    tasks = {'bouquets': repairs.bouquet_plan, 'cache': repairs.cache_plan,
             'logs': p.safe_flash_cleanup_candidates}
    plan, errors = {}, {}
    for key in keys:
        try:
            plan[key] = tasks[key]()
        except Exception as error:
            plan[key] = []
            errors[key] = str(error) or type(error).__name__
    return plan, errors


def summary(key, entries):
    if key == 'bouquets':
        changes = [new for item in entries for _, new in item['edits']]
        removed = changes.count(None)
        return L('Korekty nazw %d  •  Martwe wpisy do usunięcia %d  •  Z kopią',
                 'Name fixes %d  •  Missing entries to remove %d  •  With backup') % (len(changes) - removed, removed)
    if key == 'cache':
        return L('Pliki PYC do kompilacji ze źródła  %d', 'PYC files to compile from source  %d') % len(entries)
    size = p.format_bytes(sum(item['size'] for item in entries))
    return L('%d plików  •  %s  •  Usunięcia nie można cofnąć',
             '%d files  •  %s  •  Deletion cannot be undone') % (len(entries), size)


def describe(key, entries):
    lines = [summary(key, entries), '']
    if key == 'bouquets':
        lines.append(L('Zmiany dotyczą wyłącznie indeksów. Kopię przywrócisz w Narzędziach.',
                       'Only indexes change. Restore the backup in Tools.'))
        lines.append(L('Pomijam niejednoznaczne nazwy i indeksy bez sprawnego bukietu.',
                       'Ambiguous names and indexes without a usable bouquet are skipped.'))
        for item in entries:
            lines.extend(['', item['path']])
            for old, new in item['edits']:
                lines.append('%s  →  %s' % (old, new or L('usuń wpis', 'remove entry')))
    elif key == 'cache':
        lines.append(L('Tylko ucięte nagłówki lub błędna sygnatura. Kod wtyczek nie jest uruchamiany.',
                       'Only truncated headers or wrong signatures. Plug-in code is never executed.'))
        lines.extend(entry[2] for entry in entries)
    else:
        lines.append(L('Tylko logi starsze niż 24 godziny. Trzy najnowsze na partycji systemu zostają.',
                       'Only logs older than 24 hours. Keep the three newest on the root filesystem.'))
        lines.extend('%s   %s' % (p.format_bytes(x['size']), x['path']) for x in entries)
    return '\n'.join(lines)


def recording(session):
    try:
        if session.nav.getRecordings():
            return True
    except Exception:
        return None
    try:
        shift = session.nav.getCurrentService().timeshift()
        if shift is not None and shift.isTimeshiftActive():
            return True
    except Exception:
        return None
    return False


def execute(selected):
    # Widget callbacks and eDVBDB are deliberately absent from the I/O worker.
    lines, reload_list = [], False
    for key in KEYS:
        items = selected.get(key)
        if not items:
            continue
        lines.append(caption(key))
        try:
            if key == 'bouquets':
                count, directory = repairs.apply_bouquets(items, p.create_backup, p.record_operation)
                reload_list = True
                lines.append(L('Zweryfikowane zmiany  %d\nKopia  %s', 'Verified changes  %d\nBackup  %s')
                             % (count, directory))
            elif key == 'cache':
                fixed, errors = 0, []
                for item in items:
                    try:
                        repairs.rebuild_cache(item)
                        fixed += 1
                    except Exception as error:
                        errors.append(os.path.basename(item[0]) + '  ' + str(error))
                lines.append(L('Odbudowano %d z %d', 'Rebuilt %d of %d') % (fixed, len(items)))
                lines.extend(errors)
                if fixed:
                    p.record_operation('Cache Python 3', 'information', {'rebuilt': fixed}, False)
            else:
                removed, failed, size = p.perform_safe_flash_cleanup(items)
                lines.append(L('Usunięto %d z %d  •  Rozmiar plików %s',
                               'Removed %d of %d  •  File size %s')
                             % (len(removed), len(items), p.format_bytes(size)))
                lines.extend(failed)
                skipped = len(items) - len(removed) - len(failed)
                if skipped:
                    lines.append(L('Pominięto zmienione pliki  %d', 'Skipped changed files  %d') % skipped)
        except Exception as error:
            lines.append(L('Błąd  ', 'Error  ') + str(error))
        lines.append('')
    return '\n'.join(lines), reload_list


class RepairPlan(p.Screen):
    skin = p.premium_results_skin('E2DoctorRepairPlan')

    def __init__(self, session, keys=KEYS):
        p.Screen.__init__(self, session)
        self.worker = Worker(self)
        self.repair_keys = tuple(keys)  # Screen is a mapping; never replace keys().
        self.plan, self.errors, self.selected = {}, {}, set()
        self.started = self.applying = False
        for key in ('header_bg', 'accent', 'footer_bg'):
            self[key] = p.Label('')
        self['title'] = p.Label(L('Automatyczna naprawa', 'Automatic repair'))
        self['status'] = p.Label(L('Sprawdzam pliki…', 'Checking files…'))
        self['list'] = p.E2DoctorV2ResultList([])
        self['key_red'] = p.StaticText(L('Wróć', 'Back'))
        self['key_green'] = p.StaticText(L('Napraw wybrane', 'Repair selected'))
        self['key_yellow'] = p.StaticText(L('Podgląd plików', 'Preview files'))
        self['key_blue'] = p.StaticText(L('Odśwież', 'Refresh'))
        self['actions'] = p.ActionMap(['OkCancelActions', 'ColorActions'], {
            'cancel': self.leave, 'red': self.leave, 'ok': self.toggle, 'blue': self.refresh,
            'green': self.confirm, 'yellow': self.preview,
        }, -1)
        self.onShown.append(self.start)

    def start(self):
        if not self.started:
            self.started = True
            self.refresh()

    def leave(self):
        if not self.applying:
            self.close(False)

    def refresh(self):
        if self.worker.busy or self.applying:
            return
        self['status'].setText(L('Sprawdzam pliki…', 'Checking files…'))
        keys = self.repair_keys
        self.worker.start(lambda: prepare(keys), self.ready)

    def ready(self, result, error):
        if error:
            self.plan, self.errors, self.selected = {}, {}, set()
            self['list'].setList([])
            self['status'].setText(error)
            return
        self.plan, self.errors = result
        self.selected = {key for key, items in self.plan.items()
                         if items and key != 'logs' and key not in self.errors}
        self.render()

    def render(self):
        index = self['list'].getSelectedIndex()
        rows = []
        for key in self.repair_keys:
            items = self.plan[key]
            if key in self.errors:
                rows.append((p.STATUS_ERROR, caption(key), self.errors[key]))
            elif items:
                checked = key in self.selected
                rows.append((p.STATUS_OK if checked else p.STATUS_WARN,
                             ('[X]   ' if checked else '[  ]   ') + caption(key), summary(key, items)))
            else:
                rows.append((p.STATUS_INFO, caption(key), L('Brak plików do automatycznej zmiany',
                                                          'No eligible files')))
        self['list'].setList(rows)
        if 0 <= index < len(rows):
            self['list'].moveToIndex(index)
        text = L('OK zaznacza lub odznacza  •  Wybrano %d  •  Zielony zatwierdza plan',
                 'OK toggles items  •  Selected %d  •  Green reviews the plan') % len(self.selected)
        if self.errors:
            text += L('  •  Błędy odczytu: %d', '  •  Read failures: %d') % len(self.errors)
        elif not any(self.plan.values()):
            text = L('Brak automatycznych zmian. Pozostałe problemy sprawdź w Centrum naprawy.',
                     'No automatic changes. Check remaining issues in the Repair Centre.')
        self['status'].setText(text)

    def current(self):
        index = self['list'].getSelectedIndex()
        if self.plan and not self.worker.busy and 0 <= index < len(self.repair_keys):
            return self.repair_keys[index]
        return None

    def toggle(self):
        key = self.current()
        if key and key not in self.errors and self.plan[key]:
            self.selected.symmetric_difference_update([key])
            self.render()

    def preview(self):
        key = self.current()
        if key:
            self.session.open(p.E2DoctorTextScreen, caption(key),
                              self.errors.get(key) or describe(key, self.plan[key]),
                              L('Podgląd przed zmianą', 'Preview before changes'))

    def confirm(self):
        if self.worker.busy or self.applying:
            return
        if not self.selected:
            self['status'].setText(L('Nie wybrano zmian. Zaznacz pozycję klawiszem OK.',
                                     'No changes selected. Press OK to select an item.'))
            return
        items = [summary(key, self.plan[key]) for key in self.repair_keys if key in self.selected]
        text = L('Wykonać wybrane naprawy?', 'Run the selected repairs?') + '\n\n' + '\n\n'.join(items)
        self.session.openWithCallback(self.confirmed, p.MessageBox, text, p.MessageBox.TYPE_YESNO, default=False)

    def confirmed(self, answer):
        if not answer or not self.selected or self.worker.busy or self.applying:
            return
        busy = recording(self.session)
        if busy is not False:
            self['status'].setText(L('Trwa nagrywanie lub timeshift. Spróbuj później.',
                                     'Recording or timeshift in progress. Try later.') if busy else
                                   L('Nie można potwierdzić stanu nagrywania. Naprawa wstrzymana.',
                                     'Cannot verify recording state. Repair blocked.'))
            return
        selected = {key: self.plan[key] for key in self.selected}
        self.applying = True
        self['status'].setText(L('Naprawiam i weryfikuję pliki…', 'Repairing and verifying files…'))
        if not self.worker.start(lambda: execute(selected), self.finished):
            self.applying = False
            self['status'].setText(L('Nie uruchomiono naprawy. Odśwież plan.', 'Repair did not start. Refresh the plan.'))

    def finished(self, result, error):
        self.applying = False
        text, reload_list = (error, False) if error else result
        if reload_list:
            try:
                p.reload_bouquets_safe()
                text += L('\nPrzeładowano bukiety.', '\nBouquets reloaded.')
            except Exception as exc:
                text += L('\nPliki zapisane. Przeładuj listę ręcznie. ', '\nFiles saved. Reload the list manually. ') + str(exc)
        self.close(True, text)
