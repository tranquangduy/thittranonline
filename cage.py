"""
cage.py – Lồng bè auf Đảo Hải Ngọc (Khu nuôi lồng bè, Cô Tư): Giống thả, ernten, nachsetzen, Miete verlängern.

Ablauf (Endlosschleife, bis Strg+C oder Geld fehlt; ohne Energie/Essen wartet der Bot und verlängert weiter):
  1. An den eigenen Lồng bè laufen (Stehplatz "front", Reichweite CAGE_TERMS.REACH = 3 m)
  2. Leer             -> act ls:shop:process {shop, kind: 'longbe', recipe, qty}   (z. B. 4 Lứa Tôm hùm = 360.000đ)
  3. Fertig           -> act ls:shop:collect {shop}   (Tôm hùm / Cua landen im Fischkorb, Ngọc trai in mats, Rong nho im Inventar)
  4. Miete läuft aus  -> act ls:shop:renew {shop}     (90.000đ für +7 Spieltage, erst in den letzten 2 Spieltagen erlaubt)
  5. Platz frei       -> act ls:shop:rent {shop}      (nur den mit --cage gewählten Platz, außer --no-rent)
  Essen: Standard Khay cá tươi (--food ca_tuoi), packt fehlende aus passenden Fischen im Korb.
  Optional --pack hai_san_cao_cap: geerntete Tôm hùm gleich zu Hải sản đại dương verpacken
  (15.000đ + 5 Energie pro Thùng).

Daten aus /shared/townlife.js (CAGE_TERMS, CAGES, CAGE_MACHINE) und /shared/world-map.js (islePoint):
  RENT 90.000đ · TERM_DAYS 7 · RENEW_DAYS 2 · GRACE_DAYS 1 · REACH 3.0 · max. 4 Lứa pro Mẻ
  Spielzeit: 2 Spielminuten pro echter Sekunde -> 1 Spieltag = 12 min, Miete 7 Tage = 84 min,
  Verlängerungsfenster 2 Tage = 24 min. Die Lứa einer Mẻ laufen nacheinander: 4 × 480 Spielminuten
  (mit Đê chắn sóng −20 %) ≈ 1.536 Spielminuten ≈ 12,8 echte Minuten.
Zustand: you.lamson.shops[<LBx>] = {owner, name, since, until, longbe: {recipe, qty, out, readyAt} | null}
         kommt mit 'you' und als Teil-Update 'ls'.
"""
import math
import random
import time

import packing
import stall
from tt_client import ANIM_IDLE, ANIM_WALK, GAME_MIN_PER_SEC

RENT = 90000
TERM_DAYS = 7
RENEW_DAYS = 2      # Server erlaubt Verlängern erst, wenn until - clock <= 2 Spieltage
GRACE_DAYS = 1      # nach Ablauf noch 1 Spieltag zum Verlängern / Ernten
REACH = 3.0
MAX_QTY = 4
WALK_SPEED = 4.0
DAY = 1440          # Spielminuten pro Spieltag

# Rezepte (CAGE_MACHINE.recipes). cost/energy jeweils pro Lứa.
RECIPES = {
    "tomhum": {"name": "Tôm hùm", "cost": 90000, "energy": 2, "minutes": 480, "bag": "fish", "item": "tom_hum", "per": 3},
    "cua":    {"name": "Cua biển", "cost": 55000, "energy": 2, "minutes": 360, "bag": "fish", "item": "cua_bien", "per": 3},
    "hau":    {"name": "Ngọc trai", "cost": 45000, "energy": 2, "minutes": 360, "bag": "mats", "item": "ngoc_trai", "per": 2,
               "needs": ("so_diep", 2)},
    "rong":   {"name": "Rong nho", "cost": 20000, "energy": 1, "minutes": 240, "bag": "inv", "item": "rong_nho", "per": 4},
}

# Đảo Hải Ngọc liegt in derselben Welt wie Bình Minh, aber um 180° gedreht:
# isleToWorld(x, z) = (168 − x, −340 − z)   (shared/world-map.js ISLE_ORIGIN)
ISLE_ORIGIN = (168.0, -340.0)
ISLAND_BOUNDS = (ISLE_ORIGIN[0] - 175, ISLE_ORIGIN[0] + 175, ISLE_ORIGIN[1] - 132, ISLE_ORIGIN[1] + 165)


def _isle_to_world(x, z):
    return ISLE_ORIGIN[0] - x, ISLE_ORIGIN[1] - z


def _cages():
    out = {}
    for i in range(10):
        x, z = -168 - (i % 2) * 10, -20 + (i // 2) * 18   # Lồng-Mitte, Inselkoordinaten
        out[f"LB{i + 1}"] = {"center": _isle_to_world(x, z), "front": _isle_to_world(x + 5, z)}
    return out


CAGES = _cages()   # z. B. LB5: front (331, -356)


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
    """Spielminuten -> 'X Tage Y h (≈ Z min echt)'."""
    game_min = max(0, game_min)
    real = game_min / GAME_MIN_PER_SEC / 60
    d, h = int(game_min // DAY), int(game_min % DAY // 60)
    txt = f"{d} Tg {h} h" if d else f"{h} h {int(game_min % 60)} min"
    return f"{txt} (≈ {real:.0f} min echt)"


def have_of(c, bag, item):
    return int(((c.you or {}).get(bag) or {}).get(item) or 0)


def goto_cage(c, cid):
    fx, fz = CAGES[cid]["front"]
    if math.hypot(fx - c.x, fz - c.z) <= REACH - 1.0:
        return True
    if not on_island(c):
        c.log(f"Du bist nicht auf Đảo Hải Ngọc (Position {c.x:.0f}, {c.z:.0f}). "
              "Fahr einmal im Browser mit der Tàu cao tốc rüber – danach bleibt die Position gespeichert.")
        return False
    c.log(f"Laufe zum Lồng bè {cid} ({fx:.1f}, {fz:.1f}) …")
    c.travel(fx, fz, WALK_SPEED, ANIM_WALK)
    return math.hypot(fx - c.x, fz - c.z) <= REACH - 0.5


def plan_qty(c, args, rec):
    """Wie viele Lứa sind mit Geld, Material und Energie drin? (0 = keine)"""
    qty = max(1, min(MAX_QTY, args.qty))
    qty = min(qty, max(0, (c.money() - args.min_money) // rec["cost"]))
    if rec.get("needs"):
        item, per = rec["needs"]
        qty = min(qty, have_of(c, "mats", item) // per)
    return int(qty)


def run(c, args):
    rec = RECIPES[args.recipe]
    stats = {"batches": 0, "collected": 0, "spent": 0, "renewals": 0}
    renew_at = min(max(args.renew_days, 0.05), RENEW_DAYS)  # in Spieltagen vor Ablauf
    last_renew_try = 0.0
    last_ping = time.monotonic()
    wait_key = None  # damit "Warte …" / "abgelaufen" nur einmal pro Zustand geloggt wird
    packs = packing.parse_packs(args.pack, default="none")
    packed = {}
    keeper = stall.Keeper(c, args)  # Sạp chợ nebenbei (--stall / TT_STALL_<n>)

    def idle(seconds):
        """In Häppchen warten, damit 'ls'-Updates und Strg+C greifen; ab und zu Position melden.
        Mit Sạp: in der Wartezeit an der Sạp stehen (mehr Kunden), auffüllen, Kasse leeren."""
        nonlocal last_ping
        end = time.monotonic() + seconds  # der Weg zur Sạp zählt zur Wartezeit
        keeper.service(stay=True)
        while c.alive and time.monotonic() < end:
            c.sleep(min(5.0, end - time.monotonic()))
            if time.monotonic() - last_ping > 45:
                c.send_pos(ANIM_IDLE)
                last_ping = time.monotonic()

    # Spielzeit abwarten (kommt mit init bzw. 'clock')
    for _ in range(20):
        if c.clock_now() is not None or not c.alive:
            break
        time.sleep(0.5)
    if c.clock_now() is None:
        c.log("Keine Spielzeit vom Server erhalten – Abbruch.")
        return

    cid = (args.cage or "").upper() or find_my_cage(c)
    if not cid:
        c.log("Du hast keinen Lồng bè gemietet. Mit --cage LB1…LB10 einen Platz wählen (wird gemietet, wenn frei).")
        return
    if cid not in CAGES:
        c.log(f"Unbekannter Lồng bè {cid} (gültig: LB1–LB10).")
        return
    c.log(f"Lồng bè {cid} · Rezept '{args.recipe}' ({rec['name']}) · {args.qty} Lứa pro Mẻ · "
          f"verlängern {renew_at:g} Spieltage vor Ablauf" + ("" if args.renew else " (aus)"))
    c.log("Essen: " + packing.menu_text(args) + " · Verpacken nach der Ernte: "
          + (", ".join(packing.FISH_PACKS[p]["label"] for p in packs) or "aus"))

    if not goto_cage(c, cid):
        if keeper.enabled and c.alive:
            c.log("Lồng bè nicht erreichbar – der Bot betreut nur die Sạp.")
            stall.keep(c, keeper)
        return

    try:
        while c.alive:
            now = c.clock_now()
            s = shops(c).get(cid)

            # ---- Platz gehört uns nicht (mehr) ----
            if not s or s.get("owner") != my_id(c):
                if s:
                    c.log(f"{cid} ist an {s.get('name')} vermietet (noch {fmt_left(s.get('until', 0) - now)}). Stopp.")
                    break
                if not args.rent:
                    c.log(f"{cid} ist nicht (mehr) gemietet. Stopp. (ohne --no-rent mietet der Bot ihn neu)")
                    break
                if c.money() - args.min_money < RENT:
                    c.log(f"Zu wenig Geld zum Mieten ({c.money():,}đ). Stopp.")
                    break
                if not goto_cage(c, cid):
                    break
                if c.act("ls:shop:rent", shop=cid):
                    stats["spent"] += RENT
                    c.log(f"{cid} für {RENT:,}đ gemietet ({TERM_DAYS} Spieltage).")
                    c.sleep(1.0)
                    continue
                c.log("Mieten abgelehnt. Stopp.")
                break

            until = s.get("until") or 0
            left = until - now

            # ---- Miete verlängern ----
            if args.renew and left <= renew_at * DAY and time.monotonic() - last_renew_try > 20:
                last_renew_try = time.monotonic()
                if c.money() - args.min_money < RENT:
                    c.log(f"Miete läuft in {fmt_left(left)} ab, aber zu wenig Geld zum Verlängern ({c.money():,}đ).")
                elif goto_cage(c, cid) and c.act("ls:shop:renew", shop=cid, quiet=True):
                    stats["renewals"] += 1
                    stats["spent"] += RENT
                    c.sleep(1.0)
                    s = shops(c).get(cid) or s
                    c.log(f"Miete verlängert ({RENT:,}đ) – läuft jetzt noch {fmt_left((s.get('until') or 0) - c.clock_now())}.")
                    continue
                else:
                    c.log(f"Verlängern abgelehnt: {c.last_error} – neuer Versuch in 20 s.")

            job = s.get("longbe")

            # ---- Ernten ----
            if job and (job.get("readyAt") or 0) <= now:
                if not goto_cage(c, cid):
                    break
                out_rec = RECIPES.get(job.get("recipe"), rec)
                before = have_of(c, out_rec["bag"], out_rec["item"])
                if c.act("ls:shop:collect", shop=cid):
                    c.sleep(0.8)
                    got = have_of(c, out_rec["bag"], out_rec["item"]) - before
                    got = got if got > 0 else (job.get("out") or 0)
                    stats["collected"] += got
                    c.log(f"Geerntet: +{got} {out_rec['name']} (jetzt {have_of(c, out_rec['bag'], out_rec['item'])}).")
                    if packs:
                        # Energie für die nächste Mẻ übrig lassen
                        reserve = rec["energy"] * max(1, min(MAX_QTY, args.qty)) + args.min_energy
                        for pid, n in packing.pack_all(c, args, packs, reserve).items():
                            packed[pid] = packed.get(pid, 0) + n
                else:
                    c.sleep(5)
                continue

            # ---- Neue Mẻ einsetzen ----
            if not job:
                if args.batches and stats["batches"] >= args.batches:
                    c.log(f"{args.batches} Mẻ erledigt.")
                    break
                if left <= 0:
                    # Gnadenfrist (1 Spieltag): Verlängern wird oben weiter versucht; danach ist der Platz frei
                    # und wird (ohne --no-rent) neu gemietet.
                    if not args.renew and not args.rent:
                        c.log(f"Miete abgelaufen ({cid}). Stopp.")
                        break
                    if wait_key != ("expired", until):
                        wait_key = ("expired", until)
                        c.log(f"Miete abgelaufen – Gnadenfrist noch {fmt_left(until + GRACE_DAYS * DAY - now)}.")
                    idle(20)
                    continue
                qty = plan_qty(c, args, rec)
                if qty < 1:
                    c.log(f"Zu wenig Geld/Material für 1 Lứa {rec['name']} (Geld {c.money():,}đ). Stopp.")
                    break
                need = rec["energy"] * qty + args.min_energy
                if not packing.ensure_energy(c, args, need):
                    qty = min(qty, max(0, (c.energy() - args.min_energy) // rec["energy"]))
                    if qty < 1:
                        # Nicht aufhören: sonst läuft die Miete ab. Energie regeneriert (2 pro Spielstunde
                        # beim Ausruhen), oder es landen neue Khay cá tươi / Fische im Inventar.
                        if wait_key != ("energy", until):
                            wait_key = ("energy", until)
                            c.log(f"Energie zu niedrig ({c.energy()}) und nichts zu essen – warte auf Regeneration "
                                  "oder neues Essen im Inventar (Miete wird weiter verlängert).")
                        idle(60)
                        continue
                if not goto_cage(c, cid):
                    break
                r = c.act("ls:shop:process", shop=cid, kind="longbe", recipe=args.recipe, qty=qty)
                if r:
                    stats["batches"] += 1
                    stats["spent"] += rec["cost"] * qty
                    c.sleep(0.8)
                    job = (shops(c).get(cid) or {}).get("longbe") or {}
                    ready = job.get("readyAt")
                    eta = f"fertig in {fmt_left(ready - c.clock_now())}" if ready else ""
                    c.log(f"Mẻ #{stats['batches']}: {qty} Lứa {rec['name']} eingesetzt "
                          f"({rec['cost'] * qty:,}đ) · {eta} · Energie {c.energy()}")
                else:
                    c.sleep(5)
                continue

            # ---- Warten bis zum nächsten Ereignis ----
            wake = [job.get("readyAt") or now]
            if args.renew and left > renew_at * DAY:
                wake.append(until - renew_at * DAY)
            secs = (min(wake) - now) / GAME_MIN_PER_SEC
            if secs > 30 and wait_key != (job.get("readyAt"), until):
                wait_key = (job.get("readyAt"), until)
                c.log(f"Warte {secs / 60:.1f} min (Mẻ fertig in {fmt_left((job.get('readyAt') or now) - now)}, "
                      f"Miete noch {fmt_left(left)}).")
            idle(max(1.0, min(secs + 1.0, 60.0)))
            time.sleep(random.uniform(0, args.jitter))
    except KeyboardInterrupt:
        c.log("Abbruch durch Benutzer. Die laufende Mẻ läuft im Spiel weiter.")

    c.log("=" * 50)
    c.log(f"Mẻ eingesetzt: {stats['batches']}  geerntet: {stats['collected']}  "
          f"verlängert: {stats['renewals']}×  ausgegeben: {stats['spent']:,}đ  Positionskorrekturen: {c.corrections}")
    if packed:
        c.log("Verpackt: " + ", ".join(f"{n}× {packing.FISH_PACKS[p]['name']}" for p, n in packed.items()))
    if keeper.summary():
        c.log(keeper.summary())
