"""
wood.py – Rừng thông in Ga Lâm Sơn: chop the pines P1–P20 for Khúc gỗ thông.

Flow (endless loop until Ctrl+C; without energy/food the bot chops at the pace of regeneration):
  1. Chop a pine that has grown back, the nearest one first (GATHER.pine in /shared/lamson.js):
       🪓 Chặt cây thông: 2 energy, 8 s, +1 Khúc gỗ thông (labor skill 3 / 6 / 9: 25 / 50 / 100 % chance of 2,
       from skill 9 one energy less), grows back after 240 game minutes (2 real minutes).
       Like the browser: stand next to the trunk, play the axe animation (40) for the chop time, then act ls:gather {node}.
  2. Energy too low -> eat (--food, default Khay cá tươi, then anything else edible). Nothing to eat -> chop at the
     pace of regeneration (1 energy per 15 s).
  3. --saw-at Khúc gỗ thông in the bag (default 150 = full) -> walk down to the 🏭 Cụm xưởng Lâm Sơn (Bác Minh), rent
     the Xưởng (--workshop, default auto: the own one, else X1, else the next free one; ls:shop:rent, 60,000đ for
     7 game days, one per person) and run the 🪚 Máy cưa xẻ gỗ:
       act ls:shop:process {shop, kind: 'saw', recipe: 'go_xe', qty}   1 Khúc gỗ thông -> 1 Gỗ xẻ, 10 game min each,
       no energy, at most 20 per batch (20 = 200 game min = 100 real s);  act ls:shop:collect {shop} when it is done.
     The bot stays until every log is loaded; the last batch keeps running and is collected on the next visit.
     Gỗ xẻ goes to the material bag (max. 150); Chú Kiên in Bình Minh buys it (the bot does not take the train).
     The lease is renewed on every visit in its last 2 game days, and the bot makes an extra trip for that if needed.
     --workshop none: no sawing, the bot waits with a full bag until there is room again.
  --pines limits the trees: south (P1–P9, between the Phố Ga and Phố Thung Lũng Thông), north (P10–P20, along the
  Đường Vòng Đồi up to the Biệt thự Đồi Thông) or a list like P1,P2,P3.

Where (Lâm Sơn local coordinates, world = local + (1000, 170); /shared/lamson.js PINES, slightly shifted by jitter()):
the pine forest on the west slope, x −130 … −166, z −66 … 114. The way between the trees crosses the Đường Vòng Đồi
and the Suối Thông (no collider, it can be walked through). In the way: the trunks themselves, the house lots
LS_R1–LS_R10 along Phố Thung Lũng Thông (/shared/ls-valley.js LS_HOME_SLOTS), the walled Suối Khoáng terrace and the
villa block (LS_PLATEAUS), the Bãi đỗ Đầu Cao Tốc car park, the spring at the head of the stream and the west edge
of the map. The bot plans on the 25 cm grid (pathing.plan) and gets around things not on the map (pathing.walk).

The way to the workshops is long (~230 m from the south pines, ~300 m from the north ones) and a grid over all of it
would be too slow. So the bot walks in stages: through the forest to the Đường Vòng Đồi at the west end of the
Đường Chân Đồi (x −136.5, z −6), then along the middle of the Đường Chân Đồi (z −6, /shared/towns.js LS_PLAN.street
z −9 … −3) in 20 m legs straight through to the Cụm xưởng, where Xưởng X1–X4 open onto the street (door at z −7.7)
and X5–X8 onto the yard behind it (door at z 10.7). Each leg is planned on the grid on its own. On the street: stone
benches on both pavements (TOWN_BENCHES), the Sạp LS_C4–LS_C6 of the Chợ Cụm Xưởng, Bác Minh, the Chung cư Phố Thông
and the Nhà Trọ Thông Xanh beside it; lamp posts and parked cars are not on the map and are walked around when they block.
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

# 🏭 Cụm xưởng Lâm Sơn (/shared/lamson.js WORKSHOPS, WORKSHOP, MACHINES.saw)
WS_RENT = 60000
WS_TERM_DAYS = 7
WS_RENEW_DAYS = 2
WS_GRACE_DAYS = 1
DAY = 1440
SAW = {"kind": "saw", "recipe": "go_xe", "max": 20, "minutes": 10}
OUT, OUT_NAME = "go_xe", "Gỗ xẻ"


def _workshops():
    out = {}
    for i, x in enumerate((76, 96, 116, 136)):
        out[f"X{i + 1}"] = mine.ls_to_world(x, -14.5 + 5.5 + 1.3)   # north row, door to the street (z −7.7)
        out[f"X{i + 5}"] = mine.ls_to_world(x, 17.5 - 5.5 - 1.3)    # south row, door to the yard (z 10.7)
    return out


WORKSHOPS = dict(sorted(_workshops().items(), key=lambda kv: int(kv[0][1:])))
STREET_Z = -6.0                                    # middle of the Đường Chân Đồi
HUBS = [mine.ls_to_world(x, STREET_Z) for x in (-136.5, *range(-120, 141, 20))]   # x −136.5 = Đường Vòng Đồi
HUB_LANES = (0.0, 2.2, -2.2, 3.6, -4.2)            # m beside the middle of the street (z −6): −3.8 … −10.2
FAR = 45.0                                         # m: further than this goes via the street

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
    # Đường Chân Đồi and the Cụm xưởng
    *[_box(x - 0.9, x + 0.9, z - 0.35, z + 0.35) for x, z in ((-100, -8.45), (-64, -8.45), (-28, -8.45), (30, -8.45),
                                                             (-82, -3.5), (-46, -3.5), (40, -3.5))],   # stone benches
    *[_box(x - 1.4, x + 1.4, -13.6, -11.4) for x in (42, 48, 54)],     # Sạp LS_C4–LS_C6 (Chợ Cụm Xưởng)
    _box(59.6, 60.4, 1.6, 2.4),         # Bác Minh
    _box(-122, -100, -27, -11), _box(-96, -80, -25, -13),             # Chung cư Phố Thông, Nhà Trọ Thông Xanh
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


def parse_workshop(value):
    """--workshop auto | none | X1…X8 -> 'auto', None or the id."""
    text = (value or "auto").strip().upper()
    if text in ("", "AUTO"):
        return "auto"
    if text in ("NONE", "OFF", "0"):
        return None
    if text not in WORKSHOPS:
        raise ValueError(f"unknown Xưởng '{value}' (valid: auto, none, X1–X8)")
    return text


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
        self.want_ws = parse_workshop(getattr(args, "workshop", "auto"))
        self.saw_at = max(1, min(MAT_CAP, int(getattr(args, "saw_at", MAT_CAP) or MAT_CAP)))
        self.ws_renew = getattr(args, "renew", True)
        self.saw_pause = 0.0                  # time.monotonic() until which no trip to the Xưởng is made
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
        self.stats = {"chops": 0, "got": 0, "sawn": 0, "planks": 0, "trips": 0, "spent": 0, "renewals": 0}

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

    def planks(self):
        return int(((self.c.you or {}).get("mats") or {}).get(OUT) or 0)

    def bag_text(self):
        return f"{self.logs()}/{MAT_CAP} {ITEM_NAME}, {self.planks()} {OUT_NAME}"

    # ---------- Xưởng state ----------
    def shops(self):
        return ((self.c.you or {}).get("lamson") or {}).get("shops") or {}

    def my_ws(self):
        me = (self.c.you or {}).get("id")
        return next((w for w in WORKSHOPS if (self.shops().get(w) or {}).get("owner") == me), None)

    def pick_ws(self):
        """Own Xưởng, else --workshop, else (auto) X1 or the next free one."""
        own = self.my_ws()
        if own or not self.want_ws:
            return own
        if self.want_ws != "auto":
            return self.want_ws
        return next((w for w in WORKSHOPS if not self.shops().get(w)), None)

    def saw_job(self, wid):
        return (self.shops().get(wid) or {}).get(SAW["kind"])

    # ---------- Walking ----------
    def goto(self, spot, what, tol=0.5, quiet=False):
        c = self.c
        if self.dist(spot) <= tol:
            return True
        if self.learned and time.monotonic() - self.learned_at > LEARN_FOR:
            self.learned.clear()   # props move: forget the learned blocks now and then
        if not self.learned:
            self.learned_at = time.monotonic()
        del self.learned[:-LEARN_MAX]
        if self.dist(spot) > 12 and not quiet:
            c.log(f"Walking to {what} ({self.dist(spot):.0f} m) …")
        ok = pathing.walk(c, spot, OBSTACLES, what, tol=tol, planner=self.plan, memory=self.learned)
        self.walk_fails = 0 if ok else self.walk_fails + 1
        return ok

    def plan(self, a, b, obstacles):
        """Grid planner; if the learned blocks (cars, lamp posts) close every way, forget them and plan again."""
        legs = pathing.grid_route(a, b, obstacles)
        if not legs and self.learned:
            self.c.log("No way around the learned blocks – forgetting them and planning again.")
            del self.learned[:]
            legs = pathing.grid_route(a, b, OBSTACLES)
        return legs

    def walk_far(self, spot, what):
        """Long ways (forest <-> Cụm xưởng): via the Đường Chân Đồi in short legs, each planned on the grid."""
        c = self.c
        if self.dist(spot) <= FAR:
            return self.goto(spot, what)
        enter = min(range(len(HUBS)), key=lambda i: self.dist(HUBS[i]))
        leave = min(range(len(HUBS)), key=lambda i: math.dist(HUBS[i], spot))
        if math.dist((c.x, c.z), HUBS[enter]) + abs(enter - leave) * 20 > self.dist(spot) * 1.6:
            return self.goto(spot, what)   # the street would be a big detour
        c.log(f"Walking to {what} ({self.dist(spot):.0f} m, via the Đường Chân Đồi) …")
        step = 1 if leave >= enter else -1
        missed = 0
        for i in range(enter, leave + step, step):
            # A parked car or a lamp post can stand right on the middle of the street: then try the lanes beside it,
            # and if the whole spot is blocked, go on to the next one.
            hx, hz = HUBS[i]
            for dz in HUB_LANES:
                p = (hx, hz + dz)
                if not pathing.free_spot(p, OBSTACLES + self.learned):
                    continue
                if self.goto(p, f"{what} (Đường Chân Đồi)", tol=1.5, quiet=True):
                    missed = 0
                    self.walk_fails = 0
                    break
            else:
                missed += 1
                if missed >= 3:
                    c.log(f"The Đường Chân Đồi is blocked several times in a row (now at {c.x:.1f}, {c.z:.1f}).")
                    return False
        return self.goto(spot, what, quiet=True)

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
                self.c.log(f"Bag full: {MAT_CAP} {ITEM_NAME} – no more chopping until there is room again.")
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
        if not self.walk_far(spot, f"pine {pid}") or self.dist(tree) > CHOP["reach"] - 0.2:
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

    # ---------- Xưởng: Máy cưa xẻ gỗ ----------
    def saw_room(self):
        return MAT_CAP - self.planks()

    def renew_due(self, wid, now):
        s = self.shops().get(wid) or {}
        return self.ws_renew and bool(s) and (s.get("until") or 0) - now <= (WS_RENEW_DAYS - 0.1) * DAY

    def trip_due(self, now):
        """Go to the Xưởng now? (enough logs and something to do there, or the lease needs renewing)"""
        if not self.want_ws or time.monotonic() < self.saw_pause:
            return False
        wid = self.pick_ws()
        if not wid:
            self.say_once(("no-ws",), "No free Xưởng in the Cụm xưởng (and none of our own) – not sawing for now.")
            self.saw_pause = time.monotonic() + 600
            return False
        if self.renew_due(wid, now) and wid == self.my_ws():
            return True
        if self.logs() < self.saw_at:
            return False
        job = self.saw_job(wid)
        if job and (job.get("readyAt") or 0) <= now and self.saw_room() < int(job.get("out") or job.get("qty") or 0):
            self.say_once(("planks-full", self.planks()), f"{OUT_NAME} bag full ({self.planks()}/{MAT_CAP}) – the finished "
                          "batch stays in the Xưởng. Sell Gỗ xẻ to Chú Kiên in Bình Minh to make room.")
            return False
        if not job and self.saw_room() < 1:
            self.say_once(("planks-full", self.planks()), f"{OUT_NAME} bag full ({self.planks()}/{MAT_CAP}) – not sawing. "
                          "Sell Gỗ xẻ to Chú Kiên in Bình Minh to make room.")
            return False
        return True

    def saw_trip(self):
        """Walk to the Xưởng, rent / renew it, collect and load the Máy cưa until every log is in. True if it did something."""
        c = self.c
        wid = self.pick_ws()
        front = WORKSHOPS[wid]
        self.stats["trips"] += 1
        c.report(f"walking to Xưởng {wid}")
        if not self.walk_far(front, f"Xưởng {wid}"):
            self.saw_pause = time.monotonic() + 120
            c.log(f"Could not reach Xưởng {wid} – back to chopping, trying again in 2 min.")
            return True
        did = False
        while c.alive:
            now = c.clock_now()
            s = self.shops().get(wid)
            me = (c.you or {}).get("id")
            if not s or s.get("owner") != me:
                if s:
                    c.log(f"Xưởng {wid} is rented to {s.get('name')} – trying another one later.")
                    if self.want_ws == wid:
                        self.want_ws = "auto"
                    self.saw_pause = time.monotonic() + 30
                    break
                if c.money() - self.args.min_money < WS_RENT:
                    c.log(f"Not enough money to rent Xưởng {wid} ({c.money():,}đ, needs {WS_RENT:,}đ) – "
                          "back to chopping, trying again in 10 min.")
                    self.saw_pause = time.monotonic() + 600
                    break
                if not c.act("ls:shop:rent", shop=wid, quiet=True):
                    c.log(f"Renting Xưởng {wid} rejected: {c.last_error} – trying again in 10 min.")
                    self.saw_pause = time.monotonic() + 600
                    break
                self.stats["spent"] += WS_RENT
                c.log(f"🏭 Rented Xưởng {wid} for {WS_RENT:,}đ ({WS_TERM_DAYS} game days).")
                c.sleep(1.0)
                did = True
                continue
            if self.renew_due(wid, now) and c.money() - self.args.min_money >= WS_RENT \
                    and ("ws-renew-no", s.get("until")) not in self.said:
                if c.act("ls:shop:renew", shop=wid, quiet=True):
                    self.stats["renewals"] += 1
                    self.stats["spent"] += WS_RENT
                    c.sleep(1.0)
                    left = ((self.shops().get(wid) or {}).get("until") or 0) - c.clock_now()
                    c.log(f"🏭 Xưởng {wid} renewed ({WS_RENT:,}đ) – now {fmt_left(left)} left.")
                    did = True
                    continue
                self.say_once(("ws-renew-no", s.get("until")), f"Renewing Xưởng {wid} rejected: {c.last_error}.")
            job = s.get(SAW["kind"])
            if job and (job.get("readyAt") or 0) <= now:
                n = int(job.get("out") or job.get("qty") or 0)
                if self.saw_room() < n:
                    self.say_once(("planks-full", self.planks()), f"{OUT_NAME} bag full ({self.planks()}/{MAT_CAP}) – "
                                  "the finished batch stays in the Xưởng.")
                    break
                before = self.planks()
                if not c.act("ls:shop:collect", shop=wid, quiet=True):
                    c.log(f"Collecting the Gỗ xẻ rejected: {c.last_error} – back to chopping.")
                    self.saw_pause = time.monotonic() + 300
                    break
                c.sleep(0.6)
                got = self.planks() - before
                got = got if got > 0 else n
                self.stats["planks"] += got
                c.report(wood=f"{self.stats['chops']} chopped · {self.stats['planks']} Gỗ xẻ")
                c.log(f"📦 Collected +{got} {OUT_NAME} from Xưởng {wid} · bag: {self.bag_text()}")
                did = True
                continue
            if job:
                if self.logs() < 1:
                    break   # everything is loaded: the last batch is collected on the next visit
                secs = ((job.get("readyAt") or now) - now) / GAME_MIN_PER_SEC
                c.report(f"Xưởng {wid}: Máy cưa ready in {secs:.0f} s")
                self.idle(max(1.0, min(secs + 1.0, 60.0)))
                continue
            qty = min(SAW["max"], self.logs(), self.saw_room())
            if qty < 1:
                break
            if (s.get("until") or 0) <= now:
                c.log(f"Xưởng {wid}: the lease has expired (grace period) – cannot load the Máy cưa.")
                self.saw_pause = time.monotonic() + 300
                break
            if not c.act("ls:shop:process", shop=wid, kind=SAW["kind"], recipe=SAW["recipe"], qty=int(qty), quiet=True):
                c.log(f"Máy cưa xẻ gỗ ×{qty} rejected: {c.last_error} – back to chopping, trying again in 5 min.")
                self.saw_pause = time.monotonic() + 300
                break
            self.stats["sawn"] += qty
            c.sleep(0.6)
            c.log(f"🪚 Máy cưa xẻ gỗ: loaded {qty} {ITEM_NAME} (ready in {fmt_left(qty * SAW['minutes'])}) · "
                  f"bag: {self.bag_text()}")
            did = True
        self.full_said = False
        return did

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
                self.walk_far(stand_spot(nxt, (c.x, c.z)), f"pine {nxt}")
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
    if w.want_ws:
        own = w.my_ws()
        c.log(f"Máy cưa xẻ gỗ: at {w.saw_at} {ITEM_NAME} walk to the Cụm xưởng, Xưởng "
              + (f"{own} (own)" if own else "X1 or the next free one" if w.want_ws == "auto" else w.want_ws))
    else:
        c.log("Sawing off (--workshop none).")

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
            if w.trip_due(now):
                w.saw_trip()
                continue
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
    st = w.stats
    c.log(f"Chopped {st['chops']}× · +{st['got']} {ITEM_NAME} · sawn {st['sawn']} -> collected {st['planks']} {OUT_NAME} "
          f"in {st['trips']} trip(s) · Xưởng renewed {st['renewals']}× · spent {st['spent']:,}đ · bag: {w.bag_text()} · "
          f"position corrections: {c.corrections}")
    if w.keeper.summary():
        c.log(w.keeper.summary())
