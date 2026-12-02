"""Configuration from environment variables, the ultrafeeder way.

rid2all is configured the same way as the rest of a docker ADS-B stack
(sdr-enthusiasts ultrafeeder and friends): environment variables in the
compose service or `.env`, with every output target on one line:

    RID2ALL_CONFIG=sbs,ultrafeeder,32006;listen,30003

Constructs (separated by `;`, fields by `,` -- so values can't contain either):

    sbs,<host>,<port>          push SBS to host:port (reconnects forever)
    listen,<port>[,<bind>]     serve SBS to anyone who connects

When RID2ALL_CONFIG is unset, rid2all works out a sensible default:

    * an `ultrafeeder` host resolves (same compose network)
        -> push into its SBS input: sbs,ultrafeeder,32006
      (ultrafeeder always runs readsb with --net-sbs-in-port=32006)
    * otherwise -> serve SBS locally: listen,30003

The serial device is discovered the same way: RID2ALL_DEVICE if set, else
the first /dev/serial/by-id/* entry, else the first /dev/ttyACM*.

`load_config` is pure apart from the injectable discovery hooks, so tests
exercise discovery without a network or a radio. It returns the dict shape
the daemon consumes, plus a `notes` list describing how each value was chosen
(logged once at startup so users can see what rid2all decided).
"""

import glob
import os
import socket

ULTRAFEEDER_HOST = "ultrafeeder"
ULTRAFEEDER_SBS_IN_PORT = 32006
DEFAULT_LISTEN_PORT = 30003
DEFAULT_DB_DIR = "/rid-db"
OFF_VALUES = {"off", "none", "false", "0", "no", ""}


class ConfigError(ValueError):
    """Invalid configuration; the message tells the user what to fix."""


def _resolves(host: str) -> bool:
    try:
        socket.getaddrinfo(host, None)
        return True
    except OSError:
        return False


def list_devices() -> list[str]:
    """Candidate radio devices, most specific first."""
    return sorted(glob.glob("/dev/serial/by-id/*")) + sorted(glob.glob("/dev/ttyACM*"))


def _port(value: str, construct: str) -> int:
    try:
        port = int(value)
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise ConfigError(f"RID2ALL_CONFIG: bad port {value!r} in {construct!r}")
    return port


def parse_constructs(text: str) -> tuple[list[dict], list[dict]]:
    """Parse RID2ALL_CONFIG into (listen_targets, push_targets)."""
    listen, push = [], []
    for raw in text.split(";"):
        construct = raw.strip()
        if not construct:
            continue
        fields = [f.strip() for f in construct.split(",")]
        kind = fields[0].lower()
        if kind == "sbs":
            if len(fields) != 3 or not fields[1]:
                raise ConfigError(
                    f"RID2ALL_CONFIG: {construct!r} -- expected sbs,<host>,<port>")
            push.append({"host": fields[1], "port": _port(fields[2], construct)})
        elif kind == "listen":
            if len(fields) not in (2, 3):
                raise ConfigError(
                    f"RID2ALL_CONFIG: {construct!r} -- expected listen,<port>[,<bind>]")
            bind = fields[2] if len(fields) == 3 and fields[2] else "0.0.0.0"
            listen.append({"port": _port(fields[1], construct), "bind": bind})
        else:
            raise ConfigError(
                f"RID2ALL_CONFIG: unknown construct {fields[0]!r} in {construct!r} "
                "(use sbs,<host>,<port> or listen,<port>)")
    return listen, push


def _number(env, name: str, default, cast):
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = cast(raw)
    except ValueError:
        raise ConfigError(f"{name}: expected a number, got {raw!r}") from None
    if value <= 0:
        raise ConfigError(f"{name}: must be positive, got {raw!r}")
    return value


def load_config(environ=None, resolve=_resolves, find_devices=list_devices,
                path_exists=os.path.exists) -> dict:
    """Build the daemon config from environment variables (see module doc)."""
    env = os.environ if environ is None else environ
    notes = []

    # --- outputs ---
    spec = env.get("RID2ALL_CONFIG", "").strip()
    if spec:
        listen, push = parse_constructs(spec)
        if not (listen or push):
            raise ConfigError("RID2ALL_CONFIG has no outputs (need sbs,... or listen,...)")
        notes.append(f"outputs from RID2ALL_CONFIG: {spec}")
    elif resolve(ULTRAFEEDER_HOST):
        listen, push = [], [{"host": ULTRAFEEDER_HOST, "port": ULTRAFEEDER_SBS_IN_PORT}]
        notes.append("outputs auto-discovered: ultrafeeder found -> "
                     f"sbs,{ULTRAFEEDER_HOST},{ULTRAFEEDER_SBS_IN_PORT}")
    else:
        listen, push = [{"port": DEFAULT_LISTEN_PORT, "bind": "0.0.0.0"}], []
        notes.append("outputs default: no ultrafeeder found -> "
                     f"listen,{DEFAULT_LISTEN_PORT}")

    # --- serial device ---
    device = env.get("RID2ALL_DEVICE", "").strip()
    if device:
        notes.append(f"device from RID2ALL_DEVICE: {device}")
    else:
        found = find_devices()
        device = found[0] if found else ""
        notes.append(f"device auto-discovered: {device}" if device else
                     "device: none found yet (/dev/serial/by-id, /dev/ttyACM*) -- "
                     "will keep looking")

    # --- drone db export (tar1090 type/serial lookups) ---
    db_env = env.get("RID2ALL_DB")
    if db_env is not None and db_env.strip().lower() in OFF_VALUES:
        db_out = ""
        notes.append("db export: off (RID2ALL_DB)")
    elif db_env:
        db_out = db_env.strip()
        notes.append(f"db export: {db_out}")
    elif path_exists(DEFAULT_DB_DIR):
        db_out = f"{DEFAULT_DB_DIR}/db.csv.gz"
        notes.append(f"db export: {db_out} ({DEFAULT_DB_DIR} is mounted)")
    else:
        db_out = ""
    db_base = env.get("RID2ALL_DB_BASE", "").strip()
    if not db_base and db_out:
        candidate = os.path.join(os.path.dirname(db_out), "base-aircraft.csv.gz")
        if path_exists(candidate):
            db_base = candidate
            notes.append(f"db base: {db_base}")

    return {
        "source": {
            "device": device,
            "device_from_env": bool(env.get("RID2ALL_DEVICE", "").strip()),
            "baud": _number(env, "RID2ALL_BAUD", 115200, int),
        },
        "sbs": {"listen": listen, "push": push},
        "track": {
            "expire_seconds": _number(env, "RID2ALL_TRACK_EXPIRE", 60, int),
            "position_interval": _number(env, "RID2ALL_POSITION_INTERVAL", 1.0, float),
            "ident_interval": _number(env, "RID2ALL_IDENT_INTERVAL", 30.0, float),
        },
        "db": {"output": db_out, "base": db_base},
        "log": {"level": env.get("RID2ALL_LOG_LEVEL", "").strip() or "info"},
        "notes": notes,
    }
