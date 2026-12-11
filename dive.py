"""
dive.py – Bãi lặn sò điệp on Đảo Hải Ngọc: dive for Sò điệp (and now and then a Ngọc trai) at V1–V8.

Flow (endless loop until Ctrl+C; without energy/food the bot dives at the pace of regeneration):
  0. Not on the island but in Bình Minh -> take the Tàu cao tốc (ferry.py, 25,000đ; --no-ferry: stop instead).
  1. Walk from the pier along the trục chính and the Đường Trong (HN_CURVES.inner) to the bãi lặn on the east coast.
  2. Dive at a spot that has grown back, the nearest one first (/shared/haingoc.js HN_GATHER.dive):
       🤿 Lặn bắt sò điệp: 2 energy, 7 s, +1 Sò điệp, 5 % chance of +1 Ngọc trai, grows back after 240 game minutes
       (2 real minutes). Like the browser: stand within 3.2 m of the spot, play the dive animation (45) for 7 s,
       then act ls:gather {node} (the same action as the pines / salt pans).
  3. Energy too low -> eat (--food, default Khay cá tươi, then anything else edible).
  4. Need ≥ --toilet-at (default 60) -> 🚻 Nhà vệ sinh Bãi Dừa right at the bãi lặn (needs.py). Đau bụng / Kiệt sức /
     Cảm lạnh -> take the cure if it is in the inventory.
  5. --sell-at Sò điệp in the bag (default 150 = full) -> walk to Chị Loan (Sàn giao thương biển, at the ferry square,
     5h–21h) and sell: act ls:trade {npc: 'chiloan', item, qty}. Sò điệp 2,000đ, Ngọc trai 25,000đ each.
     --keep N Sò điệp stay in the bag (e.g. as giống for the Hàu ngọc trai in a Lồng bè). --sell-at 0: never sell,
     wait with a full bag.

Where (island coordinates, world = (168 − x, −340 − z), /shared/world-map.js isleToWorld):
  bãi lặn HAINGOC.divebeach x 130 … 172, z −14 … 80, the spots V1–V8 a few metres out in the water along the east
  coast (z −10, 2, 14 … 74). On the island there is no swimming: the shallow water is walked like the beach.
  Way from the pier: HAINGOC.arrive (3, −118) -> trục chính (x 3) north to z −24 -> Đường Trong east
  (6, −24) … (40, −26.5) … (80, −25) … (96, −11) … (118, 2) … (132, 12), where it ends at the beach.
  Toilet: hn_wc_congvien (143, −7), door to the west; Chị Loan stands at (26, −95.6), north of the Sàn giao thương.
"""
import math
import random
import time

import ferry
import needs
import packing
import pathing
import pearl
import stall
from cage import fmt_left
from tt_client import ANIM_IDLE, GAME_MIN_PER_SEC

isle = ferry.isle

DIVE = {"verb": "Lặn bắt sò điệp", "energy": 2, "ms": 7000, "regrow": 240, "reach": 3.2, "anim": 45}
ITEM, ITEM_NAME = "so_diep", "Sò điệp"
PEARL, PEARL_NAME = "ngoc_trai", "Ngọc trai"
PRICES = {ITEM: 2000, PEARL: 25000}
MAT_CAP = 150
KEEP_ENERGY = 1               # never dive down to 0 (Kiệt sức)
BACKOFF_MAX = 1800
GAP = 1.8                     # stand this far from the spot, towards the island (reach 3.2)
TRADER, TRADER_NAME, TRADER_HOURS = "chiloan", "Chị Loan", (5, 21)


def _dives():
    out = {}
    for i, z in enumerate((-10, 2, 14, 26, 38, 50, 62, 74)):
        x = math.floor((160 * math.sqrt(1 - (z / 120) ** 2) + 3 + (i % 2) * 4) * 10 + 0.5) / 10   # JS Math.round
        out[f"V{i + 1}"] = (x, z)
    return out


SPOTS_LOCAL = _dives()                                     # /shared/haingoc.js DIVES
SPOTS = {k: isle(*p) for k, p in SPOTS_LOCAL.items()}


def stand_local(pid):
    x, z = SPOTS_LOCAL[pid]
    k = math.hypot(x, z) or 1.0
    return x - x / k * GAP, z - z / k * GAP


STANDS = {k: isle(*stand_local(k)) for k in SPOTS_LOCAL}
TOILET = needs.TOILETS["hn_wc_congvien"]
ISLE_TOILETS = ("hn_wc_congvien", "hn_wc_pho", "hn_wc_choca")   # bãi lặn, đường làng nghề, Chợ Cá / lồng bè
TRADER_SPOT = isle(26, -93.6)                              # in front of Chị Loan (26, −95.6, facing +z)

# Road network (island coordinates), all lines meet at the junction trục chính / đường làng nghề (3, −24):
#   pier   – trục chính from the pier north to the junction
#   east   – Đường Trong (HN_CURVES.inner) east to the bãi lặn
#   west   – đường làng nghề (villageRoad z −27 … −21) west past the Lán H1–H6, then to the lồng bè on the west coast
LINES = {
    "pier": [(3, -116), (3, -110), (3, -96), (3, -84), (3, -66), (3, -48), (3, -24)],
    "east": [(3, -24), (8, -24.2), (23, -25.3), (40, -26.5), (60, -25.8), (80, -25), (88, -18), (96, -11),
             (107, -4.5), (118, 2), (125, 7), (132, 12), (137, 10)],
    "west": [(3, -24), (-12, -24), (-30, -24), (-50, -24), (-70, -24), (-90, -24), (-104, -24), (-112, -24),
             (-125, -24), (-138, -14), (-150, -4)],
}


def _network():
    nodes, edges = [], {}
    def node(p):
        w = isle(*p)
        for i, q in enumerate(nodes):
            if math.dist(q, w) < 0.5:
                return i
        nodes.append(w)
        edges[len(nodes) - 1] = set()
        return len(nodes) - 1
    for line in LINES.values():
        ids = [node(p) for p in line]
        for a, b in zip(ids, ids[1:]):
            edges[a].add(b)
            edges[b].add(a)
    return nodes, edges


NODES, EDGES = _network()
ROAD = NODES                                # kept for older checks
LANES = (0.0, 2.2, -2.2, 3.2, -3.2)        # m across the road (trục chính 6 m, Đường Trong 8 m wide)


def road_path(i, j):
    """Shortest node path i -> j in the road network (Dijkstra; a handful of nodes)."""
    dist, prev, todo = {i: 0.0}, {}, {i}
    while todo:
        k = min(todo, key=dist.get)
        todo.discard(k)
        if k == j:
            break
        for n in EDGES[k]:
            d = dist[k] + math.dist(NODES[k], NODES[n])
            if d < dist.get(n, math.inf):
                dist[n], prev[n] = d, k
                todo.add(n)
    if j not in dist:
        return []
    path = [j]
    while path[-1] != i:
        path.append(prev[path[-1]])
    return path[::-1]

OBSTACLES = [
    *ferry.ISLE_OBSTACLES,
    *needs.BOXES,
    ferry.isle_box(94, 124, -58, -20),        # Quảng trường Lửa Trại (bonfires, benches)
    ferry.isle_box(98, 112, -66, -59),        # stage
    ferry.isle_box(25.6, 26.4, -96, -95.2),   # Chị Loan
    ferry.isle_box(78, 96, 46, 62),           # Chung cư Vịnh Ngọc
    ferry.isle_box(80, 94, 70, 80),           # Nhà trọ
    ferry.isle_box(126.2, 131.8, -54.4, -49.6),   # Em Linh's hut (kayak, mô tô nước)
    ferry.isle_box(-146.4, -145.6, 19.6, 20.4),   # Cô Tư (lồng bè)
    *[ferry.isle_box(x - 3.3, x + 3.3, z - 3.3, z + 3.3)          # Lồng bè LB1–LB10
      for x, z in [(-168 - i % 2 * 10, -20 + i // 2 * 18) for i in range(10)]],
]
LEARNED = ferry.LEARNED["haingoc"]


def on_island(c):
    return c.x is not None and stall.region_of(c.x, c.z) == "haingoc"


class Diver:
    def __init__(self, c, args):
        self.c, self.args = c, args
        self.farm = pearl.PearlFarm(self, args) if getattr(args, "pearls", False) else None
        sell_at = getattr(args, "sell_at", None)
        if sell_at is None:
            sell_at = 0 if self.farm else MAT_CAP          # pearl chain: never sell unless asked
        self.sell_at = max(0, min(MAT_CAP, int(sell_at)))
        self.trip_at = max(1, min(MAT_CAP, int(getattr(args, "trip_at", MAT_CAP) or MAT_CAP)))
        keep = getattr(args, "keep", None)
        self.keep = max(0, int(keep if keep is not None else (40 if self.farm else 0)))
        self.sell_jewels = getattr(args, "sell_jewelry", False)
        if self.sell_at and self.keep >= self.sell_at:
            raise ValueError(f"--keep {self.keep} must be below --sell-at {self.sell_at}")
        self.ferry_ok = getattr(args, "ferry", True)
        self.keeper = stall.Keeper(c, args)   # Sạp chợ on the side (--stall / TT_STALL_<n>)
        self.blocked = {}
        self.backoff = {}
        self.fails = 0
        self.walk_fails = 0
        self.wait_key = None
        self.tired_said = False
        self.full_said = False
        self.last_ping = time.monotonic()
        self.said = set()
        self.sell_pause = 0.0
        self.stats = {"dives": 0, "got": 0, "pearls": 0, "sold": 0, "earned": 0, "toilet": 0, "ferries": 0}

    # ---------- State ----------
    def mats(self, item):
        return int(((self.c.you or {}).get("mats") or {}).get(item) or 0)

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
        return DIVE["energy"] + max(KEEP_ENERGY, self.args.min_energy)

    def bag_text(self):
        return f"{self.mats(ITEM)}/{MAT_CAP} {ITEM_NAME}, {self.mats(PEARL)} {PEARL_NAME}"

    def hour(self):
        now = self.c.clock_now() or 0
        return int(now % 1440 // 60)

    # ---------- Walking ----------
    def goto(self, spot, what, tol=0.6):
        if self.dist(spot) <= tol:
            return True
        ok = pathing.walk(self.c, spot, OBSTACLES, what, tol=tol, planner=pathing.route, memory=LEARNED)
        self.walk_fails = 0 if ok else self.walk_fails + 1
        return ok

    def road_point(self, path, k, what):
        """Reach path node k, or a lane beside it (across the road) if something stands on the node itself."""
        a, b = NODES[path[max(0, k - 1)]], NODES[path[min(len(path) - 1, k + 1)]]
        dx, dz = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dz) or 1.0
        here = NODES[path[k]]
        for off in LANES:
            p = (here[0] - dz / n * off, here[1] + dx / n * off)
            if not pathing.free_spot(p, OBSTACLES + LEARNED):
                continue
            if pathing.walk(self.c, p, OBSTACLES, what, tol=1.5, planner=pathing.route, memory=LEARNED):
                return True
        return False

    def walk(self, spot, what):
        """Along the roads (pier, bãi lặn, Lán, lồng bè, Chị Loan) when it is far, else straight around the boxes."""
        c = self.c
        here = (c.x, c.z)
        direct = math.dist(here, spot)
        i = min(range(len(NODES)), key=lambda k: math.dist(NODES[k], here))
        j = min(range(len(NODES)), key=lambda k: math.dist(NODES[k], spot))
        path = road_path(i, j) if direct > 30 and i != j else []
        along = sum(math.dist(NODES[a], NODES[b]) for a, b in zip(path, path[1:]))
        if path and math.dist(here, NODES[i]) + along + math.dist(NODES[j], spot) < direct * 2.5:
            c.log(f"Walking to {what} ({direct:.0f} m, along the roads) …")
            missed = 0
            for k in range(len(path)):
                if self.road_point(path, k, what):
                    missed = 0
                    continue
                missed += 1   # a parked car, a lamp post … right on the waypoint: go on to the next one
                if missed >= 3:
                    c.log(f"The road is blocked several times in a row (now at {c.x:.1f}, {c.z:.1f}).")
                    self.walk_fails += 1
                    return False
        elif direct > 12:
            c.log(f"Walking to {what} ({direct:.0f} m) …")
        return self.goto(spot, what)

    def idle(self, seconds):
        end = time.monotonic() + seconds
        self.keeper.service()
        while self.c.alive and time.monotonic() < end:
            self.c.sleep(min(5.0, end - time.monotonic()))
            if time.monotonic() - self.last_ping > 45:
                self.c.send_pos(ANIM_IDLE)
                self.last_ping = time.monotonic()
            if needs.due(self.c, self.args):
                return

    # ---------- Getting there ----------
    def reach_island(self):
        c = self.c
        if on_island(c):
            return True
        where = stall.region_of(c.x, c.z) if c.x is not None else None
        if not self.ferry_ok or where != "binhminh":
            pos = f"{c.x:.0f}, {c.z:.0f}" if c.x is not None else "unknown"
            c.log(f"The account is not on Đảo Hải Ngọc (position {pos}, {stall.REGION_NAMES.get(where, where)}). "
                  + ("Take the ferry once in the browser (--no-ferry)." if where == "binhminh" else
                     "The bot only takes the ferry from Bình Minh; bring the account to Bình Minh or the island first."))
            return False
        c.log("Taking the ferry to Đảo Hải Ngọc …")
        if not ferry.ride(c, "haingoc", self.args.min_money):
            return False
        self.stats["ferries"] += 1
        return True

    # ---------- Toilet / sickness ----------
    def relieve(self):
        c = self.c
        needs.cure(c, self.args)
        if not needs.due(c, self.args):
            return False
        toilet = min((needs.TOILETS[t] for t in ISLE_TOILETS), key=lambda t: self.dist(t["front"]))
        if needs.use(c, toilet, self.walk):
            self.stats["toilet"] += 1
        else:
            self.walk_fails += 1
        return True

    # ---------- Diving ----------
    def has_room(self):
        if self.mats(ITEM) + 1 > MAT_CAP:
            if not self.full_said:
                self.full_said = True
                self.c.log(f"Bag full: {MAT_CAP} {ITEM_NAME} – no more diving until there is room again.")
            return False
        self.full_said = False
        return True

    def pick(self, now):
        if not self.has_room():
            return None
        ready = [p for p in SPOTS if self.ready_at(p) <= now and self.blocked.get(p, 0) <= time.monotonic()]
        return min(ready, key=lambda p: self.dist(SPOTS[p]), default=None)

    def pause(self, key):
        secs = min(BACKOFF_MAX, self.backoff.get(key, 30) * 2)
        self.backoff[key] = secs
        return secs

    def dive(self, pid):
        c, spot = self.c, SPOTS[pid]
        c.report(f"diving at {pid}")
        if not self.walk(STANDS[pid], f"dive spot {pid}") or self.dist(spot) > DIVE["reach"] - 0.2:
            self.blocked[pid] = time.monotonic() + 60
            return False
        c.ry = math.atan2(spot[0] - c.x, spot[1] - c.z)
        before, pearls = self.mats(ITEM), self.mats(PEARL)
        c.send_pos(DIVE["anim"])
        c.sleep(DIVE["ms"] / 1000 + random.uniform(0.2, 0.6))   # the browser sends ls:gather after the animation
        if not c.alive:
            return False
        r = c.act("ls:gather", node=pid, quiet=True)
        c.send_pos(ANIM_IDLE)
        if not r:
            self.fails += 1
            secs = self.pause(pid)
            self.blocked[pid] = time.monotonic() + secs
            self.say_once(("rejected", pid, c.last_error),
                          f"{DIVE['verb']} {pid} rejected: {c.last_error} – skipping it for {secs // 60} min "
                          "(doubles up to 30 min while it keeps failing).")
            return False
        self.fails = 0
        self.backoff.pop(pid, None)
        c.sleep(0.6)   # let the state update arrive
        got = self.mats(ITEM) - before
        if got <= 0:
            got = int(r.get("qty") or 1) if isinstance(r, dict) else 1
        pearl = max(0, self.mats(PEARL) - pearls)
        self.stats["dives"] += 1
        self.stats["got"] += got
        self.stats["pearls"] += pearl
        if self.ready_at(pid) <= c.clock_now():
            # no node state from the server (yet): skip it for the regrow time (game minutes -> real seconds)
            self.blocked[pid] = time.monotonic() + DIVE["regrow"] / GAME_MIN_PER_SEC
        c.report(dive=f"{self.stats['dives']} dives · +{self.stats['got']} Sò điệp · {self.stats['pearls']} Ngọc trai")
        c.log(f"🤿 {DIVE['verb']} {pid}: +{got} {ITEM_NAME}" + (f" +{pearl} {PEARL_NAME} ⚪" if pearl else "")
              + f" · energy {c.energy()} · need {needs.level(c):.0f} · bag: {self.bag_text()}")
        return True

    # ---------- Selling at Chị Loan ----------
    def sell_due(self):
        return bool(self.sell_at) and self.mats(ITEM) >= self.sell_at and time.monotonic() >= self.sell_pause

    def closed_for(self, walk_m=0.0):
        """Real seconds until Chị Loan buys again, if she is closed when we would get there (0 = open then)."""
        c = self.c
        speed = getattr(c, "run_speed", 0) or 4.0
        now = c.clock_now() or 0
        arrive = now + (walk_m * 1.6 / speed * GAME_MIN_PER_SEC + 20 if walk_m else 0)   # game min; road > straight
        h = arrive % 1440 / 60
        if TRADER_HOURS[0] <= h < TRADER_HOURS[1]:
            return 0.0
        return ((TRADER_HOURS[0] * 60 - arrive % 1440) % 1440) / GAME_MIN_PER_SEC + 5

    def sell_trip(self):
        c = self.c
        wait = self.closed_for(self.dist(TRADER_SPOT))
        if wait:
            self.say_once(("closed", int((c.clock_now() or 0) // 1440)),
                          f"{TRADER_NAME} buys only {TRADER_HOURS[0]}h–{TRADER_HOURS[1]}h (now {self.hour()}h) – "
                          f"selling in {wait / 60:.0f} min, diving on until the bag is full.")
            self.sell_pause = time.monotonic() + wait
            return
        c.report(f"selling to {TRADER_NAME}")
        if not self.walk(TRADER_SPOT, TRADER_NAME):
            self.sell_pause = time.monotonic() + 300
            return
        early = self.closed_for()
        if 0 < early <= 90:
            c.log(f"{TRADER_NAME} opens at {TRADER_HOURS[0]}h – waiting {early:.0f} s here.")
            self.idle(early)
        goods = [(ITEM, ITEM_NAME, self.mats(ITEM) - self.keep)]
        if not self.farm:
            goods.append((PEARL, PEARL_NAME, self.mats(PEARL)))        # the pearl chain needs its pearls
        if self.sell_jewels:
            goods.append((pearl.JEWEL_ITEM, pearl.JEWEL_NAME, int(((c.you or {}).get("inv") or {}).get(pearl.JEWEL_ITEM) or 0)))
        for item, name, qty in goods:
            if qty <= 0:
                continue
            money = c.money()
            if not c.act("ls:trade", npc=TRADER, item=item, qty=int(qty), quiet=True):
                wait = self.closed_for() or 300
                c.log(f"Selling {qty}× {name} to {TRADER_NAME} rejected: {c.last_error} – "
                      f"trying again in {wait / 60:.0f} min.")
                self.sell_pause = time.monotonic() + wait
                break
            c.sleep(0.6)
            earned = c.money() - money
            self.stats["sold"] += qty if item == ITEM else 0
            self.stats["earned"] += max(0, earned)
            c.log(f"💰 Sold {qty}× {name} to {TRADER_NAME}: +{max(0, earned):,}đ (money {c.money():,}đ).")
        c.report(dive=f"sold {self.stats['sold']} · +{self.stats['earned']:,}đ")

    # ---------- Waiting ----------
    def wait(self, now, tired):
        c = self.c
        c.report("tired – no food, waiting for energy" if tired else
                 "bag full – waiting" if not self.has_room() else "waiting: spots growing back")
        if tired:
            secs = 15.0   # 2 energy per game hour = 1 per 15 s
            if not self.tired_said:
                self.tired_said = True
                c.log(f"Energy too low ({c.energy()}) and nothing to eat – diving at the pace of regeneration "
                      "(1 energy per 15 s) until there is food in the inventory again.")
        elif not self.has_room():
            secs = 60.0
        else:
            wake = []
            for p in SPOTS:
                blocked = self.blocked.get(p, 0) - time.monotonic()
                wake.append((max(self.ready_at(p), now + blocked * GAME_MIN_PER_SEC), p))
            at, nxt = min(wake)
            secs = max(2.0, min((at - now) / GAME_MIN_PER_SEC + 0.5, 60.0))
            if secs > 4 and self.dist(STANDS[nxt]) > 1.5:
                self.walk(STANDS[nxt], f"dive spot {nxt}")   # stand at the spot that grows back next
                return
            key = round(at)
            if secs > 20 and key != self.wait_key:
                self.wait_key = key
                c.log(f"Waiting {secs:.0f} s – no spot has grown back yet ({nxt} is next) · bag: {self.bag_text()}")
        self.idle(secs)


def run(c, args):
    try:
        d = Diver(c, args)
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
    c.log(f"Bãi lặn sò điệp Hải Ngọc · spots V1–V8 · {DIVE['energy']} energy per dive, grows back after "
          f"{fmt_left(DIVE['regrow'])} · bag: {d.bag_text()}")
    c.log("Food: " + packing.menu_text(args) + " · toilet: "
          + (f"at need {needs.threshold(args)} ({TOILET['name']})" if needs.threshold(args) else "off (--toilet-at 0)"))
    c.log(f"Selling: at {d.sell_at} {ITEM_NAME} to {TRADER_NAME}" + (f", keeping {d.keep}" if d.keep else "")
          + (", pearls are kept for the chain" if d.farm else "") + (f", {pearl.JEWEL_NAME} too" if d.sell_jewels else "")
          if d.sell_at else "Selling: off – everything stays in the bag.")
    if d.farm:
        f = d.farm
        c.log(f"Pearl chain: Lồng bè {f.own(pearl.CAGES) or f.want_cage} (🦪 Hàu ×{f.hau_qty} per Mẻ) -> "
              f"Lán {f.own(pearl.SHEDS) or f.want_shed} (📿 Bàn kim hoàn) · first trip when the bag holds {d.trip_at} Sò điệp")
    if not d.reach_island():
        if d.keeper.enabled and c.alive:
            c.log("The bot only tends the Sạp.")
            stall.keep(c, d.keeper)
        return

    try:
        while c.alive:
            if not on_island(c):
                c.log(f"The account has left Đảo Hải Ngọc ({c.x:.0f}, {c.z:.0f}). Stopping.")
                break
            if d.walk_fails >= 5:
                c.log("5 walks in a row did not arrive. Walk the character to the bãi lặn on the east coast once in "
                      "the browser, then start the bot again. Stopping.")
                break
            if args.max_dives and d.stats["dives"] >= args.max_dives:
                c.log(f"{d.stats['dives']} dives done (--max-dives {args.max_dives}).")
                break
            if d.relieve():
                continue
            if d.farm and d.farm.due():
                d.farm.trip()
                continue
            if d.farm and d.farm.stop_diving():
                c.report("using up Sò điệp – waiting for the Lồng bè")
                spot = d.farm.wait_spot()
                if spot and d.dist(spot) > 3:
                    d.walk(spot, "Lồng bè (waiting)")
                d.idle(15)
                continue
            if d.sell_due():
                d.sell_trip()
                continue
            now = c.clock_now()
            if c.energy() >= 30:
                d.tired_said = False
            tired = False
            pid = d.pick(now)
            if pid and not packing.ensure_energy(c, args, d.energy_need()):
                pid, tired = None, True
            if pid:
                d.dive(pid)
                if d.fails >= 6:
                    if d.fails >= 18:
                        c.log("Diving was rejected 18 times in a row. Stopping.")
                        break
                    c.log("Diving keeps getting rejected – pausing 60 s.")
                    d.idle(60)
                time.sleep(random.uniform(0, args.jitter))
                continue
            d.wait(now, tired)
    except KeyboardInterrupt:
        c.log("Aborted by user.")

    c.log("=" * 50)
    st = d.stats
    c.log(f"Dived {st['dives']}× · +{st['got']} {ITEM_NAME} · +{st['pearls']} {PEARL_NAME} · sold {st['sold']} "
          f"{ITEM_NAME} (+{st['earned']:,}đ incl. pearls) · toilet {st['toilet']}× · ferry {st['ferries']}× · "
          f"bag: {d.bag_text()} · position corrections: {c.corrections}")
    if d.farm:
        c.log(d.farm.summary())
    if d.keeper.summary():
        c.log(d.keeper.summary())
