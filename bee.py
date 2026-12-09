"""
bee.py – Tổ ong rừng in Ga Lâm Sơn: take honey from the hives O1–O6 and have Cô Hương bottle it.

Flow (endless loop until Ctrl+C):
  1. Take honey at a hive that has grown back, nearest first (GATHER.hive in /shared/lamson.js):
       2 energy, 7 s, +1 Sáp mật ong (farming skill 3 / 6 / 9: 25 / 50 / 100 % chance of 2), grows back after
       360 game minutes (3 real minutes). Like the browser: stand next to the hive, play the smoke animation (43)
       for the gather time, then act ls:gather {node}.
  2. Energy too low -> eat (--food, default Khay cá tươi, then anything else edible). The own honey
     (Mật ong rừng Lâm Sơn) is never eaten unless it is named in --food. Nothing to eat -> take honey at the
     pace of regeneration.
  3. Bag full (--bottle-at, default 150 Sáp mật ong = MAT_CAP) -> walk to Cô Hương in front of the Hợp tác xã
     (open 6h–22h game time) and act ls:coop {recipe: 'matong', qty}:
       🍯 Lọc & đóng chai mật ong: 12 Sáp mật ong + 3,000đ + 1 energy -> 1 Mật ong rừng Lâm Sơn (max 20 per order)
     Then back to the hives. The bottles stay in the inventory.

Where (Lâm Sơn local coordinates, world = local + (1000, 170)): the bee yard is the east half of the herb garden
on the summit of Phố Chợ Núi (/shared/ls-land.js LS_HERB_GARDEN x 23–42, z 72–89.5), two rows of hives at
x 35.5 / 39.2, z 77.2 / 82.4 / 87.6. Cô Hương stands at (33.5, 103.6) in front of the Hợp tác xã on the
Quảng trường Miếu Sơn Thần.

The way in between is full of obstacles (/shared/ls-sites.js LS_SITE_COLLIDERS, /shared/towns.js
LS_TOWN_COLLIDERS, /shared/ls-land.js LS_LAND_WALLS): the bamboo fence around the garden with a 2 m gate in the
south fence (toward the square) and one in the west fence (toward the car park), the hives and herb clumps
themselves, the drying rack and the honey shed, the stone railing along the east edge of the summit, the pond
right in front of the south gate, the stone benches around it, the toilet hut between the pond and the Hợp tác xã,
the Hợp tác xã itself, the shrine with its incense burner and stone lanterns, and the car bollards along the car
park. The bot walks around all of them (pathing.route) and, if something that is not on this map is in the way
(a parked car, a new prop), blocks that spot and plans a new way around it (pathing.walk).
"""
import math
import random
import time

import packing
import pathing
import stall
from tt_client import ANIM_IDLE, GAME_MIN_PER_SEC

LS_ORIGIN = (1000.0, 170.0)   # Lâm Sơn local -> world coordinates (/shared/world-map.js lsToWorld)
MAT_CAP = 150                 # max. per material in the bag (/shared/lamson.js MAT_CAP)
KEEP_ENERGY = 1               # never work down to 0: that causes Kiệt sức (double energy cost)
BACKOFF_MAX = 1800            # s: a rejected hive / order is retried after 60 s, then 2, 4, … up to 30 min

ITEM, ITEM_NAME = "mat_ong_tho", "Sáp mật ong"            # raw honey, material bag (you.mats)
OUT, OUT_NAME = "mat_ong_rung", "Mật ong rừng Lâm Sơn"    # bottled honey, inventory (you.inv); 30 energy, base 60,000đ

# /shared/lamson.js GATHER.hive
TAKE = {"verb": "Lấy mật ong", "energy": 2, "ms": 7000, "regrow": 360, "reach": 2.4, "anim": 43}
# /shared/lamson.js COOP (Hợp tác xã, NPC 'bahoa' = Cô Hương) and COOP.recipes.matong
COOP_HOURS = (6, 22)
COOP_MAX = 20                 # portions per ls:coop
RECIPE = {"id": "matong", "name": "Lọc & đóng chai mật ong", "use": 12, "fee": 3000, "energy": 1}

STAND = 1.4                   # m from the hive center (hive collider 0.5, reach 2.4)
NPC_STAND = 2.2               # m from Cô Hương (the server allows 8)
LEARN_FOR = 1800              # s: spots where an unknown prop blocked the way are avoided this long
LEARN_MAX = 12                # at most this many of them (oldest dropped)


def ls_to_world(x, z):
    return x + LS_ORIGIN[0], z + LS_ORIGIN[1]


def _box(x1, x2, z1, z2):
    return x1 + LS_ORIGIN[0], x2 + LS_ORIGIN[0], z1 + LS_ORIGIN[1], z2 + LS_ORIGIN[1]


def _line(x1, z1, x2, z2, w):
    """Fence segment of thickness w (ls-sites.js line())."""
    return _box(min(x1, x2) - w / 2, max(x1, x2) + w / 2, min(z1, z2) - w / 2, max(z1, z2) + w / 2)


def _dot(x, z, r):
    return _box(x - r, x + r, z - r, z + r)


def _bench(x, z, face):
    """Stone bench (towns.js TOWN_BENCHES, social.js bench()): ~1.8 m long, ~0.7 m deep."""
    along_x = abs(math.cos(face)) > 0.5   # facing ±z -> the bench runs along x
    return _box(x - 0.9, x + 0.9, z - 0.35, z + 0.35) if along_x else _box(x - 0.35, x + 0.35, z - 0.9, z + 0.9)


HG = (23.0, 42.0, 72.0, 89.5)   # LS_HERB_GARDEN x1, x2, z1, z2
HIVES = {f"O{i + 1}": ls_to_world(x, z)
         for i, (x, z) in enumerate((x, z) for x in (HG[1] - 6.5, HG[1] - 2.8) for z in (77.2, 82.4, 87.6))}
HERBS = [ls_to_world(x, z) for x in (HG[0] + 2.5, HG[0] + 7) for z in (75, 81, 87)]
CO_HUONG = ls_to_world(33.5, 103.6)
SUMMIT = _box(-2.5, 42, 60, 118)   # the bot only works up here (LS_SUMMIT plus the end of the pass road)

OBSTACLES = [
    # 🌿🐝 herb garden & bee yard (ls-sites.js HERB_LOOK): bamboo fence, west gate z 78.2–80.8, south gate x 32–34.4
    _line(HG[0] + 0.2, HG[2] + 0.3, HG[0] + 0.2, 78.2, 0.24),
    _line(HG[0] + 0.2, 80.8, HG[0] + 0.2, HG[3] - 0.2, 0.24),
    _line(HG[0] + 0.2, HG[2] + 0.3, HG[1] - 0.4, HG[2] + 0.3, 0.24),
    _line(HG[0] + 0.2, HG[3] - 0.2, HG[0] + 9, HG[3] - 0.2, 0.24),
    _line(HG[0] + 11.4, HG[3] - 0.2, HG[1] - 0.4, HG[3] - 0.2, 0.24),
    _box(HG[0] + 1.2, HG[0] + 7.2, HG[2] + 0.6, HG[2] + 1.6),    # drying rack
    _box(HG[1] - 3.6, HG[1] - 0.5, HG[2] + 0.5, HG[2] + 2.8),    # honey shed (north corner)
    *[(x - 0.5, x + 0.5, z - 0.5, z + 0.5) for x, z in HIVES.values()],     # hives (NODE_R.hive 0.5)
    *[(x - 0.45, x + 0.45, z - 0.45, z + 0.45) for x, z in HERBS],          # herb clumps D1–D6 (NODE_R.herb)
    # ⛩️ summit edges (ls-land.js LS_LAND_WALLS): stone railing along the east edge, north edge of the square
    _box(41.8, 42.2, 69.5, 118), _box(-2.5, 42, 117.8, 118.2),
    # pond on the square (towns.js rimOf(LS_LAKE): octagon around (33, 95.5), rx 5.5 + 0.3, rz 4 + 0.3)
    _box(27.2, 38.8, 91.2, 99.8),
    _bench(26, 95.5, math.pi / 2), _bench(33, 101.2, math.pi),   # stone benches around the pond
    _bench(3, 96, math.pi / 2), _bench(3, 103, math.pi / 2),
    _box(38.7, 41.3, 101.3, 104.7),     # toilet hut ls_wc_quangtruong (needs.js, 3.4 × 2.6 m at (40, 103))
    _box(25.5, 41.5, 106, 116),         # Hợp tác xã (ls-land.js LS_COOP_BUILDING)
    _box(33.1, 33.9, 103.2, 104.0),     # Cô Hương
    # Miếu Sơn Thần: shrine hall, incense burner, two stone lanterns
    _box(10, 22, 108, 116), _dot(16, 102.5, 0.6), _dot(11.5, 102.5, 0.45), _dot(20.5, 102.5, 0.45),
    # car bollards between the car park and the square (0.3 m every 1.6 m)
    *[_dot(round(-2.2 + 1.6 * k, 2), 89.75, 0.15) for k in range(15)],
]


def in_lamson(c):
    return c.x is not None and stall.region_of(c.x, c.z) == "lamson"


def on_summit(c):
    return c.x is not None and pathing.inside((c.x, c.z), pathing.grow(SUMMIT, 2.0))


def spots_around(center, radius):
    """Free places `radius` m around center (8 directions)."""
    out = []
    for k in range(8):
        a = k * math.pi / 4
        p = (center[0] + math.sin(a) * radius, center[1] + math.cos(a) * radius)
        if pathing.free_spot(p, OBSTACLES):
            out.append(p)
    return out


class Beekeeper:
    def __init__(self, c, args):
        self.c, self.args = c, args
        self.bottle_at = max(RECIPE["use"], min(MAT_CAP, int(getattr(args, "bottle_at", MAT_CAP) or MAT_CAP)))
        # The 'any' food fallback must not eat what we produce (unless --food names it explicitly).
        args.keep_goods = set(getattr(args, "keep_goods", None) or ()) | {OUT}
        self.keeper = stall.Keeper(c, args)   # Sạp chợ on the side (--stall / TT_STALL_<n>)
        self.blocked = {}                     # hive id -> time.monotonic() until which it is skipped
        self.backoff = {}                     # hive id / "coop" -> seconds of the next pause after a rejection
        self.fails = 0                        # rejected takes in a row
        self.walk_fails = 0                   # walks that did not arrive, in a row
        self.learned = []                     # boxes where something not on the map blocked the way
        self.learned_at = time.monotonic()
        self.coop_pause = 0.0                 # time.monotonic() until which bottling is paused
        self.wait_key = None
        self.tired_said = False
        self.full_said = False
        self.last_ping = time.monotonic()
        self.said = set()
        self.stats = {"takes": 0, "got": 0, "bottled": 0, "fees": 0, "orders": 0}

    # ---------- State ----------
    def raw(self):
        return int(((self.c.you or {}).get("mats") or {}).get(ITEM) or 0)

    def ready_at(self, nid):
        nodes = ((self.c.you or {}).get("lamson") or {}).get("nodes") or {}
        return nodes.get(nid) or 0

    def coop_open(self, now):
        hour = int(now % 1440 // 60)
        return COOP_HOURS[0] <= hour < COOP_HOURS[1]

    def dist(self, p):
        return math.hypot(p[0] - self.c.x, p[1] - self.c.z)

    def say_once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.c.log(msg)

    def energy_need(self, cost):
        return cost + max(KEEP_ENERGY, self.args.min_energy)

    def pause(self, key):
        secs = min(BACKOFF_MAX, self.backoff.get(key, 30) * 2)
        self.backoff[key] = secs
        return secs

    def bag_text(self):
        return f"{self.raw()}/{MAT_CAP} {ITEM_NAME}, {self.c.inv(OUT)} {OUT_NAME}"

    # ---------- Walking ----------
    def goto_near(self, center, radius, near, what):
        """Walk to the free place `radius` m around center that is the shortest walk away (grid planner: the fence
        gates, the pond and the props in between). Nothing to do if the bot is within `near` m already."""
        c = self.c
        if self.dist(center) <= near and pathing.free_spot((c.x, c.z), OBSTACLES, body=0.2):
            return True
        if self.learned and time.monotonic() - self.learned_at > LEARN_FOR:
            self.learned.clear()   # props move: forget the learned blocks now and then
        if not self.learned:
            self.learned_at = time.monotonic()
        del self.learned[:-LEARN_MAX]
        goal, legs = pathing.plan((c.x, c.z), spots_around(center, radius), OBSTACLES + self.learned)
        if goal is None:
            self.walk_fails += 1
            c.log(f"No way found to {what} from ({c.x:.1f}, {c.z:.1f}).")
            return False
        if self.dist(goal) > 8:
            c.log(f"Walking to {what} …")
        ok = pathing.walk(c, goal, OBSTACLES, what, tol=0.4, planner=pathing.grid_route, memory=self.learned)
        self.walk_fails = 0 if ok else self.walk_fails + 1
        return ok

    def idle(self, seconds):
        """Wait in small chunks so updates and Ctrl+C get through; tend the Sạp; report the position now and then."""
        end = time.monotonic() + seconds
        self.keeper.service()
        while self.c.alive and time.monotonic() < end:
            self.c.sleep(min(5.0, end - time.monotonic()))
            if time.monotonic() - self.last_ping > 45:
                self.c.send_pos(ANIM_IDLE)
                self.last_ping = time.monotonic()

    # ---------- 1. Taking honey ----------
    def can_take(self):
        if self.raw() + 1 > MAT_CAP:
            if not self.full_said:
                self.full_said = True
                self.c.log(f"Bag full: {MAT_CAP} {ITEM_NAME}.")
            return False
        self.full_said = False
        return True

    def pick_hive(self, now):
        if not self.can_take():
            return None
        ready = [nid for nid in HIVES if self.ready_at(nid) <= now and self.blocked.get(nid, 0) <= time.monotonic()]
        return min(ready, key=lambda nid: self.dist(HIVES[nid]), default=None)

    def take(self, nid):
        c, hive = self.c, HIVES[nid]
        c.report(f"taking honey at {nid}")
        if not self.goto_near(hive, STAND, STAND + 0.5, f"hive {nid}") or self.dist(hive) > TAKE["reach"] - 0.3:
            self.blocked[nid] = time.monotonic() + 60
            return False
        c.ry = math.atan2(hive[0] - c.x, hive[1] - c.z)
        before = self.raw()
        c.send_pos(TAKE["anim"])
        c.sleep(TAKE["ms"] / 1000 + random.uniform(0.2, 0.6))   # the browser sends ls:gather after the animation
        if not c.alive:
            return False
        r = c.act("ls:gather", node=nid, quiet=True)
        c.send_pos(ANIM_IDLE)
        if not r:
            self.fails += 1
            secs = self.pause(nid)
            self.blocked[nid] = time.monotonic() + secs
            self.say_once(("rejected", nid, c.last_error),
                          f"{TAKE['verb']} {nid} rejected: {c.last_error} – skipping it for {secs // 60} min "
                          "(doubles up to 30 min while it keeps failing).")
            return False
        self.fails = 0
        self.backoff.pop(nid, None)
        c.sleep(0.6)   # let the 'you' update arrive
        got = self.raw() - before
        if got <= 0:
            got = int(r.get("qty") or 1) if isinstance(r, dict) else 1
        self.stats["takes"] += 1
        self.stats["got"] += got
        c.report(bee=f"+{self.stats['got']} Sáp · {self.stats['bottled']} bottled")
        if self.ready_at(nid) <= c.clock_now():
            # no node state from the server (yet): skip it for the regrow time (game minutes -> real seconds)
            self.blocked[nid] = time.monotonic() + TAKE["regrow"] / GAME_MIN_PER_SEC
        c.log(f"{TAKE['verb']} {nid}: +{got} {ITEM_NAME} · energy {c.energy()} · bag: {self.bag_text()}")
        return True

    # ---------- 2. Bottling at Cô Hương ----------
    def bottle_due(self):
        return self.raw() >= self.bottle_at

    def bottle(self, now):
        """Walk to Cô Hương and have the honey bottled. True if the bot did something (walked, waited, bottled);
        False if bottling is not possible right now (money, energy, rejected) – the caller then waits."""
        c, rec = self.c, RECIPE
        if time.monotonic() < self.coop_pause:
            return False
        n = min(self.raw() // rec["use"], COOP_MAX)
        if n < 1:
            return False
        afford = max(0, (c.money() - self.args.min_money) // rec["fee"])
        if afford < 1:
            self.say_once(("coop-money", c.money() // 1000),
                          f"{rec['name']}: not enough money ({c.money():,}đ, needs {rec['fee']:,}đ per bottle"
                          + (f", {self.args.min_money:,}đ stay back for --min-money" if self.args.min_money else "")
                          + ") – trying again in 60 s.")
            self.coop_pause = time.monotonic() + 60
            return False
        n = min(n, afford)
        if not packing.ensure_energy(c, self.args, self.energy_need(rec["energy"] * n)):
            n = min(n, max(0, (c.energy() - self.energy_need(0)) // rec["energy"]))
            if n < 1:
                return False
        c.report("walking to Cô Hương")
        # She faces −z (toward the pond); a bench stands right in front of her, so the bot stands beside it.
        if not self.goto_near(CO_HUONG, NPC_STAND, NPC_STAND + 1.3, "Cô Hương (Hợp tác xã)"):
            self.coop_pause = time.monotonic() + 30
            return False
        c.ry = math.atan2(CO_HUONG[0] - c.x, CO_HUONG[1] - c.z)
        now = c.clock_now()
        if not self.coop_open(now):
            hour = int(now % 1440 // 60)
            until = ((COOP_HOURS[0] - hour) % 24) * 60 - now % 60   # game minutes until 6h
            c.report(f"at Cô Hương, waiting for {COOP_HOURS[0]}h")
            self.say_once(("coop-closed", int(now // 1440)),
                          f"The Hợp tác xã is closed ({COOP_HOURS[0]}h–{COOP_HOURS[1]}h) – waiting at Cô Hương "
                          f"until {COOP_HOURS[0]}h (~{until / GAME_MIN_PER_SEC / 60:.0f} min).")
            self.idle(max(2.0, min(60.0, until / GAME_MIN_PER_SEC + 1)))
            return True
        before = c.inv(OUT)
        if not c.act("ls:coop", recipe=rec["id"], qty=int(n), quiet=True):
            secs = self.pause("coop")
            self.coop_pause = time.monotonic() + secs
            c.log(f"{rec['name']} ×{n} rejected: {c.last_error} – trying again in {secs // 60} min.")
            return False
        self.backoff.pop("coop", None)
        c.sleep(0.6)
        made = c.inv(OUT) - before
        made = made if made > 0 else n
        self.stats["orders"] += 1
        self.stats["bottled"] += made
        self.stats["fees"] += rec["fee"] * n
        c.report(bee=f"+{self.stats['got']} Sáp · {self.stats['bottled']} bottled")
        c.log(f"🍯 {rec['name']}: +{made} {OUT_NAME} ({rec['fee'] * n:,}đ, {rec['energy'] * n} energy) · "
              f"energy {c.energy()} · bag: {self.bag_text()}")
        return True

    # ---------- Waiting ----------
    def wait(self, now, tired, why=None):
        self.c.report("tired – no food, waiting for energy" if tired else f"waiting: {why}" if why
                      else "waiting: hives growing back")
        if tired:
            secs = 15.0   # 2 energy per game hour = 1 per 15 s
            if not self.tired_said:
                self.tired_said = True
                self.c.log(f"Energy too low ({self.c.energy()}) and nothing to eat – taking honey at the pace of "
                           "regeneration (1 energy per 15 s) until there is food in the inventory again.")
        elif why:
            secs = 60.0
            if self.wait_key != why:
                self.wait_key = why
                self.c.log(f"Waiting – {why} · energy {self.c.energy()} · money {self.c.money():,}đ · "
                           f"bag: {self.bag_text()}")
        else:
            wake = []
            if self.can_take():
                for nid in HIVES:
                    blocked = self.blocked.get(nid, 0) - time.monotonic()
                    wake.append((max(self.ready_at(nid), now + blocked * GAME_MIN_PER_SEC), nid))
            secs = (min(wake)[0] - now) / GAME_MIN_PER_SEC if wake else 60.0
            secs = max(2.0, min(secs + 0.5, 60.0))
            if wake and secs > 4:
                # stand at the hive that grows back next
                nid = min(wake)[1]
                if self.dist(HIVES[nid]) > STAND + 1.0:
                    self.goto_near(HIVES[nid], STAND, STAND + 0.5, f"hive {nid}")
                    return
            key = round(min(wake)[0]) if wake else None
            if secs > 20 and key != self.wait_key:
                self.wait_key = key
                self.c.log(f"Waiting {secs:.0f} s – no hive has grown back yet · bag: {self.bag_text()}")
        self.idle(secs)


def run(c, args):
    b = Beekeeper(c, args)

    # Wait for the game time (arrives with init or 'clock')
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    if c.clock_now() is None:
        c.log("No game time received from the server – aborting.")
        return
    where = f"{c.x:.0f}, {c.z:.0f}" if c.x is not None else "unknown"
    if not in_lamson(c) or not on_summit(c):
        c.log(f"The account is not at the Tổ ong rừng (position {where}). Walk it once in the browser to the "
              "hives on the summit of Phố Chợ Núi in Ga Lâm Sơn (next to the Bãi đỗ Đỉnh Đèo car park) – "
              "the bot does not take the train or walk up the pass road.")
        if b.keeper.enabled and c.alive:
            c.log("The bot only tends the Sạp.")
            stall.keep(c, b.keeper)
        return

    c.log(f"Tổ ong rừng Lâm Sơn · bottle at {b.bottle_at} {ITEM_NAME} "
          f"({RECIPE['use']} per bottle, {RECIPE['fee']:,}đ each, Cô Hương {COOP_HOURS[0]}h–{COOP_HOURS[1]}h) · "
          f"bag: {b.bag_text()}")
    c.log("Food: " + packing.menu_text(args))

    try:
        while c.alive:
            if not in_lamson(c) or not on_summit(c):
                c.log(f"The account has left the summit ({c.x:.0f}, {c.z:.0f}). Stopping.")
                break
            if b.walk_fails >= 5:
                c.log("5 walks in a row did not arrive. Walk the character to the hives once in the browser, "
                      "then start the bot again. Stopping.")
                break
            now = c.clock_now()
            if b.bottle_due():
                if b.bottle(now):
                    continue
                if not b.can_take():
                    b.wait(now, False, why="bag full, bottling not possible right now")
                    continue
                # bag not completely full yet: keep taking honey until bottling works again
            if c.energy() >= 30:
                b.tired_said = False
            tired = False
            nid = b.pick_hive(now)
            if nid and not packing.ensure_energy(c, args, b.energy_need(TAKE["energy"])):
                nid, tired = None, True   # wait for regeneration
            if nid:
                b.take(nid)
                if b.fails >= 6:
                    if b.fails >= 18:
                        c.log("Taking honey was rejected 18 times in a row. Stopping.")
                        break
                    c.log("Taking honey keeps getting rejected – pausing 60 s.")
                    b.idle(60)
                time.sleep(random.uniform(0, args.jitter))
                continue
            b.wait(now, tired)
    except KeyboardInterrupt:
        c.log("Aborted by user.")

    s = b.stats
    c.log("=" * 50)
    c.log(f"Honey taken {s['takes']}× (+{s['got']} {ITEM_NAME}) · bottled {s['bottled']} {OUT_NAME} in "
          f"{s['orders']} order(s), fees {s['fees']:,}đ · position corrections: {c.corrections}")
    if b.keeper.summary():
        c.log(b.keeper.summary())
