#!/usr/bin/env python3
"""
bot.py – Pentest-/Automatisierungs-Client für Thị Trấn Bình Minh.

  python bot.py pier  [Optionen]   Angeln am Steg
  python bot.py boat  [Optionen]   Mit dem Boot rausfahren und Netze auswerfen
"""
import argparse
import os
import sys

from tt_client import GameClient, log
import boat
import pier


def load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def main():
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--url", default=os.environ.get("TT_URL", "https://thitranonline.com"))
    common.add_argument("--token", default=os.environ.get("TT_TOKEN"), help="Session-Token (oder TT_TOKEN in .env)")
    common.add_argument("--min-energy", type=int, default=0, help="Energie-Reserve, die nicht verbraucht wird")
    common.add_argument("--pause", type=float, default=1.0, help="Pause zwischen Aktionen in s")
    common.add_argument("--jitter", type=float, default=0.8, help="zufällige Zusatzpause in s")
    common.add_argument("--debug", action="store_true", help="alle Server-Events ausgeben")
    common.add_argument("--no-eat", dest="eat", action="store_false",
                        help="bei wenig Energie NICHT automatisch essen")
    common.add_argument("--food", default="banh_mi",
                        help="Item-ID zum Essen (Standard banh_mi = Bánh mì thịt, +25 Energie)")
    common.add_argument("--refill-to", type=int, default=90, help="so lange essen, bis diese Energie erreicht ist")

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
    sb.add_argument("--keep", action="store_true", help="beim Anlegen bis zu 50 %% der Fische behalten")
    sb.add_argument("--boat-speed", type=float, default=8.0, help="m/s, Server-Maximum 10. Pentest: höher setzen")
    sb.add_argument("--haul-offset", type=int, default=150,
                    help="ms relativ zur Netzzeit. Pentest: -3000 = zu früh einholen")

    args = p.parse_args()
    if not args.token:
        sys.exit("Kein Token. Trage TT_TOKEN in .env ein oder nutze --token.")

    c = GameClient(args.url, args.token, debug=args.debug)
    try:
        c.connect()
        (pier if args.mode == "pier" else boat).run(c, args)
    except RuntimeError as e:
        log("Fehler:", e)
    finally:
        c.close()


if __name__ == "__main__":
    main()
