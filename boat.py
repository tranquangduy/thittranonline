"""
boat.py – Mit dem Boot hinausfahren und Netze auswerfen (Nghề ra khơi đánh cá).

Ablauf:
  1. Zu Bác Lâm am Hafen laufen (x 62, z -71.6)   -> act boat:start   (Level ≥ 2, 10 Energie)
  2. Server setzt dich ins Boot am Anleger (dock x 51.5, z -82) – kommt als 'pos'
  3. Zum Fanggrund fahren (move-Pakete mit a=7, max. SEA.SPEED = 10 m/s)
  4. Anhalten -> act boat:cast -> {ms}  ·  ms warten (SEA.NET_MS 4000) -> act boat:haul
     Während das Netz draußen ist nicht mehr als SEA.NET_MOVE = 2.5 m bewegen, sonst ist der Fang weg.
  5. Wiederholen, bis Laderaum voll (SEA.HOLD = 20) oder Energie leer (3 pro Netz)
  6. Zurück zum Anleger (≤ DOCK_REACH 12 m) -> act boat:end {keep?}
     Die Fangflotte kauft zu 65 % des Marktpreises; mit keep=true bleiben bis zu 50 % im Korb.

Fanggründe aus /shared/sea.js (FISHING_GROUNDS):
  ganbo    Bãi cá gần bờ             x  22, z -112, r 12, 2–3 Fische/Netz
  ransanho Rạn san hô phía tây       x -95, z -132, r 12, 2–4, seltener Fang +1
  xakhoi   Ngư trường xa khơi        x 125, z -152, r 14, 3–5, seltener Fang +2
  (Viễn dương / DEEP_SEA braucht eine Lizenz und wird hier nicht angefahren)
Bei Wetter 'drizzle' (raue See) lässt der Server keine Ausfahrt zu.
"""
import random
import time

from tt_client import ANIM_BOAT, ANIM_WALK, log

BAC_LAM = (61.0, -71.0)          # kurz vor dem NPC
DOCK = (51.5, -82.0)
OPEN_WATER = (51.5, -100.0)      # erst gerade raus, damit der Steg (x 56.2–61.8, z > -96) umfahren wird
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


def run(c, args):
    tx, tz = GROUNDS[args.ground]
    speed = min(args.boat_speed, 10.0)
    trips = 0
    total = {"nets": 0, "fish": 0, "failed": 0}

    try:
        while c.alive and (not args.trips or trips < args.trips):
            # ---- 1. Boot holen ----
            if not boat_state(c):
                if not c.ensure_energy(START_ENERGY + NET_ENERGY + args.min_energy,
                                       args.food, args.refill_to, args.eat):
                    log(f"Zu wenig Energie für eine Ausfahrt ({c.energy()}). Stopp.")
                    break
                log("Laufe zu Bác Lâm …")
                c.travel(*BAC_LAM, WALK_SPEED, ANIM_WALK)
                if not c.act("boat:start"):
                    break
                time.sleep(1.0)  # auf 'pos' / 'you' mit Boot warten
                if not boat_state(c):
                    log("Kein Boot im Spielstand – Abbruch.")
                    break

            # ---- 2./3. Rausfahren ----
            log(f"Fahre zum Fanggrund '{args.ground}' ({tx}, {tz}) mit {speed} m/s …")
            c.travel(*OPEN_WATER, speed, ANIM_BOAT)
            c.travel(tx + random.uniform(-3, 3), tz + random.uniform(-3, 3), speed, ANIM_BOAT)

            # ---- 4./5. Netze ----
            fails = 0
            while c.alive:
                b = boat_state(c)
                count = b.get("count") or 0
                cap = args.hold or HOLD
                if count >= cap:
                    log(f"Laderaum voll ({count}).")
                    break
                # Auf dem Boot essen; lehnt der Server das ab, fährt der Bot zurück.
                if not c.ensure_energy(NET_ENERGY + args.min_energy, args.food, args.refill_to, args.eat):
                    log(f"Energie zu niedrig ({c.energy()}), fahre zurück.")
                    break
                r = c.act("boat:cast")
                if not r:
                    fails += 1
                    total["failed"] += 1
                    if fails >= 3:
                        log("Netz wird mehrfach abgelehnt – fahre zurück.")
                        break
                    time.sleep(2)
                    continue
                fails = 0
                wait = (r.get("ms") or 4000) / 1000 + args.haul_offset / 1000
                log(f"Netz ausgeworfen, ziehe ein nach {wait:.1f} s …")
                c.send_pos(ANIM_BOAT)
                time.sleep(max(0, wait))
                h = c.act("boat:haul")
                total["nets"] += 1
                if h:
                    time.sleep(0.3)
                    nb = boat_state(c)
                    got = (nb.get("count") or 0) - count
                    total["fish"] += max(0, got)
                    log(f"  -> +{got} Fang · Laderaum {nb.get('count')}/{cap} · Wert ~{(nb.get('value') or 0):,} đ")
                time.sleep(args.pause + random.uniform(0, args.jitter))

            # ---- 6. Zurück und verkaufen ----
            log("Fahre zurück zum Anleger …")
            c.travel(*OPEN_WATER, speed, ANIM_BOAT)
            c.travel(*DOCK, speed, ANIM_BOAT)
            time.sleep(0.5)
            if c.act("boat:end", **({"keep": True} if args.keep else {})):
                trips += 1
                log(f"Ausfahrt {trips} abgeschlossen.")
            else:
                log("Anlegen fehlgeschlagen – Abbruch.")
                break
            time.sleep(1.0)
    except KeyboardInterrupt:
        log("Abbruch durch Benutzer. Das Boot bleibt draußen – beim nächsten Start fährt der Bot erst zurück.")

    log("=" * 50)
    log(f"Ausfahrten: {trips}  Netze: {total['nets']}  Fische: {total['fish']}  "
        f"abgelehnte Netze: {total['failed']}  Positionskorrekturen: {c.corrections}")
