# BERO — mapa API centralki

Dokument opisuje lokalne HTTP API centrali BERO/myBERO: endpointy, rejestry, zakresy i kody
odpowiedzi. Zastępuje wcześniejsze, częściowo nieaktualne opisy z blogów. Zweryfikowany na
firmware **1.0.21.40** (hardware 1.4); inne wersje mogą się różnić — patrz
[„Jak możesz pomóc”](../README.md#jak-możesz-pomóc).

Przykładowy surowy odczyt: [`przyklad-zrzut-centralki.md`](przyklad-zrzut-centralki.md).
Wszystkie nazwy pokoi, adresy, MAC i wartości w tym dokumencie są **przykładowe**.

## 1. Dostęp

| Element | Wartość |
| --- | --- |
| Adres | `http://<adres-centrali>/` (HTTP, **bez TLS**), Basic auth |
| `accesslevel` | 0 = `root`, 1 = `admin`, 2 = `user` (potwierdzone odczytem `setregister.cgi`) |
| Zapis | `<cmd status="ok"><device id="0"><reg vid="111" tid="t_lo" v="19.00" status="ok"/></device></cmd>` |
| Odczyt | XML z `v`, a dla rejestrów konfiguracyjnych także `min`/`max` |
| Dump | `syncvalues.cgi` — jeden wiersz na `vid`, pary `reg:wartość` po `;` |
| Limit | maks. **20 rejestrów** na jedno `getregister.cgi`; nadmiar jest po cichu pomijany |

## 2. Urządzenia (`getdevices.cgi`)

`cnt` podaje liczbę pozycji; dla każdego `vid` zwracane są typ, firmware, bateria (`bat`),
sygnał (`sig`), stan slotu (`s`: 1 = zajęty, 0 = wolny) i nazwa.

| Zakres `vid` | Typ | Rola |
| --- | --- | --- |
| 0 | `bero` | centralka |
| 1–20 | `BT5B` / `BT2` | czujniki temperatury i wilgotności (BT2 = zewnętrzny, bez RH) |
| 21–70 | `TH2` (`TH1`) | głowice termostatyczne |
| 71–83 | `BP1` / `HB1` | przekaźniki i listwy |

## 3. Pokoje (`vid` 100–119)

Aktywne pokoje mają `enable` = swój `vid` w kolejności rosnącej; nieużywane: `enable=255`
i pusta nazwa (encje nie powstają, urządzenie pokoju zostaje puste).

| Rejestr | Przykład `v` | `min` | `max` | Znaczenie |
| --- | --- | --- | --- | --- |
| `t_lo` / `t_norm` / `t_hi` | 19.70 / 21.60 / 23.00 | **10.00** | **40.00** | progi: obniżona / komfortowa / komfort plus (krok 0.1 — centralka przyjmuje dziesiąte) |
| `temp_pre` | 2 | 0 | 65535 | aktywny poziom + flagi blokady (niżej) |
| `temp` | 21.60 | — | — | temperatura **zadana**, wyliczana przez centralkę (tylko odczyt) |
| `heat` | 1 | 0 | 1 | czy pokój grzeje |
| `relays` | 1 | 0 | 255 | maska przekaźników |
| `hb0` / `hb1` | 0 | 0 | 2³²−1 | maski listew podłogówki |
| `enable` | 100 | 0 | 255 | kolejność pokoju; 255 = nieużywany |
| `p1` | 6 | 0 | 10 | parametr strefy (nieznany, nie ruszamy) |
| `loc_in` / `loc_out` | 1 / 3 | 0 | 9 | termostatyka wejścia/wyjścia |
| `alarm` | 0 | — | — | bit 0 = wykryte otwarcie okna |
| `tbl` | hex | — | — | harmonogram tygodniowy (niżej) |
| `name` | tekst | — | — | nazwa pokoju, URL-encoded |

### `temp_pre` — poziomy i blokady

`wartość % 4` → 0 ochrona (antyzamrożenie), 1 obniżona, 2 komfortowa, 3 komfort plus.
Flagi dodawane do wartości: `+4` blokada stała, `+16` blokada 1 h, `+32` blokada 2 h
(kombinacje np. `+48`, `+52`).

**Sprawdzone empirycznie:** same flagi (`18`, `34`, `6`) **nie zmieniają** `temp` — blokada
dotyczy czasu, nie podbicia temperatury. `temp_pre = 0` nie znaczy „wyłączony”, tylko
„poziom ochronny” (`temp_no_frost`). Przeliczenie `temp` po zapisie trwa do ~15 s, więc odczyt
„natychmiast po zapisie” pokazuje jeszcze starą wartość.

### `tbl` — harmonogram tygodniowy

- 168 znaków hex: 7 dni × 24 znaki; w obrębie dnia 12 bloków po 2 znaki = 2 godziny,
  drugi znak bloku = pierwsza godzina, pierwszy = druga; w znaku młodsze 2 bity to
  pierwsza połówka godziny, starsze — druga. Razem 48 slotów po 30 min, PN → ND.
- Wartości slotu: 0 ochrona, 1 obniżona, 2 komfortowa, 3 komfort plus.
- W zapisie `tbl` wysyłany jest cały tydzień jednym rejestrem — zapis nadpisuje harmonogram
  wszystkich dni, nie pojedynczy slot.

## 4. Centralka (`vid` 0)

| Rejestr | `min` | `max` | Znaczenie |
| --- | --- | --- | --- |
| `device_id`, `device_name`, `device_location`, `device_type` | — | — | identyfikacja; `device_name` używane jako domyślna nazwa wpisu |
| `device_soft_version`, `device_hard_version` | — | — | wersje firmware/sprzętu |
| `accesslevel` | 0 | 2 | poziom konta, którym zalogowano się do API |
| `heating_mode` | 0 | 1 | tryb grzania (0 = wg harmonogramu) |
| `holiday_en` | 0 | 1 | tryb urlopowy włączony |
| `holiday_start` / `holiday_stop` | 0 | 2³²−1 | unix time początku/końca urlopu |
| `holiday_temp` | 2.00 | 40.00 | temperatura w urlopie |
| `holiday_state` | 0 | 1 | urlop aktualnie aktywny (odczyt) |
| `temp_no_frost` | **2.00** | **15.00** | antyzamrożenie / poziom ochronny |
| `temp_hist` | 0.30 | 10.00 | histereza temperatury [°C] |
| `rh_hist` | 1 | 10 | histereza wilgotności [%] |
| `wnd_hist` | **0.30** | **5.00** | spadek temperatury uznawany za otwarte okno |
| `wnd_time` | **4** | **60** | czas zamknięcia głowic [min] |
| `wnd_cfg` | 0 | 2³²−1 | bitmaska pokoi z detekcją okna (bit 0 = vid 100) |
| `trv_mode` | 0 | 2 | 0 normalny, 1 zawsze otwarte, 2 zawsze zamknięte |
| `trv_min_pos` | 0 | 50 | minimalne otwarcie zaworu [%] |
| `trv_calib_day` | 1 | 7 | dzień kalibracji głowic |
| `trv_calib_hour` | 0 | 23 | godzina kalibracji |
| `rf_channel`, `rf_band`, `rf_power` | 0 | 4 / 6 / 10 | kanał, pasmo i moc radiowa |
| `remote_server` | 0 | 1 | połączenie z chmurą myBERO (0 = tylko lokalnie) |
| `loc_time_exp` | 0 | 2³²−1 | czas życia lokalnego dostępu (domyślnie 14 dni) |
| `datetime` | — | — | zegar centralki (unix) |
| `eth_ip`, `eth_ip_ro`, `eth_mask`, `eth_gate`, `eth_dns`, `eth_dhcp` | — | — | konfiguracja sieci |
| `gsm_pin`, `gsm_apn`, `gsm_login`, `gsm_pass` | — | — | modem GSM (pola sekretne — integracja ich nie czyta) |
| `log`, `opt`, `power_state`, `alarm_sdcard`, `alarm_gsm`, `alarm_ipconflict` | — | — | diagnostyka |

`wnd_cfg` to maska bitowa pokoi: bit `n` odpowiada `vid` `100 + n`. Wartość `0` wyłącza
detekcję okna we wszystkich pokojach.

## 5. Czujniki (`vid` 1–20)

Rejestry: `temp`, `rh`, `tlo`/`thi` (zakres 1500), `rlo`/`rhi` (150), `lock`, `bat`, `sig`,
`alarm`, `v` (firmware modułu). Czujnik `BT2` nie podaje `rh`.

Czujnik **nie ma** rejestru pokoju — przypisanie do pokoju wylicza aplikacja z numeracji
slotów. Reguła i sposób nadpisania: [`mapowanie-czujnikow.md`](mapowanie-czujnikow.md).

## 6. Głowice (`vid` 21–70)

Rejestry: `room_id` (indeks pokoju — **jedyne jawne wiązanie urządzenie→pokój**), `vtemp`
(temperatura przy zaworze), `vpos`, `vpos_min`, `vpos_range`, `bat`, `sig`, `alarm`,
`downforce`, `trv_range`.

- Otwarty zawór [%] = `(vpos − vpos_min) / vpos_range × 100`.
- `downforce` (0–82) i `trv_range` (436–724) to kalibracja — tylko odczyt.
- `vtemp` grzeje się od zaworu i bywa wyraźnie wyższa od temperatury w pokoju; do sterowania
  używaj pomiaru z czujnika, a `vtemp` traktuj jako diagnostykę.

Znaczenie bitów `alarm`:

| Bit | Czujnik (BT5B/BT2) | Głowica (TH2) | Pokój |
| --- | --- | --- | --- |
| 1 | słaba bateria | słaba bateria | wykryte otwarcie okna |
| 2 | brak komunikacji | brak komunikacji | — |
| 4 | błąd czujnika temperatury | błąd sprzętowy | — |
| 8 | błąd czujnika wilgotności | — | — |

## 7. Przekaźniki i listwy (`vid` 71–83)

Typ `BP1` zwraca `pkst` (stan przekaźnika), `bat`, `sig`, `name` (nazwa zapisywalna). Listwy
`HB1` zwracają maski `hb0`/`hb1`. **API nie udostępnia zapisu stanu przekaźnika** — w
integracji zostaje podgląd.

## 8. Wnioski dla integracji

1. Progi 10–40 °C potwierdzone przez `min`/`max` — integracja czyta je z centralki, nie
   zakłada ich z góry.
2. Poza podstawowym sterowaniem API daje: urlop (`holiday_*`), antyzamrożenie
   (`temp_no_frost`), histerezy (`temp_hist`, `rh_hist`), minimalne otwarcie zaworu
   (`trv_min_pos`), radio (`rf_*`) i GSM (tylko odczyt, moduł zwykle nieaktywny).
3. Detekcja okna = trzy parametry globalne + bitmaska pokoi + bit 0 `alarm` pokoju.
4. `temp` jest wyliczane: suwak temperatury musi pisać do progu aktywnego presetu, nigdy do
   `temp`.
5. Nieznane/nieudokumentowane pola traktuj jako tylko do odczytu — `downforce`, `p1`, `eth_*`
   wymagają konta `root` i łatwo zepsuć nimi konfigurację centralki.
