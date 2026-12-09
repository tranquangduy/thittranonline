"""
cage.py – Lồng bè on Đảo Hải Ngọc (Khu nuôi lồng bè, Cô Tư): Giống thả, harvest, start the next batch, renew the lease.

Flow (endless loop until Ctrl+C or out of money; without energy/food the bot waits and keeps renewing):
  1. Walk to your own Lồng bè (standing spot "front", reach CAGE_TERMS.REACH = 3 m)
  2. Empty            -> act ls:shop:process {shop, kind: 'longbe', recipe, qty}   (e.g. 4 Lứa Tôm hùm = 360,000đ)
  3. Ready            -> act ls:shop:collect {shop}   (Tôm hùm / Cua go to the fish basket, Ngọc trai to mats, Rong nho to the inventory)
  4. Lease expiring   -> act ls:shop:renew {shop}     (90,000đ for +7 game days, only allowed in the last 2 game days)
  5. Slot free        -> act ls:shop:rent {shop}      (only the slot chosen with --cage, unless --no-rent)
  Food: Khay cá tươi by default (--food ca_tuoi), packs missing ones from suitable fish in the basket.
  Optional --pack hai_san_cao_cap: pack harvested Tôm hùm straight into Hải sản đại dương
  (15,000đ + 5 energy per Thùng).

Data from /shared/townlife.js (CAGE_TERMS, CAGES, CAGE_MACHINE) and /shared/world-map.js (islePoint):
  RENT 90,000đ · TERM_DAYS 7 · RENEW_DAYS 2 · GRACE_DAYS 1 · REACH 3.0 · max. 4 Lứa per Mẻ
  Game time: 2 game minutes per real second -> 1 game day = 12 min, 7-day lease = 84 min,
  renewal window 2 days = 24 min. The Lứa of a Mẻ run one after another: 4 × 480 game minutes
  (with Đê chắn sóng −20 %) ≈ 1,536 game minutes ≈ 12.8 real minutes.
State: you.lamson.shops[<LBx>] = {owner, name, since, until, longbe: {recipe, qty, out, readyAt} | null}
       arrives with 'you' and as the partial update 'ls'.
"""
import math
import random
import time

import packing
import stall
from tt_client import ANIM_IDLE, ANIM_WALK, GAME_MIN_PER_SEC

RENT = 90000
TERM_DAYS = 7
RENEW_DAYS = 2      # server only allows renewing once until - clock <= 2 game days
GRACE_DAYS = 1      # after expiry, 1 more game day to renew / harvest
REACH = 3.0
MAX_QTY = 4
WALK_SPEED = 4.0
DAY = 1440          # game minutes per game day

# Recipes (CAGE_MACHINE.recipes). cost/energy are per Lứa.
RECIPES = {
    "tomhum": {"name": "Tôm hùm", "cost": 90000, "energy": 2, "minutes": 480, "bag": "fish", "item": "tom_hum", "per": 3},
    "cua":    {"name": "Cua biển", "cost": 55000, "energy": 2, "minutes": 360, "bag": "fish", "item": "cua_bien", "per": 3},
    "hau":    {"name": "Ngọc trai", "cost": 45000, "energy": 2, "minutes": 360, "bag": "mats", "item": "ngoc_trai", "per": 2,
               "needs": ("so_diep", 2)},
    "rong":   {"name": "Rong nho", "cost": 20000, "energy": 1, "minutes": 240, "bag": "inv", "item": "rong_nho", "per": 4},
}

# Đảo Hải Ngọc is in the same world as Bình Minh, but rotated by 180°:
# isleToWorld(x, z) = (168 − x, −340 − z)   (shared/world-map.js ISLE_ORIGIN)
ISLE_ORIGIN = (168.0, -340.0)
ISLAND_BOUNDS = (ISLE_ORIGIN[0] - 175, ISLE_ORIGIN[0] + 175, ISLE_ORIGIN[1] - 132, ISLE_ORIGIN[1] + 165)


def _isle_to_world(x, z):
    return ISLE_ORIGIN[0] - x, ISLE_ORIGIN[1] - z


def _cages():
    out = {}
    for i in range(10):
        x, z = -168 - (i % 2) * 10, -20 + (i // 2) * 18   # Lồng center, island coordinates
        out[f"LB{i + 1}"] = {"center": _isle_to_world(x, z), "front": _isle_to_world(x + 5, z)}
    return out


CAGES = _cages()   # e.g. LB5: front (331, -356)


def on_island(c):
    x1, x2, z1, z2 = ISLAND_BOUNDS
    return c.x is not None and x1 <= c.x <= x2 and z1 <= c.z <= z2


def shops(c):
    return ((c.you or {}).get("lamson") or {}).get("shops") or {}


def my_id(c):
    return (c.you or {}).get("id")


def find_my_cage(c):
    for cid in CAGES:
        s = shops(c).get(cid)
        if s and s.get("owner") == my_id(c):
            return cid
    return None


def fmt_left(game_min):
    """Game minutes -> 'X d Y h (≈ Z min real time)'."""
    game_min = max(0, game_min)
    real = game_min / GAME_MIN_PER_SEC / 60
    d, h = int(game_min // DAY), int(game_min % DAY // 60)
    txt = f"{d} d {h} h" if d else f"{h} h {int(game_min % 60)} min"
    return f"{txt} (≈ {real:.0f} min real time)"


def have_of(c, bag, item):
    return int(((c.you or {}).get(bag) or {}).get(item) or 0)


def goto_cage(c, cid):
    fx, fz = CAGES[cid]["front"]
    if math.hypot(fx - c.x, fz - c.z) <= REACH - 1.0:
        return True
    if not on_island(c):
        c.log(f"You are not on Đảo Hải Ngọc (position {c.x:.0f}, {c.z:.0f}). "
              "Take the Tàu cao tốc over once in the browser – the position is saved after that.")
        return False
    c.log(f"Walking to Lồng bè {cid} ({fx:.1f}, {fz:.1f}) …")
    c.travel(fx, fz, WALK_SPEED, ANIM_WALK)
    return math.hypot(fx - c.x, fz - c.z) <= REACH - 0.5


def plan_qty(c, args, rec):
    """How many Lứa do money, materials and energy allow? (0 = none)"""
    qty = max(1, min(MAX_QTY, args.qty))
    qty = min(qty, max(0, (c.money() - args.min_money) // rec["cost"]))
    if rec.get("needs"):
        item, per = rec["needs"]
        qty = min(qty, have_of(c, "mats", item) // per)
    return int(qty)


def run(c, args):
    rec = RECIPES[args.recipe]
    stats = {"batches": 0, "collected": 0, "spent": 0, "renewals": 0}
    renew_at = min(max(args.renew_days, 0.05), RENEW_DAYS)  # in game days before expiry
    last_renew_try = 0.0
    last_ping = time.monotonic()
    wait_key = None  # so "Waiting …" / "expired" is only logged once per state
    packs = packing.parse_packs(args.pack, default="none")
    packed = {}
    keeper = stall.Keeper(c, args)  # Sạp chợ on the side (--stall / TT_STALL_<n>)

    def idle(seconds):
        """Wait in small chunks so 'ls' updates and Ctrl+C get through; report the position now and then.
        With a Sạp: stand at the Sạp while waiting (more customers), restock, empty the till."""
        nonlocal last_ping
        end = time.monotonic() + seconds  # the walk to the Sạp counts toward the wait
        keeper.service(stay=True)
        while c.alive and time.monotonic() < end:
            c.sleep(min(5.0, end - time.monotonic()))
            if time.monotonic() - last_ping > 45:
                c.send_pos(ANIM_IDLE)
                last_ping = time.monotonic()

    # Wait for the game time (arrives with init or 'clock')
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    if c.clock_now() is None:
        c.log("No game time received from the server – aborting.")
        return

    cid = (args.cage or "").upper() or find_my_cage(c)
    if not cid:
        c.log("You have not rented a Lồng bè. Pick a slot with --cage LB1…LB10 (it is rented if free).")
        return
    if cid not in CAGES:
        c.log(f"Unknown Lồng bè {cid} (valid: LB1–LB10).")
        return
    c.log(f"Lồng bè {cid} · recipe '{args.recipe}' ({rec['name']}) · {args.qty} Lứa per Mẻ · "
          f"renew {renew_at:g} game days before expiry" + ("" if args.renew else " (off)"))
    c.log("Food: " + packing.menu_text(args) + " · Pack after harvest: "
          + (", ".join(packing.FISH_PACKS[p]["label"] for p in packs) or "off"))

    if not goto_cage(c, cid):
        if keeper.enabled and c.alive:
            c.log("Lồng bè not reachable – the bot only tends the Sạp.")
            stall.keep(c, keeper)
        return

    try:
        while c.alive:
            now = c.clock_now()
            s = shops(c).get(cid)

            # ---- Slot is not (or no longer) ours ----
            if not s or s.get("owner") != my_id(c):
                if s:
                    c.log(f"{cid} is rented to {s.get('name')} ({fmt_left(s.get('until', 0) - now)} left). Stopping.")
                    break
                if not args.rent:
                    c.log(f"{cid} is not (or no longer) rented. Stopping. (without --no-rent the bot rents it again)")
                    break
                if c.money() - args.min_money < RENT:
                    c.log(f"Not enough money to rent ({c.money():,}đ). Stopping.")
                    break
                if not goto_cage(c, cid):
                    break
                if c.act("ls:shop:rent", shop=cid):
                    stats["spent"] += RENT
                    c.log(f"Rented {cid} for {RENT:,}đ ({TERM_DAYS} game days).")
                    c.sleep(1.0)
                    continue
                c.log("Rent rejected. Stopping.")
                break

            until = s.get("until") or 0
            left = until - now

            # ---- Renew the lease ----
            if args.renew and left <= renew_at * DAY and time.monotonic() - last_renew_try > 20:
                last_renew_try = time.monotonic()
                if c.money() - args.min_money < RENT:
                    c.log(f"Lease expires in {fmt_left(left)}, but not enough money to renew ({c.money():,}đ).")
                elif goto_cage(c, cid) and c.act("ls:shop:renew", shop=cid, quiet=True):
                    stats["renewals"] += 1
                    stats["spent"] += RENT
                    c.sleep(1.0)
                    s = shops(c).get(cid) or s
                    c.log(f"Lease renewed ({RENT:,}đ) – now {fmt_left((s.get('until') or 0) - c.clock_now())} left.")
                    continue
                else:
                    c.log(f"Renewal rejected: {c.last_error} – retrying in 20 s.")

            job = s.get("longbe")

            # ---- Harvest ----
            if job and (job.get("readyAt") or 0) <= now:
                c.report(f"harvesting {cid}")
                if not goto_cage(c, cid):
                    break
                out_rec = RECIPES.get(job.get("recipe"), rec)
                before = have_of(c, out_rec["bag"], out_rec["item"])
                if c.act("ls:shop:collect", shop=cid):
                    c.sleep(0.8)
                    got = have_of(c, out_rec["bag"], out_rec["item"]) - before
                    got = got if got > 0 else (job.get("out") or 0)
                    stats["collected"] += got
                    c.report(cage=f"{stats['batches']} Mẻ · harvested {stats['collected']}")
                    c.log(f"Harvested: +{got} {out_rec['name']} (now {have_of(c, out_rec['bag'], out_rec['item'])}).")
                    if packs:
                        # leave enough energy for the next Mẻ
                        reserve = rec["energy"] * max(1, min(MAX_QTY, args.qty)) + args.min_energy
                        for pid, n in packing.pack_all(c, args, packs, reserve).items():
                            packed[pid] = packed.get(pid, 0) + n
                else:
                    c.sleep(5)
                continue

            # ---- Start a new Mẻ ----
            if not job:
                if args.batches and stats["batches"] >= args.batches:
                    c.log(f"{args.batches} Mẻ done.")
                    break
                if left <= 0:
                    # Grace period (1 game day): renewal keeps being attempted above; after that the slot is free
                    # and gets rented again (unless --no-rent).
                    if not args.renew and not args.rent:
                        c.log(f"Lease expired ({cid}). Stopping.")
                        break
                    if wait_key != ("expired", until):
                        wait_key = ("expired", until)
                        c.log(f"Lease expired – grace period: {fmt_left(until + GRACE_DAYS * DAY - now)} left.")
                    idle(20)
                    continue
                qty = plan_qty(c, args, rec)
                if qty < 1:
                    c.log(f"Not enough money/materials for 1 Lứa {rec['name']} (money {c.money():,}đ). Stopping.")
                    break
                need = rec["energy"] * qty + args.min_energy
                if not packing.ensure_energy(c, args, need):
                    qty = min(qty, max(0, (c.energy() - args.min_energy) // rec["energy"]))
                    if qty < 1:
                        # Don't stop: otherwise the lease expires. Energy regenerates (2 per game hour
                        # while resting), or new Khay cá tươi / fish land in the inventory.
                        if wait_key != ("energy", until):
                            wait_key = ("energy", until)
                            c.log(f"Energy too low ({c.energy()}) and nothing to eat – waiting for regeneration "
                                  "or new food in the inventory (the lease keeps being renewed).")
                        idle(60)
                        continue
                if not goto_cage(c, cid):
                    break
                c.report(f"starting a Mẻ in {cid}")
                r = c.act("ls:shop:process", shop=cid, kind="longbe", recipe=args.recipe, qty=qty)
                if r:
                    stats["batches"] += 1
                    stats["spent"] += rec["cost"] * qty
                    c.sleep(0.8)
                    job = (shops(c).get(cid) or {}).get("longbe") or {}
                    ready = job.get("readyAt")
                    eta = f"ready in {fmt_left(ready - c.clock_now())}" if ready else ""
                    c.log(f"Mẻ #{stats['batches']}: stocked {qty} Lứa {rec['name']} "
                          f"({rec['cost'] * qty:,}đ) · {eta} · energy {c.energy()}")
                else:
                    c.sleep(5)
                continue

            # ---- Wait until the next event ----
            wake = [job.get("readyAt") or now]
            if args.renew and left > renew_at * DAY:
                wake.append(until - renew_at * DAY)
            secs = (min(wake) - now) / GAME_MIN_PER_SEC
            c.report(f"{cid}: Mẻ ready in {fmt_left((job.get('readyAt') or now) - now)}")
            if secs > 30 and wait_key != (job.get("readyAt"), until):
                wait_key = (job.get("readyAt"), until)
                c.log(f"Waiting {secs / 60:.1f} min (Mẻ ready in {fmt_left((job.get('readyAt') or now) - now)}, "
                      f"lease {fmt_left(left)} left).")
            idle(max(1.0, min(secs + 1.0, 60.0)))
            time.sleep(random.uniform(0, args.jitter))
    except KeyboardInterrupt:
        c.log("Aborted by user. The running Mẻ keeps going in the game.")

    c.log("=" * 50)
    c.log(f"Mẻ started: {stats['batches']}  harvested: {stats['collected']}  "
          f"renewed: {stats['renewals']}×  spent: {stats['spent']:,}đ  position corrections: {c.corrections}")
    if packed:
        c.log("Packed: " + ", ".join(f"{n}× {packing.FISH_PACKS[p]['name']}" for p, n in packed.items()))
    if keeper.summary():
        c.log(keeper.summary())
