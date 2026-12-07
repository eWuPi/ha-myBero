"""Testy reguł nazewnictwa i modelu danych (`const`)."""
from __future__ import annotations

import pytest
from bero.const import (
    BLOCK_BY_VALUE,
    BLOCK_OPTIONS,
    CENTRAL_VID,
    HEAD_VID_MAX,
    HEAD_VID_MIN,
    MAX_REGS_PER_REQUEST,
    PRESET_KOMFORT_PLUS,
    PRESET_KOMFORTOWA,
    PRESET_OB_NIZONA,
    PRESET_OCHRONA,
    PRESETS,
    ROOM_SENSOR_OFFSET,
    ROOM_VID_MAX,
    ROOM_VID_MIN,
    SENSOR_VID_MAX,
    SENSOR_VID_MIN,
    TBL_HEX_LEN,
    TBL_SLOT_MINUTES,
    room_vid_for_sensor,
    sensor_vid_for_room,
)


@pytest.mark.parametrize("room_vid", list(range(ROOM_VID_MIN, ROOM_VID_MAX + 1)))
def test_sensor_vid_stays_in_sensor_range(room_vid: int) -> None:
    assert SENSOR_VID_MIN <= sensor_vid_for_room(room_vid) <= SENSOR_VID_MAX


def test_sensor_vid_unique_per_room() -> None:
    vids = [sensor_vid_for_room(room) for room in range(ROOM_VID_MIN, ROOM_VID_MAX + 1)]
    assert len(set(vids)) == len(vids)


def test_room_and_sensor_mapping_are_inverse() -> None:
    for room in range(ROOM_VID_MIN, ROOM_VID_MAX + 1):
        assert room_vid_for_sensor(sensor_vid_for_room(room)) == room


def test_room_offset_matches_documentation() -> None:
    assert ROOM_SENSOR_OFFSET == 1
    assert sensor_vid_for_room(101) == 2  # pokój 101 → czujnik 2 (potwierdzone danymi)


def test_vid_ranges_do_not_overlap() -> None:
    assert CENTRAL_VID < SENSOR_VID_MIN
    assert SENSOR_VID_MAX < HEAD_VID_MIN
    assert HEAD_VID_MAX < ROOM_VID_MIN
    assert ROOM_VID_MIN <= ROOM_VID_MAX


def test_block_options_roundtrip() -> None:
    assert set(BLOCK_BY_VALUE) == set(BLOCK_OPTIONS.values())
    for label, value in BLOCK_OPTIONS.items():
        assert BLOCK_BY_VALUE[value] == label


def test_block_values_fit_two_low_bits_of_temp_pre() -> None:
    # Poziom presetu zajmuje 2 najniższe bity temp_pre, blokada wyższe.
    assert all(value % 4 == 0 for value in BLOCK_OPTIONS.values())
    assert len({value % 4 for value in BLOCK_OPTIONS.values()}) == 1


def test_presets_match_level_indexes() -> None:
    assert [PRESET_OCHRONA, PRESET_OB_NIZONA, PRESET_KOMFORTOWA, PRESET_KOMFORT_PLUS] == [0, 1, 2, 3]
    assert len(PRESETS) == 4
    assert len(set(PRESETS)) == 4


def test_schedule_constants() -> None:
    assert TBL_SLOT_MINUTES == 30
    assert 24 * 60 // TBL_SLOT_MINUTES == 48, "48 półgodzin na dobę"
    assert TBL_HEX_LEN == 7 * 24


def test_max_regs_per_request() -> None:
    assert MAX_REGS_PER_REQUEST == 20
