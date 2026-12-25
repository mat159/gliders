# Wdrożenie przez Dockhand

Układ jest taki sam jak w Trackerze: push do GitHuba niczego nie wdraża, aktualizację uruchamia przycisk **Deploy**.

1. Utwórz prywatne repozytorium na GitHubie i wypchnij do niego ten katalog. Folder `makieta` jest pomijany, bo zawiera prawdziwe loty.
2. Na serwerze utwórz katalogi:
   ```bash
   mkdir -p /Appdata/szybowce/data /Appdata/szybowce/watch
   ```
3. W Dockhand → **Settings → Git** dodaj repozytorium. Token używany dla Trackera musi dostać dostęp także do tego repozytorium (Contents: Read-only).
4. Utwórz nowy stack z Gita: branch `main`, **Compose file path** `docker-compose.yml`, **Context directory** `.`, włączone **Build images on deploy**.
5. W zmiennych stacka ustaw `AUTH_USER` i `AUTH_PASS` (hasło oznacz jako Secret). `PUID` i `PGID` zostaw `0` albo wpisz użytkownika, który ma prawo zapisu do katalogów z punktu 2.
6. Kliknij **Deploy** i otwórz `http://ADRES_SERWERA:8082`.

Tracker używa portu 8081, więc obie aplikacje mogą działać obok siebie. Dostęp spoza domu wymaga HTTPS przed aplikacją, bo logowanie przesyła hasło w nagłówku.
