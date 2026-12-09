"""
farm.py - Ruộng thuê (rented farm plots A1-A12, Bình Minh): rent and renew a plot, plant seeds in
all 6 beds, water them (-30% grow time), harvest straight into the inventory, and eat automatically.
Runs as its own mode in the fleet: python bot.py farm --plot A9 --crop bap,dua_hau,trai_cay

Protocol (from /js/panels.js openFarmPlot / renderFarmModal, /shared/farming.js, /shared/newbie.js):
  farm:view    {plot}                  -> {farm: {id, empty, own, owner, ownerName, owned, until,
                                                   greenhouse, beds: [ {crop, plantedAt, readyAt, watered} | null ]}}
  farm:rent    {plot}                  on site; one plot per person, costs plotRent
  farm:renew   {plot}                  extend the lease by 7 game days (from 2 days before expiry / during grace)
  farm:plant   {plot, crop, all:true}  plant every empty bed with <crop>   (or {plot, crop, bed: idx}); not during grace
  farm:water   {plot, all:true}        water every unwatered growing bed    (or {plot, bed: idx})
  farm:harvest {plot, all:true}        harvest every ripe bed into the bag   (or {plot, bed: idx})
Values (FARMING / NEWBIE): rent 80,000đ / 7 game days; the back row A9-A12 is reserved for level <= 8 at
  half price (40,000đ) and cannot be renewed once you reach level 9. Renewable from 2 game days before
  expiry, grace 1 day, 6 beds per plot, plant 2 / water 1 / harvest 2 energy per bed, watering cuts the
  remaining grow time by 30%.
"""
import math
import time

import packing
from mine import parse_list  # '--crop bap,dua_hau' / 'all' / 'none' -> list of crop ids
from stall import region_of  # the farm plots are all in Bình Minh
from tt_client import ANIM_IDLE, ANIM_WALK, GAME_MIN_PER_SEC

DAY = 1440
WALK_SPEED = 4.0
INTERACT = 8.0          # RULES.SERVER_INTERACT_DIST
BEDS = 6
TERM_DAYS = 7
RENEW_AT = 1.9          # renew this many game days before expiry (server allows from 2)
RENT = 80000
NEWBIE_RENT = 40000     # round(RENT * NEWBIE.RENT_RATE 0.5)
NEWBIE_MAX_LEVEL = 8
NEWBIE_PLOTS = {"A9", "A10", "A11", "A12"}
PLANT_ENERGY, WATER_ENERGY, HARVEST_ENERGY = 2, 1, 2
CHECK_EVERY = 20.0      # minimum seconds between two farm:view cycles
PING_EVERY = 45.0       # keep-alive move while standing at the plot
MAX_SLEEP = 120.0       # wake at least this often to renew / re-check

# /shared/farming.js CROPS: id -> (item, seed name, seed cost, grow minutes, yield, item base price).
CROPS = {
    "bap":      ("bap",      "Hạt giống bắp nếp",  2000, 180, 3, 10000),
    "rau_cu":   ("rau_cu",   "Hạt giống rau củ",   3500, 240, 3, 18000),
    "ca_chua":  ("ca_chua",  "Hạt giống cà chua",  4200, 300, 4, 16000),
    "thao_moc": ("thao_moc", "Hom giống gừng tía", 3000, 240, 3, 14000),
    "bi_do":    ("bi_do",    "Hạt giống bí đỏ",    6500, 360, 3, 28000),
    "dua_hau":  ("dua_hau",  "Hạt giống dưa hấu",  8000, 420, 3, 35000),
    "trai_cay": ("trai_cay", "Cây giống ăn quả",  10000, 480, 3, 40000),
}
CROP_NAMES = {
    "bap": "Bắp nếp", "rau_cu": "Rổ rau củ", "ca_chua": "Cà chua", "thao_moc": "Thảo mộc",
    "bi_do": "Bí đỏ", "dua_hau": "Dưa hấu", "trai_cay": "Giỏ trái cây",
}


def _plots():
    """A1-A12 in world coordinates (the farm is in Bình Minh, so local == world).
    /shared/farming.js: 3 rows x 4 cols, numbered left to right, row 1 nearest the avenue.
    The standing spot is the plot front: (x, z - PLOT_D/2 - 1.0) = (x, z - 5.0)."""
    cols = [-198.4, -192.0, -185.6, -179.2]   # FARM_COLS; "Đợt 4c" (07/12/2026) moved the whole farm 69 m west

    rows = [14.2, 26.2, 38.2]
    out = {}
    for r, z in enumerate(rows):
        for c, x in enumerate(cols):
            pid = f"A{r * 4 + c + 1}"
            out[pid] = {"x": x, "z": z, "front": (x, z - 5.0)}
    return out


PLOTS = _plots()


def crop_name(cid):
    return CROP_NAMES.get(cid, cid)


def plot_rent(pid):
    return NEWBIE_RENT if pid in NEWBIE_PLOTS else RENT


def bed_stage(bed, clock):
    """Mirror of /shared/farming.js bedStage: status empty | growing | ripe, remaining in game minutes."""
    if not isinstance(bed, dict) or not bed.get("crop"):
        return {"status": "empty", "remaining": 0, "watered": False, "crop": None}
    ready = bed.get("readyAt", 0)
    remaining = max(0.0, ready - clock)
    return {
        "status": "ripe" if clock >= ready else "growing",
        "remaining": remaining,
        "watered": bool(bed.get("watered")),
        "crop": bed.get("crop"),
    }


def plot_order(level, prefer=None):
    """Order to scan plots when renting: a newbie (level <= 8) grabs a reserved back-row plot A9-A12
    first (half price), everyone else uses A1-A8 and leaves the reserved ones for new players."""
    newbie = [p for p in PLOTS if p in NEWBIE_PLOTS]
    normal = [p for p in PLOTS if p not in NEWBIE_PLOTS]
    order = (newbie + normal) if level <= NEWBIE_MAX_LEVEL else normal
    if prefer in PLOTS:
        order = [prefer] + [p for p in order if p != prefer]
    return order


class Farmer:
    """Tends one rented farm plot: rents/renews it, keeps all 6 beds planted and watered, harvests
    ripe beds into the inventory, and eats to keep enough energy for the next round."""

    def __init__(self, c, args):
        self.c, self.args = c, args
        want = (getattr(args, "plot", None) or "").strip().upper()
        self.want = None if want in ("", "AUTO", "OFF") else want
        cropspec = getattr(args, "crop", None)
        self.crops = parse_list("bap,dua_hau,trai_cay" if cropspec is None else cropspec, CROPS, "crop")
        self.renew = getattr(args, "renew", True)
        self.rent_ok = getattr(args, "rent", True)
        self.water = getattr(args, "water", True)
        self.mix = getattr(args, "mix", False)   # True: several crops at once (round-robin per bed)
        self.round_idx = 0                        # rotation mode: which crop the whole plot grows now
        self.round_harvested = False              # this round's batch has started to be harvested
        self.pid = None            # resolved plot id
        self.view = None
        self.disabled = False
        self.said = set()
        self.stats = {"planted": 0, "watered": 0, "harvested": {}, "renewals": 0, "seeds": 0}

    # ---------- Helpers ----------
    def say_once(self, key, msg):
        if key not in self.said:
            self.said.add(key)
            self.c.log(msg)

    def level(self):
        return int(((self.c.you or {}).get("lvl") or {}).get("level") or 1)

    def reachable(self):
        return self.c.x is not None and region_of(self.c.x, self.c.z) == "binhminh"

    def _money_ok(self, amount):
        return self.c.money() - getattr(self.args, "min_money", 0) >= amount

    def _apply(self, res):
        if isinstance(res, dict) and isinstance(res.get("farm"), dict):
            self.view = res["farm"]
        return res

    def view_plot(self, pid, quiet=True):
        return self._apply(self.c.act("farm:view", plot=pid, quiet=quiet))

    def at_plot(self, tol=INTERACT):
        if self.pid is None or self.c.x is None:
            return False
        fx, fz = PLOTS[self.pid]["front"]
        cx, cz = PLOTS[self.pid]["x"], PLOTS[self.pid]["z"]
        return min(math.hypot(fx - self.c.x, fz - self.c.z), math.hypot(cx - self.c.x, cz - self.c.z)) <= tol

    def beds(self):
        clock = self.c.clock_now() or 0
        raw = (self.view or {}).get("beds") or []
        return [bed_stage(raw[i] if i < len(raw) else None, clock) for i in range(BEDS)]

    # ---------- Resolve which plot to work ----------
    def resolve(self):
        """Pick the plot: an explicit --plot, else one this account already owns, else (if allowed)
        a free plot it is allowed to rent. farm:view works remotely, so this needs no walking."""
        if self.pid:
            return True
        if self.want:
            if self.want not in PLOTS:
                self.say_once("bad", f"Farm: unknown plot {self.want} (valid: A1-A12).")
                self.disabled = True
                return False
            if self.want in NEWBIE_PLOTS and self.level() > NEWBIE_MAX_LEVEL:
                self.say_once("newbie", f"Farm: plot {self.want} is reserved for level <= {NEWBIE_MAX_LEVEL} "
                              f"(this account is level {self.level()}). Pick A1-A8 instead.")
                self.disabled = True
                return False
            self.pid = self.want
            self.view_plot(self.pid)
            return True
        # AUTO: first a plot we already own (hint from you.farms, then a full scan)
        hints = []
        for f in (self.c.you or {}).get("farms") or []:
            fid = f if isinstance(f, str) else (f.get("id") if isinstance(f, dict) else None)
            if fid:
                hints.append(str(fid).upper())
        for pid in hints + [p for p in PLOTS if p not in hints]:
            v = self.view_plot(pid)
            if isinstance(v, dict) and (v.get("farm") or {}).get("own"):
                self.pid = pid
                self.c.log(f"Farm: tending own plot {pid}.")
                return True
        # None owned -> rent a free one if allowed
        if not self.rent_ok:
            self.say_once("none", "Farm: this account owns no plot and --no-rent is set.")
            self.disabled = True
            return False
        for pid in plot_order(self.level()):
            v = self.view_plot(pid)
            farm = v.get("farm") if isinstance(v, dict) else None
            if farm and farm.get("empty") and not (pid in NEWBIE_PLOTS and self.level() > NEWBIE_MAX_LEVEL):
                self.pid = pid
                self.c.log(f"Farm: plot {pid} is free - the bot rents it on arrival "
                           f"({plot_rent(pid):,}đ/{TERM_DAYS} game days).")
                return True
        self.say_once("full", "Farm: no free plot available right now (all A1-A12 are taken).")
        self.disabled = True
        return False

    # ---------- Walk there ----------
    def go(self):
        if not self.reachable():
            here = region_of(self.c.x, self.c.z) if self.c.x is not None else "?"
            self.say_once(("far", here), f"Farm: the plots are in Bình Minh, this account is in {here}. "
                          "Move it to Bình Minh (the bot does not take the train).")
            return False
        if self.at_plot(2.5):
            return True
        fx, fz = PLOTS[self.pid]["front"]
        self.c.log(f"Walking to plot {self.pid} ({fx:.1f}, {fz:.1f}) ...")
        self.c.travel(fx, fz, WALK_SPEED, ANIM_WALK, max_corrections=5)
        if not self.at_plot():
            self.say_once(("stuck", self.pid), f"Farm: could not reach plot {self.pid} (walked into something). Retrying.")
            return False
        return True

    # ---------- One service round ----------
    def service(self):
        if self.disabled or not self.resolve() or not self.go():
            return
        v = self.view_plot(self.pid)
        if not isinstance(v, dict) or not isinstance(v.get("farm"), dict):
            return
        # Rent if the plot is free
        if self.view.get("empty"):
            rent = plot_rent(self.pid)
            if not self._money_ok(rent):
                self.say_once(("rent-money", self.pid), f"Farm: not enough money to rent {self.pid} ({self.c.money():,}đ).")
                return
            if self._apply(self.c.act("farm:rent", plot=self.pid)):
                self.c.log(f"Farm: rented plot {self.pid} ({rent:,}đ).")
            if not (self.view or {}).get("own"):
                return
        if not self.view.get("own"):
            self.say_once(("foreign", self.pid),
                          f"Farm: plot {self.pid} belongs to {self.view.get('ownerName') or 'someone else'} - stopping.")
            self.disabled = True
            return

        self.renew_lease()
        self.harvest()
        self.plant()
        if self.water:
            self.water_beds()
        beds = self.beds()
        count = {k: sum(1 for b in beds if b["status"] == k) for k in ("ripe", "growing", "empty")}
        self.c.report(f"plot {self.pid}: " + ", ".join(f"{n} {k}" for k, n in count.items() if n),
                      farm=f"harvested {sum(self.stats['harvested'].values())}")

    def renew_lease(self):
        if self.view.get("owned"):   # legacy long-term ownership never expires
            return
        clock = self.c.clock_now()
        until = self.view.get("until")
        if not self.renew or clock is None or until is None:
            return
        left = until - clock
        if left > RENEW_AT * DAY:
            return
        if self.pid in NEWBIE_PLOTS and self.level() > NEWBIE_MAX_LEVEL:
            self.say_once(("renew-newbie", self.pid),
                          f"Farm: plot {self.pid} is a newbie plot and this account is level {self.level()} - "
                          "the lease can no longer be renewed. Move the harvest and release it.")
            return
        rent = plot_rent(self.pid)
        if not self._money_ok(rent):
            self.say_once(("renew-money", int(until)), f"Farm: not enough money to renew {self.pid} ({self.c.money():,}đ).")
            return
        if self._apply(self.c.act("farm:renew", plot=self.pid)):
            self.stats["renewals"] += 1
            nl = ((self.view or {}).get("until") or 0) - (self.c.clock_now() or 0)
            self.c.log(f"Farm {self.pid}: lease renewed ({rent:,}đ)" + (f" - now {nl / DAY:.1f} game days left." if nl > 0 else "."))

    def harvest(self):
        ripe = [i for i, b in enumerate(self.beds()) if b["status"] == "ripe"]
        if not ripe:
            return
        if not packing.ensure_energy(self.c, self.args, HARVEST_ENERGY * len(ripe) + getattr(self.args, "min_energy", 0)):
            self.say_once(("harvest-energy", len(ripe)), f"Farm {self.pid}: too little energy to harvest {len(ripe)} bed(s).")
            return
        before = {c: self.c.inv(CROPS[c][0]) for c in CROPS}
        if self._apply(self.c.act("farm:harvest", plot=self.pid, all=True)):
            self.round_harvested = True  # rotation: this batch has started draining
            gained = {}
            for cid, (item, *_rest) in CROPS.items():
                d = self.c.inv(item) - before[cid]
                if d > 0:
                    gained[cid] = gained.get(cid, 0) + d
                    self.stats["harvested"][cid] = self.stats["harvested"].get(cid, 0) + d
            txt = ", ".join(f"{n}× {crop_name(c)}" for c, n in gained.items()) or f"{len(ripe)} bed(s)"
            self.c.log(f"Farm {self.pid}: harvested {txt} into the inventory.")

    def plant(self):
        if not self.crops:
            return
        # farmLease: left <= 0 is the 1-day grace period - the server refuses farm:plant then
        until, clock = (self.view or {}).get("until"), self.c.clock_now()
        if not (self.view or {}).get("owned") and until is not None and clock is not None and until <= clock:
            self.say_once(("grace", int(until)), f"Farm {self.pid}: lease expired (1-day grace) - "
                                                 f"no planting until it is renewed.")
            return
        beds = self.beds()
        empties = [i for i, b in enumerate(beds) if b["status"] == "empty"]
        if not empties:
            return
        occupied = [b for b in beds if b["status"] != "empty"]
        # One crop: keep every bed full of it. --mix: several crops at once, round-robin per bed.
        # Default for a list: rotation - grow one crop in the whole plot, switch to the next only
        # once the whole batch has been harvested (so the plot empties fully before the next crop).
        if len(self.crops) == 1:
            groups = {self.crops[0]: list(empties)}
        elif self.mix:
            groups = {}
            for k, idx in enumerate(empties):
                groups.setdefault(self.crops[k % len(self.crops)], []).append(idx)
        elif occupied:
            if self.round_harvested:
                return  # batch is draining - wait until every bed is harvested before the next crop
            groups = {occupied[0]["crop"]: list(empties)}  # still filling the plot with this round's crop
        else:
            crop = self.crops[self.round_idx % len(self.crops)]
            self.round_idx += 1
            self.round_harvested = False
            self.c.log(f"Farm {self.pid}: new round - planting {crop_name(crop)} in all 6 beds.")
            groups = {crop: list(empties)}
        reserve = getattr(self.args, "min_money", 0)
        min_e = getattr(self.args, "min_energy", 0)
        for cid, idxs in groups.items():
            seed = CROPS[cid][2]
            # Plant as many beds as money AND energy allow, rather than all-or-nothing.
            afford = min(len(idxs), (self.c.money() - reserve) // seed if seed else len(idxs))
            if afford > 0:
                packing.ensure_energy(self.c, self.args, PLANT_ENERGY * afford + min_e)
                afford = min(afford, max(0, (self.c.energy() - min_e) // PLANT_ENERGY))
            if afford <= 0:
                self.say_once(("seed-money", cid, self.c.money() // 10000),
                              f"Farm {self.pid}: cannot plant {crop_name(cid)} now "
                              f"(seed {seed:,}đ/bed, have {self.c.money():,}đ, energy {self.c.energy()}).")
                continue
            if afford == len(empties) and len(groups) == 1:
                done = afford if self._apply(self.c.act("farm:plant", plot=self.pid, crop=cid, all=True)) else 0
            else:
                done = 0
                for i in idxs[:afford]:
                    if self._apply(self.c.act("farm:plant", plot=self.pid, crop=cid, bed=i)):
                        done += 1
            if done:
                self.stats["planted"] += done
                self.stats["seeds"] += seed * done
                self.c.log(f"Farm {self.pid}: planted {done}× {crop_name(cid)} ({seed * done:,}đ seeds).")

    def water_beds(self):
        dry = [i for i, b in enumerate(self.beds()) if b["status"] == "growing" and not b["watered"]]
        if not dry:
            return
        if not packing.ensure_energy(self.c, self.args, WATER_ENERGY * len(dry) + getattr(self.args, "min_energy", 0)):
            return
        if self._apply(self.c.act("farm:water", plot=self.pid, all=True)):
            self.stats["watered"] += len(dry)
            self.c.log(f"Farm {self.pid}: watered {len(dry)} bed(s) (-30% grow time).")

    # ---------- When to wake up again ----------
    def next_wait(self):
        """Seconds until the earliest bed is ripe (so we can harvest), capped so the lease still gets
        renewed in time. Game minutes -> real seconds via GAME_MIN_PER_SEC."""
        growing = [b["remaining"] for b in self.beds() if b["status"] == "growing"]
        if not growing:
            return 30.0 if any(b["status"] == "empty" for b in self.beds()) else MAX_SLEEP
        secs = min(growing) / GAME_MIN_PER_SEC + 1.0
        return max(CHECK_EVERY, min(MAX_SLEEP, secs))

    def summary(self):
        h = ", ".join(f"{n}× {crop_name(c)}" for c, n in self.stats["harvested"].items()) or "nothing"
        return (f"Farm {self.pid or '-'}: harvested {h} · planted {self.stats['planted']} bed(s) "
                f"({self.stats['seeds']:,}đ seeds) · watered {self.stats['watered']} · renewed {self.stats['renewals']}×")


def run(c, args):
    """Mode 'farm': rent/renew a plot, keep it planted and watered, harvest into the inventory, eat."""
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    f = Farmer(c, args)
    c.log(f"Farm mode · plot {f.want or 'auto'} · crops: {', '.join(crop_name(x) for x in f.crops)} · "
          f"food: {packing.menu_text(args)}")
    last_ping = time.monotonic()
    try:
        while c.alive and not f.disabled:
            f.service()
            if f.disabled:
                break
            end = time.monotonic() + f.next_wait()
            while c.alive and time.monotonic() < end:
                c.sleep(min(5.0, end - time.monotonic()))
                if time.monotonic() - last_ping > PING_EVERY and f.at_plot():
                    c.send_pos(ANIM_IDLE)
                    last_ping = time.monotonic()
    except KeyboardInterrupt:
        c.log("Aborted by user.")
    c.log("=" * 50)
    c.log(f.summary())
