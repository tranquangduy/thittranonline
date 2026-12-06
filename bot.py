#!/usr/bin/env python3
"""
bot.py – Pentest-/Automatisierungs-Client für Thị Trấn Bình Minh.

Ein Account:
  python bot.py pier  [Optionen]     Angeln am Steg
  python bot.py boat  [Optionen]     Mit dem Boot rausfahren, Netze auswerfen, behaltene Fische verpacken
  python bot.py cage  [Optionen]     Lồng bè (Đảo Hải Ngọc): Tôm hùm einsetzen, ernten, Miete verlängern
  python bot.py stall [Optionen]     Nur die eigene Sạp chợ betreuen: auffüllen, Preise, Kasse, verlängern
  Jeder Modus kann mit --stall <ID> nebenbei die Sạp betreuen.

Mehrere Accounts (parallel, je ein Thread):
  python bot.py fleet boat --ground xakhoi --keep --trips 0
      Startet ALLE Accounts aus der .env (TT_TOKEN_1, TT_TOKEN_2, …) mit diesem
      Standard-Modus und diesen Standard-Optionen. Pro Account lässt sich das
      über TT_MODE_<n> / TT_ARGS_<n> in der .env einzeln überschreiben.
"""
import argparse
import os
import re
import shlex
import sys
import threading
import time

import boat
import cage
import packing
import pier
import stall
from tt_client import STOP, GameClient, log


def load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def pack_arg(value):
    """--pack schon beim Einlesen prüfen (sonst würde run_one den Fehler als Verbindungsabbruch behandeln)."""
    try:
        packing.parse_packs(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def prices_arg(value):
    try:
        stall.parse_prices(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--url", default=os.environ.get("TT_URL", "https://thitranonline.com"))
    common.add_argument("--token", default=os.environ.get("TT_TOKEN"), help="Session-Token (oder TT_TOKEN in .env)")
    common.add_argument("--min-energy", type=int, default=0, help="Energie-Reserve, die nicht verbraucht wird")
    common.add_argument("--pause", type=float, default=1.0, help="Pause zwischen Aktionen in s")
    common.add_argument("--jitter", type=float, default=0.8, help="zufällige Zusatzpause in s")
    common.add_argument("--debug", action="store_true", help="alle Server-Events ausgeben")
    common.add_argument("--no-eat", dest="eat", action="store_false",
                        help="bei wenig Energie NICHT automatisch essen")
    common.add_argument("--food", default="ca_tuoi,alles",
                        help="Was gegessen wird, mehrere mit Komma in Reihenfolge. Standard ca_tuoi,alles: "
                             "Khay cá tươi (+20; fehlt sie, wird sie aus Fischen im Korb verpackt), danach "
                             "alles andere Essbare im Inventar, das Günstigste zuerst. Nur Khay: --food ca_tuoi")
    common.add_argument("--refill-to", type=int, default=90, help="so lange essen, bis diese Energie erreicht ist")
    common.add_argument("--pack", default=None, type=pack_arg,
                        help="Fische im Korb verpacken: all, none oder Komma-Liste aus ca_tuoi (Đóng khay cá tươi), "
                             "muc_tuoi (Đóng khay mực ống), hai_san_cao_cap (Đóng thùng hải sản đại dương). "
                             "Standard: boat = all, pier/cage = none")
    common.add_argument("--min-money", type=int, default=0, help="Geld-Reserve, die nicht ausgegeben wird")
    common.add_argument("--stall", default=None,
                        help="Sạp chợ nebenbei betreuen: ID (z. B. C1, HN_C1) oder auto (= die eigene). "
                             "Standard: aus (im Modus stall: auto)")
    common.add_argument("--stall-prices", default=stall.DEFAULT_PRICES, type=prices_arg,
                        help="Waren und Preise für die Sạp, Reihenfolge = Priorität (Standard %(default)s; 40k geht auch)")
    common.add_argument("--stall-kind", default="hai_san", choices=list(stall.KINDS),
                        help="Art der Sạp, falls der Bot sie neu mieten muss (Standard hai_san)")
    common.add_argument("--no-stall-renew", dest="stall_renew", action="store_false",
                        help="Sạp nicht automatisch verlängern")
    common.add_argument("--no-stall-rent", dest="stall_rent", action="store_false",
                        help="Sạp nicht neu mieten, wenn sie frei ist")
    common.add_argument("--max-reconnect", type=int, default=0,
                        help="max. Neuverbindungen nach Abbruch (0 = unbegrenzt)")

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)

    sp = sub.add_parser("pier", parents=[common], help="Angeln am Steg")
    sp.add_argument("--spot", type=int, default=0, choices=range(4), help="Angelplatz 0–3")
    sp.add_argument("--max-casts", type=int, default=0, help="0 = bis Köder/Energie leer")
    sp.add_argument("--buy-bait", action="store_true", help="bei 0 Ködern bei Chú Hải nachkaufen")
    sp.add_argument("--bait-packs", type=int, default=1, help="Packungen pro Kauf (à 10 Köder)")
    sp.add_argument("--sell", action="store_true", help="am Ende alle Fische bei Chú Hải verkaufen")
    sp.add_argument("--hook-offset", type=int, default=200,
                    help="ms relativ zum Biss. Pentest: -2000 = zu früh, 3000 = zu spät")

    sb = sub.add_parser("boat", parents=[common], help="Mit dem Boot Netze auswerfen")
    sb.add_argument("--ground", choices=list(boat.GROUNDS), default="ganbo", help="Fanggrund")
    sb.add_argument("--trips", type=int, default=1, help="Anzahl Ausfahrten (0 = bis Energie leer)")
    sb.add_argument("--hold", type=int, default=0, help="früher umkehren, z. B. bei 10 Fischen (0 = voll, 20)")
    sb.add_argument("--keep", action="store_true", help="beim Anlegen bis zu 50%% der Fische behalten")
    sb.add_argument("--boat-speed", type=float, default=8.0, help="m/s, Server-Maximum 10. Pentest: höher setzen")
    sb.add_argument("--haul-offset", type=int, default=150,
                    help="ms relativ zur Netzzeit. Pentest: -3000 = zu früh einholen")
    sb.add_argument("--weather-wait", type=float, default=30,
                    help="Sekunden warten bei rauer See, dann neuer Startversuch (statt abzubrechen)")

    sc = sub.add_parser("cage", parents=[common], help="Lồng bè: Giống thả, ernten, Miete verlängern")
    sc.add_argument("--cage", default="", help="LB1–LB10 (Standard: der eigene gemietete Lồng bè)")
    sc.add_argument("--recipe", choices=list(cage.RECIPES), default="tomhum",
                    help="tomhum (90.000đ → 3 Tôm hùm), cua, hau (braucht Sò điệp), rong")
    sc.add_argument("--qty", type=int, default=cage.MAX_QTY, help="Lứa pro Mẻ (1–4)")
    sc.add_argument("--batches", type=int, default=0, help="Anzahl Mẻ (0 = endlos)")
    sc.add_argument("--renew-days", type=float, default=1.9,
                    help="so viele Spieltage vor Ablauf verlängern (Server erlaubt höchstens 2; 1 Tag = 12 min)")
    sc.add_argument("--no-renew", dest="renew", action="store_false", help="Miete nicht automatisch verlängern")
    sc.add_argument("--no-rent", dest="rent", action="store_false",
                    help="den Platz NICHT neu mieten, wenn er frei ist (z. B. nach verpasster Verlängerung)")
    sub.add_parser("stall", parents=[common], help="Nur die Sạp chợ betreuen (an der Sạp stehen, auffüllen, verlängern)")
    return p


MODES = {"pier": pier, "boat": boat, "cage": cage, "stall": stall}


def run_one(args):
    """Verbindet einen Account und fährt seinen Modus. Reißt die Verbindung ab, wird
    automatisch eine neue Sitzung aufgebaut und weitergemacht (ein laufendes Boot
    übernimmt boat.run von selbst). Beendet sich bei regulärem Ende, bei STOP (Strg+C),
    beim Kick oder bei ungültigem Token."""
    label = getattr(args, "label", "")
    attempts = 0
    while not STOP.is_set():
        c = GameClient(args.url, args.token, debug=args.debug, label=label)
        try:
            c.connect()
            attempts = 0  # erfolgreiche Verbindung: Reconnect-Zähler zurücksetzen
            MODES[args.mode].run(c, args)
            # Noch verbunden = regulär fertig (Energie/Köder leer). Sonst ist die
            # Verbindung still abgerissen -> unten reconnecten.
            if c.sio.connected or c.kicked or STOP.is_set():
                return
            c.log("Verbindung während des Laufs verloren.")
        except Exception as e:  # Verbindungsabbruch o. Ä. – gleich reconnecten
            msg = repr(e)
            c.log("Verbindung/Lauf unterbrochen:", msg)
            if c.kicked or "unauthorized" in msg.lower():
                c.log("Konto woanders angemeldet oder Token ungültig – kein Reconnect.")
                return
        finally:
            c.close()
        if STOP.is_set():
            return
        attempts += 1
        if args.max_reconnect and attempts > args.max_reconnect:
            log(f"Mehr als {args.max_reconnect} Reconnects gescheitert – Stopp.", label=label)
            return
        wait = min(30.0, 3.0 * attempts)  # sanfter Backoff bis 30 s
        log(f"Neuverbindung in {wait:.0f}s (Versuch {attempts}) …", label=label)
        waited = 0.0
        while not STOP.is_set() and waited < wait:
            time.sleep(0.5)
            waited += 0.5


# ---------- Fleet: mehrere Accounts aus der .env ----------
def collect_accounts(default_mode, default_args):
    """Liest TT_TOKEN_<n> aus der Umgebung. Pro Account optional TT_MODE_<n>,
    TT_ARGS_<n> (eigene Optionen) und TT_LABEL_<n> (Name im Log)."""
    nums = sorted({int(m.group(1)) for k in os.environ
                   for m in [re.fullmatch(r"TT_TOKEN_(\d+)", k)] if m})
    accounts = []
    for n in nums:
        token = os.environ.get(f"TT_TOKEN_{n}")
        if not token:
            continue
        mode = os.environ.get(f"TT_MODE_{n}") or default_mode
        args = os.environ.get(f"TT_ARGS_{n}")
        if args is None:
            # Die Standard-Optionen der Befehlszeile passen nur zum Standard-Modus
            # (z. B. --ground gibt es bei cage nicht) – sonst ohne Optionen starten.
            args = default_args if mode == default_mode else ""
        # Sạp chợ pro Account: TT_STALL_<n>=C1, TT_STALL_PRICES_<n>=ca_tuoi=28000,…
        if os.environ.get(f"TT_STALL_{n}"):
            args += " --stall " + shlex.quote(os.environ[f"TT_STALL_{n}"])
        if os.environ.get(f"TT_STALL_PRICES_{n}"):
            args += " --stall-prices " + shlex.quote(os.environ[f"TT_STALL_PRICES_{n}"])
        accounts.append({
            "token": token,
            "label": os.environ.get(f"TT_LABEL_{n}", f"acc{n}"),
            "mode": mode,
            "args": args,
        })
    return accounts


def run_fleet(accounts):
    parser = build_parser()
    threads = []
    seen = set()
    for acc in accounts:
        if acc["token"] in seen:
            log(f"Token von {acc['label']} doppelt – übersprungen (sonst kickt der Account sich selbst).")
            continue
        seen.add(acc["token"])
        argv = [acc["mode"], *shlex.split(acc["args"])]
        try:
            a = parser.parse_args(argv)
        except SystemExit:
            log(f"Ungültige Optionen für {acc['label']}: {acc['mode']} {acc['args']}")
            continue
        a.token = acc["token"]
        a.label = acc["label"]
        t = threading.Thread(target=run_one, args=(a,), name=acc["label"], daemon=True)
        threads.append(t)
        t.start()
        time.sleep(1.5)  # Verbindungen staffeln, nicht alle gleichzeitig

    if not threads:
        log("Kein Account gestartet.")
        return
    log(f"{len(threads)} Account(s) gestartet. Strg+C beendet alle.")
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(0.5)
    except KeyboardInterrupt:
        log("Stoppe alle Accounts … (sie fahren noch zu Ende / verkaufen)")
        STOP.set()
        for t in threads:
            t.join(timeout=25)
    log("Fleet beendet.")


def main():
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    argv = sys.argv[1:]

    if argv and argv[0] == "fleet":
        rest = argv[1:]
        if not rest or rest[0] not in MODES:
            sys.exit("Nutzung: bot.py fleet <boat|pier|cage|stall> [Standard-Optionen]")
        default_mode = rest[0]
        default_args = " ".join(shlex.quote(x) for x in rest[1:])
        accounts = collect_accounts(default_mode, default_args)
        if not accounts:
            sys.exit("Keine Accounts in der .env gefunden. Trage TT_TOKEN_1, TT_TOKEN_2, … ein.")
        run_fleet(accounts)
        return

    args = build_parser().parse_args(argv)
    if not args.token:
        sys.exit("Kein Token. Trage TT_TOKEN in .env ein oder nutze --token.")
    args.label = ""
    run_one(args)


if __name__ == "__main__":
    main()
