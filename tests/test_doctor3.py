"""Headless regression tests. All mutations are confined to temporary trees."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from test_e2doctor import p, r, BASE, Session
from E2Doctor import autofix, charts, repairs, telemetry


def finish(worker):
    deadline = time.monotonic() + 3
    while worker.busy and time.monotonic() < deadline:
        worker.poll()
        time.sleep(0.005)
    if worker.busy:
        raise AssertionError('worker timeout')


def receiver(values=None, recordings=(), timeshift=False):
    service = SimpleNamespace(
        frontendInfo=lambda: SimpleNamespace(getAll=lambda _: {}, getFrontendStatus=lambda: values),
        timeshift=lambda: SimpleNamespace(isTimeshiftActive=lambda: timeshift))
    session = Session()
    session.nav = SimpleNamespace(getCurrentService=lambda: service, getRecordings=lambda: recordings)
    return session


class TelemetryTests(unittest.TestCase):
    def test_cpu_uses_deltas_and_excludes_guest(self):
        old = telemetry.cpu_ticks('cpu  10 5 5 80 10 0 0 0 4 5\ncpu0 1')
        new = telemetry.cpu_ticks('cpu  30 5 10 145 20 0 0 0 22 12')
        self.assertEqual(old, (110, 90))
        self.assertEqual(telemetry.cpu_usage(old, new), 25)
        for previous in (None, new, (500, 300)):
            self.assertIsNone(telemetry.cpu_usage(previous, new))
        self.assertIsNone(telemetry.cpu_ticks(''))

    def test_memory_temperature_and_missing_sensors(self):
        self.assertEqual(telemetry.memory('MemTotal: 100 kB\nMemAvailable: 45 kB'), (55, 46080))
        self.assertEqual(telemetry.memory('MemTotal: 100 kB\nMemFree: 1 kB\nCached: 9 kB'), (90, 10240))
        self.assertEqual(telemetry.memory('MemTotal: 123 kB'), (None, None))
        def absent(_):
            raise OSError()
        empty = telemetry.collect(lambda _: '', absent, lambda: 10)
        values = telemetry.rates(None, empty)
        for key in ('cpu', 'rx', 'tx', 'temp', 'ram', 'flash'):
            self.assertIsNone(values[key])
        self.assertEqual(telemetry.temperatures(lambda name: '52700' if name.endswith('temp0/value') else '0')[0][1], 52.7)

    def test_interface_route_delta_and_reset(self):
        dev = 'lo: 600 0 0 0 0 0 0 0 600\neth0: 12 0 0 0 0 0 0 0 7\nwlan0: 2 0 0 0 0 0 0 0 4'
        route = 'wlan0 00000000 01010101 0003 0 0 10 00000000'
        old = {'stamp': 1, 'net': telemetry.interface_counters(dev, route)}
        self.assertEqual(old['net'], ('wlan0', 2, 4))
        new = {'stamp': 3, 'net': ('wlan0', 250002, 500004)}
        rates = telemetry.rates(old, new)
        self.assertEqual((rates['rx'], rates['tx']), (1.0, 2.0))
        for net in (('eth0', 100, 200), ('wlan0', 1, 3), None):
            self.assertIsNone(telemetry.rates(old, dict(new, net=net))['rx'])

    def test_dvb_units_missing_and_integer_lock(self):
        session = receiver({'tuner_locked': 0, 'tuner_signal_quality': 32768,
                            'tuner_signal_quality_db': 1234, 'tuner_signal_power': 65535,
                            'tuner_bit_error_rate': 0})
        data = telemetry.frontend(session)
        self.assertAlmostEqual(data['snr'], 50, places=2)
        self.assertEqual((data['db'], data['agc'], data['ber']), (12.34, 100, 0))
        for values, expected in ((None, 'INFO'), ({'tuner_locked': 0}, 'WARN'),
                                 ({'tuner_number': 2}, 'INFO'), ({'lock': 1}, 'OK')):
            results = []
            p.check_live_tuner(results, receiver(values))
            self.assertEqual(results[0]['status'], expected)
        self.assertIsNone(telemetry.frontend(receiver({'tuner_signal_quality': -1}))['snr'])

    def test_scan_history_missing_old_data_and_aggregation(self):
        items = []
        with patch.object(p, 'read_text', return_value='MemTotal: 1024000 kB\nMemAvailable: 768000 kB'):
            p.check_memory(items)
        with patch.object(telemetry, 'temperatures', return_value=[('cpu', 57), ('soc', 62)]):
            p.check_temperature(items)
        snapshot = p.compact_snapshot(items)
        self.assertEqual(snapshot['metrics'], {'ram': 25.0, 'temp': 62})
        rows = charts.history_rows([snapshot, {'score': 95}, None])
        self.assertEqual(rows[0]['score'], 95)
        self.assertNotIn('ram', rows[0])
        self.assertEqual(rows[-1]['ram'], 25)

    def test_missing_data_does_not_report_dvb_success(self):
        self.assertEqual(p.module_badge([{'status': 'INFO', 'module': 'tuners'}], 'tuners')[0], 'INFO')

    def test_dns_tls_and_tcp_failures_are_distinct(self):
        for rc, token in ((2, 'DNS'), (3, '443'), (4, 'TLS')):
            results = []
            with patch.object(p, 'run_command', return_value=(rc, '', 'test')), patch.object(sys, 'executable', '/usr/bin/enigma2'):
                p.check_network(results)
                self.assertNotIn('enigma2', r.python_command())
            self.assertIn(token, results[-1]['summary'])
            self.assertEqual(results[-1]['status'], 'WARN')

    def test_charts_layout_hd_fhd_native_and_fallback(self):
        for fhd in (True, False):
            for native in (True, False):
                layout, width, height = charts.layout(fhd, native)
                root = ET.fromstring(layout)
                sw, sh = map(int, root.attrib['size'].split(','))
                self.assertLessEqual(sw, 1920 if fhd else 1280)
                self.assertLessEqual(sh, 1080 if fhd else 720)
                for widget in root:
                    x, y = map(int, widget.attrib['position'].split(','))
                    w, h = map(int, widget.attrib['size'].split(','))
                    self.assertTrue(0 <= x < x+w <= sw and 0 <= y < y+h <= sh)
        for source in (charts.CanvasSource, None):
            with patch.object(charts, 'CanvasSource', source):
                screen = charts.Charts(Session())
                screen.paint()
                for widget in ET.fromstring(screen.skin):
                    self.assertIn(widget.get('name') or widget.get('source'), screen)
                for page in range(3):
                    screen.page = page
                    screen.paint()
                screen.close()
                self.assertFalse(screen.timer.running)

    def test_canvas_bounds_and_gaps(self):
        from e2_stubs import CanvasSource
        canvas = CanvasSource()
        for fhd in (True, False):
            _, w, h = charts.layout(fhd, True)
            charts.plot(canvas, w, h, [100, None, 0], 100, 0xabcdef, 60)
            self.assertFalse(any(op == 'line' for op, _ in canvas.draws))
            charts.plot(canvas, w, h, [100, 0] * 30, 100, 0xffc000, 60)
            self.assertTrue(any(op == 'line' for op, _ in canvas.draws))
            for op, (x, y, a, b, color) in canvas.draws:
                self.assertTrue(0 <= x < w and 0 <= y < h)
                if op == 'fill':
                    self.assertTrue(0 < a <= w-x and 0 < b <= h-y)
                else:
                    self.assertTrue(0 <= a < w and 0 <= b < h)

    def test_monitor_lifecycle_and_thread_boundaries(self):
        thread = threading.current_thread()
        def collect():
            self.assertIsNot(threading.current_thread(), thread)
            return {'stamp': 1, 'ram': 41}
        def frontend(session):
            self.assertIs(threading.current_thread(), thread)
            return {}
        with patch.object(telemetry, 'collect', side_effect=collect), patch.object(telemetry, 'frontend', side_effect=frontend):
            screen = charts.Charts(Session())
            screen.start()
            finish(screen.worker)
            self.assertEqual(screen['value1'].getText(), '41%')
            screen.toggle()
            self.assertFalse(screen.timer.running)
            screen.tick()
            self.assertFalse(screen.worker.busy)
            screen.next_page()
            screen.next_page()
            self.assertEqual(screen.page, 2)
            screen.close()
            self.assertFalse(screen.worker.alive)


def ref(name):
    return '#SERVICE 1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "' + name + '" ORDER BY bouquet\r\n'


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = self.home = Path(tmp.name)
        state = self.state = home / 'doctor'
        self.plugins = home / 'Extensions'
        self.plugins.mkdir()
        for ctx in (patch.multiple(repairs, BASE=str(home), ROOTS=(str(self.plugins),)),
                    patch.multiple(p, E2D_STATE_DIR=str(state), E2D_BACKUP_DIR=str(state/'backups'),
                                   E2D_OPERATIONS_FILE=str(state/'operations.json'),
                                   E2D_SETTINGS_FILE=str(state/'settings.json'),
                                   E2D_HISTORY_FILE=str(state/'history.json'), eDVBDB=None)):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.tv = home/'bouquets.tv'
        self.good = home/'userbouquet.AIO.tv'
        self.good.write_text('#NAME Moje kanały\n')
        self.contents = '#NAME Moje\r\n' + ref('userbouquet.aio.tv') + ref('userbouquet.missing.tv')
        self.tv.write_bytes(self.contents.encode())

    def apply(self, plan):
        return repairs.apply_bouquets(plan, p.create_backup, p.record_operation)

    def cache(self, body='raise RuntimeError("do not import")\n'):
        folder = self.plugins / 'Test'
        folder.mkdir()
        src = folder/'plugin.py'
        src.write_text(body)
        path = Path(importlib.util.cache_from_source(str(src)))
        path.parent.mkdir()
        path.write_bytes(b'bad')
        return src, path

    def test_plan_preview_preserves_bytes_and_rollback(self):
        plan = repairs.bouquet_plan()
        self.assertEqual(len(plan[0]['edits']), 2)
        self.assertNotIn('missing', plan[0]['after'])
        self.assertFalse(self.state.exists())
        self.assertEqual(self.tv.read_bytes(), self.contents.encode())
        self.assertEqual(self.apply(plan)[0], 2)
        self.assertEqual(self.tv.read_bytes(), ('#NAME Moje\r\n'+ref(self.good.name)).encode())
        self.assertEqual(repairs.bouquet_plan(), [])
        p.rollback_last_operation()
        self.assertEqual(self.tv.read_bytes(), self.contents.encode())
        self.assertIsNone(p.last_reversible_operation())

    def test_stale_index_and_new_target_abort(self):
        plan = repairs.bouquet_plan()
        new = self.home/'userbouquet.missing.tv'
        new.write_text('#NAME Recovered')
        with self.assertRaises(ValueError):
            self.apply(plan)
        new.unlink()
        self.tv.write_text('#NAME New\n')
        with self.assertRaises(ValueError):
            self.apply(plan)
        self.assertEqual(self.tv.read_text(), '#NAME New\n')

    def test_rollback_rejects_later_user_change(self):
        self.apply(repairs.bouquet_plan())
        self.tv.write_text('USER CHANGED')
        with self.assertRaises(ValueError):
            p.rollback_last_operation()
        self.assertEqual(self.tv.read_text(), 'USER CHANGED')

    def test_no_deletion_with_ambiguous_names_links_paths_or_last_entry(self):
        (self.home/'userbouquet.Aio.tv').write_text('#NAME two')
        (self.home/'userbouquet.link.tv').symlink_to('absent')
        self.tv.write_text(ref('userbouquet.aio.tv') + ref('userbouquet.link.tv') +
                           ref('userbouquet../bad.tv') + ref('userbouquet.absent.tv'))
        self.assertEqual(repairs.bouquet_plan(), [])
        self.tv.write_text(ref(self.good.name) + ref('userbouquet.aio.tv') +
                           ref('userbouquet.link.tv') + ref('userbouquet../bad.tv'))
        self.assertEqual(repairs.bouquet_plan(), [])

    def test_linked_index_or_non_utf8_not_rewritten(self):
        self.tv.write_bytes(b'\xff')
        with self.assertRaises(UnicodeError):
            repairs.bouquet_plan()
        self.tv.unlink()
        self.tv.symlink_to(self.good)
        with self.assertRaises(ValueError):
            repairs.bouquet_plan()

    def test_group_reverts_on_second_write_error(self):
        radio = self.home/'bouquets.radio'
        (self.home/'userbouquet.AIO.radio').write_text('#NAME Radio')
        radio.write_text(self.contents.replace('.tv', '.radio'))
        plan = repairs.bouquet_plan()
        self.assertEqual(len(plan), 2)
        write = r.atomic_write
        def fail(path, value):
            if path == str(radio):
                raise OSError('full')
            write(path, value)
        with patch.object(r, 'atomic_write', side_effect=fail), self.assertRaises(OSError):
            self.apply(plan)
        self.assertEqual(self.tv.read_bytes(), self.contents.encode())
        self.assertIsNone(p.last_reversible_operation())

    def test_no_unjournalled_bouquet_change(self):
        with patch.object(p, 'record_operation', side_effect=OSError('full')), self.assertRaises(OSError):
            self.apply(repairs.bouquet_plan())
        self.assertEqual(self.tv.read_bytes(), self.contents.encode())

    def test_cache_compile_never_imports_source(self):
        source, path = self.cache()
        plan = repairs.cache_plan()
        self.assertEqual(len(plan), 1)
        repairs.rebuild_cache(plan[0])
        self.assertEqual(path.read_bytes()[:4], importlib.util.MAGIC_NUMBER)
        self.assertEqual(repairs.cache_plan(), [])
        source.unlink()
        path.write_bytes(b'x')
        self.assertEqual(repairs.cache_plan(), [])

    def test_cache_rejects_changed_source_and_invalid_syntax(self):
        src, path = self.cache('bad syntax !!')
        item = repairs.cache_plan()[0]
        with self.assertRaises(Exception):
            repairs.rebuild_cache(item)
        self.assertEqual(path.read_bytes(), b'bad')
        src.write_text('value = 1')
        with self.assertRaises(ValueError):
            repairs.rebuild_cache(item)
        self.assertEqual(path.read_bytes(), b'bad')

    def test_cache_skips_symlinks(self):
        src, path = self.cache()
        path.unlink()
        path.symlink_to(src)
        self.assertEqual(repairs.cache_plan(), [])

    def test_preview_cancel_recording_and_timeshift(self):
        plan = repairs.bouquet_plan()
        for session in (Session(), receiver(recordings=['active']), receiver(timeshift=True)):
            screen = autofix.RepairPlan(session, ('bouquets',))
            screen.ready(({'bouquets': plan}, {}), None)
            screen.confirm()
            self.assertFalse(session.opened[-1][1]['default'])
            screen.confirmed(False)
            screen.confirmed(True)
            self.assertFalse(screen.worker.busy)
            self.assertEqual(self.tv.read_bytes(), self.contents.encode())
            screen.close()

    def test_real_batch_repair_and_followup_scan(self):
        self.cache()
        session = receiver()
        screen = autofix.RepairPlan(session)
        with patch.object(p, 'safe_flash_cleanup_candidates', return_value=[{'path': 'x', 'size': 1}]):
            screen.start()
            finish(screen.worker)
        self.assertEqual(screen.selected, {'bouquets', 'cache'})
        with patch.object(p, 'reload_bouquets_safe') as reload_bouquets, patch.object(p, 'perform_safe_flash_cleanup') as clean:
            screen.confirmed(True)
            finish(screen.worker)
            reload_bouquets.assert_called_once()
            clean.assert_not_called()
        self.assertTrue(screen.closed[0])
        self.assertFalse(repairs.cache_plan())
        self.assertFalse(repairs.bouquet_plan())
        dashboard = p.E2DoctorDashboard(session)
        dashboard.results = [{'title': 'Listy kanałów', 'status': 'WARN', 'summary': 'x', 'module': 'channels'}]
        with patch.object(p, 'run_all_checks', return_value=[{'title':'Listy kanałów','status':'OK','summary':'y'}]):
            dashboard.auto_closed(*screen.closed)
            finish(dashboard.worker)
        self.assertIn('94 → 100', session.opened[-1][0][-1])
        self.assertEqual(p.load_history()[0]['score'], 100)
        dashboard.close()

    def test_manual_repair_uses_same_guarded_plan(self):
        screen = p.E2DoctorQuickRepairScreen(Session(), [])
        screen.request_action('repair_bouquet_refs')
        self.assertIs(screen.session.opened[-1][0][1], autofix.RepairPlan)
        screen.close()


    def test_selective_cleanup_preserves_three_newest_changed_and_non_e2_logs(self):
        names = ['enigma2_crash_%02d.log' % i for i in range(6)] + ['user_crash_notes.log']
        paths = [self.home / name for name in names]
        for i, path in enumerate(paths):
            path.write_text('test')
            when = time.time() - (1 if i < 4 else 3) * 43200 - i
            os.utime(path, (when, when))
        link = self.home/'enigma2_crash_link.log'
        link.symlink_to(paths[-1])
        with patch.object(p, 'find_crashlogs', return_value=list(map(str, paths + [link]))), \
                patch.object(p, 'LOG_DIRS', (str(self.home),)), patch.object(p, '_is_on_root_filesystem', return_value=True):
            candidates = p.safe_flash_cleanup_candidates()
            self.assertEqual([x['path'] for x in candidates], [str(paths[4]), str(paths[5])])
            paths[4].write_text('changed')
            deleted, failed, size = p.perform_safe_flash_cleanup(candidates)
            self.assertEqual((deleted, failed, size), ([str(paths[5])], [], 4))
        self.assertTrue(link.is_symlink())
        self.assertTrue(all(path.is_file() for path in paths if path != paths[5]))

    def test_monitor_runs_outside_gui_and_stops(self):
        monitor = p.E2DoctorMonitor(Session())
        gui_thread = threading.current_thread()
        checks = []
        def check():
            checks.append(threading.current_thread())
            return []
        with patch.object(monitor, 'critical_issues', side_effect=check):
            monitor.check()
            finish(monitor.worker)
            self.assertNotEqual(checks[0], gui_thread)
            self.assertTrue(monitor.timer.running)
            monitor.close()
            self.assertFalse(monitor.timer.running)
            self.assertFalse(monitor.worker.alive)

    def test_cache_help_in_both_languages(self):
        try:
            self.cache()
            items = []
            p.check_python_cache(items)
            self.assertEqual(p.available_problem_actions(items[0])[0], 'rebuild_cache')
            for lang, word in (('pl', 'Odbuduj cache'), ('en', 'Rebuild cache')):
                p.refresh_language({'language':lang})
                self.assertIn(word, p.build_solution_text(items[0]))
        finally:
            p.refresh_language()

    def test_iptv_is_not_reported_as_unlocked_dvb(self):
        session = receiver({'tuner_locked': 0})
        session.nav.getCurrentlyPlayingServiceReference = lambda: SimpleNamespace(type=4097)
        self.assertEqual(telemetry.frontend(session), {})
        session.nav.getCurrentlyPlayingServiceReference = lambda: SimpleNamespace(type=1, getPath=lambda:'https://example.invalid/x')
        self.assertEqual(telemetry.frontend(session), {})

    def test_partial_or_malformed_history(self):
        p.save_json_file(p.E2D_HISTORY_FILE, [None, 42, {'score': 15}, {'score': 12, 'counts': {}, 'issues': [None]}])
        self.assertEqual(p.load_history(), [])
        p.save_history_snapshot([{'title': 'Temperatura', 'status':'OK', 'metrics':{'temp':53}}])
        self.assertEqual(p.load_history()[0]['metrics']['temp'], 53)

    def test_shortcuts_and_pending_selection(self):
        dashboard = p.E2DoctorDashboard(receiver())
        with patch.object(p, 'run_all_checks', return_value=[{'title':'t', 'summary':'x', 'status':'OK'}]):
            dashboard.scan()
            dashboard.open_auto()
            dashboard['dashboard'].moveToIndex(4)
            finish(dashboard.worker)
        self.assertIs(dashboard.session.opened[-1][0][1], autofix.RepairPlan)
        dashboard.open_live()
        self.assertIs(dashboard.session.opened[-1][0][0], charts.Charts)
        dashboard.close()

    def test_timer_signal_variant(self):
        class Timer:
            def __init__(self):
                self.timeout = SimpleNamespace(connect=lambda fn: fn)
            def stop(self):
                pass
            def start(self, *args):
                pass
        from E2Doctor import dashboard
        with patch.object(dashboard, 'eTimer', Timer), patch.object(charts, 'eTimer', Timer):
            screen = charts.Charts(receiver())
            self.assertIsNotNone(screen.connection)
            self.assertIsNotNone(screen.worker.connection)
            screen.close()
            self.assertIsNone(screen.worker.connection)
            self.assertIsNone(screen.connection)


class ScreenCompatibilityTests(unittest.TestCase):
    def test_repair_plan_preserves_screen_mapping_contract(self):
        for keys in (autofix.KEYS, ('bouquets',)):
            screen = autofix.RepairPlan(receiver(), keys)
            # OpenATV 7.6 calls keys() while applying the skin.
            self.assertTrue(callable(screen.keys))
            for key in screen.keys():
                self.assertIsNotNone(screen[key])
            self.assertEqual(screen.repair_keys, keys)
            screen.close()

    def test_plan_errors_cannot_be_selected(self):
        screen = autofix.RepairPlan(receiver(), ('cache',))
        screen.ready(({'cache': [('x', 'y', 'z')]}, {'cache': 'read error'}), None)
        screen.toggle()
        self.assertFalse(screen.selected)
        self.assertIn('1', screen['status'].getText())
        screen.ready(None, 'failure')
        self.assertEqual(screen.errors, {})
        screen.close()

    def test_unknown_timeshift_blocks_repair(self):
        session = receiver()
        session.nav.getCurrentService = lambda: (_ for _ in ()).throw(RuntimeError('unavailable'))
        self.assertIsNone(autofix.recording(session))


class PackageTests(unittest.TestCase):
    def test_manifest_both_formats_and_payloads(self):
        doc = json.loads((BASE/'update.json').read_text())
        data = []
        for kind in ('ipk', 'deb'):
            manifest = r.select_package(doc, kind)
            package = BASE/'releases'/manifest['download_url'].split('/')[-1]
            self.assertEqual(package.suffix, '.' + kind)
            self.assertTrue(r.verify_ipk(str(package), manifest))
            members = r.read_ar_members(str(package))
            data.append(members['data.tar.gz'])
            with tarfile.open(fileobj=io.BytesIO(members['data.tar.gz'])) as archive:
                files = {path.relative_to(BASE/'src').as_posix() for path in (BASE/'src').rglob('*')
                         if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.pyo')}
                self.assertEqual({name[2:] for name in archive.getnames()}, files)
                for name in files:
                    self.assertEqual(archive.extractfile('./'+name).read(), (BASE/'src'/name).read_bytes())
        self.assertEqual(data[0], data[1])

    def test_manager_selection_and_fail_closed(self):
        for manager, kind in (('opkg','ipk'), ('dpkg','deb'), ('other',None)):
            with patch.object(r.shutil, 'which', side_effect=lambda name: name if name == manager else None):
                self.assertEqual(r.package_kind(), kind)
                if kind:
                    self.assertEqual(r.install_command(kind, '/tmp/x.'+kind)[0], manager)
                    with self.assertRaises(ValueError):
                        r.install_command(kind, '/tmp/x.invalid')
                results = []
                p.check_opkg(results)
                self.assertNotEqual(results[0]['status'], 'ERROR')
        doc = json.loads((BASE/'update.json').read_text())
        for key, value in (('deb_url', doc['download_url']), ('deb_url','https://github.com/x'),
                           ('deb_sha256','bad'), ('min_python',4)):
            with self.assertRaises(ValueError):
                r.select_package(dict(doc, **{key:value}), 'deb')

    def test_bootstrap_simulated_opkg_and_dpkg(self):
        embedded = (BASE/'installer.sh').read_text().split("<<'E2DOCTOR_PY'\n", 1)[1].split('\nE2DOCTOR_PY')[0]
        self.assertIn((Path(p.PLUGIN_PATH)/'runtime.py').read_text().split("if __name__ == '__main__':")[0], embedded)
        doc = json.loads((BASE/'update.json').read_text())
        for manager, kind in (('opkg','ipk'), ('dpkg','deb')):
            env = {'__name__': 'test_installer'}
            exec(compile(embedded, 'installer.sh', 'exec'), env)
            def download(url, path, *args):
                asset = BASE/'releases'/url.rsplit('/',1)[1] if not url.endswith('update.json') else BASE/'update.json'
                Path(path).write_bytes(asset.read_bytes())
            calls = []
            def run(args, timeout):
                calls.append(args)
                return 0, 'Package: %s\nVersion: %s\nStatus: install ok installed' % (r.PACKAGE, doc['version']), ''
            env.update(download=download, run_command=run, package_kind=lambda:kind)
            with patch.object(env['signal'], 'alarm'), patch('builtins.print'):
                env['install']()
            self.assertEqual(calls[0][0], manager)
            self.assertTrue(calls[0][-1].endswith('.' + kind))
            self.assertEqual(calls[-1][-1], r.PACKAGE)

    def test_gui_installs_matching_package_only(self):
        doc = json.loads((BASE/'update.json').read_text())
        for manager, kind in (('opkg','ipk'), ('dpkg','deb')):
            calls = []
            with patch.object(r, 'package_kind', return_value=kind), patch.object(p, 'process_running', return_value=False):
                screen = p.E2DoctorUpdateScreen(receiver())
                screen.install_manifest = r.select_package(doc, kind)
                path = BASE/'releases'/screen.install_manifest['download_url'].split('/')[-1]
                Path(screen.temp_ipk).write_bytes(path.read_bytes())
                with patch.object(screen, '_new_console', return_value=SimpleNamespace(execute=lambda cmd:calls.append(cmd))):
                    screen.start_install()
                self.assertTrue(calls[0].startswith(manager + ' '))
                self.assertTrue(calls[0].endswith('.' + kind))
                screen.close()

    def test_checksum_file(self):
        for line in (BASE/'SHA256SUMS.txt').read_text().splitlines():
            sha, name = line.split('  ')
            self.assertEqual(hashlib.sha256((BASE/name).read_bytes()).hexdigest(), sha)

    def test_iptv_redaction(self):
        self.assertNotIn('NeverPrint', r.redact('1:0:0:http%3a//server/live/user/NeverPrint/stream.ts'))
