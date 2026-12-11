# BERO — projekt integracji (config flow, encje, nazewnictwo)

Dokument projektowy. Referencja API: [`api-centralki.md`](api-centralki.md).
Domena: `bero`, `iot_class: local_polling`, `config_flow: true`.

## 1. Wykrywanie centralki — co jest realnie możliwe

Sprawdziłem centralkę pod kątem standardowych mechanizmów wykrywania:

| Mechanizm | Wynik |
|---|---|
| mDNS / zeroconf (`_http._tcp.local`, :5353) | brak odpowiedzi |
| SSDP / UPnP (:1900) | brak odpowiedzi |
| Reverse DNS / nazwa hosta | brak (`herror`) |
| Nagłówki HTTP | tylko `Content-Type: text/html` (brak `Server`, brak `WWW-Authenticate` w 200) |

Centralka nie reklamuje się w sieci, więc **prawdziwego zeroconf nie będzie**. Zamiast
tego config flow robi to, co zastępuje discovery:

1. **Skan podsieci HA** — `GET /getregister.cgi?0@device_name` na wszystkie 254 adresy /24
   (do 3 podsieci, równolegle, `SCAN_CONCURRENCY = 96`, timeout 1,2 s). Podsieci bierze z:
   adresu IP bieżącego żądania (`X-Forwarded-For` / `request.remote`), `async_get_source_ip`,
   adresów adapterów (`async_get_adapters`) oraz `internal_url`/`external_url`. Kolejność:
   prywatne /24 najpierw, maks. 3.
   Kandydatem jest host, który odpowie poprawnym XML BERO **albo 401 z realm
   `Enter your login and password`** — centralka nie oddaje nazwy bez logowania, więc bez
   hasła widać ją jako „BERO (wymaga logowania)”, a po wpisaniu hasła i ponownym skanie
   pojawia się prawdziwa nazwa (`device_name`, np. `Centrala`).
   Skan używa **własnej sesji `aiohttp`** (`TCPConnector(limit=96, limit_per_host=1,
   force_close=True)`) — wspólna sesja HA gubiła sondy przy 250+ równoległych zapytaniach
   i skan wychodził pusty.
2. Jeśli skan nic nie znajdzie → zostaje pole „Adres IP centralki” (host lub `host:port`).
3. `unique_id` wpisu = **MAC centralki** (`eth_mac`), więc zmiana IP nie tworzy drugiego wpisu.
4. Opcjonalnie: `dhcp` discovery po nazwie hosta, jeśli router przekaże `bero` — dodane
   jako best-effort, bez gwarancji.

## 2. Config flow — kroki

```
[1] Jedno okno „Centralka BERO” (async_step_user)
     • lista rozwijana „Wykryte centralki (propozycja)” — wynik skanu /24, etykieta
       „<device_name> — <ip>”, pierwszy wynik zaznaczony
     • pole „Adres IP centralki” — wpisanie ręczne; wpisany adres ma pierwszeństwo
       przed propozycją (puste = użyj propozycji)
     • pole „Adres IP centralki” ma domyślnie pusty tekst i placeholder z pierwszej propozycji
     • port (80), użytkownik (`admin`), hasło, nazwa instalacji (puste = `device_name`
       centralki, np. „Centrala”), przedrostek encji (`bero`)
     • checkbox „Przeszukaj sieć ponownie” — powtarza skan bez opuszczania okna
     • weryfikacja: GET /getregister.cgi?0@device_name + /syncvalues.cgi
     • 401 → „Błędne dane logowania”, brak hosta → „Podaj adres IP centralki”

[2] Mapowanie czujników na pokoje
     • API centralki nie przechowuje przypisania czujnik→pokój (dowody w §2a)
     • propozycja liczona regułą pozycyjną: pokój 100+i → czujnik o vid i+1
     • tabela czujniki × lista pokoi, każdy pokój domyślnie ze swoim czujnikiem;
       można poprawić lub pominąć (wtedy pokój z samą głowicą nie ma encji czujnika)
     • wynik zapisywany w opcjach wpisu (`sensor_map`), reguła zostaje fallbackiem

[3] Utworzenie wpisu (bez osobnego kroku podsumowania)
```

Kroki dodatkowe (standard HA):

- **Reauth** (`async_step_reauth`): gdy centralka zwróci 401 — jeden krok z hasłem, wpis
  i encje zostają, `entity_id` się nie zmieniają.
- **Reconfigure**: zmiana adresu, portu, użytkownika i hasła bez usuwania wpisu.
- **Options flow**: interwał odpytywania (10–300 s, domyślnie 30), mapowanie czujników,
  włączanie/wyłączanie grupy encji (harmonogram, diagnostyka, parametry globalne).

Wszystkie dane logowania w `config_entry.data`, nigdy w `secrets.yaml`; hasło nie trafia
do logów (`_LOGGER.debug` bez URL-i zawierających dane).

## 2a. Przypisanie czujnik→pokój — dowody, że centralka tego nie ma

Sprawdzone na fw 1.0.21.40:

| Test | Wynik |
|---|---|
| 845 nazw rejestrów × `vid 100` (pokój) i `vid 1` (BT5B) przez `getregister.cgi` | wartości zwracają tylko `temp`, `rh`, `p1` (pokój) — żadne `room*`, `sensor*`, `link`, `assign`, `pair`, `map`, `src` |
| `room_id` na czujnikach (vid 1–10, 20) | `status="not_found"` — rejestr istnieje **tylko** na TH2 (21–27) |
| `setregister.cgi?20@room_id=0` | `not_found` → to nie rejestr „tylko do zapisu”, czujnik go nie ma |
| pokój jako pośrednik (`100@rh`, `100@bat`, `100@name`) | `not_found` — pokój nie proxuje pól czujnika |
| `getregister.cgi?100@temp` | 21.30 = `t_norm` (temperatura **zadana**), nie pomiar czujnika |
| ~100 nazw endpointów (`*rooms*`, `*map*`, `*pair*`, `getconfig`, `info.cgi`, `sync.cgi`, `debug.cgi?dump`) | działają tylko 4 CGI z dokumentacji + `debug.cgi` (puste `<cmd status="ok"/>`) |
| porty 21–10000 | otwarty wyłącznie 80 — brak ukrytego API aplikacji |
| `getalarms.cgi` (różne formaty) | `error_wtf` — nieprzewidziane parametry |

Wniosek: mapowanie 1:1 („w pokoju maksymalnie jeden czujnik") z dokumentacji API jest
realizowane po stronie chmury myBERO. Centralka dostaje z chmury harmonogramy, `temp_pre`
i nazwy pokoi, ale relacji czujnik→pokój nie przechowuje w żadnym rejestrze odczytowym.
Z tego powodu `room_id` jest jedynym **pewnym** powiązaniem (głowica→pokój, `ROOM_VID_MIN + room_id`).

### 2a.1 Gdzie przypisanie faktycznie powstaje (odczyt z aplikacji, 2026-12-07)

Aplikacja myBERO pokazuje przypisanie w karcie pokoju (*Konfiguracja → Parametry
zaawansowane → Urządzenia radiowe*), ale nie odczytuje go z żadnego pola — wylicza je
z kolejności slotów: pokój `100+i` ↔ czujnik `i+1`. To ta sama reguła, której używa
integracja (szczegóły i nadpisywanie: [`mapowanie-czujnikow.md`](mapowanie-czujnikow.md)).

## 3. Urządzenia w rejestrze HA

| Urządzenie | Źródło nazwy | Powiązanie |
|---|---|---|
| centralka (nazwa z `device_name`) | `device_name` centralki | — |
| pokoje — jeden na aktywny `vid` 100–119 | `name` pokoju z centralki | centralka |
| `Czujnik zewnętrzny` | vid 10 (BT2) | centralka |

Głowica i czujnik pokoju są częścią urządzenia pokoju (nie osobnych urządzeń) — fizycznie
to jeden pokój, a użytkownik widzi jedną kartę na pokój.

Powiązanie dzieci z centralką idzie przez **`via_device_id`**, nie przez przestarzałe
`via_device` (w HA 2026 `via_device` jest oznaczone jako usuwane w 2027.8). Ponieważ
`via_device_id` wymaga identyfikatora rejestru, a ten powstaje dopiero przy tworzeniu
urządzenia, centralka jest tworzona **eagerly** w `async_setup_entry`:

```python
central = dr.async_get(hass).async_get_or_create(
    config_entry_id=entry.entry_id, **coordinator.central_device_info
)
coordinator.central_device_id = central.id   # pokoje i czujnik używają go dalej
```

Dzięki temu encje centralki i pokojów trafiają do jednego urządzenia centralki
(`async_get_or_create` dopasowuje po `identifiers`), a kaskadowe usunięcie wpisu
sprząta całe drzewo.

## 4. Encje

**Konwencja: każdy `entity_id` zaczyna się od `bero_`** — łatwe wyszukiwanie i filtr
w automatyzacjach (`bero_*`). `entity_id` jest ustawiane wprost w `BeroEntity.__init__`
(`self.entity_id = f"{domena}.{object_id}"`), bo HA 2026 wylicza `entity_id` z nazwy
i ignoruje `suggested_object_id`. Nazwa wyświetlana w UI pozostaje bez przedrostka, bo
encje są grupowane po urządzeniu — „Pokój 101 › Temperatura”.

Wzór: `bero_<pokój>_<co>` dla pokojów, **`bero_centrala_<co>`** dla centralki
(żeby encje centralki nie mieszały się z pokojowymi), `bero_zewnetrzny_<co>` dla czujnika
zewnętrznego. Slug pokoju powstaje z nazwy w centralce (`Pokój 104` → `pokoj_104`) z transliteracją
polskich znaków (`Łazienka` → `lazienka`).
Przedrostek jest konfigurowalny (`prefix` w config flow / opcjach, domyślnie `bero`).
`has_entity_name = true`; `unique_id` = `<mac>_<vid>_<rejestr>` (nie zmienia się przy
zmianie nazwy pokoju w centralce, więc zmiana nazwy pokoju nie tworzy duplikatów).
Zmiana `prefix` w opcjach nie zmienia `entity_id` już utworzonych encji — rejestr encji
zachowuje pierwsze `entity_id`; wymaga usunięcia encji, by powstały od nowa.

### 4.1 Encje centralki

| Encja | Typ | Nazwa | Rejestr | Zakres |
|---|---|---|---|---|
| `switch.bero_centrala_tryb_urlopowy` | switch | Tryb urlopowy | `holiday_en` | 0/1 |
| `number.bero_centrala_temperatura_urlopowa` | number | Temperatura urlopowa | `holiday_temp` | 2–40 °C, 0.1 |
| `sensor.bero_centrala_urlop_od` / `_do` | sensor | Urlop od / do | `holiday_start` / `_stop` | ISO 8601, np. `2026-12-01T22:00:00+01:00` |
| `binary_sensor.bero_centrala_urlop_aktywny` | binary | Urlop aktywny | `holiday_state` | — |
| `number.bero_centrala_temperatura_antyzamrozeniowa` | number | Antyzamrożenie | `temp_no_frost` | 2–15 °C |
| `number.bero_centrala_histereza_temperatury` | number | Histereza temperatury | `temp_hist` | 0.3–10 °C |
| `number.bero_centrala_histereza_wilgotnosci` | number | Histereza wilgotności | `rh_hist` | 1–10 % |
| `number.bero_centrala_prog_okna` | number | Spadek temp. = otwarte okno | `wnd_hist` | 0.3–5 °C |
| `number.bero_centrala_czas_okna` | number | Czas zamknięcia głowic | `wnd_time` | 4–60 min |
| `number.bero_centrala_minimalne_otwarcie_zaworu` | number | Minimalne otwarcie zaworu | `trv_min_pos` | 0–50 % |
| `select.bero_centrala_tryb_glowic` | select | Tryb głowic | `trv_mode` | Normalny / Zawsze otwarte / Zawsze zamknięte |
| `number.bero_centrala_dzien_kalibracji` / `_godzina` | number | Dzień / godzina kalibracji | `trv_calib_day` / `_hour` | 1–7 / 0–23 |
| `select.bero_centrala_tryb_grzania` | select | Tryb grzania | `heating_mode` | Harmonogram / Stały |
| `switch.bero_centrala_polaczenie_z_chmura` | switch | Połączenie z myBERO | `remote_server` | 0/1 |
| `number.bero_centrala_moc_nadawania` / `_kanal` / `_pasmo` | number | Moc / kanał / pasmo radiowe | `rf_power` / `rf_channel` / `rf_band` | 0–10 / 0–4 / 0–6 |
| `sensor.bero_centrala_wersja_oprogramowania` | sensor (diag.) | Wersja oprogramowania | `device_soft_version` | — |
| `sensor.bero_centrala_adres_ip` / `_maska` / `_brama` | sensor (diag.) | Adres IP / Maska / Brama | `eth_ip` … | — |
| `binary_sensor.bero_centrala_konflikt_adresow_ip` | binary (problem) | Konflikt adresów IP | `alarm_ipconflict` | — |
| `binary_sensor.bero_centrala_awaria_karty_sd` | binary (problem) | Awaria karty SD | `alarm_sdcard` | — |
| `binary_sensor.bero_centrala_alarm_gsm` | binary (problem) | Alarm GSM | `alarm_gsm` | — |
| `sensor.bero_centrala_czas_centralki` | sensor (diag.) | Czas centralki | `datetime` (data i godzina, atrybut `znacznik_czasu`) | — |
| `binary_sensor.bero_centrala_alarm_zbiorczy` | binary (problem) | Alarm zbiorczy | suma alarmów urządzeń, pokoi i centralki | atrybuty `liczba_alarmow`, `zrodla` |

Encje diagnostyczne (`diagnostic`), problemy (`PROBLEM`) i konfiguracyjne — ukryte
w UI domyślnie tam, gdzie to ma sens (radio, GSM).

### 4.2 Encje pokoju — przykład pokoju z głowicą i czujnikiem (vid 101, głowica 24)

| Encja | Typ | Nazwa | Źródło |
|---|---|---|---|
| `climate.bero_pokoj_101` | climate | (nazwa urządzenia) | `temp_pre`, `temp`, `heat`, progi |
| `number.bero_pokoj_101_prog_obnizona` | number | Próg obniżona | `t_lo` 10–40 °C |
| `number.bero_pokoj_101_prog_komfortowa` | number | Próg komfortowa | `t_norm` 10–40 °C |
| `number.bero_pokoj_101_prog_komfort_plus` | number | Próg komfort plus | `t_hi` 10–40 °C |
| `select.bero_pokoj_101_blokada` | select | Blokada presetu | flagi `temp_pre` +4/+16/+32 |
| `sensor.bero_pokoj_101_czujnik_temperatura` | sensor | Czujnik temperatura | czujnik `temp` (bez czujnika: głowica `vtemp`) |
| `sensor.bero_pokoj_101_glowica_temperatura` | sensor | Głowica temperatura | głowica `vtemp` (tylko gdy jest i czujnik, i głowica) |
| `sensor.bero_pokoj_101_temperatura_zadana` | sensor | Temperatura zadana | pokój `temp` |
| `sensor.bero_pokoj_101_czujnik_wilgotnosc` | sensor | Czujnik wilgotność | czujnik `rh` (jeśli niepuste) |
| `binary_sensor.bero_pokoj_101_okno` | binary | Otwarte okno | pokój `alarm` bit 0 |
| `binary_sensor.bero_pokoj_101_grzanie` | binary | Grzanie | pokój `heat` |
| `sensor.bero_pokoj_101_glowica_zawor` | sensor | Głowica zawór | `(vpos−vpos_min)/vpos_range` |
| `sensor.bero_pokoj_101_glowica_bateria` | sensor | Głowica bateria | `bat` |
| `sensor.bero_pokoj_101_glowica_sygnal` | sensor | Głowica sygnał | `sig` |
| `sensor.bero_pokoj_101_czujnik_bateria` | sensor | Czujnik bateria | czujnik `bat` |
| `sensor.bero_pokoj_101_czujnik_sygnal` | sensor | Czujnik sygnał | czujnik `sig` |
| `binary_sensor.bero_pokoj_101_glowica_alarm` | binary (problem) | Głowica alarm | głowica `alarm` (bity: bateria, brak łączności, błąd) |
| `binary_sensor.bero_pokoj_101_czujnik_alarm` | binary (problem) | Czujnik alarm | czujnik `alarm` (osobny rejestr) |
| `sensor.bero_pokoj_101_harmonogram` | sensor | Harmonogram (opis) | `tbl` → „Obniżona 22:00–04:00, Komfort 04:00–22:00” |
| `select.bero_pokoj_101_poziom_harmonogramu` | select | Poziom harmonogramu | zapis `tbl` (cały tydzień jednym poziomem) |

Pokoje są wyposażone różnie, więc **model encji zależy od sprzętu w pokoju**:

| Co jest w pokoju | Encje |
|---|---|
| głowica TH2 (+ czujnik BT5B) | `climate`, 3× próg, blokada, poziom harmonogramu, temperatura, temperatura zadana, otwarcie zaworu, bateria i sygnał głowicy, bateria i sygnał czujnika, wilgotność (jeśli czujnik podaje `rh`), okno, grzanie, przełącznik wykrywania okna, harmonogram, problem — **19** |
| tylko głowica (Pokój 105, Pokój 108) | jak wyżej, bez encji czujnika (temperatura pochodzi z głowicy), bez alarmu czujnika — **17** |
| tylko czujnik (Pokój 109 — BT2) | temperatura, bateria czujnika, sygnał czujnika, alarm czujnika, problem — **5**; **brak** `climate`, progów, blokady, harmonogramu, okna, grzania i zaworu, bo BT2 nie ma termostatu |
| nic (Pokój 106, Pokój 107, Pokój 110) | tylko `sensor.bero_<pokój>_id` (ID pokoju, encja diagnostyczna **wyłączona**) — pokój istnieje w rejestrze HA z nazwą i ID, ale nie ma czym sterować |

BT2 nie raportuje wilgotności (`rh` puste), więc `wilgotnosc` powstaje tylko tam, gdzie
czujnik faktycznie podaje `rh` (BT5B).

`room_has_head(vid)` w koordynatorze decyduje o `climate`, progach, blokadzie, poziomie
harmonogramu, oknie, grzaniu i przełączniku okna.

**Urządzenie, potem właściwość — w nazwie i w `entity_id`**: `sensor.bero_<pokój>_czujnik_bateria`,
`..._czujnik_sygnal`, `..._czujnik_temperatura`, `..._czujnik_wilgotnosc`, `..._glowica_bateria`,
`..._glowica_sygnal`, `..._glowica_temperatura`, `..._glowica_zawor`. Reszta pokoju (progi, blokada,
harmonogram, okno, grzanie, zadana) zostaje bez przedrostka. `entity_id` się nie zmieniają
(nazwa wyświetlana ≠ `entity_id`), więc automacje i historia działają dalej.

Dwa termometry: `temperatura` zawsze pokazuje pomiar **czujnika** (atrybuty `zrodlo`,
`czujnik_temp`, `glowica_vtemp`); gdy w pokoju jest i czujnik, i głowica, dochodzi
`glowica_temperatura` z `vtemp`. W pokoju z samą głowicą (Pokój 105, Pokój 108) jest tylko jedna
encja — `sensor.bero_<pokój>_glowica_temperatura` z `zrodlo: glowica`. Różnica bywa duża (Pokój 101: czujnik 18,47 °C,
głowica 24,3 °C), bo głowica grzeje się od zaworu — do automatyzacji używaj encji czujnika.

`select.bero_<pokój>_poziom_harmonogramu` pokazuje **dominujący poziom tygodnia**
(najczęstszy slot z 7×48; przy remisie wygrywa wyższy komfort), więc harmonogram mieszany
nie daje `unknown`. Atrybuty: `rozklad` (liczba slotów na poziom), `zgodny` (False, gdy
tydzień jest mieszany), `opis_poniedzialku`. Wybór opcji nadal nadpisuje **cały tydzień**
jednym poziomem — to jedyny zapis, na jaki pozwala rejestr `tbl`.

W „informacjach o urządzeniu" każdego pokoju jest ID centralki w polu **Model**:
`Pokój ID 101 (głowica + czujnik)`, `Pokój ID 109 (czujnik)`, `Pokój ID 106`.

Razem: **12 urządzeń** (centralka + 11 pokoi), **164 encje `bero`** w rejestrze
(30 centralki, 19 w każdym z 5 pokoi z głowicą i czujnikiem, 16 w dwóch pokojach z samą
głowicą, 4 na „Pokój 109", po 1 wyłączonej w trzech pustych pokojach); w stanie HA
widocznych jest **161** — 3 encje ID pustych pokoi są wyłączone.

### 4.3 `climate` — zachowanie

| Element | Odwzorowanie |
|---|---|
| `hvac_modes` | `heat`, `off` (`off` = `temp_pre = 0`, poziom ochronny) |
| `preset_modes` | `ochrona`, `obnizona`, `komfortowa`, `komfort_plus` |
| `preset_mode` | `temp_pre % 4` |
| `current_temperature` | głowica `vtemp` (fallback: czujnik pokoju) |
| `target_temperature` | pokój `temp` (odczyt), zapis → **próg aktywnego presetu** |
| `target_temp_step` | 0.1 (centralka przyjmuje dziesiąte części stopnia) |
| `min_temp` / `max_temp` | z `min`/`max` rejestru aktywnego progu, fallback 10–40 |
| `hvac_action` | `heating` gdy `heat=1`, inaczej `idle` |
| `preset_mode = obnizona` + blokada | osobny `select.*_blokada` (Brak / Stała / 1 h / 2 h) |

Zapis progu natychmiast wywołuje `async_request_refresh` (bez czekania na cykl).

## 5. Cykl odpytywania i wydajność

- Jedno `GET /syncvalues.cgi` na cykl (≈ 10 KB, 103 linie) — zastępuje 21 osobnych
  zapytań REST, które HA wykonuje dziś.
- Domyślnie 30 s; po każdej operacji zapisu natychmiastowe odświeżenie.
- `setregister.cgi` może przyjąć wiele par `vid@tid=wartość` w jednym żądaniu → zapis
  progu, presetu i blokady idzie jednym HTTP.
- Timeout 10 s, `aiohttp.ClientTimeout`, po 3 błędach z rzędu `UpdateFailed`
  (encje `unavailable`, jak dziś, ale z jednolitym stanem dla całej centralki).

## 6. Migracja z obecnych 21 encji REST

1. Wgrać `custom_components/bero` → restart HA → dodać integrację.
2. Sprawdzić `entity_id` nowych encji (sekcja 4).
3. Dopiero potem usunąć z `configuration.yaml` blok `rest`/`sensor` z `getregister.cgi`
   (linie ~192–470) — stare encje znikną, nowe mają inne `entity_id`
   (`sensor.temperatura_kuchnia` → `sensor.bero_pokoj_101_temperatura`), więc automatyzacje
   wymagają podmiany nazw.
4. `input_number.temperatura_zadana_wyliczona = 350.0` (350 %) to osobna logika
   użytkownika — nie ruszamy.

## 7. Weryfikacja na prawdziwym HA (nie atrapy)

Dwa poziomy testów: harness na źródłach konkretnej wersji HA (import modułów, tworzenie encji
`climate`/`number`/`select`/`switch`/`sensor`/`binary_sensor`, `async_step_user`, `options flow`,
zapis rejestrów) oraz test na prawdziwym `hass` z `pytest-homeassistant-custom-component`
(rejestr encji i urządzeń, `async_setup_entry`, usługa `climate.set_temperature`).

Harness jest potrzebny, bo wydania `pytest-homeassistant-custom-component` bywają przypięte do
starszej wersji HA niż ta na urządzeniu — wtedy zgodność z nowszą wersją potwierdza import
modułów wprost ze źródeł HA i uruchomienie `async_setup_entry` na atrapie koordynatora.
Testy nie są częścią tego repozytorium (wymagają lokalnego zrzutu `syncvalues.cgi` z centralki).

Co test na prawdziwym HA wykrył (i co z tego wynikło):

- **`_attr_native_temperature_unit` / `native_*` są właściwe dla 2026.12.** Wcześniejsza
  wersja używała `_attr_temperature_unit` i `target_temperature`; po przejściu na
  `native_current_temperature`, `native_target_temperature`, `_attr_native_temperature_unit`
  encje `climate` publikują `target` (wcześniej `temperature: null` przy poprawnych danych).
  Uwaga: `min_temp`/`max_temp` **nie** mają wariantu `native_*` — nadpisuje się je wprost
  (`min_temp`, `max_temp`), inaczej zostają domyślne 7/35 °C. Testy puszczaj przez
  `PYTHONPATH` wskazujący na źródła Home Assistant w wersji docelowej.
- **`via_device` → `via_device_id`.** HA 2026 zgłasza `via_device` jako przestarzałe
  (usunięcie 2027.8). Centralka jest tworzona w `async_setup_entry`, jej `id` trafia do
  koordynatora i jest używane przez pokoje oraz czujnik zewnętrzny.
- **Rejestr czujnika zewnętrznego to `10@temp`, nie `10@v`.** Potwierdzone działającym
  `rest` użytkownika (`temperatura_zewnetrzna` → `getregister.cgi?10@temp`); `v` to napięcie
  baterii (1,7 V), a nie temperatura.
- Test pełnego setupu potwierdza też **`entity_id` ustawione wprost**: encje powstają jako
  `climate.bero_pokoj_101`, `sensor.bero_centrala_wersja_oprogramowania`,
  `number.bero_hol_prog_komfortowa` itd., a nie z nazwy wyświetlanej.
