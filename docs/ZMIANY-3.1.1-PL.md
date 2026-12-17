# E2 Doctor 3.1.1

Zgłoszenie: ekran aktualizacji wyświetlał 3.0.0, podczas gdy OPKG odmawiał instalacji 3.1.0, ponieważ ta wersja była już zainstalowana. Uruchomione GUI może utrzymywać starsze moduły Pythona w pamięci.

- Aktualizator czyta metadane aktualnych plików i status dokładnego pakietu w OPKG lub dpkg.
- Gdy na dysku znajduje się inna, potwierdzona wersja, proponuje restart GUI zamiast powtórnej instalacji.
- Kod 255 OPKG związany z komunikatem o identycznej wersji jest traktowany jako sukces tylko wtedy, gdy zgadzają się wersja, build i stan zainstalowanego pakietu. Inne błędy są widoczne.
- Weryfikacja instalacji i zachowanie ochrony nagrań oraz timeshift.
- Zawiera poprawkę RepairPlan z 3.1.0.

Testy automatyczne z atrapami Enigma2. Nie potwierdzono jeszcze działania na fizycznym Vu+.
