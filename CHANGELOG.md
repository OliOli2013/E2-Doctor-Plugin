# 3.1.1 — 17.12.2026

- Instalator odróżnia uruchomiony kod GUI od zainstalowanego pakietu.
- Status OPKG 255 przy tej samej wersji nie jest mylnie prezentowany jako błąd, gdy baza i pliki potwierdzają oczekaną wersję.
- Restart GUI przed kolejną aktualizacją; zachowano zabezpieczenia nagrań.

# E2 Doctor 3.1.0 — 2026-12-17

- Naprawiono kolizję metody Screen.keys() w planie napraw (Vu+ Duo 4K SE / OpenATV 7.6).
- Nie można zaznaczyć naprawy, której analiza zakończyła się błędem; błędy są widoczne na ekranie.
- Przy nieznanym stanie timeshift naprawa wstrzymuje się zamiast zgadywać.
- Test regresji protokołu mapowania ekranu i niepełnego planu; nowe podglądy HD.
- Testy z atrapami API; wymagana weryfikacja na fizycznym Vu+.

# E2 Doctor 3.0.0 — 2026-12-12

- Klawisz 1 otwiera wykresy CPU, RAM, temperatury, partycji systemowej, sieci i sygnału DVB. Historia pokazuje też parametry zapisane przy skanie.
- Klawisz 2 przygotowuje plan napraw. Można poprawić odwołania w indeksach, odbudować uszkodzony cache Python 3 i opcjonalnie usunąć stare logi Enigma2.
- Podgląd plików, kontrola stanu nagrywania, kopie indeksów i ponowny skan z porównaniem wyników. Ochrona zmian wykonanych po podglądzie lub naprawie.
- Poprawione rozpoznawanie źródła DVB, stanu LOCK oraz brakujących danych. Rozróżnienie błędów DNS, TCP i TLS. Monitor działa w tle.
- Wspólny kod w pakietach IPK i DEB. Aktualizator i instalator wybierają wariant na podstawie wykrytego menedżera pakietów.
- 58 testów na Pythonie 3.12 i 3.13 z atrapami API. Pozostaje weryfikacja na odbiorniku.

# E2 Doctor 2.4.1 — 2026-09-10

- Przywrócona szata graficzna z wersji 2.3: logo, ocena kondycji, kolorowe liczniki i lista modułów.
- Przywrócona paleta i układ ekranów pomocniczych oraz aktualizatora.
- Zachowane poprawki diagnostyki, aktualizacji, bezpieczeństwa plików i narzędzi z 2.4.0.
- Poprzedni panel współpracuje ze skanowaniem i zapisywaniem raportów w tle.
- Zachowanie wybranego modułu po odświeżeniu; oczekiwanie na skan przed raportem lub naprawą.
- Korekta odstępów w wierszach listy; większy obszar starego aktualizatora HD, aby status nie nachodził na przyciski.
- 22 testy lokalne. Fizyczny tuner nadal wymaga weryfikacji.

# E2 Doctor 2.4.0 — 2026-09-10

- Nowy panel AIO: trzy kolumny, nieprzezroczyste tło i turkusowe akcenty.
- Skanowanie, analiza IPK/Python i pobieranie aktualizacji w tle; komunikaty postępu.
- Poprawki diagnostyki TLS, OPKG, lamedb5 i analizy crashlogów.
- Prywatne pliki tymczasowe; limity czasu/rozmiaru; SHA-256 oraz kontrola nazwy, wersji i architektury paczki.
- Sprawdzenie faktycznie zainstalowanych plików po zakończeniu OPKG.
- Ostrożniejsze czyszczenie starych crashlogów, kopie i przywracanie bukietów.
- Wyłączenie podejrzanej wtyczki poza drzewem skanowanym przez Enigma2.
- Maskowanie rozpoznanych sekretów w raportach i nowy raport awaryjny bez GUI.
- Usunięcie 43 przesłoniętych definicji; wydzielenie modułów; powtarzalne pakowanie i 20 testów.

Pełna lista ustaleń i granic testów: `docs/AUDYT-2.4.0-PL.md`.
