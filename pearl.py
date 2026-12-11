"""
pearl.py – the pearl chain of the dive mode (--pearls): Sò điệp -> Hàu ngọc trai in a Lồng bè -> Trang sức ngọc trai
at the 📿 Bàn kim hoàn in a Lán.

Recipes (/shared/townlife.js CAGE_MACHINE, /shared/haingoc.js SEA_MACHINES.kimhoan):
  Lồng bè, 🦪 Nuôi hàu ngọc trai: 45,000đ + 2 Sò điệp + 2 energy per Lứa -> 2 Ngọc trai, 360 game min each
      (the Lứa of a Mẻ run one after another: 4 Lứa = 1,440 game min = 12 real min), at most 4 Lứa per Mẻ.
  Lán, 📿 Xâu trang sức ngọc trai: 4 Ngọc trai + 3 Sò điệp + 2 energy -> 1 Trang sức ngọc trai (inventory,
      Chị Loan pays 75 % of 280,000đ = 210,000đ), 20 game min each, at most 12 per Mẻ.
Leases (one Lồng bè and one Lán per person): Lồng bè LB1–LB10 90,000đ, Lán H1–H6 70,000đ, 7 game days each,
renewable in the last 2 game days, 1 grace day after expiry.
Actions (same as the Xưởng in Lâm Sơn): ls:shop:rent / renew {shop}, ls:shop:process {shop, kind, recipe, qty},
ls:shop:collect {shop}; stand at the front of the Lồng bè / Lán (reach 3 m).
State: you.lamson.shops[<id>] = {owner, until, longbe | kimhoan: {recipe, qty, out, readyAt} | null}.

A trip (west along the đường làng nghề): Lồng bè first (collect the pearls, start the next Mẻ), then the Lán on the way
back (collect the jewellery, start the next Mẻ). It dives until the bag holds --trip-at Sò điệp (default 150), then stops diving and uses them up: it waits at
its Lồng bè, puts Hàu in whenever the Lồng bè is free and makes Trang sức as soon as there are 4 pearls. When no
Sò điệp can be used any more (fewer than 2, or no money for Hàu), it dives again up to --trip-at.
Nothing is sold in this mode unless --sell-at is given (then only the Sò điệp above --keep, never the pearls).
Diving is faster than the Lồng bè uses Sò điệp (8 per 12 min), so with a full bag the bot waits until there is room.

Where (island coordinates): Lồng bè LB1–LB10 off the west coast at x −168 / −178, z −20 … 52, front 5 m east of the
centre (LB1 (−163, −20)); Cô Tư at (−146, 20). Lán H1–H3 at x −80 / −60 / −40, z −36 (door north, front z −30.2),
H4–H6 at z −12 (door south, front z −17.8), all along the đường làng nghề.
"""
import math
import time

import cage
import ferry
import packing
from tt_client import GAME_MIN_PER_SEC

DAY = 1440
RENEW_DAYS, GRACE_DAYS = 2, 1
CAGE_RENT, SHED_RENT = 90000, 70000
HAU = {"kind": "longbe", "recipe": "hau", "cost": 45000, "use": 2, "energy": 2, "out": 2, "minutes": 360, "max": 4}
JEWEL = {"kind": "kimhoan", "recipe": "trangsuc", "pearls": 4, "shells": 3, "energy": 2, "minutes": 20, "max": 12}
JEWEL_ITEM, JEWEL_NAME = "trang_suc_ngoc", "Trang sức ngọc trai"
MIN_GAP = 60              # real s between two trips (only matters when a step keeps failing)
WAIT_JEWELS = 45          # real s: wait at the Lán for a short jewellery Mẻ instead of walking back later
OWN_TRIP_JEWELS = 3       # a trip just for the Lán only once this many Trang sức can be made
RETRY = 300               # real s: after a failed step


def _sheds():
    out = {}
    for i, x in enumerate((-80, -60, -40)):
        out[f"H{i + 1}"] = ferry.isle(x, -36 + 5.8)     # face +z: door on the north side
        out[f"H{i + 4}"] = ferry.isle(x, -12 - 5.8)     # face −z
    return dict(sorted(out.items(), key=lambda kv: int(kv[0][1:])))


SHEDS = _sheds()
CAGES = {k: v["front"] for k, v in cage.CAGES.items()}


def parse_id(value, ids, what):
    v = str(value or "auto").strip().upper()
    if v == "AUTO":
        return "auto"
    if v not in ids:
        raise ValueError(f"{what} must be auto or one of {', '.join(ids)} (got {value!r})")
    return v


class PearlFarm:
    def __init__(self, diver, args):
        self.d, self.c, self.args = diver, diver.c, args
        self.want_cage = parse_id(getattr(args, "cage", "auto"), list(CAGES), "--cage")
        self.want_shed = parse_id(getattr(args, "shed", "auto"), list(SHEDS), "--shed")
        self.hau_qty = max(1, min(HAU["max"], int(getattr(args, "hau", HAU["max"]) or HAU["max"])))
        self.renew = getattr(args, "renew", True)
        self.last_trip = -1e9
        self.using = False        # True: bag reached --trip-at, no diving until the Sò điệp are used up
        self.pause = {"cage": 0.0, "shed": 0.0}
        self.stats = {"trips": 0, "hau": 0, "pearls": 0, "jewels_started": 0, "jewels": 0, "spent": 0, "renewals": 0}

    # ---------- State ----------
    def shops(self):
        return ((self.c.you or {}).get("lamson") or {}).get("shops") or {}

    def me(self):
        return (self.c.you or {}).get("id")

    def own(self, ids):
        now = self.c.clock_now() or 0
        for i in ids:
            s = self.shops().get(i) or {}
            if s.get("owner") == self.me() and (s.get("until") or 0) + GRACE_DAYS * DAY > now:
                return i
        return None

    def pick(self, ids, want):
        own = self.own(ids)
        if own:
            return own
        if want != "auto":
            return want
        return next((i for i in ids if not self.shops().get(i)), None)

    def job(self, sid, kind):
        return (self.shops().get(sid) or {}).get(kind)

    def money_left(self):
        return self.c.money() - self.args.min_money

    def hau_money(self):
        """Money for Hàu: keeps the Lán rent back while there is no Lán yet (the pearls need somewhere to go)."""
        return self.money_left() - (0 if self.own(SHEDS) else SHED_RENT)

    def mats(self, item):
        return self.d.mats(item)

    def jewels(self):
        return int(((self.c.you or {}).get("inv") or {}).get(JEWEL_ITEM) or 0)

    def ready(self, sid, kind):
        j = self.job(sid, kind) if sid else None
        return bool(j) and (j.get("readyAt") or 0) <= (self.c.clock_now() or 0)

    # ---------- When ----------
    def renew_due(self, sid, rent):
        s = self.shops().get(sid) or {}
        return self.renew and (s.get("until") or 0) - (self.c.clock_now() or 0) <= RENEW_DAYS * DAY \
            and self.money_left() >= rent

    def cage_todo(self):
        """Is there something to do at the Lồng bè? (only then the bot walks over there)"""
        if time.monotonic() < self.pause["cage"]:
            return False
        cid = self.own(CAGES)
        if not cid:   # first time: once the bag is full (--sell-at) and there is money for the rent and one Mẻ
            return self.mats("so_diep") >= self.d.trip_at and self.hau_money() >= CAGE_RENT + HAU["cost"]
        if self.renew_due(cid, CAGE_RENT):
            return True
        if self.job(cid, HAU["kind"]):
            return self.ready(cid, HAU["kind"])
        return self.mats("so_diep") >= HAU["use"] and self.hau_money() >= HAU["cost"]

    def shed_todo(self, least=1):
        """least: how many Trang sức make a walk worth it (a trip of its own only for a few, on the way for one)."""
        if time.monotonic() < self.pause["shed"]:
            return False
        hid = self.own(SHEDS)
        if not hid:
            return self.jewel_qty() >= least and self.money_left() >= SHED_RENT
        if self.renew_due(hid, SHED_RENT):
            return True
        if self.job(hid, JEWEL["kind"]):
            return self.ready(hid, JEWEL["kind"])
        return self.jewel_qty() >= least

    def due(self):
        least = 1 if self.using else OWN_TRIP_JEWELS
        return time.monotonic() - self.last_trip >= MIN_GAP and (self.cage_todo() or self.shed_todo(least))

    # ---------- Collect, then use up ----------
    def can_use(self):
        """Can the Sò điệp in the bag still go somewhere (Hàu or Trang sức)?"""
        so, now = self.mats("so_diep"), time.monotonic()
        hau = so >= HAU["use"] and self.hau_money() >= HAU["cost"] and now >= self.pause["cage"]
        cid = self.own(CAGES)
        pearls_coming = self.mats("ngoc_trai") >= JEWEL["pearls"] or bool(cid and self.job(cid, HAU["kind"]))
        jewel = so >= JEWEL["shells"] and pearls_coming and now >= self.pause["shed"]
        return hau or jewel

    def stop_diving(self):
        """Dive until the bag holds --trip-at Sò điệp, then use them up in the Lồng bè / Lán, then dive again."""
        so = self.mats("so_diep")
        if not self.using and so >= self.d.trip_at and self.can_use():   # no money for Hàu: just dive on
            self.using = True
            self.c.log(f"🛑 {so} Sò điệp collected – no more diving, using them up in the Lồng bè / Lán.")
        elif self.using and not self.can_use():
            self.using = False
            self.c.log(f"✅ Sò điệp used up ({so} left) – diving again until {self.d.trip_at}.")
        return self.using

    def wait_spot(self):
        """While using up: wait at the own Lồng bè (the Lán is 85 m away, the toilet Chợ Cá 15 m)."""
        cid = self.own(CAGES)
        return CAGES[cid] if cid else None

    # ---------- Lease ----------
    def lease(self, sid, rent, label):
        """Rent sid if free, renew it in the last days. True if it is ours afterwards."""
        c, now = self.c, self.c.clock_now() or 0
        s = self.shops().get(sid)
        if s and s.get("owner") != self.me():
            self.d.say_once(("taken", sid), f"{label} {sid} is rented by {s.get('name') or 'another player'}.")
            return False
        if not s:
            if self.money_left() < rent:
                self.d.say_once(("rent-money", sid), f"{label} {sid}: not enough money to rent it "
                                                     f"({c.money():,}đ, needs {rent:,}đ + reserve {self.args.min_money:,}đ).")
                return False
            if not c.act("ls:shop:rent", shop=sid, quiet=True):
                c.log(f"Renting {label} {sid} rejected: {c.last_error}")
                return False
            c.sleep(0.6)
            self.stats["spent"] += rent
            c.log(f"🔑 Rented {label} {sid} for {rent:,}đ (7 game days).")
            return True
        left = (s.get("until") or 0) - now
        if self.renew and left <= RENEW_DAYS * DAY and self.money_left() >= rent:
            if c.act("ls:shop:renew", shop=sid, quiet=True):
                c.sleep(0.6)
                self.stats["spent"] += rent
                self.stats["renewals"] += 1
                c.log(f"🔑 Renewed {label} {sid} (+7 game days, {rent:,}đ).")
            else:
                self.d.say_once(("renew", sid, c.last_error), f"Renewing {label} {sid} rejected: {c.last_error}")
        return True

    def collect(self, sid, kind, label):
        c = self.c
        j = self.job(sid, kind)
        if not j:
            return True
        left = (j.get("readyAt") or 0) - (c.clock_now() or 0)
        if left > 0:
            c.log(f"{label} {sid}: still running, ready in {cage.fmt_left(left)}.")
            return False
        before = (self.mats("ngoc_trai"), self.jewels())
        if not c.act("ls:shop:collect", shop=sid, quiet=True):
            c.log(f"Collecting at {label} {sid} rejected: {c.last_error}")
            return False
        c.sleep(0.6)
        got_p, got_j = self.mats("ngoc_trai") - before[0], self.jewels() - before[1]
        if kind == HAU["kind"]:
            self.stats["pearls"] += max(0, got_p)
            c.log(f"🦪 Lồng bè {sid}: collected +{max(0, got_p)} Ngọc trai (now {self.mats('ngoc_trai')}).")
        else:
            self.stats["jewels"] += max(0, got_j)
            c.log(f"📿 Lán {sid}: collected +{max(0, got_j)} {JEWEL_NAME} (now {self.jewels()} in the inventory).")
        return True

    def start(self, sid, spec, qty, label, what):
        c = self.c
        if qty <= 0:
            return False
        need = spec["energy"] * qty + max(1, self.args.min_energy)
        if not packing.ensure_energy(c, self.args, need):
            qty = min(qty, max(0, (c.energy() - max(1, self.args.min_energy)) // spec["energy"]))
            if qty <= 0:
                c.log(f"{label} {sid}: too little energy for {what} ({c.energy()}) and nothing to eat.")
                return False
        if not c.act("ls:shop:process", shop=sid, kind=spec["kind"], recipe=spec["recipe"], qty=int(qty), quiet=True):
            c.log(f"{label} {sid}: {what} ×{qty} rejected: {c.last_error}")
            return False
        c.sleep(0.6)
        mins = spec["minutes"] * qty
        c.log(f"{label} {sid}: started {what} ×{qty}, ready in {cage.fmt_left(mins)} · energy {c.energy()} · "
              f"bag: {self.d.bag_text()}")
        return qty

    # ---------- The trip ----------
    def trip(self):
        c = self.c
        self.last_trip = time.monotonic()
        self.stats["trips"] += 1
        c.report("pearl trip: Lồng bè / Lán")
        if self.cage_todo() and not self.tend_cage():
            self.pause["cage"] = time.monotonic() + RETRY
        if self.shed_todo() and not self.tend_shed():      # after the Lồng bè: its pearls count already
            self.pause["shed"] = time.monotonic() + RETRY
        c.report(pearl=f"{self.stats['hau']} Lứa · {self.stats['pearls']} pearls · {self.stats['jewels']} Trang sức")

    def tend_cage(self):
        c = self.c
        cid = self.pick(list(CAGES), self.want_cage)
        if not cid:
            self.d.say_once("no-cage", "No free Lồng bè (LB1–LB10) – the pearl chain waits.")
            return False
        if not self.d.walk(CAGES[cid], f"Lồng bè {cid}") or self.d.dist(CAGES[cid]) > 2.6:
            return False
        if not self.lease(cid, CAGE_RENT, "Lồng bè"):
            return False
        if not self.collect(cid, HAU["kind"], "Lồng bè"):
            return True          # still running: nothing else to do here
        qty = min(self.hau_qty, self.mats("so_diep") // HAU["use"], max(0, self.hau_money()) // HAU["cost"])
        if qty <= 0:
            self.d.say_once(("hau-none", self.stats["trips"] // 10),
                            f"Lồng bè {cid}: no Hàu this time ({self.mats('so_diep')} Sò điệp, {c.money():,}đ; "
                            f"one Lứa needs {HAU['use']} Sò điệp + {HAU['cost']:,}đ).")
            return True
        n = self.start(cid, HAU, qty, "Lồng bè", "🦪 Nuôi hàu ngọc trai")
        if n:
            self.stats["hau"] += n
            self.stats["spent"] += n * HAU["cost"]
        return bool(n)

    def jewel_qty(self):
        return min(JEWEL["max"], self.mats("ngoc_trai") // JEWEL["pearls"], self.mats("so_diep") // JEWEL["shells"])

    def tend_shed(self):
        c = self.c
        hid = self.own(SHEDS)
        if not hid and self.jewel_qty() <= 0:
            return True          # no Lán yet and nothing to make: don't pay rent for nothing
        hid = hid or self.pick(list(SHEDS), self.want_shed)
        if not hid:
            self.d.say_once("no-shed", "No free Lán (H1–H6) – no jewellery for now.")
            return False
        if not self.d.walk(SHEDS[hid], f"Lán {hid}") or self.d.dist(SHEDS[hid]) > 2.6:
            return False
        if not self.lease(hid, SHED_RENT, "Lán"):
            return False
        if not self.collect(hid, JEWEL["kind"], "Lán"):
            return True
        n = self.start(hid, JEWEL, self.jewel_qty(), "Lán", "📿 Xâu trang sức ngọc trai")
        if n:
            self.stats["jewels_started"] += n
            secs = JEWEL["minutes"] * n / GAME_MIN_PER_SEC + 1
            if secs <= WAIT_JEWELS:
                c.log(f"Waiting {secs:.0f} s at Lán {hid} for the Trang sức.")
                self.d.idle(secs)
                self.collect(hid, JEWEL["kind"], "Lán")
        return True

    def summary(self):
        st = self.stats
        return (f"Pearl chain: {st['trips']} trips · Hàu {st['hau']} Lứa · +{st['pearls']} Ngọc trai collected · "
                f"{st['jewels_started']} Trang sức started, {st['jewels']} collected · spent {st['spent']:,}đ · "
                f"renewals {st['renewals']} · {JEWEL_NAME} in the inventory: {self.jewels()}")
