"""
stall.py – Sạp chợ (market stall): stock goods from the inventory, set prices, open, empty the till,
renew the lease automatically. As its own mode (python bot.py stall) or on the side in cage/boat/pier
(option --stall or TT_STALL_<n> in the .env).

Protocol (from /js/panels.js openStall…, /shared/stalls.js):
  stall:view    {stall}               -> {stall: {id, kind, name, own, empty, open, stock: {item: {qty, price}},
                                                    till, lease: {status, left, canRenew}, until, zone}}
  stall:renew   {stall}               remotely, when ≤ 2 game days are left (or during the grace period)
  stall:open    {stall, open: true}   remotely
  stall:price   {stall, item, price}  remotely
  stall:stock   {stall, item, qty}    only at the Sạp: qty > 0 stocks from the inventory (< 0 = back into the bag)
  stall:collect {stall}               only at the Sạp: empty the till
  stall:rent    {stall, kind}         only at the Sạp, 1 Sạp per person
  stall:release {stall}               only at the Sạp: give it back (goods back into the bag, till into the wallet,
                                      no refund for the rest of the lease) – not used by the bot
Values (STALL): rent 70,000đ (Hải Ngọc 60,000đ, Lâm Sơn 55,000đ) for 7 game days, renewable from 2 days before expiry,
  grace period 1 day, CAPACITY 40 items in total, SLOTS 3 kinds of goods at once, sales 5:00–22:00
  (customers buy while you are offline too). If the owner stands ≤ 5 m away, 1.5× as many customers come.
  Two Sạp in the same zone selling the same item share the customers.
Newbie Sạp (/shared/newbie.js NEWBIE): C3, P3, V3, M2 can only be rented up to level 8, at half rent (35,000đ).
  From level 9 the account "graduates": the current lease runs out but can't be renewed.
Customers (/shared/stalls.js stallDemand, /shared/world.js priceAttract): per game hour ∝ the zone's demand factor
  for the kind of Sạp at that hour × the price factor (1 at market value ITEMS.base, 2 at half price,
  0.33 at 1.5×, 0.11 at 2×). --stall-auto-price learns the rest from the sales and sets the prices (PriceTuner).
"""
import math
import time

from tt_client import ANIM_IDLE, ANIM_WALK

CAPACITY = 40
SLOTS = 3
RENEW_DAYS = 2
RENEW_AT = 1.9        # renew this many game days before expiry (server allows at most 2)
DAY = 1440
PRESENCE_DIST = 5.0
WALK_SPEED = 4.0
CHECK_EVERY = 60.0    # seconds between two stall:view calls (renew, open, prices)
TILL_TRIP = 100_000   # from this much money in the till, an extra trip to the Sạp is worth it (boat/pier)
NEWBIE_STALLS = {"C3", "P3", "V3", "M2"}   # one per Bình Minh market zone, level <= 8 only
NEWBIE_MAX_LEVEL = 8
NEWBIE_RENT = 35000   # round(STALL.RENT 70,000 * NEWBIE.RENT_RATE 0.5)

KINDS = {
    "an_uong": ("ca_phe", "banh_mi", "nuoc_ngot", "tra_sua", "com_tam"),
    "tap_hoa": ("trai_cay", "rau_cu", "bap", "ca_chua", "bi_do", "dua_hau", "nuoc_ngot"),
    "hai_san": ("ca_tuoi", "muc_tuoi", "hai_san_cao_cap", "ca_chua", "rau_cu"),
    "hoa_cay": ("hoa_tuoi", "hoa_sen", "chau_cay", "thao_moc"),
}
ITEM_NAMES = {"ca_tuoi": "Khay cá tươi", "muc_tuoi": "Mực ống tươi", "hai_san_cao_cap": "Hải sản đại dương"}
DEFAULT_PRICES = "ca_tuoi=28000,muc_tuoi=40000,hai_san_cao_cap=110000"

# ---------- Automatic prices (--stall-auto-price) ----------
# Market value (/shared/world.js ITEMS[id].base): the Sạp panel's price label and the customers' price
# sensitivity (priceAttract) are measured against it.
BASE_PRICES = {
    "ca_phe": 12000, "banh_mi": 15000, "nuoc_ngot": 10000, "tra_sua": 25000, "com_tam": 30000,
    "trai_cay": 40000, "rau_cu": 18000, "bap": 10000, "ca_chua": 16000, "bi_do": 28000, "dua_hau": 35000,
    "ca_tuoi": 22000, "muc_tuoi": 36000, "hai_san_cao_cap": 95000,
    "hoa_tuoi": 50000, "hoa_sen": 30000, "chau_cay": 90000, "thao_moc": 14000,
}
OPEN_HOURS = (5, 22)       # STALL.HOURS: customers buy from 5:00 to 22:00
PRICE_STEP = 500           # price step of the Sạp panel (minimum 1,000đ)
MIN_PRICE_FACTOR = 1.0     # auto prices never go below the market value (hard floor, not configurable lower)
DEFAULT_PRICE_RANGE = "1.5-2.0"   # auto prices stay between 1× and 2× the market value
DEFAULT_COVER = 17.0       # sell the current supply within this many market hours (17 = one market day)
MAX_MOVE = 0.15            # change a price by at most 15 % per adjustment
DEADBAND = 0.05            # ... and only if it moves by at least 5 %
MIN_GAP = 120              # at most one adjustment per item every 2 game hours (= 1 real minute)
LEARN_WINDOW = 2 * DAY     # learn the number of customers from the last 2 game days
MIN_LEARN_HOURS = 2.0      # first adjustment after this many observed market hours
CONCERT_START, CONCERT_EVERY, CONCERT_LENGTH = 19 * 60, 10 * DAY, 1200   # /shared/world.js CONCERT (town schedule)

# ---------- Sạp locations (world coordinates) ----------
REGIONS = {  # /shared/world-map.js REGIONS
    "haingoc": (168 - 175, 168 + 175, -340 - 132, -340 + 165),
    "lamson": (1000 - 170, 1000 + 170, 170 - 120, 170 + 120),
}
REGION_NAMES = {"binhminh": "Bình Minh", "haingoc": "Đảo Hải Ngọc", "lamson": "Lâm Sơn"}


def region_of(x, z):
    for rid, (x1, x2, z1, z2) in REGIONS.items():
        if x1 <= x <= x2 and z1 <= z <= z2:
            return rid
    return "binhminh"


def _stalls():
    reach = 0.9 + 1.1  # STALL.D / 2 + 1.1: standing spot in front of the counter
    out = {}

    def add(sid, zone, x, z, ry, region, rent):
        s, c = round(math.sin(ry)), round(math.cos(ry))
        newbie = sid in NEWBIE_STALLS
        out[sid] = {"zone": zone, "x": x, "z": z, "front": (x + s * reach, z + c * reach), "region": region,
                    "rent": NEWBIE_RENT if newbie else rent, "newbie": newbie}

    # C1-C3: moved 3 m back to the new Đường Cảng sidewalk edge (server "đợt 4b", z -55.6 -> -58.6)
    for sid, zone, x, z, ry in (("C1", "cang", 18, -58.6, 0), ("C2", "cang", 23.5, -58.6, 0), ("C3", "cang", 13.0, -58.6, 0),
                                ("P1", "pho", 9.6, 26.5, -math.pi / 2), ("P2", "pho", 9.6, 32, -math.pi / 2),
                                ("P3", "pho", 10.6, 37.5, -math.pi / 2),
                                ("V1", "san", 74.6, 54, -math.pi / 2), ("V2", "san", 74.6, 84.5, -math.pi / 2),
                                ("V3", "san", 74.6, 59, -math.pi / 2),
                                ("M1", "cho", 55, -17.5, 0), ("M2", "cho", 69, -17.5, 0)):
        add(sid, zone, x, z, ry, "binhminh", 70000)
    # Đảo Hải Ngọc: isleToWorld(x, z) = (168 − x, −340 − z), counter rotated by 180°
    for sid, zone, x, z, face in (("HN_C1", "hn_ca", -98, -31, 1), ("HN_C2", "hn_ca", -104, -31, 1), ("HN_C3", "hn_ca", -110, -31, 1),
                                  ("HN_C4", "hn_ben", 9, -92, -1), ("HN_C5", "hn_ben", 15, -92, -1), ("HN_C6", "hn_ben", 21, -92, -1)):
        local = 0 if face > 0 else math.pi
        add(sid, zone, 168 - x, -340 - z, local + math.pi, "haingoc", 60000)
    # Lâm Sơn: lsToWorld(x, z) = (x + 1000, z + 170)
    for sid, zone, x, z, face in (("LS_C1", "ls_dem", 2.6, -66, "x-"), ("LS_C2", "ls_dem", 2.6, -58, "x-"), ("LS_C3", "ls_dem", 2.6, -50, "x-"),
                                  ("LS_C4", "ls_xuong", 42, -12.5, 1), ("LS_C5", "ls_xuong", 48, -12.5, 1), ("LS_C6", "ls_xuong", 54, -12.5, 1)):
        add(sid, zone, x + 1000, z + 170, -math.pi / 2 if face == "x-" else 0, "lamson", 55000)
    return out


STALLS = _stalls()   # e.g. C1: front (18, -56.6) · HN_C1: front (266, -311)


def parse_prices(text):
    """'ca_tuoi=28000,muc_tuoi=40k' -> [('ca_tuoi', 28000), ('muc_tuoi', 40000)] (order = priority)."""
    out = []
    for part in str(text or "").split(","):
        part = part.strip()
        if not part:
            continue
        item, sep, price = part.replace(":", "=").partition("=")
        item, price = item.strip(), price.strip().lower().replace(".", "").replace("đ", "")
        mult = 1000 if price.endswith("k") else 1
        price = price[:-1] if price.endswith("k") else price
        if not sep or not item or not price.isdigit():
            raise ValueError(f"Cannot parse price '{part}' (example: ca_tuoi=28000,muc_tuoi=40k)")
        out.append((item, int(price) * mult))
    return out


def item_name(item):
    return ITEM_NAMES.get(item, item)


def parse_range(text):
    """'1.0-2.0' -> (1.0, 2.0): auto prices as multiples of the market value (min >= MIN_PRICE_FACTOR)."""
    lo, sep, hi = str(text or "").replace(" ", "").replace(",", ".").replace(":", "-").partition("-")
    try:
        lo, hi = float(lo), float(hi)
    except ValueError:
        raise ValueError(f"Cannot parse price range '{text}' (example: 1.0-2.0 = 1× to 2× the market value)")
    if not sep or not MIN_PRICE_FACTOR <= lo <= hi <= 5:
        raise ValueError(f"Price range '{text}': need {MIN_PRICE_FACTOR:g} <= min <= max <= 5 "
                         f"(never below the market value; example: 1.0-2.0)")
    return lo, hi


# ---------- Customer model (from the game's shared code) ----------
def price_attract(price, base):
    """/shared/world.js priceAttract: customer factor of a price (1 at market value, up to 2 when cheap)."""
    r = price / base
    if r <= 1:
        return 1 + min(1.0, (1 - r) * 2)
    return math.exp(-(r - 1) * 2.2)


def attract_ratio(a):
    """Inverse of price_attract: the price / market value ratio that gives customer factor a."""
    if a >= 2:
        return 0.5
    if a > 1:
        return 1 - (a - 1) / 2
    return 1 - math.log(max(a, 1e-9)) / 2.2


def _concert_crowd(clock):
    """/shared/world.js concertInfo (town schedule only): 1 during the show, 0.75 in the hour before, else 0."""
    since = clock - CONCERT_START
    into = since % CONCERT_EVERY
    if since >= 0 and into < CONCERT_LENGTH:
        return 1.0
    return 0.75 if CONCERT_EVERY - into <= 60 else 0.0


def stall_demand(zone, kind, clock):
    """/shared/stalls.js stallDemand: customer factor by market zone, kind of Sạp and game hour."""
    hour = int(clock % DAY // 60)
    food = kind == "an_uong"
    if zone == "hn_ca":
        if kind == "hai_san":
            return 2 if hour < 9 else 1.7 if 15 <= hour < 18 else 0.9
        return 1.1 if kind == "tap_hoa" else (1.4 if hour < 9 else 0.8) if food else 0.5
    if zone == "hn_ben":
        if food:
            return 1.6 if 11 <= hour < 14 else 1.4 if 16 <= hour < 19 else 0.9
        return 1.1 if kind == "hoa_cay" else 0.8
    if zone == "ls_dem":
        if food:
            return 2.2 if 18 <= hour < 22 else 1.2
        return 0.9 if kind == "tap_hoa" else 0.6
    if zone == "ls_xuong":
        if food:
            return 2 if hour < 9 else 1.6 if 11 <= hour < 13 else 0.6
        return 1 if kind == "tap_hoa" else 0.5
    if kind == "hoa_cay":
        if zone == "cang":
            return 0.5
        if zone == "pho":
            return 1.8 if 16 <= hour < 19 else 1.6 if 7 <= hour < 11 else 1
        if zone == "cho":
            return 1.3 if 5 <= hour < 10 else 0.7
        return 0.3 + _concert_crowd(clock) * 3
    if zone == "cang":
        if kind == "hai_san":
            return 2.1 if hour < 10 else 1.8 if 15 <= hour < 19 else 1.1
        if food:
            return 2.2 if hour < 9 else 1.6 if 11 <= hour < 13 else 0.7
        return 0.7
    if zone == "pho":
        if food:
            return 1.4 if 11 <= hour < 13 else 1
        return 1.8 if 16 <= hour < 19 else 1.3 if hour < 9 else 1.1
    if zone == "cho":
        rush = 2 if 5 <= hour < 9 else 1.4 if 16 <= hour < 18 else 1.1 if 9 <= hour < 12 else 0.6
        return rush * 1.15 if kind in ("tap_hoa", "hai_san") else rush if food else rush * 0.8
    crowd = _concert_crowd(clock)   # "san": stadium gate
    return 0.45 + crowd * 2.8 if food else 0.35 + crowd * 0.6


def _market_slices(t0, t1):
    """Split [t0, t1) (game minutes) at full hours and keep the open market hours: yields (start, minutes)."""
    t = t0
    while t < t1:
        nxt = min(t1, (math.floor(t / 60) + 1) * 60)
        if OPEN_HOURS[0] <= int(t % DAY // 60) < OPEN_HOURS[1]:
            yield t, nxt - t
        t = nxt


def market_hours(t0, t1):
    return sum(m for _, m in _market_slices(t0, t1)) / 60


def market_demand(zone, kind, t0, t1):
    """Customer factor summed over the open market hours in [t0, t1) (unit: market hours at factor 1)."""
    return sum(stall_demand(zone, kind, t) * m for t, m in _market_slices(t0, t1)) / 60


def demand_ahead(zone, kind, now, hours):
    """Customer factor summed over the next `hours` open market hours from now."""
    total, left, t = 0.0, hours * 60, now
    while left > 1e-6:
        nxt = (math.floor(t / 60) + 1) * 60
        if OPEN_HOURS[0] <= int(t % DAY // 60) < OPEN_HOURS[1]:
            m = min(nxt - t, left)
            total += stall_demand(zone, kind, t) * m / 60
            left -= m
        t = nxt
    return total


class PriceTuner:
    """Learns how many customers a Sạp gets per item and picks the price that sells the current supply
    (on the Sạp + in the inventory) within the next `cover` market hours.

    Model from the game's shared code: customers ∝ stallDemand(zone, kind, hour) × priceAttract(price).
    The unknown factor (town size, competing Sạp, owner presence) is learned per item from the sales:
      rate = sold / Σ(stallDemand × priceAttract) over the last 2 game days (≈ buyers per market hour
      at market value and demand factor 1).
    Since the hour only scales the number of customers, one price for all hours sells a given supply for the
    most money (rush hours sell more by themselves); the hours count for how much sells in the next `cover` hours.
    Little supply -> higher price, a pile of goods -> lower price, always inside [lo, hi] × market value."""

    def __init__(self, lo, hi, cover):
        self.lo, self.hi, self.cover = lo, hi, cover
        self.obs = {}        # item -> [(clock, sold, exposure, market hours)]
        self.snap = None     # (clock, {item: (qty, price)}) after the last adjustment
        self.stocked = {}    # item -> qty the bot put on the Sạp since then
        self.changed = {}    # item -> clock of the last price change

    def note_stocked(self, item, qty):
        self.stocked[item] = self.stocked.get(item, 0) + qty

    def observe(self, zone, kind, now, stock):
        """Book the sales since the last snapshot (stall qty drop, minus what the bot stocked meanwhile)."""
        if self.snap and now > self.snap[0]:
            t0, before = self.snap
            hours = market_hours(t0, now)
            demand = market_demand(zone, kind, t0, now)
            for item, (q0, p0) in before.items():
                base = BASE_PRICES.get(item)
                if not base or not p0 or q0 <= 0 or hours <= 0:
                    continue   # nothing on sale (goods stocked just now count from the next snapshot)
                q1 = int((stock.get(item) or {}).get("qty") or 0)
                sold = max(0, q0 + self.stocked.get(item, 0) - q1)
                exposure = demand * price_attract(p0, base)
                if sold >= q0:
                    exposure *= 0.5   # sold out in between: assume halfway (the true rate was at least this)
                self.obs.setdefault(item, []).append((now, sold, exposure, hours))
        self.stocked = {}
        for item, obs in self.obs.items():
            self.obs[item] = [o for o in obs if o[0] >= now - LEARN_WINDOW]

    def snapshot(self, now, stock):
        self.snap = (now, {i: (int((st or {}).get("qty") or 0), int((st or {}).get("price") or 0))
                           for i, st in stock.items()})

    def rate(self, item):
        """Learned buyers per market hour at market value and demand factor 1; None while still learning."""
        obs = self.obs.get(item) or []
        if sum(o[3] for o in obs) < MIN_LEARN_HOURS:
            return None
        return (sum(o[1] for o in obs) + 0.5) / max(sum(o[2] for o in obs), 1e-6)

    def target(self, item, zone, kind, now, supply, current):
        """-> (price, note) or None (unknown market value or nothing to sell: leave the price alone)."""
        base = BASE_PRICES.get(item)
        if not base or supply <= 0 or current <= 0:
            return None
        cur = current / base
        rate = self.rate(item)
        if rate is None:
            r, note = cur, "learning"
        else:
            ahead = rate * demand_ahead(zone, kind, now, self.cover)   # sales in the next `cover` h at market value
            r = attract_ratio(supply / ahead) if ahead > 0 else self.lo
            r = min(max(r, cur * (1 - MAX_MOVE)), cur * (1 + MAX_MOVE))
            day = rate * demand_ahead(zone, kind, now, OPEN_HOURS[1] - OPEN_HOURS[0])
            note = f"{supply} to sell · ~{day:.0f} buyers per market day at market value"
        lo = max(self.lo, MIN_PRICE_FACTOR)
        r = min(max(r, lo), self.hi)
        price = int(round(r * base / PRICE_STEP)) * PRICE_STEP
        # Rounding to the panel's 500đ step must never push the price below the floor
        floor = max(1000, math.ceil(lo * base / PRICE_STEP) * PRICE_STEP)
        price = max(price, floor)
        in_range = lo <= cur <= self.hi
        if in_range and (abs(price - current) < max(PRICE_STEP, current * DEADBAND)
                         or now - self.changed.get(item, -1e9) < MIN_GAP):
            return current, note
        self.changed[item] = now
        return price, f"{price / base:.2f}× market value · {note}"


_TUNERS = {}   # stall id -> PriceTuner; survives reconnects (a new Keeper) within the same process


class Keeper:
    """Tends your own Sạp. tick() handles everything that works remotely; visit() walks there,
    empties the till and stocks goods. service() decides whether a trip is needed."""

    def __init__(self, c, args, default=None):
        self.c, self.args = c, args
        want = getattr(args, "stall", None) or default
        self.want = (want or "").strip().upper() or None
        if self.want in ("NONE", "OFF"):
            self.want = None
        self.prices = parse_prices(getattr(args, "stall_prices", DEFAULT_PRICES))
        self.auto = bool(getattr(args, "stall_auto_price", False))
        self.price_range = parse_range(getattr(args, "stall_price_range", None) or DEFAULT_PRICE_RANGE)
        self.cover = float(getattr(args, "stall_cover", None) or DEFAULT_COVER)
        self.kind = getattr(args, "stall_kind", "hai_san")
        self.renew = getattr(args, "stall_renew", True)
        self.rent_ok = getattr(args, "stall_rent", True)
        self.view = None
        self.last_check = -1e9
        self.disabled = False
        self.said = set()
        self.stats = {"stocked": {}, "till": 0, "renewals": 0, "ferries": 0}
        self.ferry_ok = False      # stall mode only: take the ferry to a Sạp on the island (ferry.py)
        self.move_ok = bool(getattr(args, "stall_move", False))
        self.ferry_pause = 0.0
        c.keeper = self   # the fleet status table reads the Sạp stock and sales from here

    # ---------- Helpers ----------
    @property
    def enabled(self):
        return bool(self.want) and not self.disabled

    def say_once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.c.log(msg)

    def sid(self):
        own = (self.c.you or {}).get("stall")
        return own if self.want == "AUTO" else self.want

    def info(self):
        return STALLS.get(self.sid() or "")

    def reachable(self):
        s = self.info()
        return bool(s) and self.c.x is not None and region_of(self.c.x, self.c.z) == s["region"]

    def level(self):
        return int(((self.c.you or {}).get("lvl") or {}).get("level") or 1)

    def newbie_blocked(self, sid):
        """True if sid is a newbie Sạp and this account is above level 8 (can't rent or renew it)."""
        return sid in NEWBIE_STALLS and self.level() > NEWBIE_MAX_LEVEL

    def at_stall(self, tol=1.5):
        s = self.info()
        return bool(s) and self.c.x is not None and math.hypot(s["front"][0] - self.c.x, s["front"][1] - self.c.z) <= tol

    def _apply(self, res):
        if isinstance(res, dict) and isinstance(res.get("stall"), dict):
            self.view = res["stall"]
        return res

    def _money_ok(self, amount):
        return self.c.money() - getattr(self.args, "min_money", 0) >= amount

    def stock(self):
        return (self.view or {}).get("stock") or {}

    def total(self):
        return sum(int((st or {}).get("qty") or 0) for st in self.stock().values())

    def wanted_items(self):
        kind = (self.view or {}).get("kind") or self.kind
        allowed = KINDS.get(kind, ())
        return [(i, p) for i, p in self.prices if i in allowed]

    def refresh(self):
        sid = self.sid()
        if sid:
            self._apply(self.c.act("stall:view", stall=sid, quiet=True))
            self.last_check = time.monotonic()
        return self.view

    # ---------- Remote ----------
    def tick(self, force=False):
        if not self.enabled:
            return
        if not force and time.monotonic() - self.last_check < CHECK_EVERY:
            return
        sid = self.sid()
        if not sid:
            self.say_once("none", "Sạp: this account has not rented a Sạp (pick one with --stall C1 or TT_STALL_<n>).")
            self.disabled = True
            return
        if sid not in STALLS:
            self.say_once("unknown", f"Sạp: unknown Sạp {sid} (valid: {', '.join(STALLS)}).")
            self.disabled = True
            return
        if self.auto:
            self.say_once(("start", sid), f"Sạp {sid} ({REGION_NAMES[STALLS[sid]['region']]}) · goods: "
                          + ", ".join(item_name(i) for i, _ in self.prices)
                          + f" · auto prices {self.price_range[0]:g}–{self.price_range[1]:g}× market value, "
                            f"supply sold within {self.cover:g} market hours")
        else:
            self.say_once(("start", sid), f"Sạp {sid} ({REGION_NAMES[STALLS[sid]['region']]}) · prices: "
                          + ", ".join(f"{item_name(i)} {p:,}đ" for i, p in self.prices))
        v = self.refresh()
        if not v:
            return
        if v.get("empty"):
            if self.rent_ok and self.newbie_blocked(sid):
                self.say_once(("newbie", sid), f"Sạp {sid} is a newbie Sạp (level <= {NEWBIE_MAX_LEVEL} only) and this "
                                               f"account is level {self.level()} – pick a normal Sạp with --stall / TT_STALL_<n>.")
                self.disabled = True
            elif self.rent_ok:
                self.say_once(("free", sid), f"Sạp {sid} is free – the bot rents it as soon as it gets there.")
            else:
                self.say_once(("free", sid), f"Sạp {sid} is not (or no longer) rented. (without --no-stall-rent the bot rents it)")
                self.disabled = True
            return
        if not v.get("own"):
            self.say_once(("foreign", sid), f"Sạp {sid} belongs to {v.get('ownerName') or 'someone else'} – Sạp tending off.")
            self.disabled = True
            return

        lease = v.get("lease") or {}
        left = lease.get("left")
        if left is None and self.c.clock_now() is not None:
            left = (v.get("until") or 0) - self.c.clock_now()
        rent = STALLS[sid]["rent"]
        if self.renew and self.newbie_blocked(sid):
            days = f"{left / DAY:.1f} game days" if left is not None else "the current lease"
            self.say_once(("graduated", v.get("until")),
                          f"Sạp {sid} is a newbie Sạp and this account is level {self.level()}: it can't be renewed. "
                          f"It still sells for {days} (+1 day grace) – then switch to a normal Sạp with --stall / TT_STALL_<n>.")
        elif self.renew and lease.get("canRenew") and left is not None and left <= RENEW_AT * DAY:
            if not self._money_ok(rent):
                self.say_once(("renew-money", v.get("until")), f"Sạp {sid}: not enough money to renew ({self.c.money():,}đ).")
            elif self._apply(self.c.act("stall:renew", stall=sid)):
                self.stats["renewals"] += 1
                nl = ((self.view or {}).get("lease") or {}).get("left")
                self.c.log(f"Sạp {sid} renewed ({rent:,}đ)" + (f" – now {nl / DAY:.1f} game days left." if nl else "."))
        if not (self.view or {}).get("open") and ((self.view or {}).get("lease") or {}).get("status") != "grace":
            if self._apply(self.c.act("stall:open", stall=sid, open=True)):
                self.c.log(f"Sạp {sid} opened.")
        self.set_prices()

    def set_prices(self):
        if self.auto:
            return self.auto_prices()
        sid = self.sid()
        for item, price in self.wanted_items():
            st = self.stock().get(item)
            if st is not None and st.get("price") != price:
                if self._apply(self.c.act("stall:price", stall=sid, item=item, price=price)):
                    self.c.log(f"Sạp {sid}: price {item_name(item)} -> {price:,}đ")

    def tuner(self, sid):
        t = _TUNERS.get(sid)
        if t is None:
            t = _TUNERS[sid] = PriceTuner(*self.price_range, self.cover)
        t.lo, t.hi, t.cover = *self.price_range, self.cover
        return t

    def auto_prices(self):
        """--stall-auto-price: book the sales since the last check, then price every item so that what is on
        the Sạp + in the inventory sells within the next --stall-cover market hours (see PriceTuner)."""
        sid, v, now = self.sid(), self.view or {}, self.c.clock_now()
        if not sid or not v.get("own") or now is None:
            return
        zone, kind = v.get("zone") or STALLS[sid]["zone"], v.get("kind") or self.kind
        t = self.tuner(sid)
        t.observe(zone, kind, now, self.stock())
        for item, configured in self.wanted_items():
            st = self.stock().get(item)
            if st is None:
                continue
            current = int(st.get("price") or configured)
            # goods in the inventory only count if the bot can bring them here (same area)
            supply = int(st.get("qty") or 0) + (self.c.inv(item) if self.reachable() else 0)
            res = t.target(item, zone, kind, now, supply, current)
            if res is None or res[0] == current:
                continue
            price, note = res
            if self._apply(self.c.act("stall:price", stall=sid, item=item, price=price)):
                self.c.log(f"Sạp {sid}: price {item_name(item)} {current:,}đ -> {price:,}đ ({note})")
        t.snapshot(now, self.stock())

    # ---------- Stocking ----------
    def fill_plan(self):
        """Spread the free space (up to CAPACITY) evenly across the goods in the inventory.
        At most SLOTS kinds at once on the Sạp."""
        free = CAPACITY - self.total()
        stock = self.stock()
        kind = (self.view or {}).get("kind") or self.kind
        active = {i for i in KINDS.get(kind, ()) if int((stock.get(i) or {}).get("qty") or 0) > 0}
        items = [i for i, _ in self.wanted_items()]
        left = {i: self.c.inv(i) for i in items}
        plan = dict.fromkeys(items, 0)
        progress = True
        while free > 0 and progress:
            progress = False
            for i in items:
                if free <= 0:
                    break
                if left[i] - plan[i] <= 0 or (i not in active and len(active) >= SLOTS):
                    continue
                plan[i] += 1
                active.add(i)
                free -= 1
                progress = True
        return {i: q for i, q in plan.items() if q > 0}

    def needs_visit(self):
        if not self.enabled or not self.view or not self.reachable():
            return False
        if self.view.get("empty"):
            return self.rent_ok
        if int(self.view.get("till") or 0) >= TILL_TRIP:
            return True
        plan = self.fill_plan()
        if not plan:
            return False
        empty_item = any(int((self.stock().get(i) or {}).get("qty") or 0) == 0 for i in plan)
        return empty_item or sum(plan.values()) >= 10 or self.total() == 0

    def visit(self):
        """Walk to the Sạp, rent it if needed, empty the till, restock, set prices. True if it got there."""
        sid, s = self.sid(), self.info()
        if not s or not self.reachable():
            return False
        if not self.at_stall():
            self.c.report(f"walking to Sạp {sid}")
            if s["region"] == "haingoc" or (s["region"] == "binhminh" and self.c.x > 100):
                import ferry   # island / coming from the ferry quay: along the streets around the known obstacles
                ferry.walk_to(self.c, s["front"], f"Sạp {sid}", s["region"])
            else:
                self.c.log(f"Walking to Sạp {sid} ({s['front'][0]:.1f}, {s['front'][1]:.1f}) …")
                self.c.travel(*s["front"], WALK_SPEED, ANIM_WALK)
            if not self.at_stall(2.5):
                return False
        v = self.refresh()
        if not v:
            return True
        if v.get("empty"):
            if not self.rent_ok:
                return True
            if self.newbie_blocked(sid):
                self.say_once(("newbie", sid), f"Sạp {sid} is a newbie Sạp (level <= {NEWBIE_MAX_LEVEL} only) and this "
                                               f"account is level {self.level()} – not renting it.")
                self.disabled = True
                return True
            if not self._money_ok(s["rent"]):
                self.say_once(("rent-money", sid), f"Sạp {sid}: not enough money to rent ({self.c.money():,}đ).")
                return True
            if self._apply(self.c.act("stall:rent", stall=sid, kind=self.kind)):
                self.c.log(f"Sạp {sid} rented ({s['rent']:,}đ, {self.kind}).")
            v = self.refresh() or v
            if not v.get("own"):
                return True
        if not v.get("own"):
            self.say_once(("taken", sid), f"Sạp {sid} is rented by another player – pick a free one with --stall.")
            return True
        till = int(v.get("till") or 0)
        if till > 0 and self._apply(self.c.act("stall:collect", stall=sid)):
            self.stats["till"] += till
            self.c.log(f"Sạp {sid}: till emptied +{till:,}đ (money now {self.c.money():,}đ).")
        for item, qty in self.fill_plan().items():
            if self._apply(self.c.act("stall:stock", stall=sid, item=item, qty=qty)):
                self.stats["stocked"][item] = self.stats["stocked"].get(item, 0) + qty
                if self.auto:
                    self.tuner(sid).note_stocked(item, qty)
                st = self.stock().get(item) or {}
                self.c.log(f"Sạp {sid}: stocked {qty}× {item_name(item)} ({st.get('qty', '?')} on the Sạp, "
                           f"{self.c.inv(item)} left in inventory) · total {self.total()}/{CAPACITY}")
        self.set_prices()
        if not self.view.get("open") and (self.view.get("lease") or {}).get("status") != "grace":
            self._apply(self.c.act("stall:open", stall=sid, open=True))
        if self.total() == 0 and not any(self.c.inv(i) for i, _ in self.wanted_items()):
            self.say_once(("sold-out", self.stats["till"]), f"Sạp {sid}: sold out, no goods left in the inventory.")
        return True

    def service(self, stay=False):
        """Maintain remotely; go there if needed (stay=True: always stand at the Sạp).
        True if the bot walked for it (the caller may need to walk back)."""
        if not self.enabled:
            return False
        moved_from = (self.c.x, self.c.z)
        self.tick()
        if not self.enabled or not self.view:
            return False
        if self.other_stall_blocks():
            return False
        if not self.reachable() and self.ferry_ok and time.monotonic() >= self.ferry_pause:
            import ferry
            s, here = self.info(), region_of(self.c.x, self.c.z) if self.c.x is not None else None
            if here and ferry.supported(here, s["region"]):
                self.say_once(("ferry", self.sid()), f"Sạp {self.sid()} is on {REGION_NAMES[s['region']]}: taking the "
                              f"Tàu cao tốc there ({ferry.FARE:,}đ).")
                if ferry.ride(self.c, s["region"], getattr(self.args, "min_money", 0)):
                    self.stats["ferries"] += 1
                    self.visit()
                    return True
                self.ferry_pause = time.monotonic() + 300
                self.c.log("Trying the ferry again in 5 min.")
                return (self.c.x, self.c.z) != moved_from
        if not self.reachable():
            s = self.info()
            here = region_of(self.c.x, self.c.z) if self.c.x is not None else "?"
            self.say_once(("far", self.sid(), here),
                          f"Sạp {self.sid()} is in {REGION_NAMES[s['region']]}, the account is in {REGION_NAMES.get(here, here)}. "
                          "Renewing, opening and prices work remotely; stocking and emptying the till only work on site.")
            return False
        if (stay and not self.at_stall()) or self.needs_visit():
            self.visit()
        return (self.c.x, self.c.z) != moved_from

    def other_stall_blocks(self):
        """One Sạp per person: True while the account still rents another Sạp than --stall (and can't give it back)."""
        own = (self.c.you or {}).get("stall")
        if self.want in (None, "AUTO") or not own or own == self.want:
            return False
        if not self.move_ok:
            self.say_once(("other", own), f"This account still rents Sạp {own}; one Sạp per person, so {self.want} "
                          f"can't be rented. Give {own} back in the game or let its lease run out – or start with "
                          f"--stall-move: then the bot gives {own} back itself (goods back into the bag, till into "
                          "the wallet, the rest of its lease is lost).")
            return True
        return not self.give_back(own)

    def give_back(self, own):
        """--stall-move: walk to the old Sạp, empty the till, give it back (stall:release). True if done."""
        import ferry
        s = STALLS.get(own)
        if not s:
            return False
        here = region_of(self.c.x, self.c.z) if self.c.x is not None else None
        if here != s["region"]:
            if not (self.ferry_ok and ferry.supported(here, s["region"]) and time.monotonic() >= self.ferry_pause
                    and ferry.ride(self.c, s["region"], getattr(self.args, "min_money", 0))):
                self.say_once(("other-far", own), f"Sạp {own} ({REGION_NAMES[s['region']]}) has to be given back on site "
                              "first – the account is not there.")
                self.ferry_pause = time.monotonic() + 300
                return False
        self.c.report(f"giving back Sạp {own}")
        if math.hypot(s["front"][0] - self.c.x, s["front"][1] - self.c.z) > 1.5:
            ferry.walk_to(self.c, s["front"], f"Sạp {own}", s["region"])
        v = self.c.act("stall:view", stall=own, quiet=True) or {}
        till = int((v.get("stall") or {}).get("till") or 0)
        if till and self.c.act("stall:collect", stall=own):
            self.stats["till"] += till
            self.c.log(f"Sạp {own}: till emptied +{till:,}đ.")
        if not self.c.act("stall:release", stall=own):
            self.say_once(("release-no", own), f"Giving back Sạp {own} rejected: {self.c.last_error}.")
            return False
        self.c.log(f"Sạp {own} given back (goods back in the bag) – moving to Sạp {self.want}.")
        self.c.sleep(1.0)
        if (self.c.you or {}).get("stall") == own:
            self.c.you["stall"] = None   # the next 'you' update confirms it
        self.view = None
        self.tick(force=True)
        return True

    def summary(self):
        if not self.want:
            return None
        st = ", ".join(f"{n}× {item_name(i)}" for i, n in self.stats["stocked"].items()) or "nothing"
        out = f"Sạp: stocked {st} · till emptied {self.stats['till']:,}đ · renewed {self.stats['renewals']}×"
        if self.stats["ferries"]:
            out += f" · ferry trips {self.stats['ferries']}"
        if self.auto and self.view:
            prices = ", ".join(f"{item_name(i)} {int(s.get('price') or 0):,}đ" for i, s in self.stock().items()
                               if s and s.get("price"))
            out += f" · last prices: {prices or '-'}"
        return out


def run(c, args):
    """Mode 'stall': only tend the Sạp – stand at the Sạp (more customers), restock, empty the till, renew."""
    k = Keeper(c, args, default="auto")
    k.ferry_ok = getattr(args, "stall_ferry", True)
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    keep(c, k)


def keep(c, k):
    """Endless loop for the Sạp (also the fallback for cage when the Lồng bè is not reachable)."""
    last_ping = time.monotonic()
    try:
        while c.alive and k.enabled:
            k.service(stay=True)
            v = k.view or {}
            c.report(f"at Sạp {k.sid()} · {'open' if v.get('open') else 'closed'}" if k.at_stall()
                     else f"Sạp {k.sid()} (not standing at it)")
            end = time.monotonic() + 30
            while c.alive and time.monotonic() < end:
                c.sleep(min(5.0, end - time.monotonic()))
                if time.monotonic() - last_ping > 45:
                    c.send_pos(ANIM_IDLE)
                    last_ping = time.monotonic()
    except KeyboardInterrupt:
        c.log("Aborted by user.")
    c.log("=" * 50)
    c.log(k.summary() or "Sạp: nothing to do.")
