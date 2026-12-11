"""
pier.py – rod fishing at Bến câu cá (the pier).

Flow per cast:
  act fish:cast {spot} -> {biteIn, window, bait}
  wait biteIn (+ hook_offset)
  act fish:hook        -> {fish, name?, price?}

Constants from /shared/world.js (FISHING):
  BAIT_PRICE 2000 · BAIT_PACK 10 · ENERGY 3 per cast
  BITE_MIN 3000 · BITE_MAX 9000 · HOOK_WINDOW 1400 · LATENCY 600
NPC Chú Hải (buy bait / sell fish): x -46.5, z -72
Food: Khay cá tươi by default; if there is none, the bot packs it from its own catch (packing.py).
With --pack, fish are packed at the end (before --sell, which sells the rest).
Toilet: need ≥ --toilet-at (default 60) between two casts -> Nhà vệ sinh bến phía tây (−57.5, −38.5, door on the
south side, ~33 m north of the spots), then back to the spot (needs.py). Sickness -> cure from the inventory.
"""
import math
import random
import time

import needs
import packing
import stall
from tt_client import ANIM_WALK

SPOTS = [(-64.0, -73.4), (-60.5, -73.4), (-57.0, -73.4), (-53.5, -73.4)]
CHU_HAI = (-46.5, -70.5)  # just in front of the NPC
ENERGY_PER_CAST = 3
WALK_SPEED = 4.0
TOILET = needs.TOILETS["bentay"]
LEARNED = []                      # blocks found on the way to the toilet and back (kept for the process)


def run(c, args):
    stats = {"casts": 0, "caught": 0, "missed": 0, "errors": 0, "value": 0, "fish": {}}
    bait = lambda: int((c.you or {}).get("bait") or 0)

    def goto(x, z):
        if math.hypot(x - c.x, z - c.z) > 0.5:
            c.log(f"Walking to ({x:.1f}, {z:.1f}) …")
            c.travel(x, z, WALK_SPEED, ANIM_WALK)

    sx, sz = SPOTS[args.spot]
    keeper = stall.Keeper(c, args)  # Sạp chợ on the side (--stall / TT_STALL_<n>)
    if args.buy_bait and bait() <= 0:
        goto(*CHU_HAI)
        c.act("fish:bait", packs=args.bait_packs)
    goto(sx, sz)
    c.log(f"At fishing spot {args.spot}. Bait: {bait()}, energy: {c.energy()}")

    try:
        while c.alive:
            if args.max_casts and stats["casts"] >= args.max_casts:
                c.log("Maximum number of casts reached.")
                break
            if not packing.ensure_energy(c, args, ENERGY_PER_CAST + args.min_energy):
                c.log(f"Energy too low ({c.energy()}). Stopping.")
                break
            if keeper.service():   # renew / restock the Sạp; if the bot walked over there, go back to the spot
                goto(sx, sz)
            needs.cure(c, args)
            if needs.due(c, args):
                walk = needs.walk_simple(c, [], LEARNED)
                needs.use(c, TOILET, walk)
                walk((sx, sz), f"fishing spot {args.spot}")
            if bait() <= 0:
                if not args.buy_bait:
                    c.log("Out of bait. Stopping. (use --buy-bait to buy more)")
                    break
                goto(*CHU_HAI)
                if not c.act("fish:bait", packs=args.bait_packs):
                    break
                time.sleep(0.5)
                goto(sx, sz)
                continue

            c.report(f"fishing at spot {args.spot} · bait {bait()}")
            r = c.act("fish:cast", spot=args.spot)
            if not r:
                stats["errors"] += 1
                if stats["errors"] >= 5:
                    c.log("Too many errors in a row. Stopping.")
                    break
                time.sleep(2)
                continue
            stats["errors"] = 0
            stats["casts"] += 1
            bite, window = r.get("biteIn", 0), r.get("window", 1400)
            wait = max(0, bite + args.hook_offset) / 1000
            c.log(f"Cast #{stats['casts']}: bite in {bite} ms, window {window} ms, "
                  f"hooking after {wait:.2f} s (bait left: {r.get('bait')})")
            time.sleep(wait)

            h = c.act("fish:hook")
            if h and h.get("fish"):
                name, price = h.get("name") or h["fish"], h.get("price") or 0
                stats["caught"] += 1
                stats["value"] += price
                stats["fish"][name] = stats["fish"].get(name, 0) + 1
                c.report(pier=f"{stats['caught']} caught / {stats['casts']} casts")
                c.log(f"  -> caught: {name}" + (f" (~{price:,} đ)" if price else ""))
            else:
                stats["missed"] += 1
                c.log("  -> nothing caught")
            time.sleep(args.pause + random.uniform(0, args.jitter))
    except KeyboardInterrupt:
        c.log("Aborted by user.")
        c.act("fish:cancel", quiet=True)

    packs = packing.parse_packs(args.pack, default="none")
    if packs and c.alive:
        packing.pack_all(c, args, packs, args.min_energy)
    if c.alive:
        keeper.service()  # stock the freshly packed goods right away
    if args.sell and c.alive:
        goto(*CHU_HAI)
        c.act("fish:sell")

    c.log("=" * 50)
    c.log(f"Casts: {stats['casts']}  Catches: {stats['caught']}  Missed: {stats['missed']}  "
          f"Position corrections from server: {c.corrections}")
    if stats["value"]:
        c.log(f"Estimated value: {stats['value']:,} đ")
    for name, n in sorted(stats["fish"].items(), key=lambda x: -x[1]):
        c.log(f"  {name}: {n}")
    if keeper.summary():
        c.log(keeper.summary())
