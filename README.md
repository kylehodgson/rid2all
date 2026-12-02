# rid2all

**Remote ID to anything.** A small daemon that reads drone Remote ID from
[DroneScout](https://dronescout.co/) radios and republishes it as
[SBS BaseStation](http://woodair.net/sbs/article/barebones42_socket_data.htm),
so drones land in the same pipelines as classic ADS-B: `readsb`,
`ultrafeeder`, `tar1090`, and any network that ingests SBS.

It complements the open-source ADS-B stack rather than replacing it. Your
1090 MHz feed keeps flowing exactly as before, and rid2all adds drones as one
more source. It works with or without any particular aggregator.

```
DroneScout DS110/DS220/DB120 ──MAVLink (USB serial)──▶ rid2all ──SBS──▶ ultrafeeder ──▶ tar1090 map
                                                          └──SBS──▶ any other SBS consumer (optional)
```

## Add it to an ultrafeeder stack (the usual way)

If you run [ultrafeeder](https://github.com/sdr-enthusiasts/docker-adsb-ultrafeeder)
with docker compose (e.g. in `/opt/adsb`), plug the DroneScout radio into a
USB port and paste this into the `services:` section of your
`docker-compose.yml`:

```yaml
  rid2all:
    image: ghcr.io/kylehodgson/rid2all:0.2.0
    container_name: rid2all
    hostname: rid2all
    restart: unless-stopped
    device_cgroup_rules:
      - "c 166:* rwm"
    volumes:
      - /dev:/dev:ro
    environment:
      - TZ=${FEEDER_TZ:-UTC}
```

```sh
docker compose up -d
docker logs rid2all
```

That's all. No config file, and no changes to ultrafeeder or `.env`. rid2all
finds the radio, sees `ultrafeeder` on the compose network, and pushes drones
into ultrafeeder's SBS input (port 32006, always enabled). Drones appear on
your tar1090 map with `FFxxxx` hexes. The log says what it found:

```
config: outputs auto-discovered: ultrafeeder found -> sbs,ultrafeeder,32006
config: device auto-discovered: /dev/serial/by-id/usb-...
sbs push connected ultrafeeder:32006
```

The same block, with comments, is in
[`compose-examples/ultrafeeder-service.yml`](compose-examples/ultrafeeder-service.yml).

> **Note:** ultrafeeder's beast feeds to aggregators carry only Mode-S
> messages. readsb doesn't forward SBS-sourced aircraft on them, so drones
> reach an aggregator only if it ingests SBS and you push to it (below).

### Sending drones to more places

List every destination on one line in `RID2ALL_CONFIG`, ultrafeeder style:
constructs separated by `;`, fields by `,`.

```yaml
    environment:
      - RID2ALL_CONFIG=sbs,ultrafeeder,32006;sbs,feed.example.net,30105;listen,30003
```

| Construct | Meaning |
|---|---|
| `sbs,<host>,<port>` | push SBS to host:port (reconnects automatically) |
| `listen,<port>[,<bind>]` | serve SBS to anyone who connects, e.g. `nc rid2all 30003` |

Setting `RID2ALL_CONFIG` turns off auto-discovery, so include
`sbs,ultrafeeder,32006` yourself if you still want the local map.

### Drone icon and details in tar1090 (optional)

rid2all can also write a readsb aircraft database (tar1090-db csv format)
with one entry per drone. It contains type code `Q1`/`Q4` for tar1090's drone
icon, the description "Unmanned Rotorcraft (Remote ID)", and the full Remote ID
serial. readsb re-reads it every 30 s. Share a directory between the two
containers:

```yaml
  rid2all:
    # ... as above, plus:
    volumes:
      - /dev:/dev:ro
      - ./rid-db:/rid-db          # rid2all writes /rid-db/db.csv.gz when this is mounted

  ultrafeeder:
    # ... your existing service, plus:
    environment:
      - READSB_EXTRA_ARGS=--db-file=/rid-db/db.csv.gz   # container path
    volumes:
      - ./rid-db:/rid-db:ro
```

If your stack already sets `READSB_EXTRA_ARGS`, append the flag to the
existing value.

If the station also has an SDR (real aircraft), copy the standard database in
so real-aircraft lookups keep working. rid2all concatenates the two
automatically:

```sh
docker cp ultrafeeder:/usr/local/share/tar1090/aircraft.csv.gz ./rid-db/base-aircraft.csv.gz
```

### Troubleshooting

- **`waiting for the radio`**: the radio isn't plugged in, or isn't a USB
  ACM device. Check `ls -l /dev/serial/by-id/ /dev/ttyACM*` on the host.
  rid2all picks it up as soon as it appears, so there's no need to restart.
  If your radio shows up as `/dev/ttyUSB*` instead, set
  `RID2ALL_DEVICE=/dev/ttyUSB0` and use `"c 188:* rwm"` in
  `device_cgroup_rules`.
- **`outputs default: no ultrafeeder found`**: rid2all isn't on the same
  compose network as a container named `ultrafeeder`. Add it to the same
  `docker-compose.yml`, or set `RID2ALL_CONFIG` explicitly.
- **`sbs push ... failed`**: rid2all retries forever with backoff. Check that
  the target is up.

## Standalone (no ultrafeeder)

```yaml
# docker-compose.yml
services:
  rid2all:
    image: ghcr.io/kylehodgson/rid2all:0.2.0
    container_name: rid2all
    restart: unless-stopped
    device_cgroup_rules:
      - "c 166:* rwm"
    volumes:
      - /dev:/dev:ro
    ports:
      - "30003:30003"
```

With no ultrafeeder around, rid2all serves SBS on port 30003. Watch it with
`nc localhost 30003` while a drone transmits in range. Point any SBS
consumer at it, or set `RID2ALL_CONFIG` to push instead.

### plain readsb (bare metal)

Give readsb an SBS input (append to `NET_OPTIONS` in `/etc/default/readsb`,
then restart readsb):

```
--net-sbs-in-port 30006
```

and push to it with `RID2ALL_CONFIG=sbs,127.0.0.1,30006`.

### Without Docker (systemd)

```sh
sudo python3 -m venv /opt/rid2all/venv
sudo /opt/rid2all/venv/bin/pip install git+https://github.com/kylehodgson/rid2all@v0.2.0
sudo mkdir -p /etc/rid2all
sudo cp rid2all.env.example /etc/rid2all/rid2all.env      # edit as needed
sudo cp systemd/rid2all.service /etc/systemd/system/
sudo systemctl enable --now rid2all
```

The unit runs as user `rid2all` in group `plugdev`, which owns the radio on
Raspberry Pi OS. See `systemd/rid2all.service`.

## Configuration reference

All settings are environment variables. Every one is optional;
[`rid2all.env.example`](rid2all.env.example) lists them with comments.

| Variable | Default | |
|---|---|---|
| `RID2ALL_CONFIG` | auto: `sbs,ultrafeeder,32006` if ultrafeeder resolves, else `listen,30003` | outputs (see above) |
| `RID2ALL_DEVICE` | auto: first `/dev/serial/by-id/*`, else first `/dev/ttyACM*` | radio serial device |
| `RID2ALL_BAUD` | `115200` | DroneScout supports only 115200 |
| `RID2ALL_DB` | `/rid-db/db.csv.gz` when `/rid-db` exists, else off | drone db export; `off` disables |
| `RID2ALL_DB_BASE` | `base-aircraft.csv.gz` next to the db, if present | standard db to concatenate |
| `RID2ALL_LOG_LEVEL` | `info` | `debug`, `info`, `warning` |
| `RID2ALL_TRACK_EXPIRE` | `60` | seconds without radio messages before a drone is dropped |
| `RID2ALL_POSITION_INTERVAL` | `1.0` | max position (MSG,3/4) rate per drone, seconds |
| `RID2ALL_IDENT_INTERVAL` | `30.0` | re-send identification (MSG,1) every N seconds |

Upgrading from 0.1.x: `config.toml` is gone. Translate each
`[[sbs.push]]` and `[[sbs.listen]]` entry into one `RID2ALL_CONFIG` construct,
drop the config volume and `user:` line, and use the `device_cgroup_rules`
and `/dev` mount shown above.

## Features

- **Both DroneScout output formats**, auto-detected per message:
  `MAVLink OPEN_DRONE_ID_MESSAGE_PACK` (Remote ID) and `MAVLink ADSB_VEHICLE`.
  Switch the radio's UART message type any time without restarting.
- **Multiple drones at once**: one track table keyed by Remote ID serial
  (or ADS-B ICAO), with expiry and per-aircraft cadence.
- **Stable ICAO synthesis**: drones have no Mode-S address, so rid2all uses
  the Bluemark convention: `FF` (an unassigned ICAO prefix) plus a checksum
  of the Remote ID serial. The same drone maps to the same ICAO everywhere.
- **Correct SBS semantics**: speed in knots, altitude in feet, GNSS altitude
  preferred, and ODID ground/emergency status mapped to SBS flags.
- **Hot-plug**: the radio can be unplugged and replugged without a restart.

## ODID → SBS mapping

| ODID field | SBS usage |
|---|---|
| BasicID `UAS ID` (serial preferred) | ICAO = `FF` + checksum(serial); callsign = first 4 + last 4 chars |
| Location `latitude/longitude` | MSG,3 lat/lon |
| `altitude geometric` (fallback: barometric) | MSG,3 altitude (m→ft) |
| `speed horizontal` | MSG,4 groundspeed (m/s→kt) |
| `direction` | MSG,4 track |
| `speed vertical` | MSG,3 vertical rate (m/s→ft/min) |
| `status`: ground / airborne / emergency / system failure | SBS on-ground / emergency flags |
| MAVLink `ADSB_VEHICLE` (ICAO, callsign, squawk, …) | mapped directly |

Message cadence: MSG,1 ident on first sight, on callsign change, and every
30 s. MSG,3 + MSG,4 every second per aircraft while the radio keeps it
fresh; a stationary drone is held with a 10 s keep-alive.

## Related projects

| Repo | What it is |
|---|---|
| **rid2all** (this repo) | The bridge itself: DroneScout radio → SBS. MIT-licensed and standalone. |
| [wellclear-infra](https://github.com/kylehodgson/wellclear-infra) | Public infrastructure for the [WellClear](https://wellclear.aero) community network (readsb hub, mlat-server, tar1090 map with a Remote ID drone marker), plus its feeder docs. |

Images are published to `ghcr.io/kylehodgson/rid2all` (amd64, arm64,
arm/v7) for each release tag. Pin a version rather than using `latest`.

## Licenses & credits

- rid2all is MIT licensed. The ODID message-pack parser is adapted from
  [Bluemark Innovations' RemoteID-DroneScout-Bridge-Python](https://github.com/BluemarkInnovations/RemoteID-DroneScout-Bridge-Python)
  (MIT). Thank you, Bluemark.
- Works alongside [readsb](https://github.com/wiedehopf/readsb),
  [tar1090](https://github.com/wiedehopf/tar1090) and
  [ultrafeeder](https://github.com/sdr-enthusiasts/docker-adsb-ultrafeeder).
