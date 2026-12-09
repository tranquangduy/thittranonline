"""
wood.py – Rừng thông in Ga Lâm Sơn: chop the pines P1–P20 for Khúc gỗ thông.

Flow (endless loop until Ctrl+C; without energy/food the bot chops at the pace of regeneration):
  1. Chop a pine that has grown back, the nearest one first (GATHER.pine in /shared/lamson.js):
       🪓 Chặt cây thông: 2 energy, 8 s, +1 Khúc gỗ thông (labor skill 3 / 6 / 9: 25 / 50 / 100 % chance of 2,
       from skill 9 one energy less), grows back after 240 game minutes (2 real minutes).
       Like the browser: stand next to the trunk, play the axe animation (40) for the chop time, then act ls:gather {node}.
  2. Energy too low -> eat (--food, default Khay cá tươi, then anything else edible). Nothing to eat -> chop at the
     pace of regeneration (1 energy per 15 s).
  3. Bag full (MAT_CAP 150 Khúc gỗ thông) -> wait until there is room again (the logs stay in the material bag).
  --pines limits the trees: south (P1–P9, between the Phố Ga and Phố Thung Lũng Thông), north (P10–P20, along the
  Đường Vòng Đồi up to the Biệt thự Đồi Thông) or a list like P1,P2,P3.

Where (Lâm Sơn local coordinates, world = local + (1000, 170); /shared/lamson.js PINES, slightly shifted by jitter()):
the pine forest on the west slope, x −130 … −166, z −66 … 114. The way between the trees crosses the Đường Vòng Đồi
and the Suối Thông (no collider, it can be walked through). In the way: the trunks themselves, the house lots
LS_R1–LS_R10 along Phố Thung Lũng Thông (/shared/ls-valley.js LS_HOME_SLOTS), the walled Suối Khoáng terrace and the
villa block (LS_PLATEAUS), the Bãi đỗ Đầu Cao Tốc car park, the spring at the head of the stream and the west edge
of the map. The bot plans on the 25 cm grid (pathing.plan) and gets around things not on the map (pathing.walk).
"""
import math
import random
import time

import mine
import packing
import pathing
import pen
import stall
from cage import fmt_left
from tt_client import ANIM_IDLE, GAME_MIN_PER_SEC

LS_ORIGIN = mine.LS_ORIGIN
MAT_CAP = 150
KEEP_ENERGY = 1               # never work down to 0 (Kiệt sức)
BACKOFF_MAX = 1800
ITEM, ITEM_NAME = "go_thong", "Khúc gỗ thông"
# /shared/lamson.js GATHER.pine
CHOP = {"verb": "Chặt cây thông", "energy": 2, "ms": 8000, "regrow": 240, "reach": 2.8, "anim": 40}
TRUNK = 0.55                  # PINE_R: trunk collider ±0.55
GAP = 1.5                     # stand this far from the trunk center (reach 2.8)
LEARN_FOR = 1800
LEARN_MAX = 12

_PINES = [(-165, -62), (-155, -58), (-147, -66), (-160, -48), (-150, -46), (-166, -20), (-156, -16), (-147, -22),
          (-147, -8), (-145, 50), (-146, 63), (-141, 72), (-166, 84), (-155, 92), (-164, 104), (-150, 102), (-160, 114),
          (-133, 44), (-130, 58), (-135, 68)]
PINES = {f"P{i + 1}": mine.ls_to_world(mine._round1(x + mine._jitter(i, 1) * 0.4), mine._round1(z + mine._jitter(i, 2) * 0.4))
         for i, (x, z) in enumerate(_PINES)}
AREAS = {"south": [f"P{i}" for i in range(1, 10)], "north": [f"P{i}" for i in range(10, 21)]}


def _box(x1, x2, z1, z2):
    return x1 + LS_ORIGIN[0], x2 + LS_ORIGIN[0], z1 + LS_ORIGIN[1], z2 + LS_ORIGIN[1]


OBSTACLES = [
    *[(x - TRUNK, x + TRUNK, z - TRUNK, z + TRUNK) for x, z in PINES.values()],
    # house lots along Phố Thung Lũng Thông (LS_HOME_SLOTS, a bit generous: their exact z follows the curved lane)
    *[_box(x - 5, x + 5, -3, 12) for x in (-126, -113, -100, -87)],          # LS_R1–LS_R4 (lower row, 10 × 12)
    *[_box(x - 6, x + 6, 18, 36) for x in (-127, -113, -96, -82)],           # LS_R5–LS_R8 (upper row, 12 × 14)
    _box(-167, -153, 17, 33), _box(-167, -153, -6.6, 9.4),                   # LS_R9 / LS_R10 (garden villas)
    _box(-124, -68, 36, 86),            # Suối Khoáng terrace (LS_PLATEAUS[0], walled; stairs only from the lane)
    _box(-142, -3.5, 86, 118),          # villa block (LS_PLATEAUS[1], walled)
    _box(-126, -108, -70, -47),         # Bãi đỗ Đầu Cao Tốc (parked cars)
    _box(-168.4, -163.6, -32.4, -27.6),  # spring at the head of the Suối Thông (LS_STREAM_SPRING)
    _box(-176, -169.6, -125, 125),      # west edge of the map (LS_BOUNDS x −170)
    *pen.OBSTACLES,                     # station, workshops, mine, pens, pass road, summit
]


def in_lamson(c):
    return c.x is not None and stall.region_of(c.x, c.z) == "lamson"


def parse_pines(value):
    """--pines all | south | north | P1,P2,… -> list of pine ids."""
    text = (value or "all").strip().lower()
    if text in ("", "all"):
        return list(PINES)
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        ids = AREAS.get(part) or ([part.upper()] if part.upper() in PINES else None)
        if not ids:
            raise ValueError(f"unknown pine '{part}' (valid: all, south, north, P1–P20)")
        out += [i for i in ids if i not in out]
    if not out:
        raise ValueError("--pines needs at least one tree")
    return out


def stand_spot(pid, frm):
    """Where to stand for pine pid: GAP m from the trunk, on the side the bot comes from (else the nearest free side)."""
    x, z = PINES[pid]
    dx, dz = frm[0] - x, frm[1] - z
    k = math.hypot(dx, dz)
    a0 = math.atan2(dx, dz) if k > 0.01 else 0.0
    for step in (0, 1, -1, 2, -2, 3, -3, 4):
        a = a0 + step * math.pi / 4
        spot = (x + math.sin(a) * GAP, z + math.cos(a) * GAP)
        if pathing.free_spot(spot, OBSTACLES):
            return spot
    return (x + GAP, z)


class Woodcutter:
    def __init__(self, c, args):
        self.c, self.args = c, args
        self.pines = parse_pines(getattr(args, "pines", "all"))
        self.keeper = stall.Keeper(c, args)   # Sạp chợ on the side (--stall / TT_STALL_<n>)
        self.blocked = {}                     # pine id -> time.monotonic() until which it is skipped
        self.backoff = {}
        self.fails = 0
        self.walk_fails = 0
        self.learned = []
        self.learned_at = time.monotonic()
        self.wait_key = None
        self.tired_said = False
        self.full_said = False
        self.last_ping = time.monotonic()
        self.said = set()
        self.stats = {"chops": 0, "got": 0}

    # ---------- State ----------
    def logs(self):
        return int(((self.c.you or {}).get("mats") or {}).get(ITEM) or 0)

    def ready_at(self, pid):
        nodes = ((self.c.you or {}).get("lamson") or {}).get("nodes") or {}
        return nodes.get(pid) or 0

    def dist(self, p):
        return math.hypot(p[0] - self.c.x, p[1] - self.c.z)

    def say_once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.c.log(msg)

    def energy_need(self):
        return CHOP["energy"] + max(KEEP_ENERGY, self.args.min_energy)

    def pause(self, key):
        secs = min(BACKOFF_MAX, self.backoff.get(key, 30) * 2)
        self.backoff[key] = secs
        return secs

    def bag_text(self):
        return f"{self.logs()}/{MAT_CAP} {ITEM_NAME}"

    # ---------- Walking ----------
    def goto(self, spot, what, tol=0.5):
        c = self.c
        if self.dist(spot) <= tol:
            return True
        if self.learned and time.monotonic() - self.learned_at > LEARN_FOR:
            self.learned.clear()   # props move: forget the learned blocks now and then
        if not self.learned:
            self.learned_at = time.monotonic()
        del self.learned[:-LEARN_MAX]
        if self.dist(spot) > 12:
            c.log(f"Walking to {what} ({self.dist(spot):.0f} m) …")
        ok = pathing.walk(c, spot, OBSTACLES, what, tol=tol, planner=pathing.grid_route, memory=self.learned)
        self.walk_fails = 0 if ok else self.walk_fails + 1
        return ok

    def idle(self, seconds):
        end = time.monotonic() + seconds
        self.keeper.service()
        while self.c.alive and time.monotonic() < end:
            self.c.sleep(min(5.0, end - time.monotonic()))
            if time.monotonic() - self.last_ping > 45:
                self.c.send_pos(ANIM_IDLE)
                self.last_ping = time.monotonic()

    # ---------- Chopping ----------
    def has_room(self):
        if self.logs() + 1 > MAT_CAP:
            if not self.full_said:
                self.full_said = True
                self.c.log(f"Bag full: {MAT_CAP} {ITEM_NAME} – waiting until there is room again "
                           "(sell / use the logs, e.g. in a Xưởng's Máy cưa xẻ gỗ).")
            return False
        self.full_said = False
        return True

    def pick(self, now):
        if not self.has_room():
            return None
        ready = [p for p in self.pines if self.ready_at(p) <= now and self.blocked.get(p, 0) <= time.monotonic()]
        return min(ready, key=lambda p: self.dist(PINES[p]), default=None)

    def chop(self, pid):
        c, tree = self.c, PINES[pid]
        c.report(f"chopping {pid}")
        spot = stand_spot(pid, (c.x, c.z))
        if not self.goto(spot, f"pine {pid}") or self.dist(tree) > CHOP["reach"] - 0.2:
            self.blocked[pid] = time.monotonic() + 60
            return False
        c.ry = math.atan2(tree[0] - c.x, tree[1] - c.z)
        before = self.logs()
        c.send_pos(CHOP["anim"])
        c.sleep(CHOP["ms"] / 1000 + random.uniform(0.2, 0.6))   # the browser sends ls:gather after the animation
        if not c.alive:
            return False
        r = c.act("ls:gather", node=pid, quiet=True)
        c.send_pos(ANIM_IDLE)
        if not r:
            self.fails += 1
            secs = self.pause(pid)
            self.blocked[pid] = time.monotonic() + secs
            self.say_once(("rejected", pid, c.last_error),
                          f"{CHOP['verb']} {pid} rejected: {c.last_error} – skipping it for {secs // 60} min "
                          "(doubles up to 30 min while it keeps failing).")
            return False
        self.fails = 0
        self.backoff.pop(pid, None)
        c.sleep(0.6)   # let the 'you' update arrive
        got = self.logs() - before
        if got <= 0:
            got = int(r.get("qty") or 1) if isinstance(r, dict) else 1
        self.stats["chops"] += 1
        self.stats["got"] += got
        if self.ready_at(pid) <= c.clock_now():
            # no node state from the server (yet): skip it for the regrow time (game minutes -> real seconds)
            self.blocked[pid] = time.monotonic() + CHOP["regrow"] / GAME_MIN_PER_SEC
        c.report(wood=f"{self.stats['chops']} chopped · +{self.stats['got']} Khúc")
        c.log(f"🪓 {CHOP['verb']} {pid}: +{got} {ITEM_NAME} · energy {c.energy()} · bag: {self.bag_text()}")
        return True

    # ---------- Waiting ----------
    def wait(self, now, tired):
        c = self.c
        c.report("tired – no food, waiting for energy" if tired else
                 "bag full – waiting" if not self.has_room() else "waiting: pines growing back")
        if tired:
            secs = 15.0   # 2 energy per game hour = 1 per 15 s
            if not self.tired_said:
                self.tired_said = True
                c.log(f"Energy too low ({c.energy()}) and nothing to eat – chopping at the pace of regeneration "
                      "(1 energy per 15 s) until there is food in the inventory again.")
        elif not self.has_room():
            secs = 60.0
        else:
            wake = []
            for p in self.pines:
                blocked = self.blocked.get(p, 0) - time.monotonic()
                wake.append((max(self.ready_at(p), now + blocked * GAME_MIN_PER_SEC), p))
            at, nxt = min(wake)
            secs = max(2.0, min((at - now) / GAME_MIN_PER_SEC + 0.5, 60.0))
            if secs > 4 and self.dist(PINES[nxt]) > GAP + 1.0:
                # stand at the pine that grows back next
                self.goto(stand_spot(nxt, (c.x, c.z)), f"pine {nxt}")
                return
            key = round(at)
            if secs > 20 and key != self.wait_key:
                self.wait_key = key
                c.log(f"Waiting {secs:.0f} s – no pine has grown back yet ({nxt} is next) · bag: {self.bag_text()}")
        self.idle(secs)


def run(c, args):
    try:
        w = Woodcutter(c, args)
    except ValueError as e:
        c.log(f"Invalid option: {e}")
        return
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    if c.clock_now() is None:
        c.log("No game time received from the server – aborting.")
        return
    if not in_lamson(c):
        where = f"{c.x:.0f}, {c.z:.0f}" if c.x is not None else "unknown"
        c.log(f"The account is not in Ga Lâm Sơn (position {where}). Take the train there once in the browser and walk "
              "to the pine forest on the west slope – the bot does not take the train.")
        if w.keeper.enabled and c.alive:
            c.log("The bot only tends the Sạp.")
            stall.keep(c, w.keeper)
        return

    area = "all 20" if len(w.pines) == len(PINES) else ", ".join(w.pines)
    c.log(f"Rừng thông Lâm Sơn · pines: {area} · {CHOP['energy']} energy per chop, grows back after "
          f"{fmt_left(CHOP['regrow'])} · bag: {w.bag_text()}")
    c.log("Food: " + packing.menu_text(args))

    try:
        while c.alive:
            if not in_lamson(c):
                c.log(f"The account has left Ga Lâm Sơn ({c.x:.0f}, {c.z:.0f}). Stopping.")
                break
            if w.walk_fails >= 5:
                c.log("5 walks in a row did not arrive. Walk the character into the pine forest once in the browser, "
                      "then start the bot again. Stopping.")
                break
            if args.max_logs and w.stats["got"] >= args.max_logs:
                c.log(f"{w.stats['got']} {ITEM_NAME} chopped (--max-logs {args.max_logs}).")
                break
            now = c.clock_now()
            if c.energy() >= 30:
                w.tired_said = False
            tired = False
            pid = w.pick(now)
            if pid and not packing.ensure_energy(c, args, w.energy_need()):
                pid, tired = None, True
            if pid:
                w.chop(pid)
                if w.fails >= 6:
                    if w.fails >= 18:
                        c.log("Chopping was rejected 18 times in a row. Stopping.")
                        break
                    c.log("Chopping keeps getting rejected – pausing 60 s.")
                    w.idle(60)
                time.sleep(random.uniform(0, args.jitter))
                continue
            w.wait(now, tired)
    except KeyboardInterrupt:
        c.log("Aborted by user.")

    c.log("=" * 50)
    c.log(f"Chopped {w.stats['chops']}× · +{w.stats['got']} {ITEM_NAME} · bag: {w.bag_text()} · "
          f"position corrections: {c.corrections}")
    if w.keeper.summary():
        c.log(w.keeper.summary())
