"""Env-var configuration: constructs, discovery, defaults, errors."""

import pytest

from rid2all.config import ConfigError, load_config, parse_constructs


def cfg(env=None, ultrafeeder=False, devices=(), paths=()):
    return load_config(
        environ=env or {},
        resolve=lambda host: ultrafeeder and host == "ultrafeeder",
        find_devices=lambda: list(devices),
        path_exists=lambda p: p in paths,
    )


# --- RID2ALL_CONFIG constructs ---------------------------------------------

def test_single_push():
    listen, push = parse_constructs("sbs,ultrafeeder,32006")
    assert listen == []
    assert push == [{"host": "ultrafeeder", "port": 32006}]


def test_multiple_constructs_whitespace_and_empty_segments():
    listen, push = parse_constructs(
        " sbs, ultrafeeder ,32006 ;; sbs,feed.example.org,30105; listen,30003,127.0.0.1 ;")
    assert push == [{"host": "ultrafeeder", "port": 32006},
                    {"host": "feed.example.org", "port": 30105}]
    assert listen == [{"port": 30003, "bind": "127.0.0.1"}]


def test_listen_bind_defaults_to_all_interfaces():
    assert parse_constructs("listen,30003")[0] == [{"port": 30003, "bind": "0.0.0.0"}]


def test_keyword_is_case_insensitive():
    assert parse_constructs("SBS,host,1")[1] == [{"host": "host", "port": 1}]


@pytest.mark.parametrize("text, fragment", [
    ("sbs,host", "expected sbs,<host>,<port>"),
    ("sbs,,32006", "expected sbs,<host>,<port>"),
    ("sbs,host,32006,extra", "expected sbs,<host>,<port>"),
    ("sbs,host,notaport", "bad port"),
    ("sbs,host,0", "bad port"),
    ("sbs,host,70000", "bad port"),
    ("listen", "expected listen,<port>"),
    ("listen,abc", "bad port"),
    ("beast,host,30004", "unknown construct 'beast'"),
])
def test_bad_constructs_name_the_problem(text, fragment):
    with pytest.raises(ConfigError, match=fragment.replace("(", r"\(").replace(")", r"\)")):
        parse_constructs(text)


def test_config_with_only_separators_is_an_error():
    with pytest.raises(ConfigError, match="no outputs"):
        cfg({"RID2ALL_CONFIG": " ; ; "})


# --- output discovery -------------------------------------------------------

def test_ultrafeeder_discovered_when_config_unset():
    c = cfg(ultrafeeder=True)
    assert c["sbs"] == {"listen": [], "push": [{"host": "ultrafeeder", "port": 32006}]}
    assert any("auto-discovered: ultrafeeder" in n for n in c["notes"])


def test_listen_default_without_ultrafeeder():
    c = cfg(ultrafeeder=False)
    assert c["sbs"] == {"listen": [{"port": 30003, "bind": "0.0.0.0"}], "push": []}
    assert any("no ultrafeeder" in n for n in c["notes"])


def test_explicit_config_disables_discovery():
    c = cfg({"RID2ALL_CONFIG": "listen,40000"}, ultrafeeder=True)
    assert c["sbs"] == {"listen": [{"port": 40000, "bind": "0.0.0.0"}], "push": []}


# --- device discovery -------------------------------------------------------

def test_device_first_discovered_wins():
    c = cfg(devices=["/dev/serial/by-id/usb-DroneScout-if00", "/dev/ttyACM0"])
    assert c["source"]["device"] == "/dev/serial/by-id/usb-DroneScout-if00"


def test_device_env_overrides_discovery():
    c = cfg({"RID2ALL_DEVICE": "tcp:fake:5760"}, devices=["/dev/ttyACM0"])
    assert c["source"]["device"] == "tcp:fake:5760"


def test_no_device_is_not_an_error():
    c = cfg(devices=[])
    assert c["source"]["device"] == ""
    assert any("none found yet" in n for n in c["notes"])


def test_real_list_devices_orders_by_id_first(monkeypatch):
    from rid2all import config
    fake = {"/dev/serial/by-id/*": ["/dev/serial/by-id/b", "/dev/serial/by-id/a"],
            "/dev/ttyACM*": ["/dev/ttyACM1", "/dev/ttyACM0"]}
    monkeypatch.setattr(config.glob, "glob", lambda pattern: fake[pattern])
    assert config.list_devices() == ["/dev/serial/by-id/a", "/dev/serial/by-id/b",
                                     "/dev/ttyACM0", "/dev/ttyACM1"]


# --- db export --------------------------------------------------------------

def test_db_off_by_default_without_mount():
    assert cfg()["db"] == {"output": "", "base": ""}


def test_db_auto_enabled_when_rid_db_mounted():
    c = cfg(paths={"/rid-db"})
    assert c["db"] == {"output": "/rid-db/db.csv.gz", "base": ""}


def test_db_base_picked_up_next_to_output():
    c = cfg(paths={"/rid-db", "/rid-db/base-aircraft.csv.gz"})
    assert c["db"] == {"output": "/rid-db/db.csv.gz",
                       "base": "/rid-db/base-aircraft.csv.gz"}


@pytest.mark.parametrize("value", ["off", "OFF", "none", "false", "0", ""])
def test_db_can_be_switched_off_even_when_mounted(value):
    assert cfg({"RID2ALL_DB": value}, paths={"/rid-db"})["db"]["output"] == ""


def test_db_explicit_paths():
    c = cfg({"RID2ALL_DB": "/data/x.csv.gz", "RID2ALL_DB_BASE": "/data/base.csv.gz"})
    assert c["db"] == {"output": "/data/x.csv.gz", "base": "/data/base.csv.gz"}


# --- scalars ----------------------------------------------------------------

def test_defaults():
    c = cfg()
    assert c["source"]["baud"] == 115200
    assert c["track"] == {"expire_seconds": 60, "position_interval": 1.0,
                          "ident_interval": 30.0}
    assert c["log"]["level"] == "info"


def test_scalar_overrides():
    c = cfg({"RID2ALL_BAUD": "57600", "RID2ALL_TRACK_EXPIRE": "30",
             "RID2ALL_POSITION_INTERVAL": "0.5", "RID2ALL_IDENT_INTERVAL": "10",
             "RID2ALL_LOG_LEVEL": "debug"})
    assert c["source"]["baud"] == 57600
    assert c["track"] == {"expire_seconds": 30, "position_interval": 0.5,
                          "ident_interval": 10.0}
    assert c["log"]["level"] == "debug"


@pytest.mark.parametrize("name, value", [
    ("RID2ALL_BAUD", "fast"), ("RID2ALL_TRACK_EXPIRE", "1.5"),
    ("RID2ALL_POSITION_INTERVAL", "-1"), ("RID2ALL_IDENT_INTERVAL", "0"),
])
def test_bad_scalars_are_clear_errors(name, value):
    with pytest.raises(ConfigError, match=name):
        cfg({name: value})
