# E2 Doctor 3.1.0 — 2026-12-17

- Naprawiono kolizję metody Screen.keys() w planie napraw (Vu+ Duo 4K SE / OpenATV 7.6).
- Nie można zaznaczyć naprawy, której analiza zakończyła się błędem; błędy są widoczne na ekranie.
- Przy nieznanym stanie timeshift naprawa wstrzymuje się zamiast zgadywać.
- Test regresji protokołu mapowania ekranu i niepełnego planu; nowe podglądy HD.
- Testy z atrapami API; wymagana weryfikacja na fizycznym Vu+.

## Przyczyna

Enigma2 wywołuje keys() w readSkin. E2 Doctor 3.0.0 przypisywał krotkę do self.keys. Wersja 3.1.0 używa self.repair_keys i zachowuje interfejs Screen.
