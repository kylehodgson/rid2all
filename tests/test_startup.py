"""Startup behaviour: TOML refusal, config errors, waiting for the radio."""

import logging

import pytest

from rid2all.main import main
from rid2all.source import MavlinkSource


def test_config_flag_is_refused_with_migration_hint(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["-c", "/data/config.toml"])
    assert exc.value.code == 2
    assert "RID2ALL_CONFIG" in capsys.readouterr().err


def test_bad_env_exits_cleanly(monkeypatch, capsys):
    monkeypatch.setenv("RID2ALL_CONFIG", "beast,host,30004")
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    assert "unknown construct 'beast'" in capsys.readouterr().err


def _source(device="", finder=None):
    return MavlinkSource(device, 115200, on_odid=None, on_adsb=None,
                         reconnect_delay=0, find_devices=finder)


def test_missing_radio_logs_once_then_picks_up_hotplug(caplog):
    plugged = []
    src = _source(finder=lambda: list(plugged))
    with caplog.at_level(logging.INFO, logger="rid2all.source"):
        assert src._device_present() is False
        assert src._device_present() is False
        waits = [r for r in caplog.records if "waiting for the radio" in r.message]
        assert len(waits) == 1
        plugged.append("/dev/null")       # exists on any POSIX box
        assert src._device_present() is True
        assert src.device == "/dev/null"
        assert any("radio found: /dev/null" in r.message for r in caplog.records)


def test_explicit_missing_device_path_waits():
    src = _source(device="/dev/does-not-exist")
    assert src._device_present() is False


def test_non_path_devices_are_not_checked_on_disk():
    # pymavlink URLs (tcp:, udpin:) are used for testing without a radio
    assert _source(device="tcp:fake-dronescout:5760")._device_present() is True
