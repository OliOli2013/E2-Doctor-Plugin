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
