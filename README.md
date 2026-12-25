# Gliders

Dziennik szybowcowy: własna aplikacja do przeglądania i analizy lotów z plików IGC. Jeden kontener Dockera, dane w jednym pliku SQLite.

- **Import**: pliki `.igc` i paczki `.zip` z przeglądarki albo z obserwowanego folderu. Kołowanie i duplikaty są pomijane, loty innych pilotów trafiają na osobną listę.
- **Lot**: widok 3D na zdjęciu satelitarnym, odtwarzanie, barogram, kominy, przeskoki, wiatr z dryfu, trasa przez 5 punktów zwrotnych, trójkąt FAI i dolot-powrót.
- **Postępy**: mapa kominów, noszenie według wysokości, kierunek krążenia, porównanie lotów.
- Ręczna poprawka wyczepienia, nazwy miejsc, notatki, kosz, pobieranie oryginału i kopia bazy.

## Uruchomienie

```bash
cp .env.example .env        # ustaw AUTH_USER i AUTH_PASS, jeśli aplikacja będzie dostępna spoza domu
mkdir -p /Appdata/gliders/data /Appdata/gliders/watch
docker compose up -d --build
```

Adres: `http://ADRES_SERWERA:8082`. Wdrożenie przez Dockhand opisuje [DEPLOY-DOCKHAND.md](DEPLOY-DOCKHAND.md).

## Zmienne

| Nazwa | Domyślnie | Znaczenie |
|---|---|---|
| `HOST_PORT` | `8082` | port na serwerze |
| `AUTH_USER`, `AUTH_PASS` | puste | logowanie; bez nich każdy w sieci ma pełny dostęp |
| `PUID`, `PGID` | `0` | użytkownik kontenera; musi móc pisać do obu katalogów |
| `DATA_DIR_HOST` | `/Appdata/gliders/data` | baza oraz pobrany teren i zdjęcia |
| `WATCH_DIR_HOST` | `/Appdata/gliders/watch` | obserwowany folder |
| `WATCH_INTERVAL` | `300` | co ile sekund sprawdzać folder, `0` wyłącza |
| `TERRAIN_ENABLED` | `1` | `0` wyłącza pobieranie terenu i zdjęć |
| `MAX_UPLOAD_MB` | `200` | limit jednego wgrywanego pliku |

## Połączenia z internetem

Teren, zdjęcia i nazwy miejsc są pobierane raz dla każdej okolicy (zwykle 5–8 MB) i zostają w `/data/regions`. Na zewnątrz wysyłane są tylko granice obszaru zaokrąglone do 0,2°, nigdy ślad lotu. Pierwsze pobranie trwa do minuty i dzieje się w tle po imporcie. Bez internetu aplikacja działa, a scena 3D pokazuje siatkę zamiast terenu.

- Zdjęcia: EOxCloudless (Sentinel-2) 2025, licencja CC BY-NC-SA 4.0, tylko do użytku niekomercyjnego.
- Wysokości: Tilezen Joerd (AWS Open Data). Nazwy: OpenStreetMap przez Overpass API.

## Jak liczone są wyniki

- **Wyczepienie** to początek krążenia z prędkością szybowca albo trwały koniec wznoszenia po holu. Gdy się pomyli, ustaw kursor na barogramie i użyj „Ustaw wyczepienie w miejscu kursora”.
- **Komin** to krążenie dłuższe niż 45 s; udany daje ponad 50 m. **Wiatr** jest średnią z dryfu w udanych kominach trwających co najmniej 2 minuty.
- **Punkty** są przybliżeniem zasad WeGlide Free: 1 pkt/km trasy plus większa z premii (0,3 za FAI, 0,2 za dolot-powrót), przed uwzględnieniem indeksu szybowca.
- Doskonałość i prędkość są liczone względem ziemi, bo pliki nie zawierają prędkości powietrznej.

## Kopia zapasowa

Strona *Wgraj* → **Pobierz kopię bazy**. Baza zawiera oryginalne pliki IGC, więc wystarcza do pełnego odtworzenia. Przy kopiowaniu pliku `gliders.db` ręcznie najpierw zatrzymaj kontener.

## Testy

```bash
pip install -r requirements.txt
python -m unittest discover -s tests
```
