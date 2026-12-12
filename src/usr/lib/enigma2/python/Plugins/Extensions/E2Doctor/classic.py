# -*- coding: utf-8 -*-
"""One dashboard controller. File checks run on a worker, Enigma calls stay on the GUI thread."""
from . import plugin as p
from .dashboard import Worker

L = p.L


class E2DoctorDashboard(p.Screen):
    skin = p.dashboard_skin_22()

    def __init__(self, session):
        p.Screen.__init__(self, session)
        self.results = []
        self.pending = None
        self._scan_started = False
        self.scanning = False
        self.recheck = None
        self.worker = Worker(self)
        for name in (
            'header_bg', 'top_glow', 'accent', 'logo_panel', 'logo_line', 'score_bg', 'score_top',
            'ok_bg', 'ok_line', 'info_bg', 'info_line', 'warn_bg', 'warn_line', 'error_bg', 'error_line',
            'recommend_bg', 'recommend_line', 'footer_bg', 'brand_badge', 'subtitle', 'change',
            'score_title', 'score_grade', 'recommendation', 'footer'
        ):
            self[name] = p.Label('')
        for key in ('ok', 'info', 'warn', 'error'):
            self[key + '_count'] = p.Label('0')
            self[key + '_label'] = p.Label('')
        for key in ('red', 'green', 'yellow', 'blue'):
            self['key_' + key] = p.StaticText('')
        self['logo'] = p.Pixmap()
        self['title'] = p.Label('E2 Doctor ' + p.PLUGIN_VERSION)
        self['score_value'] = p.Label('—/100')
        self['score_bar'] = p.ProgressBar()
        self['score_bar'].setValue(0)
        self['dashboard'] = p.E2DoctorDashboardList([])
        self['actions'] = p.ActionMap(
            ['OkCancelActions', 'ColorActions', 'MenuActions', 'InfoActions', 'NumberActions'],
            {'cancel': self.close, 'blue': self.close, 'red': self.scan, 'ok': self.open_selected,
             'green': self.open_selected, 'yellow': self.save_report, 'menu': self.open_settings,
             'info': self.open_tools, '0': self.open_update, '1': self.open_live, '2': self.open_auto}, -1)
        p.apply_dashboard_language(self)
        self.onShown.append(self.first_show)

    def first_show(self):
        if not self._scan_started and self.settings.get('auto_scan', True):
            self.scan()

    def refresh_dashboard(self):
        index = self['dashboard'].getSelectedIndex()
        p.refresh_modules(self)
        if index >= 0:
            self['dashboard'].moveToIndex(index)

    def update_summary(self, change=None):
        p.update_scan_summary(self, change)

    def scan(self):
        if self.worker.busy:
            return
        self._scan_started = self.scanning = True
        self['change'].setText(L('Trwa diagnostyka…', 'Scanning…'))
        self['key_red'].setText(L('Skanowanie…', 'Scanning…'))
        self['recommendation'].setText(L('Możesz otworzyć wykresy klawiszem 1 lub wyjść klawiszem EXIT.',
                                         'Press 1 for live charts or EXIT to close the panel.'))
        self.previous_history = p.load_history()
        worker = self.worker
        worker.start(lambda: p.run_all_checks(progress=worker.notify, cancel=worker.cancel),
                     self.scan_done, self.scan_progress)

    def scan_progress(self, index, total, name):
        self['change'].setText(L('Etap %d / %d', 'Step %d / %d') % (index + 1, total))

    def scan_done(self, results, error):
        self.scanning = False
        self['key_red'].setText(L('Skanuj', 'Scan'))
        check, self.recheck = self.recheck, None
        if error:
            self.pending = None
            self['change'].setText(L('Błąd diagnostyki  ', 'Scan failed  ') + error)
            if check:
                self.session.open(p.E2DoctorTextScreen, L('Wynik naprawy', 'Repair results'), check[1] + '\n' + error)
            return
        self.results = results
        p.check_live_tuner(self.results, self.session)
        p.assign_modules(self.results)
        previous = self.previous_history[0] if self.previous_history else None
        current = p.compact_snapshot(self.results)
        change = p.compare_snapshots(current, previous)
        try:
            p.save_history_snapshot(self.results, force=bool(check))
        except Exception as exc:
            change = L('Nie zapisano historii  ', 'History not saved  ') + str(exc)
        self.update_summary(change)
        self.refresh_dashboard()
        callback, self.pending = self.pending, None
        if check:
            before, report = check
            headline = L('Wynik przed i po  %d → %d / 100', 'Score before and after  %d → %d / 100') % (
                before['score'], current['score'])
            details = [report, '', p.compare_snapshots(current, before), '',
                       L('Pozostałe ostrzeżenia i błędy', 'Remaining warnings and errors')]
            details.extend(p.translate_text(x['title']) + '  —  ' + p.translate_text(x['summary'])
                           for x in current['issues'])
            if not current['issues']:
                details.append(L('Brak', 'None'))
            self.session.open(p.E2DoctorTextScreen, L('Wynik naprawy', 'Repair results'),
                              '\n'.join(details), headline)
        elif callback:
            callback()

    def selected_key(self):
        index = self['dashboard'].getSelectedIndex()
        if 0 <= index < len(p.DASHBOARD_MODULES):
            return p.DASHBOARD_MODULES[index][0]

    def open_selected(self):
        self.open_module(self.selected_key())

    def open_live(self):
        if not self.pending and not self.recheck:
            from .charts import Charts
            self.session.open(Charts)

    def open_auto(self):
        self.open_module('auto')

    def after_scan(self, callback):
        if self.scanning or not self.results:
            if not self.recheck and (self.scanning or not self.worker.busy):
                self.pending = callback
                self['recommendation'].setText(L('Wybrana opcja otworzy się po skanie.',
                                                 'The selection will open after the scan.'))
                self.scan()
            return True
        return False

    def open_module(self, key):
        if key == 'live':
            return self.open_live()
        if not key:
            return
        if key not in ('py3', 'update', 'history', 'ipk', 'tools') and self.after_scan(lambda: self.open_module(key)):
            return
        if self.worker.busy:
            return
        if key == 'auto':
            from .autofix import RepairPlan
            self.session.openWithCallback(self.auto_closed, RepairPlan)
        elif key == 'repair':
            self.session.openWithCallback(self.changed, p.E2DoctorQuickRepairScreen, self.results)
        elif key == 'history':
            self.session.open(p.E2DoctorHistoryScreen)
        elif key == 'py3':
            self['change'].setText(L('Trwa analiza zgodności…', 'Checking compatibility…'))
            self.worker.start(p.python3_compatibility_report, self.compatibility_done)
        elif key == 'ipk':
            self.session.open(p.E2DoctorIPKBrowser)
        elif key == 'tools':
            self.open_tools()
        elif key == 'update':
            self.open_update()
        else:
            selected = p.module_results(self.results, key)
            if selected:
                self.session.openWithCallback(self.changed, p.E2DoctorResultsScreen, p.module_title_23(key), selected)
            else:
                self.session.open(p.MessageBox, L('Brak wyników dla tego modułu.', 'No results for this module.'),
                                  p.MessageBox.TYPE_INFO, timeout=5)

    def auto_closed(self, changed=False, report=''):
        if changed:
            self.recheck = (p.compact_snapshot(self.results), report)
            self.scan()

    def changed(self, changed=False):
        if changed:
            self.scan()

    def compatibility_done(self, text, error):
        self['change'].setText(L('Analiza zakończona', 'Analysis complete'))
        if error:
            self.session.open(p.MessageBox, error, p.MessageBox.TYPE_ERROR)
        else:
            self.session.open(p.E2DoctorTextScreen, L('Zgodność Python 3', 'Python 3 compatibility'), text)

    def save_report(self):
        if self.after_scan(self.save_report) or self.worker.busy:
            return
        self['change'].setText(L('Zapisywanie raportu…', 'Saving report…'))
        results = self.results
        self.worker.start(lambda: p.make_report(results), self.report_done)

    def report_done(self, path, error):
        self['change'].setText(L('Błąd zapisu', 'Save failed') if error else L('Zapis zakończony', 'Save complete'))
        self.session.open(p.MessageBox, error or L('Raport zapisano:\n', 'Report saved:\n') + path,
                          p.MessageBox.TYPE_ERROR if error else p.MessageBox.TYPE_INFO)

    def open_tools(self):
        if not self.worker.busy:
            self.session.openWithCallback(self.changed, p.E2DoctorTools)

    def open_settings(self):
        if not self.worker.busy:
            self.session.openWithCallback(self.settings_closed, p.E2DoctorSettingsScreen)

    def settings_closed(self, changed=False):
        if changed:
            p.apply_dashboard_language(self)

    def open_update(self):
        if not self.worker.busy:
            self.session.open(p.E2DoctorUpdateScreen)
