"""
ferry.py – Tàu cao tốc Bình Minh – Đảo Hải Ngọc, and walking on both sides of it.

Used by the Sạp mode (stall.py) to get to a Sạp on the island (HN_C1–HN_C6) and back.

The ferry (/shared/travel.js ROUTES.haingoc, ferryPose):
  shuttle, period 120 game min (60 real s): [0, 30) Bình Minh -> island, [30, 60) docked at the island,
  [60, 90) island -> Bình Minh, [90, 120) docked in Bình Minh; the clock is shifted by offset 30.
  Fare 25,000đ. To board, stand on the quay while the ferry is docked and act train:board (no payload: the
  server knows the route from where you stand, /shared/regions.js platformAt). you.train is set while riding;
  the server puts you ashore at the other end ('pos').
  Bình Minh quay: PORT.quay x 143 … 167, z −74 … −66.5 (world = town coordinates), get off at PORT.arrive (155, −70).
  Island pier: HAINGOC.pier x −3 … 9, z −152 … −112 (island coordinates), get off at HAINGOC.arrive (3, −118).

Walking: long ways go in stages along the streets, each stage planned around the known boxes (pathing.route);
things not on the map (lamp posts, parked bikes) are learned when the server keeps resetting the position.
  Bình Minh: along the sea side of the Đường Cảng (z −54, /shared/world.js ROADS x −61 … 166, z −56 … −44), then
  through the 2.5 m gap between lot K8 and the waiting room down onto the quay.
  Island: the pier, the trục chính (HN_PLAN.mainRoad x 0 … 6) north to the đường làng nghề (villageRoad
  z −27 … −21), then west along it to the Chợ Cá (HN_C1–HN_C3); HN_C4–HN_C6 stand at the ferry square.
"""
import math
import time

import handover
import pathing
import stall
from tt_client import ANIM_IDLE

FARE = 25000
PERIOD, OFFSET, TRIP, DOCK = 120, 30, 30, 30
MIN_LEFT = 3            # game min: board only if the ferry stays at least this long
RIDE_TIMEOUT = 150      # real s from boarding until we must be ashore on the other side
WAIT_MAX = 240          # real s waiting at the quay for a ferry before giving up


def isle(x, z):
    """Island coordinates -> world (/shared/world-map.js isleToWorld)."""
    return 168 - x, -340 - z


def isle_box(x1, x2, z1, z2):
    (ax, az), (bx, bz) = isle(x1, z1), isle(x2, z2)
    return min(ax, bx), max(ax, bx), min(az, bz), max(az, bz)


BM_WAIT = (155.0, -70.0)            # PORT.arrive, on the quay
ISLE_WAIT = isle(3, -118)           # HAINGOC.arrive, on the pier

# Bình Minh: Đường Cảng (sea side) -> the gap at x 142.9 -> quay
BM_HUBS = [(float(x), -54.0) for x in range(-40, 141, 20)] + [(142.9, -54.0), (142.9, -67.5), BM_WAIT]
# Island: pier -> trục chính north -> đường làng nghề west (island coordinates)
ISLE_HUBS = [isle(x, z) for x, z in [(3, -116), (3, -110), (3, -96), (3, -84), (3, -66), (3, -48), (3, -24),
                                     (-12, -24), (-30, -24), (-50, -24), (-70, -24), (-90, -24), (-104, -24), (-112, -24)]]

BM_OBSTACLES = [
    *handover.PORT_OBSTACLES,
    (106, 140.2, -74, -57.8),          # lots K7 / K8 on the harbor side (world.js shop2 x 114 / 132, z −65.7)
    (145, 157, -64, -58),              # waiting room of the ferry port (PORT.house)
    (100, 168, -95, -74),              # the sea beyond the quay
]
_STALL_BOXES = [isle_box(x - 1.6, x + 1.6, z - 0.9, z + 0.9) for x, z in
                [(-98, -31), (-104, -31), (-110, -31), (9, -92), (15, -92), (21, -92)]]
ISLE_OBSTACLES = [
    isle_box(-44, -25, -110, -98),     # terminal (nhà chờ & hải quan)
    isle_box(15, 37, -110, -98),       # Sàn giao thương biển
    isle_box(-52, -48, -106, -101),    # WC
    *[isle_box(x - 6.5, x + 6.5, z - 4.5, z + 4.5) for x in (-80, -60, -40) for z in (-36, -12)],   # sheds H1–H6
    isle_box(-3, 9, -152, -151.2), isle_box(-3.1, -2.9, -120, -112), isle_box(8.9, 9.1, -120, -112),  # pier railings
    isle_box(-24, -3, -152, -120), isle_box(9, 34, -152, -120), isle_box(-24, 34, -165, -152),        # water at the pier
    isle_box(-39.6, -36.4, -95.4, -92.6),    # kiosk (Chị Hiền)
    isle_box(-21.3, -18.7, -92.25, -91.75),  # job board
    isle_box(-2.8, -0.2, -103.75, -103.25),  # ferry timetable
    *[isle_box(12.15, 12.85, z - 0.9, z + 0.9) for z in (-104, -108)],   # benches
    *[isle_box(x - w / 2, x + w / 2, -78, -68) for x, w in ((-36, 16), (-56, 12), (-72, 12), (-88, 12), (-104, 12))],  # HN_ADMIN
    isle_box(-18.5, -1.5, -80.5, -48.5),     # Bãi đỗ Đầu Cầu (parked cars)
    isle_box(-50.4, -49.6, -17.9, -17.1),    # Anh Ngư
    *_STALL_BOXES,                           # Sạp counters HN_C1–HN_C6
]

LEARNED = {"binhminh": [], "haingoc": []}   # blocks found while walking, per region (kept for the process)


def region(c):
    return stall.region_of(c.x, c.z) if c.x is not None else None


def ferry_state(clock):
    """('dock', 'binhminh' | 'haingoc', game min left) or ('transit', destination, game min to arrival)."""
    t = (clock - OFFSET) % PERIOD
    if t < TRIP:
        return "transit", "haingoc", TRIP - t
    if t < TRIP + DOCK:
        return "dock", "haingoc", TRIP + DOCK - t
    if t < 2 * TRIP + DOCK:
        return "transit", "binhminh", 2 * TRIP + DOCK - t
    return "dock", "binhminh", PERIOD - t


def wait_for_board(where, clock):
    """Game minutes until the ferry can be boarded at `where` (0 = now)."""
    phase, at, left = ferry_state(clock)
    if phase == "dock" and at == where and left >= MIN_LEFT:
        return 0.0
    t = (clock - OFFSET) % PERIOD
    start = 90 if where == "binhminh" else 30
    return (start - t) % PERIOD or PERIOD


def _nearest(points, p):
    return min(range(len(points)), key=lambda i: math.dist(points[i], p))


def walk_to(c, spot, what, where=None):
    """Walk to spot in the current region: along the street hubs when it is far, each leg around the boxes."""
    where = where or region(c)
    if where == "haingoc":
        hubs, obstacles = ISLE_HUBS, ISLE_OBSTACLES
    elif where == "binhminh":
        hubs, obstacles = BM_HUBS, BM_OBSTACLES
    else:
        return pathing.walk(c, spot, [], what, tol=0.5)
    memory = LEARNED[where]
    here = (c.x, c.z)
    i, j = _nearest(hubs, here), _nearest(hubs, spot)
    direct = math.dist(here, spot)
    if direct > 25 and math.dist(here, hubs[i]) + math.dist(hubs[j], spot) < direct:
        c.log(f"Walking to {what} ({direct:.0f} m, along the street) …")
        step = 1 if j >= i else -1
        for k in range(i, j + step, step):
            if not pathing.walk(c, hubs[k], obstacles, what, tol=1.5, planner=pathing.route, memory=memory):
                return False
    return pathing.walk(c, spot, obstacles, what, tol=0.5, planner=pathing.route, memory=memory)


def supported(a, b):
    return {a, b} == {"binhminh", "haingoc"}


def ride(c, dest, min_money=0):
    """Take the ferry to dest ('binhminh' or 'haingoc'). True once ashore there."""
    here = region(c)
    if here == dest:
        return True
    if not supported(here, dest):
        c.log(f"No ferry between {stall.REGION_NAMES.get(here, here)} and {stall.REGION_NAMES.get(dest, dest)} "
              "(the bot only takes the Tàu cao tốc Bình Minh – Hải Ngọc).")
        return False
    if c.money() - min_money < FARE:
        c.log(f"Not enough money for the ferry ticket ({c.money():,}đ, needs {FARE:,}đ).")
        return False
    wait_spot = BM_WAIT if here == "binhminh" else ISLE_WAIT
    c.report("walking to the ferry")
    if not walk_to(c, wait_spot, "the ferry quay" if here == "binhminh" else "the island pier", here):
        c.log("Could not reach the ferry.")
        return False
    end, ping, tries = time.monotonic() + WAIT_MAX, 0.0, 0
    while c.alive and time.monotonic() < end:
        clock = c.clock_now()
        if clock is None:
            c.sleep(1)
            continue
        wait = wait_for_board(here, clock)
        if wait > 0:
            secs = wait / 2
            c.report(f"waiting for the ferry ({secs:.0f} s)")
            if time.monotonic() - ping > 20:
                c.send_pos(ANIM_IDLE)
                ping = time.monotonic()
            c.sleep(min(5.0, max(0.5, secs)))
            continue
        before = c.money()
        if not c.act("train:board", quiet=True):
            tries += 1
            c.log(f"Boarding the ferry rejected: {c.last_error}" + (" – giving up." if tries >= 3 else " – next ferry."))
            if tries >= 3:
                return False
            c.sleep(10)
            continue
        c.log(f"⛴️ On the ferry to {stall.REGION_NAMES[dest]} (ticket {FARE:,}đ, money {before:,}đ -> {c.money():,}đ).")
        return _arrive(c, dest)
    c.log("No ferry boarded in time.")
    return False


def _arrive(c, dest):
    c.report(f"on the ferry to {stall.REGION_NAMES[dest]}")
    end = time.monotonic() + RIDE_TIMEOUT
    while c.alive and time.monotonic() < end:
        c.sleep(1)
        riding = bool((c.you or {}).get("train"))
        if region(c) == dest and not riding:
            c.sleep(1.5)
            c.log(f"Arrived in {stall.REGION_NAMES[dest]} at ({c.x:.1f}, {c.z:.1f}).")
            return True
        if not riding and time.monotonic() > end - RIDE_TIMEOUT + 10:
            y = c.you or {}   # no 'pos' came: take the position from the game state
            if isinstance(y.get("x"), (int, float)) and stall.region_of(y["x"], y["z"]) == dest:
                c.x, c.z = y["x"], y["z"]
    c.log(f"The ferry did not bring the account to {stall.REGION_NAMES[dest]} (now at {c.x:.1f}, {c.z:.1f}).")
    return False
