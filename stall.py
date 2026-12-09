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
        self.kind = getattr(args, "stall_kind", "hai_san")
        self.renew = getattr(args, "stall_renew", True)
        self.rent_ok = getattr(args, "stall_rent", True)
        self.view = None
        self.last_check = -1e9
        self.disabled = False
        self.said = set()
        self.stats = {"stocked": {}, "till": 0, "renewals": 0}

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
        sid = self.sid()
        for item, price in self.wanted_items():
            st = self.stock().get(item)
            if st is not None and st.get("price") != price:
                if self._apply(self.c.act("stall:price", stall=sid, item=item, price=price)):
                    self.c.log(f"Sạp {sid}: price {item_name(item)} -> {price:,}đ")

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
            return True
        till = int(v.get("till") or 0)
        if till > 0 and self._apply(self.c.act("stall:collect", stall=sid)):
            self.stats["till"] += till
            self.c.log(f"Sạp {sid}: till emptied +{till:,}đ (money now {self.c.money():,}đ).")
        for item, qty in self.fill_plan().items():
            if self._apply(self.c.act("stall:stock", stall=sid, item=item, qty=qty)):
                self.stats["stocked"][item] = self.stats["stocked"].get(item, 0) + qty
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

    def summary(self):
        if not self.want:
            return None
        st = ", ".join(f"{n}× {item_name(i)}" for i, n in self.stats["stocked"].items()) or "nothing"
        return (f"Sạp: stocked {st} · till emptied {self.stats['till']:,}đ · renewed {self.stats['renewals']}×")


def run(c, args):
    """Mode 'stall': only tend the Sạp – stand at the Sạp (more customers), restock, empty the till, renew."""
    k = Keeper(c, args, default="auto")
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
