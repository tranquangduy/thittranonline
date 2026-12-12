"""
mine.py – Mỏ Đá Quý & xưởng mài in Ga Lâm Sơn (Anh Tuấn): keep the Giấy phép Khai thác Khoáng sản (KS) valid,
dig Đá quý thô (sometimes Kim cương thô) and Đất sét đỏ, and have Anh Tuấn turn them into rings and pottery.

Flow (endless loop until Ctrl+C; without energy/food the bot waits for regeneration):
  1. KS missing or expiring -> walk to Anh Tuấn, act town:permit {code: 'KS'}
     (120,000đ for 14 game days; the server only sells it again in the last 3 game days and adds the new term on top)
  2. Dig a spot that has grown back – the first kind in --dig first (default gem,clay), nearest spot of that kind:
       Mỏm đá quý G1–G8 in front of the mine wall: 3 energy, 9 s, +1 Đá quý thô, 4 % chance of +1 Kim cương thô (needs KS)
       Gò đất sét C1–C12 in the clay pit:          2 energy, 6.5 s, +1 Đất sét đỏ
     Like the browser: stand next to it, play the shovel animation for the dig time, then act ls:gather {node}.
  3. Craft at Anh Tuấn (Xưởng mài, open 6h–22h game time) when the bot is near him anyway, has nothing else to do,
     or a material bag is almost full: act ls:gemcut {recipe, qty}
       kimcuong  Mài nhẫn kim cương   1 Kim cương thô + 2 Đá quý thô + 40,000đ + 3 energy -> Nhẫn kim cương Lâm Sơn
       nhan      Mài nhẫn đá quý      3 Đá quý thô + 15,000đ + 2 energy                -> Nhẫn đá quý Lâm Sơn
       gom       Nặn & nung bình gốm  4 Đất sét đỏ + 8,000đ + 3 energy                 -> Bình gốm đất đỏ Lâm Sơn
     2 Đá quý thô stay reserved for every Kim cương thô that is still waiting for its ring.
  4. Need ≥ --toilet-at (default 60) -> 🚻 Nhà vệ sinh Mỏ Đá Quý, right beside the mine wall (needs.py), then back to
     work. Sickness -> take the cure if it is in the inventory.
  Rings and Bình gốm stay in the inventory (Bình gốm only sells to player shops, NPCs do not buy it).

Data from /shared/townlife.js (TOWN_PERMITS.KS, PERMIT_RENEW_DAYS, GEM_NODES, GEM_GATHER, GEM_RECIPES,
LIFE_TRADES.anhtuan.hours), /shared/lamson.js (CLAYS, GATHER.clay, MAT_CAP), /shared/world.js (Anh Tuấn at
Lâm Sơn (128, 55), RULES.SERVER_INTERACT_DIST 8) and /shared/world-map.js (lsToWorld = local + (1000, 170)).
State: you.permits.KS = {until}, you.mats = {da_quy_tho, kim_cuong_tho, dat_set, …} (max. 150 each),
       you.lamson.nodes = {<node id>: game minute when it has grown back}.
"""
import math
import random
import time

import needs
import packing
import pathing
import stall
from cage import fmt_left
from tt_client import ANIM_IDLE, ANIM_WALK, GAME_MIN_PER_SEC

LS_ORIGIN = (1000.0, 170.0)   # Lâm Sơn local -> world coordinates
DAY = 1440                    # game minutes per game day
WALK_SPEED = 4.0
ANIM_DIG = 41                 # shovel animation (GATHER.clay.anim, GEM_GATHER.gem.anim)
MAT_CAP = 150                 # max. per material in the bag

PERMIT = "KS"
PERMIT_PRICE = 120000
PERMIT_DAYS = 14
PERMIT_RENEW_DAYS = 3         # the server only sells it again once until - clock <= 3 game days
RENEW_AT = PERMIT_RENEW_DAYS - 0.05
KEEP_ENERGY = 1               # never work down to 0: "làm việc tới cạn năng lượng" causes Kiệt sức (double energy cost)
BACKOFF_MAX = 1800            # s: a rejected spot / permit is retried after 60 s, then 2, 4, … up to 30 min

HOURS = (6, 22)               # Xưởng mài opening hours (game time)
CUT_MAX = 10                  # pieces per ls:gemcut (like the browser's input field)
TOILET = needs.TOILETS["ls_wc_mo"]   # front (1128.3, 250), 10–40 m from the Mỏm đá quý
TOILET_RETRY = 60             # s: pause after the toilet could not be reached / used
NEAR_TUAN = 15.0              # m: from here a detour to Anh Tuấn for crafting is cheap
FULL_AT = MAT_CAP - 10        # bag almost full -> go crafting even if it is a detour


def ls_to_world(x, z):
    return x + LS_ORIGIN[0], z + LS_ORIGIN[1]


ANH_TUAN = ls_to_world(128, 55)
TUAN_SPOT = ls_to_world(126, 55)   # 2 m in front of him; (126, 57) is now taken by the rail end-stop (ls-sites.js)

# Gathering (GEM_GATHER.gem, GATHER.clay). regrow is only a fallback when the server sends no node state.
GATHER = {
    "gem":  {"item": "da_quy_tho", "verb": "Đào đá quý", "place": "Mỏm đá quý", "energy": 3, "ms": 9000, "regrow": 300, "permit": True},
    "clay": {"item": "dat_set", "verb": "Đào đất sét", "place": "Gò đất sét", "energy": 2, "ms": 6500, "regrow": 180, "permit": False},
}
BONUS = "kim_cuong_tho"       # 4 % per Đá quý dig
REACH = 2.8

MAT_NAMES = {"da_quy_tho": "Đá quý thô", "kim_cuong_tho": "Kim cương thô", "dat_set": "Đất sét đỏ"}

# GEM_RECIPES, in order of priority
RECIPES = {
    "kimcuong": {"name": "Mài nhẫn kim cương", "use": {"kim_cuong_tho": 1, "da_quy_tho": 2}, "fee": 40000,
                 "energy": 3, "out": "nhan_kim_cuong_ls", "out_name": "Nhẫn kim cương Lâm Sơn"},
    "nhan":     {"name": "Mài nhẫn đá quý", "use": {"da_quy_tho": 3}, "fee": 15000,
                 "energy": 2, "out": "nhan_da_quy", "out_name": "Nhẫn đá quý Lâm Sơn"},
    "gom":      {"name": "Nặn & nung bình gốm", "use": {"dat_set": 4}, "fee": 8000,
                 "energy": 3, "out": "binh_gom", "out_name": "Bình gốm đất đỏ Lâm Sơn"},
}


def _jitter(i, k):
    """shared/lamson.js jitter() – JS % keeps the sign, like math.fmod."""
    return math.fmod(math.sin(i * 12.9898 + k * 78.233) * 43758.5453, 1) * 3


def _round1(v):
    return math.floor(v * 10 + 0.5) / 10   # Math.round(v * 10) / 10


def _nodes():
    out = {}
    # Mỏm đá quý in front of the mine wall (the wall starts at x 134.5); rock radius 0.9
    for i, (x, z) in enumerate([(130, 40), (130, 45), (130, 50), (130, 60), (130, 65), (130, 70), (125, 43), (125, 67)]):
        out[f"G{i + 1}"] = {"id": f"G{i + 1}", "kind": "gem", "pos": ls_to_world(x, z), "half": 0.9, "gap": 1.6}
    # Gò đất sét in the clay pit, 4 columns × 3 rows, slightly shifted; collider ±0.975 (CLAY_R × 0.75)
    for c, x in enumerate((66, 82, 98, 114)):
        for r, z in enumerate((50, 70, 90)):
            i = c * 3 + r
            nx, nz = _round1(x + _jitter(i, 3) * 0.6), _round1(z + _jitter(i, 4) * 0.6)
            out[f"C{i + 1}"] = {"id": f"C{i + 1}", "kind": "clay", "pos": ls_to_world(nx, nz), "half": 0.975, "gap": 1.8}
    return out


NODES = _nodes()   # e.g. G1: pos (1130, 210) · C1: pos (1066.5, 218.6)


# ---------- Walking around obstacles ----------
# The server and the browser share the Lâm Sơn colliders (shared/lamson.js LAMSON_COLLIDERS). The bot walks straight
# lines like the other modes, but around these boxes (world x1, x2, z1, z2): workshops X1–X8, the container yard,
# the dispatch hut, the crate pile, the siding, the mine site (wall, cart, rail end-stop, workshop, sluice, barrels,
# spoil heaps, toilet), Cô Mến's kiosk, Anh Tuấn and the spots themselves.
def _box(x1, x2, z1, z2):
    return x1 + LS_ORIGIN[0], x2 + LS_ORIGIN[0], z1 + LS_ORIGIN[1], z2 + LS_ORIGIN[1]


OBSTACLES = [
    *[_box(x - 7.5, x + 7.5, z - 5.5, z + 5.5) for x in (76, 96, 116, 136) for z in (-14.5, 17.5)],
    _box(72, 84, -77, -71), _box(90, 102, -77, -71), _box(108, 120, -77, -71),
    _box(72, 84, -59, -53), _box(90, 102, -59, -53), _box(108, 120, -59, -53),
    _box(80, 92, -41, -35), _box(100, 112, -41, -35),
    _box(29, 43, -76, -66), _box(53.5, 62.5, -62, -55), _box(22, 140, -88.6, -83.4),
    # Mine site rebuilt 08/12/2026 (shared/ls-sites.js MINE_LOOK, LS_SITE_COLLIDERS)
    _box(134.5, 168, 34, 76),          # mine wall (incl. the portal)
    _box(130.65, 132.15, 56.95, 58.05),   # mine cart on the rails (x 131.4)
    _box(124.75, 125.85, 56.95, 58.05),   # rail end-stop (dot at x 125.3, r 0.55)
    _box(136, 146, 25.5, 33),          # gem-cutting workshop
    _box(125, 132.4, 29.1, 30.1),      # sluice under the washing shelter
    _box(131.86, 132.54, 31.46, 32.14), _box(131.06, 131.74, 31.96, 32.64),   # two water barrels (r 0.34)
    _box(137.5, 142.5, 75.6, 79.6), _box(143.3, 147.5, 76.25, 79.75), _box(148.3, 151.7, 75.8, 78.6),   # spoil heaps
    _box(124.7, 127.3, 78.3, 81.7),    # mine toilet (needs.js ls_wc_mo)
    _box(13.2, 16.4, -74.2, -69.8),    # Cô Mến's kiosk near the station (towns.js KIOSKS.lamson)
    _box(127.6, 128.4, 54.6, 55.4),    # Anh Tuấn
    *[(n["pos"][0] - n["half"], n["pos"][0] + n["half"], n["pos"][1] - n["half"], n["pos"][1] + n["half"])
      for n in NODES.values()],
]
BODY = pathing.BODY                    # keep this far from every box
TURN = pathing.TURN                    # detour waypoints sit this far outside a box corner
_grow, _inside, _hit = pathing.grow, pathing.inside, pathing.hit


def route(a, b):
    """Waypoints from a to b (b included) that go around the OBSTACLES via box corners (pathing.route)."""
    return pathing.route(a, b, OBSTACLES, BODY, TURN)


def stand_spot(n, frm):
    """Where to stand for spot n: `gap` m from its center, on the side the bot comes from."""
    (x, z), d = n["pos"], n["gap"]
    dx, dz = frm[0] - x, frm[1] - z
    k = math.hypot(dx, dz)
    if k < 0.01:
        dx, dz, k = -1.0, 0.0, 1.0
    spot = (x + dx / k * d, z + dz / k * d)
    if any(_inside(spot, _grow(r, BODY)) for r in OBSTACLES):
        spot = (x - d, z)   # e.g. behind a rock against the wall: use the west side
    return spot


def parse_list(value, valid, what):
    """'gem,clay' -> ['gem', 'clay'] (order kept); 'all' = everything, 'none' = nothing."""
    text = (value or "").strip().lower()
    if text in ("", "all"):
        return list(valid)
    if text in ("none", "off", "0"):
        return []
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if part not in valid:
            raise ValueError(f"unknown {what} '{part}' (valid: {', '.join(valid)}, all, none)")
        if part not in out:
            out.append(part)
    return out


def craft_plan(mats, recipes):
    """What can be crafted from the bag right now: [(recipe, qty), …] in order of priority.
    Keeps 2 Đá quý thô back for every Kim cương thô that is still waiting for its ring."""
    raw, kc, clay = (int(mats.get(k) or 0) for k in ("da_quy_tho", "kim_cuong_tho", "dat_set"))
    plan = []
    if "kimcuong" in recipes:
        q = min(kc, raw // 2)
        if q:
            plan.append(("kimcuong", q))
            kc, raw = kc - q, raw - 2 * q
    if "nhan" in recipes:
        reserve = 2 * kc if "kimcuong" in recipes else 0
        q = max(0, raw - reserve) // 3
        if q:
            plan.append(("nhan", q))
    if "gom" in recipes and clay // 4:
        plan.append(("gom", clay // 4))
    return plan


def in_lamson(c):
    return c.x is not None and stall.region_of(c.x, c.z) == "lamson"


class Miner:
    def __init__(self, c, args):
        self.c, self.args = c, args
        self.kinds = parse_list(args.dig, GATHER, "dig")
        self.recipes = parse_list(args.craft, RECIPES, "craft")
        self.keeper = stall.Keeper(c, args)   # Sạp chợ on the side (--stall / TT_STALL_<n>)
        self.blocked = {}                     # node id -> time.monotonic() until which it is skipped
        self.backoff = {}                     # node id / "permit" -> seconds of the next pause after a rejection
        self.fails = 0                        # rejected digs in a row
        self.walk_fails = 0                   # walks the server stopped with position resets, in a row
        self.permit_next = 0.0                # time.monotonic() of the next permit attempt
        self.craft_pause = 0.0                # time.monotonic() until which crafting is paused after a rejection
        self.toilet_pause = 0.0               # time.monotonic() until which the toilet is skipped after a failure
        self.wait_key = None                  # so "Waiting …" is only logged once per state
        self.tired_said = False               # "Energy too low" once per hungry phase
        self.full = set()                     # materials whose bag is full (logged once per full phase)
        self.last_ping = time.monotonic()
        self.said = set()
        self.stats = {"digs": {k: 0 for k in GATHER}, "got": {m: 0 for m in MAT_NAMES},
                      "crafted": {}, "fees": 0, "renewals": 0, "toilet": 0}

    # ---------- State ----------
    def mats(self, item):
        return int(((self.c.you or {}).get("mats") or {}).get(item) or 0)

    def ready_at(self, nid):
        nodes = ((self.c.you or {}).get("lamson") or {}).get("nodes") or {}
        return nodes.get(nid) or 0

    def permit(self):
        return ((self.c.you or {}).get("permits") or {}).get(PERMIT)

    def permit_valid(self, now):
        p = self.permit()   # permitValid(): no until = permanent
        return bool(p) and (not p.get("until") or p["until"] > now)

    def shop_open(self, now):
        hour = int(now % DAY // 60)
        return HOURS[0] <= hour < HOURS[1]

    def dist(self, p):
        return math.hypot(p[0] - self.c.x, p[1] - self.c.z)

    def say_once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.c.log(msg)

    def bag_text(self):
        return ", ".join(f"{self.mats(m)} {n}" for m, n in MAT_NAMES.items())

    def energy_need(self, cost):
        return cost + max(KEEP_ENERGY, self.args.min_energy)

    def pause(self, key):
        """Next pause after a rejection: 60 s, then doubling up to BACKOFF_MAX."""
        secs = min(BACKOFF_MAX, self.backoff.get(key, 30) * 2)
        self.backoff[key] = secs
        return secs

    def goto(self, spot, what, tol=0.6):
        """Walk around the obstacles to spot. False if the server keeps resetting the position on the way."""
        if self.dist(spot) <= tol:
            return True
        if self.dist(spot) > 8:
            self.c.log(f"Walking to {what} ({spot[0]:.1f}, {spot[1]:.1f}) …")
        for wx, wz in route((self.c.x, self.c.z), spot):
            before = self.c.corrections
            self.c.travel(wx, wz, WALK_SPEED, ANIM_WALK, max_corrections=3)
            if self.c.corrections - before >= 3:
                self.walk_fails += 1
                self.c.log(f"The server keeps resetting the position on the way to {what} "
                           f"(now {self.c.x:.1f}, {self.c.z:.1f}).")
                return False
            if not self.c.alive:
                return False
        ok = self.dist(spot) <= tol + 0.4
        if ok:
            self.walk_fails = 0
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
            if self.toilet_due():
                return

    # ---------- Toilet, sickness ----------
    def toilet_due(self):
        return needs.due(self.c, self.args) and time.monotonic() >= self.toilet_pause

    def relieve(self):
        """Cure a sickness, go to the mine toilet when the need is high. True if the toilet was used."""
        needs.cure(self.c, self.args)
        if not self.toilet_due():
            return False
        if needs.use(self.c, TOILET, self.goto):
            self.stats["toilet"] += 1
            return True
        self.toilet_pause = time.monotonic() + TOILET_RETRY
        return False

    # ---------- 1. Giấy phép KS ----------
    def permit_step(self, now):
        """Buy / renew KS when it is missing or within the renewal window. True if it was bought."""
        if not self.args.renew or "gem" not in self.kinds:
            return False
        p = self.permit()
        if p and not p.get("until"):
            return False   # permanent
        if p and p["until"] - now > RENEW_AT * DAY:
            return False
        if self.mats("da_quy_tho") + 1 > MAT_CAP:
            return False   # bag full: no Đá quý can be dug anyway; an expired KS can be bought at any time
        if time.monotonic() < self.permit_next:
            return False
        self.permit_next = time.monotonic() + 30
        if self.c.money() - self.args.min_money < PERMIT_PRICE:
            self.say_once(("permit-money", p and p.get("until")),
                          f"Giấy phép KS: not enough money ({self.c.money():,}đ, needs {PERMIT_PRICE:,}đ) – "
                          "digging Đất sét đỏ only until there is.")
            return False
        if not self.goto(TUAN_SPOT, "Anh Tuấn (Giấy phép KS)"):
            return False
        if not self.c.act("town:permit", code=PERMIT, quiet=True):
            secs = self.pause("permit")
            self.permit_next = time.monotonic() + secs
            self.say_once(("permit-rejected", self.c.last_error, p and p.get("until")),
                          f"Giấy phép KS rejected: {self.c.last_error} – retrying later (pause doubles up to 30 min).")
            return False
        self.backoff.pop("permit", None)
        self.stats["renewals"] += 1
        self.c.sleep(0.8)
        until = (self.permit() or {}).get("until") or 0
        self.c.log(f"Giấy phép KS {'renewed' if p else 'bought'} ({PERMIT_PRICE:,}đ) – valid for "
                   f"{fmt_left(until - self.c.clock_now())}.")
        return True

    # ---------- 2. Digging ----------
    def diggable(self, now):
        """The --dig kinds that can be dug right now (Giấy phép KS for gems, room in the bag)."""
        out = []
        for k in self.kinds:
            g = GATHER[k]
            if g["permit"] and not self.permit_valid(now):
                self.say_once(("no-permit", (self.permit() or {}).get("until")),
                              "No valid Giấy phép KS – Mỏm đá quý are skipped.")
            elif self.mats(g["item"]) + 1 > MAT_CAP:
                if g["item"] not in self.full:
                    self.full.add(g["item"])
                    self.c.log(f"Bag full: {MAT_CAP} {MAT_NAMES[g['item']]} – not digging more of it for now.")
            else:
                self.full.discard(g["item"])
                out.append(k)
        return out

    def pick_node(self, now):
        """A spot that has grown back: the first --dig kind that has one, and the nearest spot of that kind."""
        for kind in self.diggable(now):
            ready = [n for n in NODES.values() if n["kind"] == kind and self.ready_at(n["id"]) <= now
                     and self.blocked.get(n["id"], 0) <= time.monotonic()]
            if ready:
                return min(ready, key=lambda n: self.dist(n["pos"]))
        return None

    def dig(self, n):
        c, g, nid = self.c, GATHER[n["kind"]], n["id"]
        spot = stand_spot(n, (c.x, c.z))
        c.report(f"digging {nid} ({g['place']})")
        if not self.goto(spot, f"{g['place']} {nid}", tol=0.5) or self.dist(n["pos"]) > REACH - 0.2:
            self.blocked[nid] = time.monotonic() + 60
            return False
        c.ry = math.atan2(n["pos"][0] - c.x, n["pos"][1] - c.z)
        before = {m: self.mats(m) for m in MAT_NAMES}
        c.send_pos(ANIM_DIG)
        c.sleep(g["ms"] / 1000 + random.uniform(0.2, 0.6))   # the browser sends ls:gather after the animation
        if not c.alive:
            return False
        r = c.act("ls:gather", node=nid, quiet=True)
        c.send_pos(ANIM_IDLE)
        if not r:
            # e.g. buried by a landslide (Lô 5.5 landslide_highland blocks G1–G3 until the town repairs it)
            self.fails += 1
            secs = self.pause(nid)
            self.blocked[nid] = time.monotonic() + secs
            self.say_once(("rejected", nid, c.last_error),
                          f"{g['verb']} {nid} rejected: {c.last_error} – skipping it for {secs // 60} min "
                          "(doubles up to 30 min while it keeps failing).")
            return False
        self.fails = 0
        self.backoff.pop(nid, None)
        self.stats["digs"][n["kind"]] += 1
        c.sleep(0.6)   # let the 'you' update arrive
        got = {m: self.mats(m) - before[m] for m in MAT_NAMES}
        if got[g["item"]] <= 0:
            got[g["item"]] = int(r.get("qty") or 1) if isinstance(r, dict) else 1
        for m, k in got.items():
            if k > 0:
                self.stats["got"][m] += k
        if self.ready_at(nid) <= c.clock_now():
            # no node state from the server (yet): skip it for the regrow time (game minutes -> real seconds)
            self.blocked[nid] = time.monotonic() + g["regrow"] / GAME_MIN_PER_SEC
        extra = f" +{got[BONUS]} {MAT_NAMES[BONUS]}!" if got[BONUS] > 0 else ""
        c.log(f"{g['verb']} {nid}: +{got[g['item']]} {MAT_NAMES[g['item']]}{extra} · energy {c.energy()} · "
              f"bag: {self.bag_text()}")
        return True

    # ---------- 3. Crafting at Anh Tuấn ----------
    def craft_step(self, now, idle):
        """Craft what the bag allows. idle=True: there is nothing else to do, so the walk is worth it."""
        if not self.recipes or not self.shop_open(now) or time.monotonic() < self.craft_pause:
            return False
        plan = craft_plan({m: self.mats(m) for m in MAT_NAMES}, self.recipes)
        if not plan:
            return False
        full = any(self.mats(m) >= FULL_AT for m in MAT_NAMES)
        worth = sum(q for _, q in plan) >= 3 or any(rid == "kimcuong" for rid, _ in plan)
        if not (idle or full or (worth and self.dist(ANH_TUAN) <= NEAR_TUAN)):
            return False
        c, did = self.c, False
        p = self.permit()
        keep = self.args.min_money
        if self.args.renew and "gem" in self.kinds and not (p and not p.get("until")):
            keep += PERMIT_PRICE   # the next Giấy phép KS comes first
        for rid, qty in plan:
            rec = RECIPES[rid]
            n = min(qty, CUT_MAX, max(0, (c.money() - keep) // rec["fee"]))
            if n < 1:
                self.say_once(("craft-money", rid), f"{rec['name']}: not enough money ({c.money():,}đ, "
                                                    f"{keep:,}đ stay back for the next Giấy phép KS / --min-money).")
                continue
            if not packing.ensure_energy(c, self.args, self.energy_need(rec["energy"] * n)):
                n = min(n, max(0, (c.energy() - self.energy_need(0)) // rec["energy"]))
                if n < 1:
                    continue
            c.report("crafting at Anh Tuấn")
            if not self.goto(TUAN_SPOT, "Anh Tuấn (Xưởng mài)"):
                return did
            if not self.shop_open(c.clock_now()):
                return did   # closed at 22h while walking / eating
            before = c.inv(rec["out"])
            if not c.act("ls:gemcut", recipe=rid, qty=n, quiet=True):
                self.c.log(f"{rec['name']} ×{n} rejected: {c.last_error} – crafting paused for 60 s.")
                self.craft_pause = time.monotonic() + 60
                return did
            did = True
            c.sleep(0.6)
            made = c.inv(rec["out"]) - before
            made = made if made > 0 else n
            self.stats["crafted"][rid] = self.stats["crafted"].get(rid, 0) + made
            c.report(mine="made " + ", ".join(f"{q} {RECIPES[r]['out_name'].split(' Lâm Sơn')[0]}"
                                              for r, q in self.stats["crafted"].items()))
            self.stats["fees"] += rec["fee"] * n
            c.log(f"{rec['name']}: +{made} {rec['out_name']} ({rec['fee'] * n:,}đ) · now {c.inv(rec['out'])} in the "
                  f"inventory · energy {c.energy()} · bag: {self.bag_text()}")
        return did

    # ---------- Waiting ----------
    def wait(self, now, tired):
        self.c.report("tired – waiting for energy" if tired else "waiting: nothing has grown back")
        if tired:
            secs = 15.0   # 2 energy per game hour = 1 per 15 s
            if not self.tired_said:
                self.tired_said = True
                self.c.log(f"Energy too low ({self.c.energy()}) and nothing to eat – digging at the pace of "
                           "regeneration (1 energy per 15 s) until there is food in the inventory again.")
        else:
            kinds, wake = self.diggable(now), []
            for n in NODES.values():
                if n["kind"] in kinds:
                    blocked = self.blocked.get(n["id"], 0) - time.monotonic()
                    wake.append(max(self.ready_at(n["id"]), now + blocked * GAME_MIN_PER_SEC))
            p = self.permit()
            if self.args.renew and "gem" in self.kinds and p and p.get("until") and p["until"] - RENEW_AT * DAY > now:
                wake.append(p["until"] - RENEW_AT * DAY)
            secs = (min(wake) - now) / GAME_MIN_PER_SEC if wake else 60.0
            secs = max(2.0, min(secs + 0.5, 60.0))
            key = (tuple(kinds), round(min(wake)) if wake else None)
            if secs > 20 and key != self.wait_key:
                self.wait_key = key
                why = "nothing has grown back yet" if kinds else "nothing left to dig (bag full or no Giấy phép KS)"
                self.c.log(f"Waiting {secs:.0f} s – {why} · bag: {self.bag_text()}")
        self.idle(secs)


def run(c, args):
    try:
        m = Miner(c, args)
    except ValueError as e:
        c.log(f"Invalid option: {e}")
        return
    if not m.kinds and not m.recipes:
        c.log("--dig none and --craft none: nothing to do.")
        return

    # Wait for the game time (arrives with init or 'clock')
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    if c.clock_now() is None:
        c.log("No game time received from the server – aborting.")
        return
    if not in_lamson(c):
        where = f"{c.x:.0f}, {c.z:.0f}" if c.x is not None else "unknown"
        c.log(f"The account is not in Ga Lâm Sơn (position {where}). "
              "Take the train there once in the browser – the position is saved after that.")
        if m.keeper.enabled and c.alive:
            c.log("The bot only tends the Sạp.")
            stall.keep(c, m.keeper)
        return

    p = m.permit()
    now = c.clock_now()
    ks = ("none" if not p else "permanent" if not p.get("until")
          else f"{fmt_left(p['until'] - now)} left" if p["until"] > now else "expired")
    c.log(f"Mỏ Đá Quý Lâm Sơn · dig: {', '.join(m.kinds) or 'off'} · craft: {', '.join(m.recipes) or 'off'} · "
          f"Giấy phép KS: {ks}" + ("" if args.renew else " (auto-renew off)"))
    c.log("Food: " + packing.menu_text(args) + " · toilet: "
          + (f"at need {needs.threshold(args)} ({TOILET['name']})" if needs.threshold(args) else "off (--toilet-at 0)")
          + f" · bag: {m.bag_text()}")

    try:
        while c.alive:
            if not in_lamson(c):
                c.log(f"The account has left Ga Lâm Sơn ({c.x:.0f}, {c.z:.0f}). Stopping.")
                break
            if m.walk_fails >= 5:
                c.log("The server stopped 5 walks in a row. Walk the character to Anh Tuấn at the Mỏ Đá Quý "
                      "once in the browser, then start the bot again. Stopping.")
                break
            if m.relieve():
                continue
            now = c.clock_now()
            if m.permit_step(now):
                continue
            if m.craft_step(now, idle=False):
                continue
            tired = False
            if c.energy() >= 30:
                m.tired_said = False
            n = m.pick_node(now)
            if n and not packing.ensure_energy(c, args, m.energy_need(GATHER[n["kind"]]["energy"])):
                n, tired = None, True   # wait for regeneration rather than switching to a lower --dig priority
            if n:
                m.dig(n)
                if m.fails >= 6:
                    if m.fails >= 18:
                        c.log("Digging was rejected 18 times in a row. Stopping.")
                        break
                    c.log("Digging keeps getting rejected – pausing 60 s.")
                    m.idle(60)
                time.sleep(random.uniform(0, args.jitter))
                continue
            if m.craft_step(now, idle=True):
                continue
            m.wait(now, tired)
    except KeyboardInterrupt:
        c.log("Aborted by user.")

    s = m.stats
    c.log("=" * 50)
    c.log(f"Dug: {s['digs']['gem']}× Đá quý, {s['digs']['clay']}× Đất sét · got: "
          + ", ".join(f"{n} {MAT_NAMES[k]}" for k, n in s["got"].items()))
    crafted = ", ".join(f"{n}× {RECIPES[r]['out_name']}" for r, n in s["crafted"].items()) or "nothing"
    c.log(f"Crafted: {crafted} · fees {s['fees']:,}đ · Giấy phép KS bought {s['renewals']}× "
          f"({s['renewals'] * PERMIT_PRICE:,}đ) · toilet {s['toilet']}× · position corrections: {c.corrections}")
    if m.keeper.summary():
        c.log(m.keeper.summary())
