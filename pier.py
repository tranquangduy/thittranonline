"""
pier.py – Angeln mit der Angel am Bến câu cá (Steg).

Ablauf pro Wurf:
  act fish:cast {spot} -> {biteIn, window, bait}
  warten biteIn (+ hook_offset)
  act fish:hook        -> {fish, name?, price?}

Konstanten aus /shared/world.js (FISHING):
  BAIT_PRICE 2000 · BAIT_PACK 10 · ENERGY 3 pro Wurf
  BITE_MIN 3000 · BITE_MAX 9000 · HOOK_WINDOW 1400 · LATENCY 600
NPC Chú Hải (Köder kaufen / Fische verkaufen): x -46.5, z -72
Essen: Standard Khay cá tươi; fehlt sie, packt der Bot sie aus dem eigenen Fang (packing.py).
Mit --pack werden am Ende Fische verpackt (vor --sell, das den Rest verkauft).
"""
import math
import random
import time

import packing
import stall
from tt_client import ANIM_WALK

SPOTS = [(-64.0, -73.4), (-60.5, -73.4), (-57.0, -73.4), (-53.5, -73.4)]
CHU_HAI = (-46.5, -70.5)  # kurz vor dem NPC
ENERGY_PER_CAST = 3
WALK_SPEED = 4.0


def run(c, args):
    stats = {"casts": 0, "caught": 0, "missed": 0, "errors": 0, "value": 0, "fish": {}}
    bait = lambda: int((c.you or {}).get("bait") or 0)

    def goto(x, z):
        if math.hypot(x - c.x, z - c.z) > 0.5:
            c.log(f"Laufe nach ({x:.1f}, {z:.1f}) …")
            c.travel(x, z, WALK_SPEED, ANIM_WALK)

    sx, sz = SPOTS[args.spot]
    keeper = stall.Keeper(c, args)  # Sạp chợ nebenbei (--stall / TT_STALL_<n>)
    if args.buy_bait and bait() <= 0:
        goto(*CHU_HAI)
        c.act("fish:bait", packs=args.bait_packs)
    goto(sx, sz)
    c.log(f"Am Angelplatz {args.spot}. Köder: {bait()}, Energie: {c.energy()}")

    try:
        while c.alive:
            if args.max_casts and stats["casts"] >= args.max_casts:
                c.log("Maximale Anzahl Würfe erreicht.")
                break
            if not packing.ensure_energy(c, args, ENERGY_PER_CAST + args.min_energy):
                c.log(f"Energie zu niedrig ({c.energy()}). Stopp.")
                break
            if keeper.service():   # Sạp verlängern / auffüllen; ist der Bot hingelaufen, zurück zum Platz
                goto(sx, sz)
            if bait() <= 0:
                if not args.buy_bait:
                    c.log("Keine Köder mehr. Stopp. (--buy-bait zum Nachkaufen)")
                    break
                goto(*CHU_HAI)
                if not c.act("fish:bait", packs=args.bait_packs):
                    break
                time.sleep(0.5)
                goto(sx, sz)
                continue

            r = c.act("fish:cast", spot=args.spot)
            if not r:
                stats["errors"] += 1
                if stats["errors"] >= 5:
                    c.log("Zu viele Fehler hintereinander. Stopp.")
                    break
                time.sleep(2)
                continue
            stats["errors"] = 0
            stats["casts"] += 1
            bite, window = r.get("biteIn", 0), r.get("window", 1400)
            wait = max(0, bite + args.hook_offset) / 1000
            c.log(f"Wurf #{stats['casts']}: Biss in {bite} ms, Fenster {window} ms, "
                  f"anschlagen nach {wait:.2f} s (Köder übrig: {r.get('bait')})")
            time.sleep(wait)

            h = c.act("fish:hook")
            if h and h.get("fish"):
                name, price = h.get("name") or h["fish"], h.get("price") or 0
                stats["caught"] += 1
                stats["value"] += price
                stats["fish"][name] = stats["fish"].get(name, 0) + 1
                c.log(f"  -> gefangen: {name}" + (f" (~{price:,} đ)" if price else ""))
            else:
                stats["missed"] += 1
                c.log("  -> nichts gefangen")
            time.sleep(args.pause + random.uniform(0, args.jitter))
    except KeyboardInterrupt:
        c.log("Abbruch durch Benutzer.")
        c.act("fish:cancel", quiet=True)

    packs = packing.parse_packs(args.pack, default="none")
    if packs and c.alive:
        packing.pack_all(c, args, packs, args.min_energy)
    if c.alive:
        keeper.service()  # frisch verpackte Ware gleich einräumen
    if args.sell and c.alive:
        goto(*CHU_HAI)
        c.act("fish:sell")

    c.log("=" * 50)
    c.log(f"Würfe: {stats['casts']}  Fänge: {stats['caught']}  Verpasst: {stats['missed']}  "
          f"Positionskorrekturen vom Server: {c.corrections}")
    if stats["value"]:
        c.log(f"Geschätzter Wert: {stats['value']:,} đ")
    for name, n in sorted(stats["fish"].items(), key=lambda x: -x[1]):
        c.log(f"  {name}: {n}")
    if keeper.summary():
        c.log(keeper.summary())
