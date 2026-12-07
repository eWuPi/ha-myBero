# myBero — integracja dla Home Assistant

[![Wersja](https://img.shields.io/github/v/release/eWuPi/ha-myBero?label=wersja)](https://github.com/eWuPi/ha-myBero/releases)
[![Pobrania](https://img.shields.io/github/downloads/eWuPi/ha-myBero/total.svg?label=pobrania)](https://github.com/eWuPi/ha-myBero/releases)
[![HACS](https://img.shields.io/badge/HACS-Repozytorium%20własne-41BDF5.svg)](https://hacs.xyz)
[![Licencja](https://img.shields.io/badge/Licencja-MIT-yellow.svg)](LICENSE)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.6%2B-18BCF2.svg)](https://www.home-assistant.io)
[![Testy](https://img.shields.io/badge/testy-70%20zielonych-brightgreen.svg)](tests)

> ⚠️ **To nieoficjalna, niekomercyjna integracja** tworzona hobbystycznie przez społeczność.
> Nie jest powiązana z producentem centrali, z aplikacją myBERO ani z Home Assistant.
> Korzysta z nieudokumentowanego, lokalnego API centrali (HTTP), które producent może
> zmienić bez ostrzeżenia. Używasz jej **na własną odpowiedzialność** — szczegóły
> w sekcji [Zastrzeżenia](#zastrzeżenia).

> 💬 Pytania, błędy, propozycje: [Issues w repozytorium](https://github.com/eWuPi/ha-myBero/issues).
> Dokumentacja API centrali: [`docs/api-centralki.md`](docs/api-centralki.md).

Integracja zastępuje ręcznie pisane encje `rest` pełnoprawnym komponentem Home Assistanta:
`climate` dla każdego pokoju, trzy progi temperatury (10–40 °C), harmonogram tygodniowy,
wykrywanie otwartego okna, zawór, baterie i sygnał głowic oraz czujników, a także encje
samej centrali. Wszystkie dane pochodzą z **jednego** odpytania `syncvalues.cgi` na cykl.

Sprawdzone na żywo na centrali myBERO z firmware **1.0.21.40** (HW 1.4).

![Schemat połączenia integracji z centralą](docs/img/architektura.svg)

## Spis treści

- [Funkcje](#funkcje)
- [Wymagania](#wymagania)
- [Instalacja](#instalacja)
- [Konfiguracja](#konfiguracja)
- [Encje i nazewnictwo](#encje-i-nazewnictwo)
- [Zasady działania](#zasady-działania)
- [Bezpieczeństwo i dobre praktyki](#bezpieczeństwo-i-dobre-praktyki)
- [Testy](#testy)
- [Debugowanie](#debugowanie)
- [Rozwiązywanie problemów](#rozwiązywanie-problemów)
- [Ograniczenia](#ograniczenia)
- [Dokumentacja](#dokumentacja)
- [Jak możesz pomóc](#jak-możesz-pomóc)
- [Zastrzeżenia](#zastrzeżenia)
- [Licencja](#licencja)
- [English summary](#english-summary)

## Funkcje

| Obszar | Encje |
| --- | --- |
| Pokój z głowicą | `climate`, progi `obniżona` / `komfortowa` / `komfort plus` (10–40 °C), blokada, poziom harmonogramu, harmonogram tygodnia, okno, grzanie, przełącznik wykrywania okna, zawór, bateria i sygnał głowicy, alarm głowicy |
| Pokój z czujnikiem | temperatura, wilgotność (jeśli czujnik ją podaje), bateria i sygnał czujnika, alarm czujnika, problem (suma alarmów pokoju) |
| Głowica + czujnik | dodatkowo osobna `Głowica temperatura` (pomiar przy zaworze) obok `Czujnik temperatura` |
| Pusty pokój | tylko diagnostyczne `ID pokoju` (wyłączone domyślnie) — pokój nadal istnieje jako urządzenie |
| Centralka | wersja, MAC, adresy, czas centralki (data i godzina), alarmy, **alarm zbiorczy** (zapalony przy dowolnym alarmie), siła radiowa, tryb urlopowy, minimalne otwarcie zaworu, numer telefonu GSM (bez PIN-ów i haseł) |

Model encji zależy od sprzętu w pokoju, więc w pokojach z samym czujnikiem nie ma martwych
encji termostatu. Jedno odpytanie `syncvalues.cgi` na cykl zasila wszystkie encje
(`DataUpdateCoordinator`), zapis idzie przez `setregister.cgi` partiami po 20 rejestrów.

## Wymagania

- Home Assistant **2024.6** lub nowszy.
- Centrala myBERO w tej samej sieci lokalnej, dostępna po HTTP (domyślnie port 80).
- Konto w centrali: `admin` lub `root` do zmiany ustawień (konto `user` tylko odczyt).
- Znajomość adresu IP centrali — najlepiej z **rezerwacją DHCP** po MAC, żeby adres się nie zmieniał.

## Instalacja

### HACS (zalecane)

Otwórz repozytorium bezpośrednio w HACS na swojej instalacji:

[![Otwórz repozytorium myBero w HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=eWuPi&repository=ha-myBero&category=integration)

![Kroki instalacji w HACS](docs/img/instalacja-hacs.svg)

1. HACS → menu **⋮** → **Repozytoria własne**.
2. Adres: `https://github.com/eWuPi/ha-myBero`, kategoria **Integration** → *Dodaj*.
3. Na liście integracji HACS znajdź **myBero** → *Pobierz*.
4. Zrestartuj Home Assistant (Ustawienia → System → *Uruchom ponownie*).
5. **Ustawienia → Urządzenia i usługi → Dodaj integrację** → wpisz `myBero`.

### Ręcznie

1. Skopiuj katalog `custom_components/bero` z tego repozytorium do `<config>/custom_components/`
   (docelowo `<config>/custom_components/bero/manifest.json`).
2. Zrestartuj Home Assistant.
3. Dalej jak w punktach 5–7 powyżej.

### Po instalacji

- Encje pojawiają się jako urządzenia **myBero**: centralka + jedno urządzenie na pokój.
- Odświeżanie: jedno `syncvalues.cgi` na cykl (domyślnie 30 s, `scan_interval` w opcjach,
  minimum 10 s).
- Aktualizacja: HACS → *Aktualizacje* → **myBero** → *Pobierz*, potem restart HA.

## Konfiguracja

[![Dodaj integrację myBero w Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=bero)

Przycisk prowadzi prosto do formularza „Dodaj integrację”. Pierwsze użycie zapyta o adres Twojej
instalacji Home Assistant — wpisz go **ze schematem i portem**, np. `http://192.168.1.50:8123`
(zapamięta go w przeglądarce). Adres musi być osiągalny z tej przeglądarki, a Ty musisz być
zalogowany w Home Assistant; linki `my.home-assistant.io` nie działają w przeglądarce
w aplikacji GitHub na telefonie.

Jeśli przycisk nic nie otworzy, dodaj integrację ręcznie:
**Ustawienia → Urządzenia i usługi → Dodaj integrację → myBero**.

| Pole | Opis |
| --- | --- |
| Adres centrali | IP lub nazwa hosta, np. `192.168.1.50` |
| Port | domyślnie `80` |
| Użytkownik / hasło | konto `admin` lub `root` (konto `user` tylko czyta) |
| Przedrostek encji | domyślnie `bero`, np. `bero_kuchnia_glowica_temperatura` |
| Nazwa | nazwa wpisu konfiguracji w HA |

W drugim kroku flow zobaczysz propozycję przypisania czujników do pokoi (reguła pozycyjna
aplikacji myBERO: pokój `100+i` → czujnik `i+1`). Można ją poprawić — w danych centrali nie ma
jawnego przypisania. Kolejne zmiany: **Konfiguruj** na kafelku integracji (opcje: interwał,
mapowanie czujników, nazwa, przedrostek).

## Encje i nazewnictwo

Kolejność: **pokój → urządzenie → właściwość**, zarówno w nazwie, jak i w `entity_id`:

```
climate.bero_kuchnia
sensor.bero_kuchnia_czujnik_temperatura
sensor.bero_kuchnia_czujnik_wilgotnosc
sensor.bero_kuchnia_glowica_temperatura
sensor.bero_kuchnia_glowica_zawor
number.bero_kuchnia_prog_komfortowa
select.bero_kuchnia_poziom_harmonogramu
switch.bero_kuchnia_wykrywanie_okna
binary_sensor.bero_kuchnia_okno
```

`Czujnik temperatura` to pomiar czujnika BT5B/BT2 (atrybuty `zrodlo`, `czujnik_temp`,
`glowica_vtemp`), `Głowica temperatura` to `vtemp` głowicy TH2 — grzeje się od zaworu i bywa
wyraźnie wyższa, więc do automatyzacji używaj encji czujnika. W pokoju z samą głowicą powstaje
tylko jedna encja temperatury (`glowica_temperatura`, `zrodlo: glowica`).

## Zasady działania

- **Progi 10–40 °C.** `number.bero_<pokój>_prog_*` zapisują rejestry `t_lo` / `t_norm` / `t_hi`.
- **Poziom harmonogramu** = dominujący slot całego tygodnia (7 × 48 slotów, `tbl`); atrybuty
  `rozklad`, `zgodny`, `opis_poniedzialku` pokazują szczegóły. Zapis nadpisuje cały tydzień.
- **Otwarte okno** — `binary_sensor.bero_<pokój>_okno` z danych centralki; przełącznik
  `switch.bero_<pokój>_wykrywanie_okna` włącza funkcję (maska `wnd_cfg`, bit = indeks pokoju).
- **ID centralki w polu Model** urządzenia pokoju (`Pokój ID 101 (głowica + czujnik)`) —
  widoczne bez włączania encji diagnostycznych.

## Bezpieczeństwo i dobre praktyki

- **Tylko sieć lokalna.** Centrala mówi po **HTTP**, nie HTTPS — hasło idzie przez sieć jawnym
  tekstem. Nie wystawiaj centrali ani portu 80 do internetu; trzymaj ją w LAN/VLAN,
  najlepiej w osobnym VLAN-ie IoT.
- **Stały adres centrali.** Zarezerwuj adres IP w routerze (DHCP), żeby wpis konfiguracyjny
  nie przestał działać po restarcie centrali.
- **Uprawnienia minimalne.** Do odczytu wystarczy konto `user`; `admin` jest potrzebny do
  progów, blokady i harmonogramu, a `root` do pól technicznych (`downforce`, część `p1`,
  `eth_*`, `wnd_cfg`). Nie używaj konta `root`, jeśli wystarczy `admin`.
- **Nie ruszaj parowania RF.** Nigdy nie wysyłaj POST na `rfbonding.cgi` ani `radiocmd.cgi` —
  centrala wchodzi w tryb parowania i zawiesza żądanie. Integracja tych endpointów nie używa.
- **Bez sekretów w repozytorium i logach.** Dane dostępowe podajesz w flow konfiguracji i lądują
  w `.storage` Home Assistanta. Integracja nie odczytuje ani nie zapisuje pól `auth_admin`,
  `auth_user`, `gsm_pass`, `gsm_pin` — są pomijane i nie trafiają do stanów encji.
- **Nie edytuj `.storage` ręcznie.** Zmiana nazw encji i urządzeń w rejestrze HA wymaga
  restartu; ręczna edycja plików `.storage` łatwo psuje wpisy konfiguracji.
- **Ogranicz tempo odpyleń.** Jedno `syncvalues.cgi` na cykl; nie schodź poniżej 10 s
  (`scan_interval`), bo centrala jest słabym serwerem HTTP.
- **Zapisuj świadomie.** Zapis harmonogramu nadpisuje cały tydzień, a zapis poziomu zmienia
  presety wszystkich dni. Przed masowymi zmianami zrób kopię zapasową Home Assistanta.
- **Jeden wpis na centralę.** Dwa wpisy do tej samej centrali dublują encje i zwiększają
  obciążenie urządzenia.

## Testy

Testy jednostkowe nie wymagają Home Assistanta ani centrali — sprawdzają parsowanie odpowiedzi
(`syncvalues.cgi`, `getregister.cgi`), reguły modelu danych i dekodowanie harmonogramu:

```bash
pip install -r requirements-dev.txt
pytest
```

```text
70 passed
```

Zakres: `parse_sync` / `parse_registers`, dzielenie zapytań na porcje po 20 rejestrów, obsługa
HTTP 401/500/timeout, `access_denied` i `not_found` przy zapisie, `accesslevel`, mapowanie
pokój → czujnik (i odwrotność), maska blokady, dekodowanie i budowanie `tbl` (7 × 48 slotów)
oraz `slugify` polskich nazw. Ruff: `ruff check custom_components tests`.

CI (GitHub Actions, workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml)) uruchamia
ruff oraz pytest na Pythonie 3.12 i 3.13 przy każdym pushu i PR. Workflow
`hassfest`/`validate` (HACS) sprawdzają strukturę integracji.

## Debugowanie

```yaml
logger:
  default: warning
  logs:
    custom_components.bero: debug
```

W logu widać cykl odpyleń, liczbę odczytanych rejestrów i ewentualne odmowy zapisu
(`access_denied`). Nie logujemy danych uwierzytelniających.

## Rozwiązywanie problemów

- **„Nieprawidłowe dane logowania”** — integracja loguje się lokalnym kontem centralki
  (HTTP Basic), a nie kontem chmury/aplikacji myBERO, więc hasło z aplikacji nie zadziała.
  Potrzebne jest konto z uprawnieniami administratora (`accesslevel` 0–1); sprawdź je
  w centralce i wpisz ponownie w opcjach wpisu.
- **Encje `unavailable`** — centrala nie odpowiada (zmiana IP po DHCP, brak zasilania,
  inny VLAN). Sprawdź `ping`/`curl http://<adres>/syncvalues.cgi` z hosta HA.
- **Zapis kończy się błędem uprawnień** — konto nie jest `admin`/`root`; pola techniczne
  (`downforce`, `eth_*`) wymagają `root`.
- **Harmonogram wygląda inaczej niż w aplikacji** — poziom jest wyliczany jako dominujący slot
  tygodnia; pełny rozkład znajdziesz w atrybutach encji (`rozklad`, `opis_poniedzialku`).
- **Po aktualizacji brak integracji** — wymagany restart HA; sprawdź `hassfest` w CI.

## Ograniczenia

- Zapis `downforce` (siła docisku) i części parametrów `p1` wymaga poziomu `root` — konto
  `admin` dostaje `access_denied`.
- Brak obsługi parowania urządzeń RF przez integrację (świadomie — patrz bezpieczeństwo).
- Tylko HTTP; brak uwierzytelniania tokenowego po stronie centrali.

## Dokumentacja

| Plik | Zawartość |
| --- | --- |
| [`docs/api-centralki.md`](docs/api-centralki.md) | Zweryfikowane rejestry, CGI, kody błędów, ograniczenia |
| [`docs/mapowanie-czujnikow.md`](docs/mapowanie-czujnikow.md) | Przypisanie czujnik → pokój, reguła pozycyjna, typy BT2/BT5B |
| [`docs/architektura-integracji.md`](docs/architektura-integracji.md) | Model encji, urządzenia, koordynator, decyzje projektowe |
| [`docs/zalozenia-projektu.md`](docs/zalozenia-projektu.md) | Pierwotne założenia i uzasadnienie architektury |
| [`docs/przyklad-zrzut-centralki.md`](docs/przyklad-zrzut-centralki.md) | Zanonimizowany przykładowy `syncvalues.cgi` |
| [`CHANGELOG.md`](CHANGELOG.md) | Historia zmian |

## Jak możesz pomóc

- **Inny firmware / inny model centrali** — zgłoś issue z listą rejestrów z `syncvalues.cgi`
  (zanonimizowaną: bez haseł, PIN-ów, adresów IP i MAC).
- **Nieznane rejestry** — jeśli w Twojej centrali jest pole, którego integracja nie pokazuje,
  dopisz je w `docs/api-centralki.md` razem z przykładową wartością.
- **Nowy sprzęt** (np. przekaźniki, dodatkowe czujniki) — opisz, jak wygląda w `syncvalues.cgi`;
  dopiszemy encje.
- Pull requesty są mile widziane — przed dużą zmianą otwórz issue.

## Zastrzeżenia

To niezależny projekt społecznościowy. **Nie jest powiązany, wspierany ani sponsorowany** przez
producenta centrali myBERO, Home Assistant ani żadną inną stronę wymienioną w tym projekcie.
Nie zgłaszaj problemów z tą integracją do producenta centrali — nie udzieli on wsparcia.

Wszystkie znaki towarowe, nazwy handlowe i produkty należą do ich właścicieli. Odniesienia do
nich służą wyłącznie identyfikacji urządzenia i nie oznaczają powiązania ani poparcia.

Integracja korzysta z lokalnego, **nieudokumentowanego** interfejsu centrali (odpytywanie
skryptów CGI typu `syncvalues.cgi`, HTTP Basic) — to nie jest interfejs panelu WWW producenta
ani chmury myBERO; zachowanie tych skryptów poznano doświadczalnie. Interfejs może się zmienić
lub zostać wyłączony bez ostrzeżenia i może podlegać warunkom producenta. Wszystkie dane pozostają w Twojej sieci: projekt nie prowadzi
żadnych serwerów i nie wysyła danych na zewnątrz. Odpowiadasz za zgodność użytkowania
z obowiązującym prawem i warunkami producenta. Użycie na własną odpowiedzialność — ograniczenia
gwarancji opisuje [licencja](LICENSE).

## Licencja

[MIT](LICENSE) — kod: [github.com/eWuPi/ha-myBero](https://github.com/eWuPi/ha-myBero).

---

## English summary

Unofficial, community-built Home Assistant integration for **myBero / BERO** heating controllers.
It polls the controller's local `syncvalues.cgi` once per cycle and exposes per-room `climate`
entities with three temperature presets (10–40 °C), weekly schedule levels, window-open
detection, valve position, head/sensor battery and signal, plus central-unit diagnostics, separate device alarms, and a collective alarm that turns
on when anything reports a problem.
Setup is UI-only (host, port, HTTP Basic credentials, entity prefix, sensor-to-room mapping).
Writes go through `setregister.cgi` in batches of 20 registers; RF pairing endpoints are never
touched. Tested against firmware 1.0.21.40 (hardware 1.4). Requires Home Assistant 2024.6+.

This project is **not affiliated with, endorsed by, or supported by** the controller
manufacturer, the myBERO app, or Home Assistant. It relies on an undocumented local HTTP API
that may change without notice. Everything stays inside your LAN — the project runs no servers.
Use at your own risk; see the [licence](LICENSE) for warranty limitations. The repository
contains no credentials, IP addresses or MAC addresses from any real installation.
