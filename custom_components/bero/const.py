"""Stałe integracji BERO."""
from __future__ import annotations

DOMAIN = "bero"

# Repozytorium integracji — link „Więcej o urządzeniu” w informacji o urządzeniu.
DOCUMENTATION_URL = "https://github.com/eWuPi/ha-myBero"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_PREFIX = "prefix"
CONF_NAME = "name"
CONF_SENSOR_MAP = "sensor_map"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_PORT = 80
DEFAULT_PREFIX = "bero"
DEFAULT_NAME = "BERO"
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 300

SCAN_TIMEOUT = 1.2
SCAN_CONCURRENCY = 96

# Centralka zwraca maks. 20 rejestrów na jedno getregister/setregister.cgi —
# nadmiarowe pary są po cichu pomijane, więc żądania trzeba dzielić.
MAX_REGS_PER_REQUEST = 20

# Zakresy vid (wg dokumentacji producenta)
CENTRAL_VID = 0
SENSOR_VID_MIN = 1
SENSOR_VID_MAX = 20
HEAD_VID_MIN = 21
HEAD_VID_MAX = 70
ROOM_VID_MIN = 100
ROOM_VID_MAX = 119

# temp_pre: niskie 2 bity = poziom, wyższe = blokada
PRESETS = ["ochrona", "obnizona", "komfortowa", "komfort_plus"]
PRESET_OCHRONA = 0
PRESET_OB_NIZONA = 1
PRESET_KOMFORTOWA = 2
PRESET_KOMFORT_PLUS = 3

BLOCK_OPTIONS = {"brak": 0, "stala": 4, "1h": 16, "2h": 32}
BLOCK_BY_VALUE = {v: k for k, v in BLOCK_OPTIONS.items()}

TRV_MODES = {"normalny": 0, "zawsze_otwarte": 1, "zawsze_zamkniete": 2}
# Panel WWW centralki („Tryb pracy”) nazywa heating_mode=0 „Tryb zima”, 1 = „Tryb lato”.
HEATING_MODES = {"zima": 0, "lato": 1}

# Wykrywanie otwartego okna per pokój: rejestr wnd_cfg to maska bitowa,
# bit (room_vid - ROOM_VID_MIN) = pokój ma włączone wykrywanie
# (APK: d.java — `d8 = d(0) | (1 << room.f2579u)` przy zapisie wnd_cfg).
WND_CFG_REG = "wnd_cfg"

# alarm: bity
ALARM_BITS = {
    "bateria": 0,
    "brak_lacznosci": 1,
    "blad_czujnika": 2,
    "blad_wilgotnosci": 3,
}
ROOM_ALARM_WINDOW = 1
# Znane bity alarmu urządzenia — tylko one decydują o stanie encji alarmu.
ALARM_MASK = 0b1111

# rejestry progów
THRESHOLD_REGS = ("t_lo", "t_norm", "t_hi")
THRESHOLD_KEYS = ("prog_obnizona", "prog_komfortowa", "prog_komfort_plus")

# Przypisanie czujnik→pokój: reguła pozycyjna aplikacji myBERO.
# Pokój o indeksie i (vid 100+i) ma czujnik o vid i+1. Potwierdzone dekompilacją APK
# (com.mybero.android.app.api.d0, metoda h(): `this.f2582x = j0Var.a(i18 + 1)`, gdzie
# i18 = indeks pokoju) oraz danymi centralki: Kuchnia (101) → czujnik 2 i głowica 24
# (room_id=1). Centralka nie przechowuje tej mapy jawnie — wynika ona z numeracji slotów.
ROOM_SENSOR_OFFSET = 1


def sensor_vid_for_room(room_vid: int) -> int:
    """Vid czujnika przypisanego do pokoju wg reguły aplikacji myBERO."""
    return room_vid - ROOM_VID_MIN + ROOM_SENSOR_OFFSET


def room_vid_for_sensor(sensor_vid: int) -> int:
    """Odwrotność reguły: vid pokoju, w którym aplikacja pokazuje dany czujnik."""
    return sensor_vid - ROOM_SENSOR_OFFSET + ROOM_VID_MIN


# Domyślne podpowiedzi w kreatorze/opcjach (nadpisywalne przez użytkownika).
# Puste pokoje pomijamy — reguła pozycyjna i tak przypisze czujniki automatycznie.
# Czujnik BT2 (vid 10) nie jest „osobnym czujnikiem zewnętrznym”: to czujnik
# pokoju „Na podwórku” (vid 109) — reguła pokój 100+i → czujnik i+1.
KNOWN_SENSOR_MAP: dict[str, str] = {}

# harmonogram
TBL_SLOT_MINUTES = 30
TBL_CHARS_PER_DAY = 24
TBL_HEX_LEN = 168
