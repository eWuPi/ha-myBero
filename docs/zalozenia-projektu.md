# Propozycja v2: integracja BERO dla HA (`custom_components/bero`)

Wersja 2 — po korekcie: **wszystko, co da się ustawić w aplikacji myBERO, musi być
ustawialne z HA**; progi presetów mają zakres 10–40 °C; wykrywanie otwartego okna
wchodzi do zakresu integracji.

## Co udało się ustalić o API (stan na dziś)

| Źródło | Co daje |
|---|---|
| `blog-techniczny.pl` (2017, dwa wpisy) | jedyny publiczny opis API: 4 endpointy HTTP, nazwy rejestrów, semantyka `temp_pre` |
| forum ArturHome (2021, „BERO ogrzewanie”) | potwierdza, że `syncvalues.cgi` i `getregister.cgi` nadal działają; pokazuje realny dump (`21;1634641;s:1;t:TH2;v:2.9;vpos:40;...`) |
| `panel.mybero.com` (sprawdzone teraz) | panel PHP, logowanie `POST /login` + OAuth Google, **brak publicznego/JSON API** — chmura nie nadaje się na ścieżkę integracji |
| `mybero.com` | brak dokumentacji deweloperskiej |
| HACS / GitHub | 0 integracji (6157 + 1370 repozytoriów, GitHub search) |

Wniosek: **oficjalnego API nie ma — nie da się go „znaleźć w internecie”.** Autorytatywnym
źródłem jest sama centralka: `getregister.cgi` zwraca przy każdym rejestrze atrybuty
`min`/`max` (np. `<reg vid="21" tid="vpos_min" v="10" min="0" max="80"/>`), więc zakres
10–40 °C nie jest zaszywany w kodzie, tylko czytany z centralki. Parser ma fallback
10–40, gdy centralka poda `min=0 max=0`.

**Etap 0 (jedyne, czego potrzebuję od Ciebie, 2 minuty):**

```
curl -u user:HASŁO "http://<IP_CENTRALKI>/syncvalues.cgi"   > sync.txt
curl -u user:HASŁO "http://<IP_CENTRALKI>/getregister.cgi?100@temp_pre&100@t_lo&100@t_norm&100@t_hi&100@tbl&100@alarm&0@wnd_hist&0@wnd_time&0@wnd_cfg" > reg.xml
curl -u user:HASŁO "http://<IP_CENTRALKI>/getdevices.cgi"   > dev.xml
```

`syncvalues.cgi` zwraca **wszystkie** rejestry wszystkich urządzeń — z tego pliku
zbudujemy pełną mapę rejestrów Twojej centralki (a nie z bloga z 2017 r.) i zobaczymy,
czy aplikacja używa dodatkowego rejestru na „temperaturę tymczasową”, którego blog
nie opisuje. To rozstrzyga ostatnią niepewność (§4).

---

## 1. Architektura

```
config_flow (IP, login, hasło, interwał 30/60/120 s)
        │
DataUpdateCoordinator ── GET /syncvalues.cgi ──► {vid: {ts, s, t, reg: {...}}}
        │  (1 zapytanie na cykl, wszystkie urządzenia)
        ├── climate.bero_<pokój>          (pokoje 100+)
        ├── number.bero_<pokój>_*         (progi 10–40 °C, parametry okna)
        ├── select.bero_*                 (blokada temp_pre, tryb głowic, kalibracja)
        ├── switch.bero_<pokój>_okno      (bit w wnd_cfg)
        ├── sensor.bero_*                 (temp, rh, bat, sig, vtemp, vpos %, ostatnia komunikacja)
        └── binary_sensor.bero_*          (grzanie, okno, alarmy bitowe, brak łączności)
```

Zapis: `GET /setregister.cgi?<vid>@<reg>=<wartość>` (wiele naraz przez `&`),
sprawdzenie `<reg ... status="ok"/>`, natychmiastowy `async_request_refresh()`.
Zapis wymaga `admin` lub `root` — `user` czyta, ale nie pisze; integracja sprawdza
`accesslevel` centralki i pokazuje „tylko odczyt”, jeśli poziom nie pozwala.

---

## 2. Pełny zestaw rzeczy do ustawienia (odpowiednik aplikacji myBERO)

### Pokój (`vid` 100+)

| Rejestr | Zakres / wartości | Encja w HA |
|---|---|---|
| `t_lo` | **10–40 °C, krok 0,1** (min/max z centralki) | `number.bero_<pokój>_obnizona` |
| `t_norm` | **10–40 °C, krok 0,1** | `number.bero_<pokój>_komfortowa` |
| `t_hi` | **10–40 °C, krok 0,1** | `number.bero_<pokój>_komfort_plus` |
| `temp_pre` | `0` ochrona, `1` obniżona, `2` komfortowa, `3` komfort plus; `+4` blokada stała, `+16` 1 h, `+32` 2 h | `climate.preset_mode` + `select.bero_<pokój>_blokada` |
| `tbl` | harmonogram tygodniowy w hex (7 × 48 półgodzin × 2 bity) | `sensor` z atrybutem + usługa `bero.set_harmonogram` |
| `relays` | maska bitowa przekaźników grzejących pokój | diagnostyka / „konfiguracja” |
| `hb0`, `hb1` | maski 32-bit listew podłogówki | j.w. |
| `enable` | 0 / ≥100 (kolejność) | **nie** wystawiamy jako `hvac_mode` — wyłączenie usuwa pokój z systemu |
| `name` | tekst | nazwa encji |
| `alarm` | bit 0 = wykryto otwarcie okna | `binary_sensor.bero_<pokój>_okno_otwarte` |
| `temp` | tylko odczyt (wynik harmonogramu) | `climate.target_temperature`, `sensor..._temperatura_zadana` |
| `heat` | tylko odczyt (0/1) | `climate.hvac_action`, `binary_sensor..._grzanie` |

### Centralka (`vid` 0) — okna i głowice, wszystko zapisywalne

| Rejestr | Znaczenie | Encja |
|---|---|---|
| `wnd_hist` | spadek temperatury [°C] uznawany za otwarte okno | `number.bero_okno_prog_spadku` |
| `wnd_time` | czas zamknięcia głowic po wykryciu okna [min] | `number.bero_okno_czas_zamkniecia` |
| `wnd_cfg` | bitmaska pokoi z aktywną detekcją (bit 0 = pokój 100…) | `switch.bero_<pokój>_okno` (1 switch = 1 bit) |
| `trv_mode` | 0 normalny, 1 zawsze otwarte, 2 zawsze zamknięte | `select.bero_tryb_glowic` |
| `trv_calib_day` / `trv_calib_hour` | dzień/godzina kalibracji głowic | `select` + `number` |
| `datetime`, `localtimezone` | zegar centralki | diagnostyka |
| `eth_ip`, `eth_dhcp`, `eth_mask`, `eth_gw` | sieć | diagnostyka (edycja w panelu centralki) |
| `device_sn`, `device_type`, `device_soft_version`, `eth_iface`, `remote_server_status`, `accesslevel` | tylko odczyt | encje diagnostyczne |

### Czujnik TRH (`vid` 1–20)

`temp` (°C), `rh` (%), `bat` (%), `sig` (%), `alarm` (bity: 0 słaba bateria,
1 brak komunikacji, 2 błąd czujnika temp, 3 błąd czujnika wilgotności), `name`
(zapisywalne) → `sensor`/`binary_sensor` + encja nazwy.

### Głowica (`vid` 21+)

`vtemp`, `vpos`, `vpos_min`, `vpos_range` → `zawor` w % = `(vpos-vpos_min)/vpos_range`;
`bat`, `sig`, `room_id`, `alarm` (0 bateria, 1 brak komunikacji, reszta błędy
sprzętowe) → `sensor`/`binary_sensor`. Głowice są radiowe (868 MHz), ale raportują
baterię, sygnał, pozycję zaworu i alarmy — to te „dane, które wyświetlają termostaty”.

### Przekaźniki (`71–78`) i listwy podłogówki (`80–83`)

`pkst`, `outs` (odczyt stanu), `sig`, `alarm`, `name` (zapis). Planowo podgląd jako
`binary_sensor`; sterowanie przekaźnikami nie jest opisane w API — jeśli `syncvalues`
pokaże rejestr zapisu, dołożymy `switch`.

---

## 3. Wykrywanie otwartego okna — jak działa w BERO i jak w HA

BERO wykrywa okno po **spadku temperatury** (nie przez kontaktron). Parametry:
`wnd_hist` (jak duży spadek), `wnd_time` (na jak długo zamykane są głowice),
`wnd_cfg` (które pokoje). Stan zgłasza bit 0 rejestru `alarm` pokoju.

W integracji:

- `switch.bero_<pokój>_okno` — ustawia/wyczyszcza bit pokoju w `wnd_cfg` (zapis
  `0@wnd_cfg=<nowa maska>`, maska liczona z aktualnego stanu, więc switche nie
  nadpisują się nawzajem).
- `number.bero_okno_prog_spadku` (`wnd_hist`) i `number.bero_okno_czas_zamkniecia`
  (`wnd_time`) — globalne, jak w aplikacji.
- `binary_sensor.bero_<pokój>_okno_otwarte` — bit 0 `alarm`, do automatyzacji
  (wyłączenie podłogówki, powiadomienie).
- Atrybut `okno_wykryte` w `climate`, żeby karta termostatu mogła to pokazać.

---

## 4. Presety i ustawianie temperatury — wersja „wszystko ustawialne”

Presety (`climate.preset_mode`): `ochrona` (0), `obnizona` (1), `komfortowa` (2),
`komfort_plus` (3). Wartości progów to trzy osobne, w pełni edytowalne encje `number`
z zakresem **10–40 °C** i krokiem 0,1 (centralka przyjmuje dziesiąte części stopnia;
aplikacja myBERO sama skacze co 0,5, ale to ograniczenie UI, nie sprzętu).

`climate.set_temperature` zapisuje wartość do progu **aktywnego** presetu
(`obnizona` → `t_lo`, `komfortowa` → `t_norm`, `komfort_plus` → `t_hi`), z walidacją
10–40 °C. Blokady czasowe (`+16` = 1 h, `+32` = 2 h, `+4` = stała) ustawia
`select.bero_<pokój>_blokada` — to inna czynność niż zmiana progu.

Otwarta kwestia, którą rozstrzygnie `syncvalues.cgi`: blog z 2017 r. opisuje
`temp_pre` wyłącznie jako **indeks** poziomu z flagami blokady — nie ma tam rejestru
„temperatura tymczasowa”. Jeśli Twoja centralka (nowszy FW) ma taki rejestr
(np. `temp_tmp` / `temp_ovr`), mapujemy go na `set_temperature` z blokadą, tak jak
robi to aplikacja przy doraźnym podniesieniu temperatury. Jeśli nie ma — zostaje
zapis progu.

---

## 5. Zachowanie i diagnostyka

- Polling 30–120 s (opcja), jedno `syncvalues` na cykl.
- `unavailable` dopiero po 3 nieudanych cyklach; wcześniej ostatnia wartość +
  atrybut `stale: true`. To leczy obecne migotanie (`termostat_salon` 8/28 próbek
  `unavailable`, `termostat_pokoj_105` 10/42, `temperatura_pokoj_103` 5/25).
- `sensor.bero_<urządzenie>_ostatnia_komunikacja` z `ts` + `binary_sensor..._brak_lacznosci`
  po przekroczeniu progu (np. 3 × interwał radiowy).
- `bat` — procent w nowszym FW (u Ciebie 13–100 %), w starym bywał napięciem:
  integracja wykrywa skalę po wartości i ustawia jednostkę.
- Log DEBUG pokazuje nieznane rejestry (pomijane, nie wywalają setupu).
- Reauth flow po rotacji haseł w myBero.

---

## 6. Ryzyka

1. API nieudokumentowane — nowy firmware może zmienić nazwy rejestrów; mapa rejestrów
   jest budowana z `syncvalues`, nie z twardych założeń.
2. Brak pusha — opóźnienie 1–2 min (radio + polling).
3. Zapis wymaga `admin`/`root`; `user` = tylko odczyt.
4. Historia: nowe `entity_id` — stare `sensor.termostat_*` zostawiamy na tydzień
   równolegle do porównania, potem usuwamy.
5. `tbl` (harmonogram) to ciąg hex — w v1 odczyt + usługa zapisu z walidacją; edytor
   graficzny to osobna karta Lovelace, nie integracja.

---

## 7. Szkielet kodu (kluczowe fragmenty)

```python
# coordinator.py
def parse_syncvalues(text: str) -> dict[int, dict]:
    out = {}
    for line in text.splitlines():
        f = line.strip().split(";")
        if not f or not f[0].isdigit():
            continue
        dev = {"reg": {}, "ts": None, "s": None, "t": None}
        for item in f[1:]:
            if ":" not in item:
                continue
            k, v = item.split(":", 1)
            if k in ("s", "t"):
                dev[k] = v
            elif k == "ts" or (dev["ts"] is None and v.isdigit() and len(v) >= 9):
                dev["ts"] = int(v)
            else:
                dev["reg"][k] = v
        if f[1].isdigit():
            dev["ts"] = int(f[1])
        out[int(f[0])] = dev
    return out
```

```python
# climate.py (skrót)
PRESETS = {0: "ochrona", 1: "obnizona", 2: "komfortowa", 3: "komfort_plus"}
THRESHOLD = {"obnizona": "t_lo", "komfortowa": "t_norm", "komfort_plus": "t_hi"}

class BeroRoom(BeroEntity, ClimateEntity):
    _attr_hvac_modes = [HVACMode.HEAT]
    _attr_preset_modes = list(PRESETS.values())
    _attr_target_temperature_step = 0.5
    _attr_temperature_unit = UnitOfTemperature.CELSIUS

    @property
    def current_temperature(self):
        return self.dev.sensor_temp or self.dev.head_temps[0]

    @property
    def target_temperature(self):
        return self.dev.reg.get("temp")            # read-only z centralki

    @property
    def hvac_action(self):
        return HVACAction.HEATING if self.dev.reg.get("heat") == "1" else HVACAction.IDLE

    @property
    def preset_mode(self):
        return PRESETS.get(int(self.dev.reg.get("temp_pre", "0")) % 4)

    async def async_set_preset_mode(self, preset):
        await self.api.set_register(self.vid, "temp_pre", value=PRESETS_INV[preset])

    async def async_set_temperature(self, **kw):
        preset = self.preset_mode
        reg = THRESHOLD.get(preset)
        if not reg:
            raise HomeAssistantError("Próg ochrony jest systemowy")
        await self.api.set_register(self.vid, reg, value=kw[ATTR_TEMPERATURE])
```

Struktura repo: `custom_components/bero/{__init__,config_flow,coordinator,api,climate,sensor,binary_sensor,number,select,const,manifest}.json` + `hacs.json`, `README.md`, tłumaczenia `pl`/`en`.

---

## 8. Plan wdrożenia

| Etap | Zakres | Czas |
|---|---|---|
| 0 | Twoje 3 × `curl` → pełna mapa rejestrów i zakresów z Twojej centralki | 15 min |
| 1 | `api.py`, `coordinator.py`, config flow, reauth, diagnostyka centralki | 1 h |
| 2 | `climate` (presety, `set_temperature`, `hvac_action`) + zakres 10–40 z min/max | 2 h |
| 3 | `number` (3 progi, `wnd_hist`, `wnd_time`), `select` (blokady, `trv_mode`, kalibracja), `switch` (okno per pokój) | 1,5 h |
| 4 | sensory/binary: baterie, sygnał, zawór %, ostatnia komunikacja, alarmy bitowe, przekaźniki, listwy | 1 h |
| 5 | Pakowanie HACS, README PL/EN, test na 7 pokojach, porównanie z obecnym `rest` | 45 min |

Efekt: 21 zapytań/min → 1; pełna edycja progów 10–40 °C, presetów, blokad,
harmonogramu, detekcji okna i kalibracji głowic z HA; baterie, sygnał i alarmy
każdego urządzenia jako encje.
