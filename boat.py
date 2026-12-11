"""
boat.py – Take the boat out and cast nets (Nghề ra khơi đánh cá).

Flow:
  1. Walk to Bác Lâm at the harbor (x 62, z -71.6)   -> act boat:start   (level ≥ 2, 10 energy)
  2. The server puts you in the boat at the dock (dock x 51.5, z -82) – arrives as 'pos'
  3. Sail to the fishing ground (move packets with a=7, max. SEA.SPEED = 10 m/s)
  4. Stop -> act boat:cast -> {ms}  ·  wait ms (SEA.NET_MS 4000) -> act boat:haul
     While the net is out, do not move more than SEA.NET_MOVE = 2.5 m, otherwise the catch is lost.
  5. Repeat until the hold is full (SEA.HOLD = 20) or energy runs out (3 per net)
  6. Back to the dock (≤ DOCK_REACH 12 m) -> act boat:end {keep?}
     The fishing fleet buys at 65 % of the market price; with keep=true up to 50 % stay in the basket.
  7. Pack the fish in the basket (packing.py, act fish:pack): Đóng khay cá tươi, Đóng khay mực ống,
     Đóng thùng hải sản đại dương. Khay cá tươi is what gets eaten (default --food ca_tuoi).
  8. Every --handover-every hours (with --handover-to): walk the goods over to a Sạp account of the fleet,
     which pays --handover-pay for them, then back to Bác Lâm (handover.py).
  9. Between two trips, need ≥ --toilet-at (default 60): walk to the Nhà vệ sinh Chợ – Cảng (58, −38.5, door on the
     south side, ~30 m north of Bác Lâm) and use it (needs.py). Sickness -> take the cure if it is in the inventory.

Fishing grounds from /shared/sea.js (FISHING_GROUNDS):
  ganbo    Bãi cá gần bờ             x  22, z -112, r 12, 2–3 fish/net
  ransanho Rạn san hô phía tây       x -95, z -132, r 12, 2–4, rare catch +1
  xakhoi   Ngư trường xa khơi        x 125, z -152, r 14, 3–5, rare catch +2
  (Viễn dương / DEEP_SEA requires a license and is not visited here)
In 'drizzle' weather (rough sea) the server does not allow any trips.
"""
import random
import time

import handover
import needs
import packing
import stall
from tt_client import ANIM_BOAT, ANIM_WALK

BAC_LAM = (61.0, -71.0)          # just in front of the NPC
TOILET = needs.TOILETS["chocang"]
LEARNED = []                     # blocks found on the way to the toilet (kept for the process)
DOCK = (51.5, -82.0)
OPEN_WATER = (51.5, -100.0)      # head straight out first so the pier (x 56.2–61.8, z > -96) is avoided
GROUNDS = {
    "ganbo": (22.0, -112.0),
    "ransanho": (-95.0, -132.0),
    "xakhoi": (125.0, -152.0),
}
HOLD = 20
NET_ENERGY = 3
START_ENERGY = 10
WALK_SPEED = 4.0


def boat_state(c):
    return (c.you or {}).get("boat") or {}


# Keywords that identify a weather-related rejection (rough sea, rain, storm).
ROUGH_HINTS = ("mưa", "động", "bão", "gió", "biển")


def start_boat(c, args):
    """Gets a boat from Bác Lâm. In rough sea (server rejects because of the weather) the
    bot waits and tries again instead of giving up. True once the start has gone through."""
    while c.alive:
        if c.act("boat:start"):
            return True
        err = c.last_error or ""
        if any(h in err for h in ROUGH_HINTS):
            c.report("waiting: sea too rough")
            c.log(f"Weather too rough – waiting {args.weather_wait:.0f}s and trying again.")
            waited = 0.0
            while c.alive and waited < args.weather_wait:
                time.sleep(0.5)
                waited += 0.5
            # Eat before the next attempt if needed (only eats when necessary).
            if not packing.ensure_energy(c, args, START_ENERGY + NET_ENERGY + args.min_energy):
                c.log(f"No energy and nothing left to eat ({c.energy()}). Stopping.")
                return False
            continue
        c.log("Boat start rejected (not weather-related) – aborting.")
        return False
    return False


def relieve(c, args):
    """On land between two trips: cure a sickness from the inventory, go to the toilet when the need is high."""
    needs.cure(c, args)
    if needs.due(c, args):
        needs.use(c, TOILET, needs.walk_simple(c, handover.PORT_OBSTACLES, LEARNED))


def run(c, args):
    tx, tz = GROUNDS[args.ground]
    speed = min(args.boat_speed, 10.0)
    trips = 0
    total = {"nets": 0, "fish": 0, "failed": 0}
    packs = packing.parse_packs(args.pack, default="all")
    packed = {}
    reserve = START_ENERGY + NET_ENERGY + args.min_energy  # after packing, enough energy remains for the next trip

    keeper = stall.Keeper(c, args)  # Sạp chợ on the side (--stall / TT_STALL_<n>)
    courier = handover.Courier(c, args, getattr(args, "label", ""), reserve)  # goods to a Sạp account (--handover-to)

    def pack_basket():
        c.report("packing / Sạp / handover")
        if packs and c.alive:
            for pid, n in packing.pack_all(c, args, packs, reserve).items():
                packed[pid] = packed.get(pid, 0) + n
        # between two trips: extend / restock the Sạp / empty the till (only walks there when needed)
        if c.alive:
            keeper.service()
        # every few hours: bring the goods to the Sạp account of the fleet, then back to the boat
        if c.alive:
            courier.service()

    c.log("Packing after each trip: " + (", ".join(packing.FISH_PACKS[p]["label"] for p in packs) or "off")
          + " · Food: " + packing.menu_text(args))

    try:
        if not boat_state(c):
            pack_basket()  # whatever is still in the basket from before
        while c.alive and (not args.trips or trips < args.trips):
            # ---- 1. Get a boat ----
            if not boat_state(c):
                relieve(c, args)
                if not packing.ensure_energy(c, args, START_ENERGY + NET_ENERGY + args.min_energy):
                    c.log(f"Not enough energy for a trip ({c.energy()}). Stopping.")
                    break
                c.report("walking to Bác Lâm")
                c.log("Walking to Bác Lâm …")
                c.travel(*BAC_LAM, WALK_SPEED, ANIM_WALK)
                if not start_boat(c, args):
                    break
                time.sleep(1.0)  # wait for 'pos' / 'you' with the boat
                if not boat_state(c):
                    c.log("No boat in the game state – aborting.")
                    break

            # ---- 2./3. Sail out ----
            c.report(f"sailing out to {args.ground}")
            c.log(f"Sailing to fishing ground '{args.ground}' ({tx}, {tz}) at {speed} m/s …")
            c.travel(*OPEN_WATER, speed, ANIM_BOAT)
            c.travel(tx + random.uniform(-3, 3), tz + random.uniform(-3, 3), speed, ANIM_BOAT)

            # ---- 4./5. Nets ----
            fails = 0
            while c.alive:
                b = boat_state(c)
                count = b.get("count") or 0
                cap = args.hold or HOLD
                c.report(f"fishing · hold {count}/{cap}")
                if count >= cap:
                    c.log(f"Hold full ({count}).")
                    break
                # Eat on the boat; if the server rejects that, the bot sails back.
                if not packing.ensure_energy(c, args, NET_ENERGY + args.min_energy):
                    c.log(f"Energy too low ({c.energy()}), sailing back.")
                    break
                r = c.act("boat:cast")
                if not r:
                    fails += 1
                    total["failed"] += 1
                    if fails >= 3:
                        c.log("Net rejected repeatedly – sailing back.")
                        break
                    time.sleep(2)
                    continue
                fails = 0
                wait = (r.get("ms") or 4000) / 1000 + args.haul_offset / 1000
                c.log(f"Net cast, hauling in after {wait:.1f} s …")
                c.send_pos(ANIM_BOAT)
                time.sleep(max(0, wait))
                h = c.act("boat:haul")
                total["nets"] += 1
                if h:
                    time.sleep(0.3)
                    nb = boat_state(c)
                    got = (nb.get("count") or 0) - count
                    total["fish"] += max(0, got)
                    c.log(f"  -> +{got} catch · hold {nb.get('count')}/{cap} · value ~{(nb.get('value') or 0):,} đ")
                time.sleep(args.pause + random.uniform(0, args.jitter))

            # ---- 6. Return and sell ----
            c.report("sailing back to the dock")
            c.log("Sailing back to the dock …")
            c.travel(*OPEN_WATER, speed, ANIM_BOAT)
            c.travel(*DOCK, speed, ANIM_BOAT)
            time.sleep(0.5)
            if c.act("boat:end", **({"keep": True} if args.keep else {})):
                trips += 1
                c.log(f"Trip {trips} completed.")
                c.report(boat=f"{trips} trip{'s' if trips != 1 else ''} · {total['fish']} fish")
            else:
                c.log("Docking failed – aborting.")
                break
            time.sleep(1.0)

            # ---- 7. Pack the fish in the basket ----
            pack_basket()
    except KeyboardInterrupt:
        c.log("Aborted by user. The boat stays out at sea – on the next start the bot sails back first.")

    c.log("=" * 50)
    c.log(f"Trips: {trips}  Nets: {total['nets']}  Fish: {total['fish']}  "
          f"Rejected nets: {total['failed']}  Position corrections: {c.corrections}")
    if packed:
        c.log("Packed: " + ", ".join(f"{n}× {packing.FISH_PACKS[p]['name']}" for p, n in packed.items()))
    if keeper.summary():
        c.log(keeper.summary())
    if courier.summary():
        c.log(courier.summary())
