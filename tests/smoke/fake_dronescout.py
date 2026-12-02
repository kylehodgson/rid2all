"""Fake DroneScout radio for smoke tests: serves MAVLink over TCP.

Emits HEARTBEAT plus OPEN_DRONE_ID_MESSAGE_PACK (BasicID + Location) for one
drone flying a slow circle, so rid2all's full parse -> track -> SBS path runs
without hardware. rid2all connects with RID2ALL_DEVICE=tcp:<this-host>:5760.
"""

import math
import socket
import struct
import sys
import time

from pymavlink.dialects.v20 import ardupilotmega as mavlink

SERIAL = b"1596F0000SMOKETEST01"          # 20-char ANSI/CTA-2063 style serial
CENTER = (43.6532, -79.3832)               # anywhere works; readsb has no range filter here
RADIUS_DEG = 0.002
ALT_M = 60.0


def basic_id() -> bytes:
    msg = bytearray(25)
    msg[0] = (0 << 4) | 2                  # type 0 BasicID, protocol v2
    msg[1] = (1 << 4) | 2                  # id_type serial, ua_type rotorcraft
    msg[2:22] = SERIAL.ljust(20, b"\0")
    return bytes(msg)


def location(t: float) -> bytes:
    angle = (t / 60.0) * 2 * math.pi
    lat = CENTER[0] + RADIUS_DEG * math.sin(angle)
    lon = CENTER[1] + RADIUS_DEG * math.cos(angle)
    alt_raw = int((ALT_M + 1000) * 2)
    msg = bytearray(25)
    msg[0] = (1 << 4) | 2                  # type 1 Location
    heading = int(math.degrees(angle) + 90) % 360
    ew = 1 if heading >= 180 else 0        # ODID: headings >=180 set the E/W bit
    msg[1] = (2 << 4) | (ew << 1)          # status airborne, speed multiplier 0
    msg[2] = heading - 180 * ew
    msg[3] = 20                            # 15 m/s
    msg[4] = 0
    struct.pack_into("<ii", msg, 5, int(lat * 1e7), int(lon * 1e7))
    struct.pack_into("<HHH", msg, 13, alt_raw, alt_raw, 0xFFFF)
    return bytes(msg)


def stream(conn: socket.socket):
    mav = mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
    last_hb = 0.0
    while True:
        now = time.time()
        if now - last_hb >= 1.0:
            conn.sendall(mav.heartbeat_encode(18, 8, 0, 0, 4).pack(mav))
            last_hb = now
        pack = basic_id() + location(now)
        msg = mav.open_drone_id_message_pack_encode(
            0, 0, [0] * 20, 25, 2, list(pack) + [0] * (225 - len(pack)))
        conn.sendall(msg.pack(mav))
        time.sleep(0.5)


def main(port: int = 5760):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", port))
    server.listen(1)
    print(f"fake-dronescout listening on {port}", flush=True)
    while True:
        conn, addr = server.accept()
        print(f"client {addr[0]} connected", flush=True)
        try:
            stream(conn)
        except OSError as exc:
            print(f"client gone: {exc}", flush=True)
        finally:
            conn.close()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5760)
