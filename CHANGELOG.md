# Zmiany

## 1.0.5 — 2026-12-11

- **Ikona integracji.** Dodane pliki brand: `custom_components/bero/brand/icon.png`
  i `icon@2x.png`. Bez nich HACS pokazywał przy „myBero" ogólny placeholder z żółtym
  ostrzeżeniem — od Home Assistant 2026.3 integracja custom dostarcza obrazki sama,
  właśnie w folderze `brand/` wewnątrz katalogu integracji.
- `manifest.json`: dodane `issue_tracker` i `codeowners` — HACS wymaga obu kluczy
  do poprawnej walidacji repozytorium.

## 1.0.4 — 2026-12-11

- **Nastawy temperatur co 0,1 °C** zamiast co 0,5 °C. Karta termostatu schodziła do
  domyślnego kroku 0,5, bo integracja ustawiała `_attr_native_target_temperature_step` —
  taki atrybut w HA nie istnieje (poprawny to `_attr_target_temperature_step`) i był
  po cichu ignorowany.
- Progi presetów (`t_lo`/`t_norm`/`t_hi`) oraz temperatury centralki (urlopowa,
  antyzamrożeniowa) mają krok 0,1. Centralka przyjmuje dziesiąte części stopnia —
  sprawdzone zapisem i odczytem (16,1 / 21,3 °C wracają bez zaokrąglania).
- Zapis formatuje wartość z dokładnością wynikającą z kroku encji (0,1 °C, 0,05 °C, 1 %),
  więc do centralki nie lecą zbędne zera.

## 1.0.3 — 2026-12-07

- Wydanie porządkowe: repozytorium bez konfiguracji CI, testy i lint uruchamiane lokalnie.

## 1.0.2 — 2026-12-07

- Naprawione testy w CI: `tests/conftest.py` rejestruje pakiet `bero` bez wykonywania
  `bero/__init__.py`, więc `pytest` nie wymaga zainstalowanego Home Assistant
  (wcześniej wszystkie testy kończyły się błędem `ModuleNotFoundError: homeassistant`).

## 1.0.1 — 2026-12-07

- Krok „Przypisanie czujników”: opis wyjaśnia, że propozycja pochodzi z numeracji centralki
  (pokój 100+i → czujnik i+1), a nie z porównania temperatur; usunięty martwy kod zbierający
  temperatury głowic, które nigdy nie były używane.
- Pola kroku mają etykiety „Czujnik 1”… „Czujnik 20” zamiast identycznego „Czujnik” dla każdego.

## 1.0.0 — 2026-12-07

Pierwsze wydanie publiczne integracji **myBero** (domena `bero`) dla centrali BERO.

### Encje

- `climate` dla każdego pokoju z głowicą: trzy presety 10–40 °C, progi, blokada presetu,
  poziom i opis harmonogramu tygodniowego (dominujący poziom + `rozklad`, `zgodny`,
  `opis_poniedzialku`), wykrywanie otwartego okna, otwarcie zaworu, bateria i sygnał głowicy.
- Model encji zależny od sprzętu w pokoju (`room_has_head`, czujnik BT2/BT5B).
- Dwa termometry: `czujnik_temperatura` (BT5B/BT2) i `glowica_temperatura` (`vtemp`).
- Osobne encje alarmów urządzeń: `binary_sensor.bero_<pokój>_glowica_alarm`
  i `binary_sensor.bero_<pokój>_czujnik_alarm` (odrębne rejestry `alarm`).
- `binary_sensor.bero_centrala_alarm_zbiorczy` — zapalony przy dowolnym alarmie;
  atrybuty `liczba_alarmow` i `zrodla` (np. „Głowica 24 (Salon): bateria”).
- Encje centralki: wersja, MAC, adresy, czas centralki (data i godzina, znacznik epoki
  w atrybucie `znacznik_czasu`), alarmy, siła radiowa, tryb urlopowy, minimalne otwarcie
  zaworu, numer telefonu GSM (bez PIN-ów i haseł).
- Urlop: `datetime.…_urlop_od_data` / `…_urlop_do_data` z wartością startową przy `0`
  i atrybutem `ustawione_w_centralce`; walidacja kolejności dat („do” nie może być
  wcześniejsze niż „od”) z komunikatem po polsku; sensory dat w formacie ISO 8601.
- Link do repozytorium w karcie każdego urządzenia (`configuration_url`).

### Komunikacja z centralą

- Jedno `syncvalues.cgi` na cykl odświeżania (domyślnie 30 s, minimum 10 s), zapis przez
  `setregister.cgi`; lokalne API opisane w `docs/api-centralki.md`.
- Basic auth liczone lokalnie (base64) — brak zależności od wersji `aiohttp`.

### Jakość i dokumentacja

- Testy jednostkowe (`tests/`, 91 przypadków) i CI (ruff + pytest na Pythonie 3.12 i 3.13),
  bez instalowania Home Assistant.
- Czyste funkcje dekodujące w `decode.py` (harmonogram, alarmy, daty) — testowalne bez HA.
- Dokumentacja w `docs/`: architektura, założenia projektu, API centralki, mapowanie
  czujników, przykładowy zrzut `syncvalues.cgi`; README z instalacją, bezpieczeństwem,
  testami i rozwiązywaniem problemów, plus skrót po angielsku.
