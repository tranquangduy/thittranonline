"""
pen.py – Chuồng gia súc in Ga Lâm Sơn (CNL1–CNL8, Trại gia súc Lâm Sơn, Cô Hương): raise cattle, pigs and hill chickens,
keep the pen 100 % clean, keep the Giấy Chứng nhận Kiểm dịch Thú y (TY) valid, renew the lease.

Flow (endless loop until Ctrl+C; without energy/food the bot waits and keeps renewing):
  1. Pen not rented      -> act ls:shop:rent {shop}      (the pen chosen with --pen, else the first free one, unless --no-rent;
                                                          one pen per person in both towns)
  2. Lease expiring      -> act ls:shop:renew {shop}     (80,000đ for +7 game days, only allowed in the last 2 game days)
  3. Pen not 100 % clean -> act ls:pen:clean {shop}      (2 energy each time, repeated until 🧹 Chuồng sạch 100 %)
  4. Batch ready         -> act ls:shop:collect {shop}   (always cleaned first: the products go to the inventory)
  5. Pen empty           -> act ls:shop:process {shop, kind: 'giasuc', recipe, qty}
                            the first recipe of --raise whose feed and money are there, up to 2 Lứa per batch
  6. TY missing/expiring -> walk up to Cô Hương (Hợp tác xã on the summit) while a batch runs, act town:permit {code: 'TY'}
                            (60,000đ for 14 game days, needs the pen ≥ 80 % clean, sold again only in the last 3 game days)
  Food: --food (default Khay cá tươi, then anything else edible). The feed and the products are never eaten
  unless --food names them.

Recipes (/shared/townlife.js PEN_MACHINES.giasuc, max. 2 Lứa per batch; numbers per Lứa):
  sua   Nuôi bò sữa     4 Bắp nếp luộc + 40,000đ  + 2 energy, 300 game min -> 6 Sữa tươi cao nguyên (15,000đ)
  bo    Nuôi bò thịt    6 Bắp nếp luộc + 120,000đ + 3 energy, 720 game min -> 4 Thịt bò cao nguyên (60,000đ)
  heo   Nuôi heo bản    5 Rổ rau củ    + 80,000đ  + 3 energy, 600 game min -> 4 Thịt heo bản (45,000đ)
  gado  Nuôi gà đồi     3 Bắp nếp luộc + 35,000đ  + 2 energy, 420 game min -> 3 Thịt gà ta (30,000đ)
  The Lứa of a batch run one after another (like the Lồng bè): 2 × 720 game min Bò thịt = 12 real minutes.
  Feed: Bắp nếp luộc and Rổ rau củ are only sold by Bác Ba in Bình Minh (or grown on a Ruộng thuê, farm mode).
  The bot does not take the train: the feed has to be in the inventory. Without feed it keeps the pen and the
  lease and waits until feed arrives (e.g. by a trade from another account).

Pen rules (/shared/townlife.js PEN, /shared/biz-papers.js BIZ_PERMITS.TY):
  every Lứa makes the pen 20 % dirtier; below 50 % disease costs 30 % of the yield; ≥ 90 % when collecting: +20 %;
  TY valid: +25 % (adds up with the clean bonus). Lease (PEN_TERMS_LS): RENT 80,000đ · TERM_DAYS 7 · RENEW_DAYS 2 ·
  GRACE_DAYS 1. Game time: 2 game minutes per real second -> 1 game day = 12 min.
State: you.lamson.shops[<CNLx>] = {owner, name, since, until, clean, giasuc: {recipe, qty, out, readyAt} | null}
       arrives with 'you' and as the partial update 'ls'. TY: you.permits.TY = {until}.

Where (Lâm Sơn local coordinates, world = local + (1000, 170); /shared/townlife.js LIVESTOCK_PENS): two rows of four pens
between Phố Chợ Núi and the tea hill, x 4 / 10.5 / 17 / 23.5. CNL1–CNL4 at z 19.5 (door to the south, z 15.6),
CNL5–CNL8 at z 27 (door to the north, z 31). The way up to Cô Hương (33.5, 103.6) goes over the tea hill: the railing
along the south edge of the upper pass road and the turnaround (/shared/ls-land.js LS_RAILS) is in the way, so the
bot walks around it to the east and onto the summit, then past the herb garden and the car park to the square.
"""
import math
import random
import time

import bee
import mine
import packing
import pathing
import stall
from cage import fmt_left
from tt_client import ANIM_IDLE, GAME_MIN_PER_SEC

LS_ORIGIN = bee.LS_ORIGIN
DAY = 1440
RENT = 80000            # PEN_TERMS_LS
TERM_DAYS = 7
RENEW_DAYS = 2          # the server only allows renewing once until - clock <= 2 game days
GRACE_DAYS = 1
MAX_QTY = 2             # PEN_MACHINES.giasuc.max
KIND = "giasuc"
KEEP_ENERGY = 1         # never work down to 0 (Kiệt sức)
BACKOFF_MAX = 1800

# /shared/townlife.js PEN
CLEAN_DROP, SICK_BELOW, SICK_CUT = 20, 50, 0.3
CLEAN_BONUS_AT, CLEAN_BONUS = 90, 0.2
TY_MIN_CLEAN, TY_BONUS = 80, 0.25
CLEAN_ENERGY = 2
CLEAN_TRIES = 8         # cleanings in a row before the bot gives the server a break

# /shared/biz-papers.js BIZ_PERMITS.TY, /shared/townlife.js PERMIT_RENEW_DAYS
TY = "TY"
TY_PRICE = 60000
TY_DAYS = 14
TY_RENEW_AT = 3 - 0.05

# /shared/townlife.js PEN_MACHINES.giasuc.recipes (per Lứa)
RECIPES = {
    "sua":  {"name": "Nuôi bò sữa",  "feed": "bap",    "feed_n": 4, "cost": 40000,  "energy": 2, "minutes": 300,
             "item": "sua_tuoi", "per": 6},
    "bo":   {"name": "Nuôi bò thịt", "feed": "bap",    "feed_n": 6, "cost": 120000, "energy": 3, "minutes": 720,
             "item": "thit_bo", "per": 4},
    "heo":  {"name": "Nuôi heo bản", "feed": "rau_cu", "feed_n": 5, "cost": 80000,  "energy": 3, "minutes": 600,
             "item": "thit_heo", "per": 4},
    "gado": {"name": "Nuôi gà đồi",  "feed": "bap",    "feed_n": 3, "cost": 35000,  "energy": 2, "minutes": 420,
             "item": "thit_ga", "per": 3},
}
NAMES = {
    "bap": "Bắp nếp luộc", "rau_cu": "Rổ rau củ",
    "sua_tuoi": "Sữa tươi cao nguyên", "thit_bo": "Thịt bò cao nguyên", "thit_heo": "Thịt heo bản", "thit_ga": "Thịt gà ta",
}
SHORT = {"sua_tuoi": "Sữa", "thit_bo": "Thịt bò", "thit_heo": "Thịt heo", "thit_ga": "Thịt gà"}
FEEDS = ("bap", "rau_cu")
PRODUCTS = ("sua_tuoi", "thit_bo", "thit_heo", "thit_ga")
EDIBLE_KEEP = ("bap", "rau_cu", "sua_tuoi")   # the edible ones among them (the meat is not edible raw)


def ls_to_world(x, z):
    return x + LS_ORIGIN[0], z + LS_ORIGIN[1]


def _box(x1, x2, z1, z2):
    return x1 + LS_ORIGIN[0], x2 + LS_ORIGIN[0], z1 + LS_ORIGIN[1], z2 + LS_ORIGIN[1]


def _pens():
    out = {}
    for i in range(8):
        x, z = 4 + (i % 4) * 6.5, (19.5 if i < 4 else 27)
        out[f"CNL{i + 1}"] = {"center": ls_to_world(x, z), "box": _box(x - 2.6, x + 2.6, z - 2.6, z + 2.6),
                              "front": ls_to_world(x, 15.6 if i < 4 else 31)}
    return out


PENS = _pens()   # e.g. CNL1: front (1004, 185.6) · CNL5: front (1004, 201)


def _turn_rail():
    """Railing around the south half of the turnaround at the end of the pass road (ls-land.js LS_RAILS 'turn')."""
    tx, tz, r = 27.5, 65.0, 6.5 + 0.15
    ta = math.atan2(4, -math.sqrt(6.5 ** 2 - 16))
    pts = [(tx + math.cos(a) * r, tz - math.sin(a) * r) for a in (ta - (ta + 0.35) * k / 12 for k in range(13))]
    return [_box(min(a[0], b[0]) - 0.18, max(a[0], b[0]) + 0.18, min(a[1], b[1]) - 0.18, max(a[1], b[1]) + 0.18)
            for a, b in zip(pts, pts[1:])]


OBSTACLES = [
    *[p["box"] for p in PENS.values()],                                   # the pens themselves (towns.js LS_TOWN_COLLIDERS)
    *[_box(x - 0.7, x + 0.7, z - 0.7, z + 0.7) for x in (6, 14, 22) for z in (37, 45, 53)],    # tea bushes T1–T9
    *[_box(x - 0.6, x + 0.6, z - 0.6, z + 0.6) for x in (30, 38, 46) for z in (37, 45, 53)],   # coffee bushes K1–K9
    _box(-2.6, 22.4, 60.67, 61.03),     # railing along the south edge of the upper pass road (rail 'east', z 65 − 4.15)
    *_turn_rail(),
    _box(-19, -3, 44.4, 60.4), _box(-19, -3, 69.6, 85.6),                 # shop lots LS_S3 / LS_N3 on the upper pass road
    _box(-40, -3.5, 86, 118),           # villa row on the old hill block (LS_PLATEAUS[1], walled)
    _box(-19, -3, 26.6, 33),            # flower garden with the toilet in the first bend (LS_GARDEN)
    *bee.OBSTACLES,                     # summit: herb garden & bee yard, pond, benches, Hợp tác xã, shrine, bollards
    *mine.OBSTACLES,                    # station, workshops, mine site
]
CO_HUONG = bee.CO_HUONG
NPC_STAND = bee.NPC_STAND
LEARN_FOR = 1800
LEARN_MAX = 12


def in_lamson(c):
    return c.x is not None and stall.region_of(c.x, c.z) == "lamson"


def shops(c):
    return ((c.you or {}).get("lamson") or {}).get("shops") or {}


def my_id(c):
    return (c.you or {}).get("id")


def find_my_pen(c):
    for pid in PENS:
        s = shops(c).get(pid)
        if s and s.get("owner") == my_id(c):
            return pid
    return None


def parse_raise(value):
    """--raise bo,heo -> ['bo', 'heo'] (order = priority); 'all' = every recipe."""
    out = mine.parse_list(value, RECIPES, "raise")
    if not out:
        raise ValueError("--raise needs at least one of " + ", ".join(RECIPES))
    return out


class Rancher:
    def __init__(self, c, args):
        self.c, self.args = c, args
        self.recipes = parse_raise(getattr(args, "raise_", None) or "bo")
        self.qty = max(1, min(MAX_QTY, int(getattr(args, "qty", MAX_QTY) or MAX_QTY)))
        self.renew = getattr(args, "renew", True)
        self.rent_ok = getattr(args, "rent", True)
        self.ty_on = getattr(args, "ty", True)
        self.renew_at = min(max(getattr(args, "renew_days", 1.9), 0.05), RENEW_DAYS)
        # The 'any' food fallback must not eat the feed or what the pen produces (unless --food names them).
        args.keep_goods = set(getattr(args, "keep_goods", None) or ()) | set(EDIBLE_KEEP)
        self.keeper = stall.Keeper(c, args)   # Sạp chợ on the side (--stall / TT_STALL_<n>)
        self.pid = None
        self.learned = []
        self.learned_at = time.monotonic()
        self.walk_fails = 0
        self.last_ping = time.monotonic()
        self.next_try = {}     # key -> time.monotonic() before which this step is not tried again
        self.backoff = {}
        self.said = set()
        self.wait_key = None
        self.cleans_in_row = 0
        self.stats = {"batches": 0, "lua": 0, "collected": {}, "spent": 0, "renewals": 0, "cleanings": 0, "ty": 0}

    # ---------- State ----------
    def shop(self):
        return shops(self.c).get(self.pid)

    def clean(self, s=None):
        s = s if s is not None else self.shop() or {}
        v = s.get("clean")
        return 100 if v is None else int(v)

    def ty(self):
        return ((self.c.you or {}).get("permits") or {}).get(TY)

    def ty_left(self, now):
        p = self.ty()
        if not p:
            return None
        return float("inf") if not p.get("until") else p["until"] - now

    def dist(self, p):
        return math.hypot(p[0] - self.c.x, p[1] - self.c.z)

    def say_once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.c.log(msg)

    def blocked(self, key):
        return time.monotonic() < self.next_try.get(key, 0)

    def pause(self, key, first=30):
        secs = min(BACKOFF_MAX, self.backoff.get(key, first // 2 or 1) * 2)
        self.backoff[key] = secs
        self.next_try[key] = time.monotonic() + secs
        return secs

    def ok(self, key):
        self.backoff.pop(key, None)
        self.next_try.pop(key, None)

    def spare(self):
        return self.c.money() - self.args.min_money

    def reserve(self):
        """Money a new batch must leave untouched: the next lease renewal and the next Giấy Kiểm dịch Thú y."""
        return (RENT if self.renew else 0) + (TY_PRICE if self.ty_on else 0)

    def energy_need(self, cost):
        return cost + max(KEEP_ENERGY, self.args.min_energy)

    def bag_text(self):
        have = [f"{self.c.inv(i)} {NAMES[i]}" for i in FEEDS + PRODUCTS if self.c.inv(i)]
        return ", ".join(have) or "no feed, no products"

    def report_done(self):
        got = " · ".join(f"{n} {SHORT[i]}" for i, n in self.stats["collected"].items())
        self.c.report(pen=f"{self.stats['batches']} batches" + (f" · {got}" if got else ""))

    # ---------- Walking ----------
    def goto(self, spot, what, tol=0.6):
        c = self.c
        if self.dist(spot) <= tol:
            return True
        self.forget()
        if self.dist(spot) > 8:
            c.log(f"Walking to {what} …")
        ok = pathing.walk(c, spot, OBSTACLES, what, tol=tol, planner=pathing.grid_route, memory=self.learned)
        self.walk_fails = 0 if ok else self.walk_fails + 1
        return ok

    def goto_pen(self):
        return self.goto(PENS[self.pid]["front"], f"Chuồng {self.pid}")

    def goto_co_huong(self):
        c = self.c
        if self.dist(CO_HUONG) <= NPC_STAND + 1.3 and pathing.free_spot((c.x, c.z), OBSTACLES, body=0.2):
            return True
        self.forget()
        goal, _ = pathing.plan((c.x, c.z), bee.spots_around(CO_HUONG, NPC_STAND), OBSTACLES + self.learned)
        if goal is None:
            self.walk_fails += 1
            c.log(f"No way found to Cô Hương from ({c.x:.1f}, {c.z:.1f}).")
            return False
        return self.goto(goal, "Cô Hương (Hợp tác xã)", tol=0.4)

    def forget(self):
        if self.learned and time.monotonic() - self.learned_at > LEARN_FOR:
            self.learned.clear()   # props move: forget the learned blocks now and then
        if not self.learned:
            self.learned_at = time.monotonic()
        del self.learned[:-LEARN_MAX]

    def idle(self, seconds):
        """Wait in small chunks so updates and Ctrl+C get through; tend the Sạp; report the position now and then."""
        end = time.monotonic() + seconds
        self.keeper.service()
        while self.c.alive and time.monotonic() < end:
            self.c.sleep(min(5.0, end - time.monotonic()))
            if time.monotonic() - self.last_ping > 45:
                self.c.send_pos(ANIM_IDLE)
                self.last_ping = time.monotonic()

    # ---------- 1./2. Lease ----------
    def pick_pen(self):
        """--pen CNLx, else the own pen, else the first free one (when renting is allowed)."""
        want = (getattr(self.args, "pen", "") or "").strip().upper()
        own = find_my_pen(self.c)
        if want in ("", "AUTO"):
            if own:
                return own
            if not self.rent_ok:
                return None
            free = [p for p in PENS if not shops(self.c).get(p)]
            return min(free, key=lambda p: self.dist(PENS[p]["front"]), default=None)
        if want not in PENS:
            raise ValueError(f"unknown pen {want} (valid: CNL1–CNL8)")
        if own and own != want:
            self.c.log(f"This account already rents {own} (one pen per person) – using {own} instead of {want}.")
            return own
        return want

    def lease_step(self, s, now):
        """Rent / renew. Returns 'stop', True (did something) or False."""
        c = self.c
        if not s or s.get("owner") != my_id(c):
            if s:
                c.log(f"{self.pid} is rented to {s.get('name')} ({fmt_left(s.get('until', 0) - now)} left). Stopping.")
                return "stop"
            if not self.rent_ok:
                c.log(f"{self.pid} is not (or no longer) rented. Stopping. (without --no-rent the bot rents it again)")
                return "stop"
            if self.spare() < RENT:
                c.log(f"Not enough money to rent {self.pid} ({c.money():,}đ, needs {RENT:,}đ). Stopping.")
                return "stop"
            if self.blocked("rent") or not self.goto_pen():
                return False
            if c.act("ls:shop:rent", shop=self.pid, quiet=True):
                self.ok("rent")
                self.stats["spent"] += RENT
                c.log(f"Rented Chuồng {self.pid} for {RENT:,}đ ({TERM_DAYS} game days).")
                c.sleep(1.0)
                return True
            secs = self.pause("rent", 60)
            c.log(f"Renting {self.pid} rejected: {c.last_error} – trying again in {secs // 60:.0f} min.")
            if secs >= 480:
                return "stop"
            return False
        left = (s.get("until") or 0) - now
        if self.renew and left <= self.renew_at * DAY and not self.blocked("renew"):
            if self.spare() < RENT:
                self.say_once(("renew-money", s.get("until")),
                              f"Lease expires in {fmt_left(left)}, but not enough money to renew ({c.money():,}đ).")
                self.next_try["renew"] = time.monotonic() + 60
                return False
            if not self.goto_pen():
                return False
            if c.act("ls:shop:renew", shop=self.pid, quiet=True):
                self.ok("renew")
                self.stats["renewals"] += 1
                self.stats["spent"] += RENT
                c.sleep(1.0)
                s = self.shop() or s
                c.log(f"Lease renewed ({RENT:,}đ) – now {fmt_left((s.get('until') or 0) - c.clock_now())} left.")
                return True
            secs = self.pause("renew", 20)
            c.log(f"Renewal rejected: {c.last_error} – retrying in {secs:.0f} s.")
        return False

    # ---------- 3. Cleaning ----------
    def clean_step(self, s):
        """Keep 🧹 Chuồng sạch at 100 %. True if the bot cleaned (or walked to clean)."""
        c = self.c
        clean = self.clean(s)
        if clean >= 100 or self.blocked("clean"):
            self.cleans_in_row = 0 if clean >= 100 else self.cleans_in_row
            return False
        if not packing.ensure_energy(c, self.args, self.energy_need(CLEAN_ENERGY)):
            self.say_once(("clean-energy", clean),
                          f"Chuồng sạch {clean}%: energy too low to clean ({c.energy()}, needs {CLEAN_ENERGY}) "
                          "and nothing to eat – waiting for regeneration.")
            self.next_try["clean"] = time.monotonic() + 30
            return False
        if not self.goto_pen():
            return False
        c.report(f"cleaning {self.pid} ({clean}%)")
        if not c.act("ls:pen:clean", shop=self.pid, quiet=True):
            secs = self.pause("clean", 30)
            c.log(f"🧹 Cleaning rejected: {c.last_error} – trying again in {secs:.0f} s.")
            return False
        self.ok("clean")
        c.sleep(0.6)
        after = self.clean()
        self.stats["cleanings"] += 1
        self.cleans_in_row += 1
        c.log(f"🧹 Chuồng {self.pid} cleaned: {clean}% -> {after}% (energy {c.energy()}).")
        if after <= clean:
            # no visible effect (the update may still be on its way): do not hammer the server
            self.next_try["clean"] = time.monotonic() + 10
        if self.cleans_in_row >= CLEAN_TRIES:
            self.cleans_in_row = 0
            self.next_try["clean"] = time.monotonic() + 60
        return True

    # ---------- 4. Collecting ----------
    def collect_step(self, s, now):
        c = self.c
        job = s.get(KIND)
        if not job or (job.get("readyAt") or 0) > now or self.blocked("collect"):
            return False
        if self.clean(s) < 100 and "clean" not in self.backoff:
            # Clean first (clean_step runs before this): the clean bonus (≥ 90 %) and the disease cut (< 50 %) count
            # when collecting. Only when the server keeps rejecting the cleaning, collect anyway.
            return False
        if not self.goto_pen():
            return False
        rec = RECIPES.get(job.get("recipe")) or {}
        item = rec.get("item")
        before = c.inv(item) if item else 0
        clean, ty = self.clean(), self.ty_left(now)
        c.report(f"collecting {self.pid}")
        if not c.act("ls:shop:collect", shop=self.pid, quiet=True):
            secs = self.pause("collect", 20)
            c.log(f"Collecting rejected: {c.last_error} – trying again in {secs:.0f} s.")
            return False
        self.ok("collect")
        c.sleep(0.8)
        got = (c.inv(item) - before) if item else 0
        got = got if got > 0 else int(job.get("out") or 0)
        if item:
            self.stats["collected"][item] = self.stats["collected"].get(item, 0) + got
        bonus = [f"sạch {clean}%"] + (["TY"] if ty and ty > 0 else [])
        c.log(f"📦 Collected {self.pid}: +{got} {NAMES.get(item, item)} ({job.get('qty')} Lứa, "
              f"{', '.join(bonus)}) · bag: {self.bag_text()}")
        self.report_done()
        return True

    # ---------- 5. New batch ----------
    def plan_batch(self):
        """First recipe of --raise with feed and money for at least 1 Lứa -> (recipe id, qty) or (None, reason)."""
        c, reasons = self.c, []
        for rid in self.recipes:
            r = RECIPES[rid]
            by_feed = c.inv(r["feed"]) // r["feed_n"]
            by_money = max(0, self.spare() - self.reserve()) // r["cost"]
            qty = int(min(self.qty, by_feed, by_money))
            if qty >= 1:
                return rid, qty
            if by_feed < 1:
                reasons.append(f"{r['name']} needs {r['feed_n']} {NAMES[r['feed']]} (have {c.inv(r['feed'])})")
            else:
                back = self.args.min_money + self.reserve()
                reasons.append(f"{r['name']} needs {r['cost']:,}đ (have {c.money():,}đ"
                               + (f", {back:,}đ kept back for the lease / TY / --min-money" if back else "") + ")")
        return None, "; ".join(reasons)

    def start_step(self, s, now):
        """Start a batch in the empty pen. True if started (or something was done on the way)."""
        c = self.c
        if s.get(KIND) or self.blocked("start"):
            return False
        if self.args.batches and self.stats["batches"] >= self.args.batches:
            return False
        if (s.get("until") or 0) <= now:
            self.say_once(("expired", s.get("until")), f"Lease expired – grace period: "
                          f"{fmt_left((s.get('until') or 0) + GRACE_DAYS * DAY - now)} left (no new batch).")
            return False
        rid, qty = self.plan_batch()
        if rid is None:
            c.report("waiting for feed / money")
            hint = (" Bắp nếp luộc and Rổ rau củ are sold by Bác Ba in Bình Minh – bring them into the inventory "
                    "(or trade them over from another account).") if " needs " in qty and "đ (have" not in qty else ""
            self.say_once(("nofeed", qty), f"No new batch: {qty}.{hint} The bot keeps the pen clean and the lease "
                          "renewed meanwhile.")
            self.next_try["start"] = time.monotonic() + 30
            return False
        r = RECIPES[rid]
        if not packing.ensure_energy(c, self.args, self.energy_need(r["energy"] * qty)):
            qty = min(qty, max(0, (c.energy() - self.energy_need(0)) // r["energy"]))
            if qty < 1:
                c.report("tired – no food, waiting for energy")
                self.say_once(("start-energy", int(now // DAY)),
                              f"Energy too low ({c.energy()}) for {r['name']} and nothing to eat – waiting for "
                              "regeneration (the lease keeps being renewed).")
                self.next_try["start"] = time.monotonic() + 60
                return False
        if not self.goto_pen():
            return False
        c.report(f"starting {r['name']} in {self.pid}")
        if not c.act("ls:shop:process", shop=self.pid, kind=KIND, recipe=rid, qty=int(qty), quiet=True):
            secs = self.pause("start", 30)
            c.log(f"{r['name']} ×{qty} rejected: {c.last_error} – trying again in {secs:.0f} s.")
            return False
        self.ok("start")
        self.stats["batches"] += 1
        self.stats["lua"] += qty
        self.stats["spent"] += r["cost"] * qty
        self.said = {k for k in self.said if not (isinstance(k, tuple) and k[0] == "nofeed")}
        c.sleep(0.8)
        job = (self.shop() or {}).get(KIND) or {}
        ready = job.get("readyAt")
        eta = f" · ready in {fmt_left(ready - c.clock_now())}" if ready else ""
        c.log(f"🐄 Batch #{self.stats['batches']}: {r['name']} ×{qty} Lứa ({r['feed_n'] * qty} {NAMES[r['feed']]}, "
              f"{r['cost'] * qty:,}đ){eta} · energy {c.energy()} · Chuồng sạch {self.clean()}%")
        self.report_done()
        return True

    # ---------- 6. Giấy Kiểm dịch Thú y ----------
    def ty_due(self, s, now):
        if not self.ty_on or self.blocked("ty"):
            return False
        left = self.ty_left(now)
        if left is not None and left > TY_RENEW_AT * DAY:
            return False
        if self.clean(s) < TY_MIN_CLEAN:
            return False
        job = s.get(KIND)
        if not job and self.plan_batch()[0] is None:
            return False   # nothing to raise: the TY would only expire unused
        if job and (job.get("readyAt") or 0) - now < 180:
            return False   # the batch is ready in under 1.5 real minutes: collect first, then walk
        return True

    def ty_step(self, s, now):
        c = self.c
        if not self.ty_due(s, now):
            return False
        if self.spare() < TY_PRICE:
            self.say_once(("ty-money", int(now // DAY)), f"Giấy Kiểm dịch Thú y: not enough money ({c.money():,}đ, "
                          f"needs {TY_PRICE:,}đ) – raising without the +25 % for now.")
            self.next_try["ty"] = time.monotonic() + 120
            return False
        had = self.ty()
        c.report("walking to Cô Hương (Giấy Kiểm dịch Thú y)")
        if not self.goto_co_huong():
            secs = self.pause("ty", 120)
            c.log(f"Could not reach Cô Hương – trying the Giấy Kiểm dịch Thú y again in {secs // 60:.0f} min. "
                  "(Alternatively switch on the automatic renewal of the TY in the game's Dịch vụ công.)")
            self.goto_pen()
            return True
        c.ry = math.atan2(CO_HUONG[0] - c.x, CO_HUONG[1] - c.z)
        if not c.act("town:permit", code=TY, quiet=True):
            secs = self.pause("ty", 120)
            c.log(f"Giấy Kiểm dịch Thú y rejected: {c.last_error} – trying again in {secs // 60:.0f} min.")
            self.goto_pen()
            return True
        self.ok("ty")
        self.stats["ty"] += 1
        self.stats["spent"] += TY_PRICE
        c.sleep(0.8)
        left = self.ty_left(c.clock_now())
        c.log(f"🩺 Giấy Kiểm dịch Thú y {'renewed' if had else 'bought'} ({TY_PRICE:,}đ) – valid for "
              f"{fmt_left(left) if left not in (None, float('inf')) else 'ever'}.")
        self.goto_pen()
        return True

    # ---------- Waiting ----------
    def wait(self, s, now):
        c = self.c
        job = s.get(KIND)
        until = s.get("until") or 0
        wake = [now + 60 * GAME_MIN_PER_SEC]
        if job:
            wake.append(job.get("readyAt") or now)
        if self.renew and until - self.renew_at * DAY > now:
            wake.append(until - self.renew_at * DAY)
        left = self.ty_left(now)
        if self.ty_on and left not in (None, float("inf")) and left > TY_RENEW_AT * DAY:
            wake.append(now + left - TY_RENEW_AT * DAY)
        secs = max(1.0, min((min(wake) - now) / GAME_MIN_PER_SEC + 1.0, 60.0))
        if job:
            c.report(f"{self.pid}: {RECIPES.get(job.get('recipe'), {}).get('name', job.get('recipe'))} ready in "
                     f"{fmt_left((job.get('readyAt') or now) - now)} · sạch {self.clean(s)}%")
            key = (job.get("readyAt"), until)
            if key != self.wait_key and (job.get("readyAt") or now) - now > 60:
                self.wait_key = key
                c.log(f"Waiting – batch ready in {fmt_left((job.get('readyAt') or now) - now)}, lease "
                      f"{fmt_left(until - now)} left, Chuồng sạch {self.clean(s)}%"
                      + (f", TY {fmt_left(left)} left" if left not in (None, float('inf')) else
                         ", no TY" if self.ty_on else ""))
        if self.dist(PENS[self.pid]["front"]) > 1.5 and not self.keeper.enabled:
            self.goto_pen()
        self.idle(secs)


def run(c, args):
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    if c.clock_now() is None:
        c.log("No game time received from the server – aborting.")
        return
    try:
        r = Rancher(c, args)
        r.pid = r.pick_pen()
    except ValueError as e:
        c.log(f"Chuồng gia súc: {e}")
        return
    keeper = r.keeper
    where = f"{c.x:.0f}, {c.z:.0f}" if c.x is not None else "unknown"
    if not in_lamson(c):
        c.log(f"The account is not in Ga Lâm Sơn (position {where}). Take the train once in the browser and walk to "
              "the Trại gia súc (between Phố Chợ Núi and the tea hill) – the bot does not take the train.")
        if keeper.enabled and c.alive:
            c.log("The bot only tends the Sạp.")
            stall.keep(c, keeper)
        return
    if not r.pid:
        c.log("This account has no Chuồng gia súc and --no-rent is set (or all eight are taken). Stopping.")
        return

    ty = r.ty_left(c.clock_now())
    c.log(f"Chuồng gia súc {r.pid} · raise {', '.join(RECIPES[x]['name'] for x in r.recipes)} · {r.qty} Lứa per batch · "
          f"renew {r.renew_at:g} game days before expiry" + ("" if r.renew else " (off)")
          + " · Giấy Kiểm dịch Thú y " + ("off" if not r.ty_on else "missing" if ty is None
                                           else "valid" if ty == float("inf") else f"{fmt_left(ty)} left"))
    c.log(f"Food: {packing.menu_text(args)} · bag: {r.bag_text()}")

    try:
        while c.alive:
            if not in_lamson(c):
                c.log(f"The account has left Ga Lâm Sơn ({c.x:.0f}, {c.z:.0f}). Stopping.")
                break
            if r.walk_fails >= 5:
                c.log("5 walks in a row did not arrive. Walk the character to the pens once in the browser, "
                      "then start the bot again. Stopping.")
                break
            now = c.clock_now()
            s = r.shop()
            done = r.lease_step(s, now)
            if done == "stop":
                break
            if done:
                continue
            s = r.shop() or {}
            if r.clean_step(s) or r.collect_step(s, now) or r.start_step(s, now) or r.ty_step(s, now):
                time.sleep(random.uniform(0, args.jitter))
                continue
            if args.batches and r.stats["batches"] >= args.batches and not s.get(KIND):
                c.log(f"{args.batches} batches done.")
                break
            if (s.get("until") or 0) + GRACE_DAYS * DAY <= now and not s.get(KIND):
                if not r.renew and not r.rent_ok:
                    c.log(f"Lease expired ({r.pid}). Stopping.")
                    break
            r.wait(s, now)
    except KeyboardInterrupt:
        c.log("Aborted by user. A running batch keeps going in the game.")

    st = r.stats
    got = ", ".join(f"{n} {NAMES[i]}" for i, n in st["collected"].items()) or "nothing"
    c.log("=" * 50)
    c.log(f"Batches {st['batches']} ({st['lua']} Lứa) · collected: {got} · cleaned {st['cleanings']}× · "
          f"lease renewed {st['renewals']}× · TY {st['ty']}× · spent {st['spent']:,}đ · "
          f"position corrections: {c.corrections}")
    if keeper.summary():
        c.log(keeper.summary())
