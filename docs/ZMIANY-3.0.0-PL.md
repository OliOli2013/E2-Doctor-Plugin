# E2 Doctor 3.0.0

Wydanie z 12 grudnia 2026 r. Build `20261212-1`. Punktem wyjścia była wersja 2.4.1.

## Co mierzą wykresy

| Odczyt | Źródło i obliczenie |
| --- | --- |
| CPU | Różnica liczników z pierwszej linii `/proc/stat`. Czas bezczynności obejmuje idle i iowait. Guest jest już w liczniku użytkownika. |
| RAM | Procent zajętej pamięci wyliczony z MemTotal i MemAvailable. Na starszym jądrze w użyciu jest przybliżenie MemFree + Buffers + Cached. |
| Temperatura | Najwyższy dostępny odczyt z obsługiwanych czujników systemu. Progi orientacyjne skanu to 75 i 90 °C. Temperatura może pochodzić z innego czujnika niż CPU. |
| Partycja systemu | Stosunek bloków niedostępnych dla zwykłego użytkownika do wszystkich bloków na `/`. Obejmuje przestrzeń zarezerwowaną. |
| Sieć | Różnica liczników RX i TX z `/proc/net/dev` podzielona przez rzeczywisty czas monotoniczny. Pierwszeństwo ma interfejs z najmniejszą metryką trasy domyślnej IPv4. Przy braku trasy wybierany jest interfejs z największą sumą liczników poza lokalnym lo. |
| DVB | Bieżące wartości z `frontendInfo`. SNR i AGC korzystają ze skali sterownika 0–65535. SNR w dB pochodzi z oddzielnego pola w setnych dB. Nieznany LOCK ma stan informacyjny. |

W historii odstęp na osi poziomej odpowiada kolejnym skanom. W widokach na żywo odpowiada kolejnym próbkom, także po zmianie odstępu lub pauzie. Brak danych, zerowanie licznika i zmiana interfejsu powodują przerwę. Starsze wpisy historii mogą zawierać tylko ocenę. Powtórzenie tego samego wyniku w ciągu pięciu minut jest pomijane, z wyjątkiem kontroli po naprawie.

## Co dokładnie zmienia plan

- Wtyczka przetwarza tylko jednoznaczne odwołania do lokalnych plików `userbouquet.*.tv` i `userbouquet.*.radio`. Chroni indeksy, które po operacji nie miałyby czytelnego, niepustego celu. Pomija nazwy niejednoznaczne, ścieżki z podkatalogami oraz martwe wpisy z osobną linią opisu. Indeksy muszą być zwykłymi plikami UTF-8 o rozmiarze do 2 MiB.
- Przed zapisem ponownie sprawdza plan i treść kopii. Każdy zmieniany indeks zapisuje atomowo. W razie błędu kolejnego zapisu próbuje przywrócić poprzednie pliki. To zabezpieczenie dotyczy błędów wykrytych w trakcie działania programu. Nagła utrata zasilania pomiędzy zapisami może wymagać użycia kopii w `/etc/enigma2/e2doctor/backups`.
- Naprawa cache obejmuje pliki z pierwszego poziomu katalogów wtyczek Extensions i SystemPlugins. Wykrywa niezgodną sygnaturę lub zbyt krótki plik w `__pycache__`. Limit na przebieg wynosi 4096 źródeł i 50 trafień. Potrzebny jest moduł `py_compile`. Pliki źródłowe większe niż 1 MiB, dowiązania i wtyczki bez kodu źródłowego są pomijane.
- Czyszczenie starych logów działa w `/home/root/logs`, `/var/log` i `/tmp` na głównym systemie plików. Pliki, które zmieniły się po zatwierdzeniu podglądu, są pomijane. Raport podaje rozmiar usuniętych plików. Faktyczna zmiana wolnego miejsca zależy od systemu plików.
- Kontrola nagrywania odbywa się przy zatwierdzeniu planu. Brak możliwości odczytu stanu nagrywania wstrzymuje operację. Wykrywanie timeshiftu zależy od API obrazu. Przed naprawą zakończ import list i inne prace zmieniające te same pliki.

## Zakres weryfikacji

Przeprowadzono 58 testów na każdym z dwóch interpreterów, Python 3.12 i 3.13. Wykorzystano atrapy Enigma2, pliki tymczasowe oraz odczyty z Linuksa. Zweryfikowano oba archiwa, sumy SHA-256, zgodność rozpakowanej zawartości ze źródłami, uruchomienie raportu awaryjnego i geometrię ekranów. Wywołania instalacji przez OPKG i dpkg były symulowane. Nie instalowano pakietu na fizycznym tunerze.

## Próba na odbiorniku

1. Na urządzeniu testowym zrób kopię ustawień i list. Zainstaluj właściwy pakiet i uruchom ponownie GUI. Przy aktualizacji z 2.4.1 sprawdź zachowanie ustawień i historii.
2. Przełącz na kanał DVB. Użyj klawisza 1, zaczekaj na dwie próbki, zmień widok i porównaj SNR i LOCK z informacją o sygnale w systemie. Sprawdź również IPTV albo odtwarzanie nagrania.
3. Zmień odstęp próbek. Włącz pauzę i wróć do pomiarów. Zamknij ekran podczas skanu i otwórz go ponownie. Zweryfikuj płynność obrazu i pilota.
4. Naciśnij 2. Przejrzyj plan i anuluj. Na kopii listy z celowo błędną wielkością liter sprawdź poprawkę, ponowny skan, przeładowanie bukietów oraz cofnięcie zmiany. Sprawdź, czy nagranie w toku blokuje wykonanie planu.
5. Sprawdź zapis raportu, powiadomienia i przycisk 0. Zapisz model odbiornika, obraz z numerem kompilacji, wersję Pythona i rozdzielczość GUI przy każdym zgłoszeniu.
