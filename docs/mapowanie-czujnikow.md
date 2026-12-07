# Przypisanie czujnik → pokój

Centralka BERO nie przechowuje przypisania czujnika temperatury/wilgotności do pokoju.
Nie ma go w żadnym rejestrze (czujnik nie ma pola `room_id`), nie ma go też w chmurze
myBERO — aplikacja wylicza je z numeracji slotów radiowych. Ten dokument zbiera dowody
i opisuje, jak integracja korzysta z tej reguły.

## 1. Co widać w aplikacji i w API

| Miejsce | Co pokazuje |
| --- | --- |
| Aplikacja → pokój → *Konfiguracja → Parametry zaawansowane → Urządzenia radiowe* | typ urządzenia i jego firmware (`BT5B (1.2)`, `TH2 (2.9)`), poziom baterii i sygnału — **bez vid, bez numeru seryjnego** |
| `getdevices.cgi` | inwentarz urządzeń radiowych: `vid`, typ (`BT5B`/`BT2`/`TH2`), firmware, `bat`, `sig`, `s` (zajęty/wolny) |
| `syncvalues.cgi` | rejestry czujnika: `temp`, `rh`, `bat`, `sig`, `tlo`/`thi`, `rlo`/`rhi`, `lock`, `alarm` — **brak odniesienia do pokoju** |
| `syncvalues.cgi?extended` | tylko inwentarz (`vid;unixtime;s:1;sn:…;t:BT5B;v:1.2`) |
| chmura (`?config&id=…`) | schemat urządzeń i rejestrów; brak pola przypisania |

Przeszukanie lokalnego API pod kątem ukrytego mapowania nie dało wyniku: słownik 579 nazw
CGI i po ~6500 nazw `tid` na typach `vid 0/1/21/100` zwrócił wyłącznie znane, udokumentowane
rejestry. `room_id` istnieje **tylko na głowicach** (`TH2`), bo to one sterują zaworem
w danym pokoju. Czujnik jest dla centralki wyłącznie urządzeniem radiowym w slocie 1–20.

## 2. Reguła, której używa aplikacja

Pokój o indeksie `i` (vid `100 + i`) należy do czujnika ze slotu `i + 1` (vid `i + 1`).
Potwierdza to dekompilacja aplikacji (klasa modelu pokoju):

```java
int i17 = hVar.f2616l;              // CFG_ROOM_START_VID = 100
int i18 = this.f2579u;              // indeks pokoju (0..)
this.f2581w = j0Var.a(i17 + i18);   // pokój   = vid 100 + i
this.f2582x = j0Var.a(i18 + 1);     // czujnik = vid i + 1   ← reguła
```

Czyli: pokój 100 → czujnik 1, pokój 101 → czujnik 2, … pokój 119 → czujnik 20.

Praktyczna konsekwencja: to nie jest „mapowanie”, które można odczytać albo zapisać — to
**konwencja numeracji**. Zmiana przypisania w aplikacji (usunięcie i ponowne sparowanie
czujnika w innym pokoju) zmienia sloty, a nie osobne pole.

## 3. Jak korzysta z tego integracja

- `const.py`: `ROOM_SENSOR_OFFSET = 1` oraz funkcje `sensor_vid_for_room()` /
  `room_vid_for_sensor()` — jedno miejsce z regułą, używane przez koordynator i kreator.
- `coordinator.room_sensor_vid(room_vid)`: najpierw sprawdza nadpisanie z **Opcji**
  (`sensor_map`), potem stosuje regułę pozycyjną.
- Kreator konfiguracji proponuje mapowanie wyliczone regułą (każdy pokój dostaje swój
  czujnik), a w drugim kroku można je poprawić. Domyślne `KNOWN_SENSOR_MAP` jest puste —
  żadne dane konkretnej instalacji nie są wpisane w kod.
- Encje powstają z tego, co faktycznie jest w centralce: pokój z czujnikiem ma
  `czujnik_temperatura` (+ `czujnik_wilgotnosc`, jeśli czujnik podaje RH), pokój z głowicą
  ma `glowica_temperatura` i `zawor`, pokój z oboma — wszystkie cztery.

### Kiedy nadpisać mapowanie ręcznie

- czujnik został przeniesiony i w centralce zajmuje slot inny niż `pokój − 99`,
- w jednym pokoju pracują dwa czujniki (integracja obsługuje jeden na pokój),
- czujnik zewnętrzny (BT2, bez RH) jest podpięty do pokoju o innym indeksie.

Nadpisanie: **Ustawienia → Urządzenia i usługi → myBero → Konfiguruj → Przypisanie
czujników**. Wartości są trwałe (zapis w opcjach wpisu), reguła działa dalej dla pokoi,
których nie nadpisano.

## 4. Typy czujników

| Typ | Rejestry | Uwagi |
| --- | --- | --- |
| `BT5B` | `temp`, `rh`, `bat`, `sig`, `tlo`, `thi`, `rlo`, `rhi`, `lock`, `alarm` | temperatura i wilgotność |
| `BT2` | `temp`, `bat`, `sig`, `tlo`, `thi`, `alarm` (`rh` pusty) | czujnik zewnętrzny, bez wilgotności; w HA powstaje bez encji wilgotności |

Bateria i sygnał są per urządzenie, więc po nadpisaniu mapowania encje baterii wędrują razem
z czujnikiem — nie trzeba ich poprawiać osobno.
