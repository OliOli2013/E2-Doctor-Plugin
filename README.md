# E2 Doctor 3.1.1

**Diagnostyka Enigma2 po polsku i angielsku.** Sprawdź obciążenie tunera podczas oglądania telewizji, przejrzyj plan napraw i porównaj wynik przed zmianami i po nich. Autor Paweł Pawełek.

[**Pobierz IPK 3.1.1**](https://raw.githubusercontent.com/OliOli2013/E2-Doctor-Plugin/main/releases/enigma2-plugin-extensions-e2doctor_3.1.1_all.ipk) · [**Pobierz DEB 3.1.1**](https://raw.githubusercontent.com/OliOli2013/E2-Doctor-Plugin/main/releases/enigma2-plugin-extensions-e2doctor_3.1.1_all.deb) · [Sumy SHA-256](SHA256SUMS.txt) · [Zmiany i testy](docs/ZMIANY-3.1.1-PL.md)

![Wykresy systemowe na podstawie przykładowych odczytów](docs/charts-system-3.1.0.png)

## Zmiany w 3.1.1

Aktualizator odróżnia zainstalowaną wersję od aktywnej wersji GUI oraz rozpoznaje ponowną instalację tej samej wersji po sprawdzeniu plików i bazy OPKG. Naprawiono także awarię ekranu planu napraw na OpenATV 7.6 (Vu+ Duo 4K SE). Plan pokazuje błędy odczytu, blokuje niedostępne naprawy i nie wykonuje zmian przy niepewnym stanie timeshift.

## Uruchomienie

Potrzebujesz obrazu Enigma2 z Pythonem 3, standardowym katalogiem wtyczek w `/usr/lib/enigma2/python` i interfejsem HD lub Full HD. Kod wtyczki zachowuje składnię Pythona 3.5+. Testy automatyczne wykonano na Pythonie 3.12 i 3.13 z atrapami API Enigma2. Zgodność z konkretnym odbiornikiem i obrazem wymaga próby na sprzęcie.

Pobierz jeden plik właściwy dla menedżera pakietów obrazu. Skopiuj go do `/tmp` na tunerze. Możesz skorzystać z lokalnego instalatora obrazu lub odpowiedniego polecenia w terminalu.

**OPKG / IPK** (typowe obrazy OpenATV i OpenPLi z Pythonem 3)

```sh
opkg install /tmp/enigma2-plugin-extensions-e2doctor_3.1.1_all.ipk
```

**dpkg / DEB** (wyłącznie obrazy Enigma2 z Pythonem 3)

```sh
dpkg -i /tmp/enigma2-plugin-extensions-e2doctor_3.1.1_all.deb
```

Po udanej instalacji zrestartuj GUI z menu tunera. Wtyczkę znajdziesz w menu wtyczek i rozszerzeń. Ustawienia, historia i kopie w `/etc/enigma2/e2doctor` pozostają na miejscu. W razie brakujących zależności skorzystaj z feedu swojego obrazu.

Aktualizator pod przyciskiem **0** korzysta z [update.json](update.json) i [katalogu releases](releases). Sprawdza SHA-256, nazwę, architekturę i wersję pakietu. Jeśli aktualizator starszej wersji nie pobiera pliku, zainstaluj IPK z linku powyżej.

## Pilot

| Klawisz na ekranie głównym | Działanie |
| --- | --- |
| 1 | Wykresy na żywo, także podczas skanowania |
| 2 | Automatyczna naprawa z podglądem |
| Czerwony | Pełny skan |
| Góra / dół, OK lub zielony | Wybór i otwieranie modułu |
| Żółty | Zapis raportu |
| INFO | Narzędzia ręczne i cofanie zmian |
| MENU | Język, skan przy otwarciu, historia i monitor |
| 0 | Aktualizacja |
| EXIT lub niebieski | Wyjście z panelu |

## Wykresy

Przełączaj widoki strzałkami w lewo i w prawo albo niebieskim klawiszem. Zielony lub OK zatrzymuje i wznawia pomiary. Żółty zmienia odstęp pomiarów między 1, 2 i 5 sekundami. W historii zielony otwiera szczegóły skanów, żółty odświeża dane.

- **System** pokazuje procent zajętości CPU, wykorzystanie RAM, najwyższą dostępną temperaturę oraz wykorzystanie miejsca na partycji systemowej.
- **Sieć i DVB** pokazuje ruch odbierany i wysyłany przez wskazany interfejs w Mb/s. To bieżący ruch wszystkich usług korzystających z tego interfejsu. Dla aktywnej głowicy zobaczysz dostępne odczyty SNR, AGC, LOCK i BER.
- **Historia** porównuje wynik kolejnych skanów, RAM, temperaturę i zajętość partycji. Wynik 0–100 wynika z liczby i rodzaju wykrytych problemów. Nie określa zużycia fizycznego podzespołów ani żywotności pamięci.

Ekran przechowuje do 60 ostatnich próbek w RAM. Do pomiaru CPU i sieci potrzebne są co najmniej dwie próbki. Kreska oznacza brak pomiaru, np. dla DVB przy odtwarzaniu IPTV. Na obrazach bez obsługi Canvas widać wartości i paski. Dane przykładowe występują tylko w podglądach dokumentacji.

![Ruch sieciowy i parametry DVB na danych przykładowych](docs/charts-network-3.1.0.png)

## Automatyczna naprawa

1. Naciśnij **2**. Wtyczka poczeka na zakończenie skanu i przygotuje plan na podstawie bieżących plików.
2. Użyj **żółtego**, aby sprawdzić pliki. **OK** zaznacza lub odznacza grupę działań.
3. Naciśnij **zielony** i potwierdź wybrany zakres. Po wykonaniu planu E2 Doctor ponownie skanuje system i pokazuje wyniki oraz pozostałe problemy.

| Działanie | Zakres i zabezpieczenia |
| --- | --- |
| Indeksy TV i radia | Korekta jednoznacznych różnic w wielkości liter. Usuwanie martwych wpisów prowadzących do brakujących lokalnych bukietów. Pliki kanałów pozostają na dysku. Przed zapisem powstaje kopia indeksów. |
| Cache Python 3 | Ponowna kompilacja plików PYC z błędną sygnaturą lub uciętym nagłówkiem, jeżeli istnieje odpowiadający im plik PY. Kod wtyczki nie jest uruchamiany. |
| Stare logi awarii | Opcja domyślnie odznaczona. Usuwa wyłącznie pasujące logi Enigma2 z partycji systemowej starsze niż 24 godziny. Chroni trzy najnowsze. Usunięcia nie można cofnąć. |

**Cofanie indeksów** jest w menu **INFO → Cofnij ostatnią bezpieczną zmianę**. Jeżeli po naprawie zmienisz listę kanałów, E2 Doctor odmówi zastąpienia jej starszą kopią.

Automatyczna naprawa nie rusza nagrań, EPG ani ustawień głowic. Sprawdza stan nagrywania przed startem i wstrzymuje się także przy wykrytym timeshifcie. Restart GUI, zmiany usług i wyłączanie wtyczek pozostają osobnymi czynnościami. Monitor w tle jedynie powiadamia.

![Ekran główny E2 Doctor](docs/dashboard-preview-3.1.1.png)

## Diagnostyka i raporty

Poza pomiarami dostępne są analiza awarii, diagnostyka pakietów, list kanałów, pamięci EPG, piconów, nośników i OSCam oraz test DNS, TCP i TLS do GitHuba. Wynik tego testu opisuje dostęp do GitHuba. Analizator IPK / DEB czyta archiwum bez instalacji. Zależy od formatów kompresji dostępnych w Pythonie obrazu.

Żółty klawisz zapisuje raport na dostępnym nośniku lub w `/tmp`. Gdy GUI nie startuje, użyj polecenia `e2doctor-report`. Przejrzyj treść przed udostępnieniem. Maskowanie znanych formatów haseł i tokenów nie obejmuje wszystkich możliwych zapisów w logach.

## Budowanie

W katalogu repozytorium na komputerze z Pythonem 3.12 lub 3.13 wykonaj

```sh
sh build_ipk.sh
python3 -m unittest discover -s tests -v
sha256sum --check SHA256SUMS.txt
```

Skrypt składa oba pakiety, aktualizuje manifest, instalator i sumy kontrolne. Źródłem samodzielnego instalatora jest wspólny moduł `runtime.py` i [packaging/installer.py](packaging/installer.py). Do odtworzenia podglądów potrzebujesz dodatkowo Pillow i czcionki DejaVu Sans. Wtyczka używa natywnych komponentów Enigma2.

## English

Install the matching IPK (OPKG) or DEB (dpkg) on a Python 3 Enigma2 receiver and restart the GUI. Press **1** for live charts and scan history, **2** for a repair preview and **0** for updates. Press yellow in the repair plan to inspect files, OK to toggle a group and green to confirm. A new scan follows the batch. Bouquet indexes are backed up. Cache repairs require local Python sources. Old crashlog deletion is opt-in and irreversible. Tested using API stubs on Python 3.12 and 3.13. Physical receiver validation remains outstanding.
