"""
handover.py – A fishing account brings its goods to a Sạp account of the same fleet every few hours,
and the Sạp account pays a fixed amount for the whole delivery.

All accounts of `python bot.py fleet …` run in one process, so the two sides coordinate directly:
  1. The fisher (boat mode, between two trips, every --handover-every real hours) checks that the receiver
     is online, in Bình Minh, not out at sea and standing still (normally at its Sạp).
  2. It walks around the harbor obstacles (pathing.py; on its own if something unknown blocks the way)
     to a free spot ≤ 2.5 m from the receiver.
  3. trade:invite {to}  -> the receiver gets 'notice' {kind: 'trade-invite', from} -> trade:accept {from}
     (the receiver only accepts the fisher it is expecting right now).
  4. Fisher: trade:lock {on: true, items: [{item, qty}], cash: 0}
     Receiver: trade:lock {on: true, items: [], cash: --handover-pay} (only if the fisher offers goods, no cash)
  5. Both locked: after the 3 s review (readyAt) both send trade:confirm -> 'trade' {closed, done}
  6. The fisher walks back to Bác Lâm (the boat).
Rules (/shared/p2p.js P2P, /js/p2p-ui.js): level ≥ 2 on both sides, invite within 2.5 m, the trade breaks beyond
  3.5 m, at most 4 kinds of goods and 999 per item, cash given to another player is taxed 5 %
  (of 10,000đ the fisher gets 9,500đ).
"""
import math
import threading
import time
import unicodedata

import packing
import pathing
import stall

TRADE_DIST = 2.5      # P2P.TRADE_DIST: invite only within this distance
SLOTS = 4             # P2P.TRADE_SLOTS: kinds of goods per trade
QTY_MAX = 999         # TRADE_QTY_MAX per item
MIN_LEVEL = 2         # P2P.MIN_LEVEL
DEFAULT_ITEMS = "ca_tuoi,muc_tuoi,hai_san_cao_cap"
RETRY = 20 * 60       # after a failed handover try again in 20 real minutes (not after the full interval)
STILL = 5.0           # the receiver must have stood still this many seconds
TRADE_TIMEOUT = 60.0
GAP = 1.4             # stand this far from the receiver

BAC_LAM = (61.0, -71.0)   # = boat.BAC_LAM: where the boat trips start
# Bình Minh harbor between the boat landing (sea.js landing 59, -73.2) and the Chợ cảng Sạp (world x1, x2, z1, z2)
PORT_OBSTACLES = [
    (29, 51, -71.7, -57.7),            # KHO CẢNG warehouse (world.js BUILDINGS: 22 × 14 at 40, -64.7)
    (54, 60, -66, -60),                # crate stack at the port (world.js staticColliders)
    (22, 27, -66, -61),                # crate stack behind C1/C2 (world.js staticColliders)
    (69.3, 70.7, -74.2, -72.8),        # post at the port (world3d.js buildPort)
    (12.95, 19.05, -66.05, -59.95),    # parked truck (scenery.js truck at 16, -63; turned or not)
    *[(x - 1.6, x + 1.6, -59.5, -57.7) for x in (13.0, 18.0, 23.5)],   # Sạp counters C3, C1, C2 (STALL.W 3.2 × D 1.8)
    (35.2, 36.0, -57.3, -56.5),        # Chú Sáu (NPC) in front of the warehouse
    (61.6, 62.4, -72.0, -71.2),        # Bác Lâm (NPC)
    (-20, 100, -120, -76.5),           # the sea south of the quay (the bot walks, it doesn't swim)
    (11, 51, -76.5, -59.5),            # harbor yard behind the Sạp and the warehouse: keep to Đường Cảng instead
]

CLIENTS = {}   # account key -> GameClient: the live sessions in this process
ARGS = {}      # account key -> its options (to see which goods the receiver's Sạp sells)
PENDING = {}   # receiver key -> {"from": fisher player id, "fisher": label, "pay": đ, "until": monotonic}
LAST = {}      # fisher key -> monotonic time of the next allowed handover (survives reconnects)
_lock = threading.Lock()


def key(label):
    """'Tieu Kê' / 'tieu ke' / ' TIEU  KE ' -> 'tieu ke' (accents, case and spaces don't matter)."""
    text = unicodedata.normalize("NFKD", " ".join(str(label or "").split()))
    return "".join(ch for ch in text if not unicodedata.combining(ch)).replace("đ", "d").replace("Đ", "d").casefold()


def parse_items(text):
    items = [i.strip() for i in str(text or "").split(",") if i.strip()]
    if not items:
        raise ValueError("--handover-items needs at least one item (example: ca_tuoi,muc_tuoi,hai_san_cao_cap)")
    return items


def _level(c):
    return int(((c.you or {}).get("lvl") or {}).get("level") or 1)


def _name(item):
    return stall.item_name(item)


# ---------- Both sides ----------
def attach(c, label, args=None):
    """Register a live session (bot.py, after connecting) and let it accept expected handovers."""
    k = key(label)
    with _lock:
        CLIENTS[k] = c
        if args is not None:
            ARGS[k] = args
    c.notice_hooks.append(lambda n: _on_notice(c, k, n))


def detach(c, label):
    with _lock:
        if CLIENTS.get(key(label)) is c:
            del CLIENTS[key(label)]


def _trade(c, items, cash, check, timeout=TRADE_TIMEOUT):
    """Lock our side, confirm once both sides are locked and the review time is over.
    check(theirs) -> None if their side is fine, else the reason to cancel. Returns (done, reason)."""
    end, tid, locks, seen = time.monotonic() + timeout, None, 0, 0.0
    while c.alive and time.monotonic() < end:
        with c.trade_changed:
            if not c.trade or c.trade["_at"] <= seen:
                c.trade_changed.wait(0.5)
            v = c.trade
        if not v or v["_at"] <= seen:
            continue   # only react to a new state from the server (never lock / confirm twice on an old one)
        seen = v["_at"]
        tid = tid or v.get("id")
        if v.get("id") != tid:
            continue
        if v.get("closed"):
            return bool(v.get("done")), v.get("reason") or ""
        mine, theirs = v.get("mine") or {}, v.get("theirs") or {}
        if not mine.get("locked"):
            locks += 1
            if locks > 5:
                break   # the other side keeps changing its offer
            if not c.act("trade:lock", on=True, items=items, cash=cash):
                reason = c.last_error or "lock rejected"
                c.act("trade:cancel", quiet=True)
                return False, reason
            continue
        if v.get("warn"):
            c.act("trade:cancel", quiet=True)
            return False, v["warn"]
        if v.get("bothLocked") and not mine.get("confirmed"):
            why = check(theirs)
            if why:
                c.act("trade:cancel", quiet=True)
                return False, why
            wait = (float(v.get("readyAt") or 0) - float(v.get("now") or 0)) / 1000 - (time.monotonic() - v["_at"])
            if wait > 0:
                time.sleep(wait + 0.3)
            if not c.act("trade:confirm"):
                reason = c.last_error or "confirm rejected"
                c.act("trade:cancel", quiet=True)
                return False, reason
    c.act("trade:cancel", quiet=True)
    return False, "no answer in time" if c.alive else "disconnected"


# ---------- Receiver (the Sạp account) ----------
def _on_notice(c, k, n):
    if n.get("kind") != "trade-invite":
        return
    p = PENDING.get(k)
    if not p or time.monotonic() > p["until"] or n.get("from") != p["from"]:
        c.log(f"Trade invite from {n.get('name') or n.get('from')} ignored (no handover expected from them).")
        return
    threading.Thread(target=_receive, args=(c, p, n), daemon=True).start()


def _receive(c, p, n):
    with c.trade_changed:
        c.trade = None
    if not c.act("trade:accept", **{"from": n["from"]}):
        return
    pay = p["pay"]

    def check(theirs):
        if not (theirs.get("items") or {}):
            return "the fisher offers no goods"
        if int(theirs.get("cash") or 0) > 0:
            return "the fisher offers cash instead of goods"
        return None

    c.report(f"receiving goods from {p['fisher']}")
    done, reason = _trade(c, [], pay, check)
    if done:
        c.log(f"Handover from {p['fisher']} received – paid {pay:,}đ. The Sạp gets restocked from the inventory.")
        got = getattr(c, "_handovers_in", 0) + 1
        c._handovers_in = got
        c.report(handover=f"received {got}× from {p['fisher']}")
    else:
        c.log(f"Handover from {p['fisher']} failed: {reason}")


# ---------- Fisher ----------
class Courier:
    """Fisher side: service() between two boat trips. Only does something when a handover is due."""

    def __init__(self, c, args, label, reserve=0):
        self.c, self.args, self.reserve = c, args, reserve   # reserve: energy kept for the next trip
        self.to = (getattr(args, "handover_to", None) or "").strip()
        self.every = float(getattr(args, "handover_every", 4.0) or 4.0) * 3600
        self.pay = int(getattr(args, "handover_pay", 10000))
        given = getattr(args, "handover_items", None)
        self.items = parse_items(given) if given else None   # None: whatever the receiver's Sạp sells
        self.keep = int(getattr(args, "handover_keep", 5))
        self.label, self.k = label, key(label)
        self.said = set()
        self.stats = {"handovers": 0, "items": {}, "paid": 0}

    @property
    def enabled(self):
        return bool(self.to)

    def say_once(self, k, msg):
        if k not in self.said:
            self.said.add(k)
            self.c.log(msg)

    def due(self):
        return time.monotonic() >= LAST.get(self.k, 0.0)

    def later(self, seconds):
        LAST[self.k] = time.monotonic() + seconds

    def wanted(self):
        """--handover-items, else the goods of the receiver's Sạp (its --stall-prices), else DEFAULT_ITEMS."""
        if self.items:
            return self.items
        a = ARGS.get(key(self.to))
        if a is not None and getattr(a, "stall", None):
            return [i for i, _ in stall.parse_prices(getattr(a, "stall_prices", stall.DEFAULT_PRICES))]
        return parse_items(DEFAULT_ITEMS)

    def pack(self):
        """Pack the fish in the basket into the goods to hand over (also with --pack none: raw fish can't be traded)."""
        packs = [i for i in self.wanted() if i in packing.FISH_PACKS]
        done = packing.pack_all(self.c, self.args, packs, self.reserve) if packs else {}
        if done:
            self.c.log("Packed for the handover: " + ", ".join(f"{n}× {packing.FISH_PACKS[p]['name']}"
                                                               for p, n in done.items()))

    def goods(self):
        """{item: qty} to hand over: the wanted goods in the inventory, minus the Khay cá tươi kept for eating."""
        out = {}
        for item in self.wanted():
            qty = self.c.inv(item) - (self.keep if item == "ca_tuoi" else 0)
            if qty > 0:
                out[item] = min(qty, QTY_MAX)
            if len(out) >= SLOTS:
                break
        return out

    def receiver(self):
        """The receiver's session if a handover can happen now, else None (with the reason logged once)."""
        r = CLIENTS.get(key(self.to))
        if r is None or not r.alive or not (r.you or {}).get("id"):
            self.say_once(("offline", self.to), f"Handover: {self.to} is not running in this fleet (TT_LABEL_<n> = "
                                                f"{self.to}?) – both accounts must run in the same `bot.py fleet`.")
            return None
        why = None
        if _level(self.c) < MIN_LEVEL or _level(r) < MIN_LEVEL:
            why = f"both accounts need level {MIN_LEVEL} to trade"
        elif r.x is None or stall.region_of(r.x, r.z) != "binhminh" or stall.region_of(self.c.x, self.c.z) != "binhminh":
            why = "both accounts must be in Bình Minh"
        elif (r.you or {}).get("boat"):
            why = f"{self.to} is out at sea"
        elif time.monotonic() - r.moved_at < STILL:
            why = f"{self.to} is walking around"
        elif r.money() < self.pay:
            why = f"{self.to} has only {r.money():,}đ cash (needs {self.pay:,}đ)"
        if why:
            self.say_once(("wait", why), f"Handover to {self.to} postponed: {why}. Trying again after the next trip.")
            return None
        return r

    def meet_spot(self, r):
        """A free spot GAP m from the receiver, preferably on the street side (north) of the Sạp."""
        for ang in (0, 45, -45, 90, -90, 135, -135, 180):
            a = math.radians(ang)
            p = (r.x + GAP * math.sin(a), r.z + GAP * math.cos(a))
            if pathing.free_spot(p, PORT_OBSTACLES):
                return p
        return r.x, r.z + GAP

    def service(self):
        """Between two trips: hand the goods over if due. True if the bot walked (the boat start walks back anyway)."""
        if not self.enabled or not self.due() or not self.c.alive:
            return False
        self.pack()
        goods = self.goods()
        if not goods:
            self.say_once(("empty", self.stats["handovers"]), f"Handover to {self.to}: nothing to hand over yet "
                                                              f"(keeps {self.keep}× Khay cá tươi for eating).")
            return False
        r = self.receiver()
        if r is None:
            return False
        self.said = {s for s in self.said if s[0] not in ("wait", "offline")}
        text = ", ".join(f"{q}× {_name(i)}" for i, q in goods.items())
        self.c.report(f"handover → {self.to}")
        self.c.log(f"Handover to {self.to}: walking over with {text} …")
        ok, reason = False, "could not get there"
        for _ in range(2):   # the receiver may have moved a little meanwhile: one more try
            spot = self.meet_spot(r)
            if not pathing.walk(self.c, spot, PORT_OBSTACLES, self.to, tol=0.5):
                break
            if math.dist((self.c.x, self.c.z), (r.x, r.z)) <= TRADE_DIST - 0.2:
                ok, reason = self.trade(r, goods)
                break
        if ok:
            self.stats["handovers"] += 1
            self.stats["paid"] += self.pay
            for i, q in goods.items():
                self.stats["items"][i] = self.stats["items"].get(i, 0) + q
            self.c.log(f"Handover to {self.to} done: {text} for {self.pay:,}đ (money now {self.c.money():,}đ). "
                       f"Next one in {self.every / 3600:g} h.")
            self.c.report(handover=f"{self.stats['handovers']}× to {self.to}, next "
                                   f"{time.strftime('%H:%M', time.localtime(time.time() + self.every))}")
            self.later(self.every)
        else:
            self.c.log(f"Handover to {self.to} failed: {reason}. Trying again in {RETRY // 60} min.")
            self.later(RETRY)
        self.c.report("walking back to Bác Lâm")
        self.c.log("Walking back to Bác Lâm (boat) …")
        pathing.walk(self.c, BAC_LAM, PORT_OBSTACLES, "Bác Lâm")
        return True

    def trade(self, r, goods):
        rk, my_id = key(self.to), (self.c.you or {}).get("id")
        with _lock:
            PENDING[rk] = {"from": my_id, "fisher": self.label, "pay": self.pay,
                           "until": time.monotonic() + TRADE_TIMEOUT + 10}
        try:
            with self.c.trade_changed:
                self.c.trade = None
            if not self.c.act("trade:invite", to=r.you["id"]):
                return False, self.c.last_error or "invite rejected"
            items = [{"item": i, "qty": q} for i, q in goods.items()]
            pay = self.pay

            def check(theirs):
                cash = int(theirs.get("cash") or 0)
                return None if cash == pay else f"{self.to} offers {cash:,}đ instead of {pay:,}đ"

            return _trade(self.c, items, 0, check)
        finally:
            with _lock:
                if PENDING.get(rk, {}).get("from") == my_id:
                    del PENDING[rk]

    def summary(self):
        if not self.enabled:
            return None
        st = ", ".join(f"{n}× {_name(i)}" for i, n in self.stats["items"].items()) or "nothing"
        return f"Handover to {self.to}: {self.stats['handovers']}× · {st} · paid by {self.to}: {self.stats['paid']:,}đ"
