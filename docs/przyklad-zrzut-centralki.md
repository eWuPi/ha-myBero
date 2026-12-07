# Przykładowy odczyt centralki (`syncvalues.cgi`)

Surowa odpowiedź endpointu, na której oparte są parsery integracji. **Dane są zmyślone**
(adresy, MAC, `device_id`, nazwy i wartości nie pochodzą z żadnej realnej instalacji);
format jest zachowany 1:1.

Źródło: `GET /syncvalues.cgi` → `http://192.0.2.10` (fw 1.0.21.40, hw 1.4, `device_id 1000`).
Znacznik czasu centralki: `1796661720` (unixtime), strefa `CET-1CEST,M3.5.0/2,M10.5.0/3`.

## Format surowy (jedna linia na urządzenie)

```
0;1796661720;s:1;device_id:1000;device_name:Przyklad;device_location:;device_type:bero;device_soft_version:1.0.21.40;device_hard_version:1.4;auth_admin:[REDACTED];auth_user:[REDACTED];accesslevel:1;datetime:1796661720;localtimezone:CET-1CEST%2CM3.5.0%2F2%2CM10.5.0%2F3;eth_mac:020000000001;eth_ip:192.0.2.10;eth_mask:255.255.255.0;eth_gate:192.0.2.1;eth_dns:8.8.8.8;eth_dns_timeout:1500;eth_dhcp:1;eth_ip_ro:192.0.2.10;eth_mask_ro:255.255.255.0;eth_gate_ro:192.0.2.1;eth_iface:1;gsm_pin:[REDACTED];gsm_apn:;gsm_login:;gsm_pass:[REDACTED];gsm_network:0;gsm_rssi:0;remote_server_status:3;rf_channel:0;rf_band:1;rf_power:3;rf_update:0;rf_offset:0;log:0;opt:0;remote_server:1;power_state:1;trv_calib_day:7;trv_calib_hour:12;trv_mode:0;wnd_time:20;wnd_hist:0.60;wnd_cfg:63;heating_mode:0;temp_hist:1.00;rh_hist:1;loc_time_exp:1209600;alarm_ipconflict:0;alarm_sdcard:0;alarm_gsm:0;holiday_en:0;holiday_start:0;holiday_stop:0;holiday_temp:7.00;holiday_state:0;temp_no_frost:7.00;trv_min_pos:4;
1;1796661121;s:1;t:BT5B;v:1.2;temp:18.68;rh:50.65;tlo:1500;thi:1500;rlo:150;rhi:150;lock:0;bat:84;sig:88;alarm:0;
10;1796661610;s:1;t:BT2;v:1.7;temp:0.44;rh:;tlo:1500;thi:1500;rlo:150;rhi:150;lock:0;bat:100;sig:88;alarm:0;
24;1796661624;s:1;t:TH2;v:2.9;vpos:40;vtemp:24.10;bat:61;sig:70;room_id:1;vpos_min:0;vpos_range:40;downforce:0;alarm:0;trv_range:668;
101;1796661720;s:1;t_lo:18.70;t_norm:21.50;t_hi:23.00;heat:1;temp_pre:2;temp:21.50;relays:1;hb0:0;hb1:0;p1:6;loc_in:1;loc_out:3;enable:101;tbl:5555a5aaaaaaaaaaaaaaaa555555a5aaaaaaaaaaaaaaaa555555a5aaaaaaaaaaaaaaaa555555a5aaaaaaaaaaaaaaaa555555a5aaaaaaaaaaaaaaaa555555a5aaaaaaaaaaaaaaaa555555a5aaaaaaaaaaaaaaaa55;alarm:0;name:Pokoj%20101;
```

Wiersze `[REDACTED]` w polach `auth_admin`, `auth_user`, `gsm_pin`, `gsm_pass` są celowo
puste — integracja tych rejestrów **nie czyta** i nie wystawia ich w encjach.

## Jak wyglądają dane po sparsowaniu

Pokoje (`vid` 100–119). Aktywny pokój ma `enable` równy swojemu `vid`, nieużywany `enable=255`
i puste `name`:

| vid | nazwa | `t_lo` | `t_norm` | `t_hi` | `temp_pre` | `temp` | `heat` | `enable` | głowica (`room_id`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | Pokój 100 | 19.00 | 21.30 | 23.00 | 2 | 21.30 | 1 | 100 | 21 (0) |
| 101 | Pokój 101 | 18.70 | 21.50 | 23.00 | 2 | 21.50 | 1 | 101 | 24 (1) |
| … | … | … | … | … | … | … | … | … | … |
| 111 | — | 19.00 | 21.00 | 23.00 | 1 | 21.00 | 0 | 255 | — |

Czujniki (`vid` 1–20):

| vid | typ | `temp` [°C] | `rh` [%] | `bat` [%] | `sig` [%] | `alarm` |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | BT5B | 18.68 | 50.65 | 84 | 88 | 0 |
| 10 | BT2 | 0.44 | — | 100 | 88 | 0 |

Głowice (`TH2`):

| vid | `vtemp` [°C] | `vpos` | `room_id` | pokój | `bat` | `sig` |
| --- | --- | --- | --- | --- | --- | --- |
| 21 | 21.80 | 40 | 0 | 100 | 71 | 85 |
| 24 | 24.10 | 40 | 1 | 101 | 61 | 70 |

## Czego w odczycie NIE MA

- `room_id` przy czujnikach (`BT5B`, `BT2`) — pole występuje wyłącznie na głowicach `TH2`.
  Przypisanie czujnik → pokój wylicza aplikacja z numeracji slotów, patrz
  [`mapowanie-czujnikow.md`](mapowanie-czujnikow.md).
- Nazw urządzeń radiowych (producent nie wystawia ich w `syncvalues.cgi`, tylko typ i firmware).
- Haseł i PIN-ów w formie jawnej: pola `auth_*` i `gsm_*` są w tym zrzucie wycięte, a
  w normalnej odpowiedzi centralki zawierają dane uwierzytelniające (dlatego integracja ich
  nie odczytuje).
