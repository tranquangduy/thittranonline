#!/usr/bin/env python3
"""
bot.py – Pentest/automation client for Thị Trấn Bình Minh.

Single account:
  python bot.py pier  [options]     Fishing at the pier
  python bot.py boat  [options]     Take the boat out, cast nets, pack the kept fish
  python bot.py cage  [options]     Lồng bè (Đảo Hải Ngọc): stock Tôm hùm, harvest, renew the lease
  python bot.py stall [options]     Only tend your own Sạp chợ: restock, prices, till, renew
  python bot.py mine  [options]     Mỏ Đá Quý (Ga Lâm Sơn): renew Giấy phép KS, dig Đá quý thô / Đất sét đỏ,
                                    have Anh Tuấn cut rings and fire Bình gốm
  python bot.py farm  [options]     Ruộng thuê (Bình Minh): rent a plot, plant / water / harvest the 6 beds
  python bot.py bee   [options]     Tổ ong rừng (Ga Lâm Sơn): take honey from the hives, have Cô Hương bottle it
  python bot.py wood  [options]     Rừng thông (Ga Lâm Sơn): chop the pines P1–P20 for Khúc gỗ thông, then saw
                                    them into Gỗ xẻ in a rented Xưởng (Cụm xưởng Lâm Sơn)
  python bot.py dive  [options]     Bãi lặn sò điệp (Đảo Hải Ngọc): dive for Sò điệp / Ngọc trai at V1–V8, sell them
                                    to Chị Loan; takes the ferry from Bình Minh if needed
  python bot.py pen   [options]     Chuồng gia súc (Ga Lâm Sơn): raise cattle / pigs / hill chickens, keep the pen
                                    100 % clean, renew the lease and the Giấy Kiểm dịch Thú y
  Every mode can also tend the Sạp on the side with --stall <ID>.
  In a fleet, a boat account can bring its goods to a Sạp account every few hours with --handover-to <LABEL>.

Multiple accounts (parallel, one thread each):
  python bot.py fleet boat --ground xakhoi --keep --trips 0
      Starts ALL accounts from .env (TT_TOKEN_1, TT_TOKEN_2, …) with this
      default mode and these default options. Each account can override
      them individually via TT_MODE_<n> / TT_ARGS_<n> in .env.

Other account file (instead of .env), e.g. to test one account on its own:
  python bot.py --env .env.biene fleet bee

The fleet shows a live status table (one block per account); the full log goes to logs/<account>.log.
--plain (anywhere on the command line) keeps the old scrolling log.
"""
import argparse
import os
import re
import shlex
import sys
import threading
import time

import bee
import boat
import cage
import dive
import farm
import handover
import mine
import needs
import packing
import pen
import pier
import wood
import stall
import status
import tt_client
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
    """Validate --pack while parsing (otherwise run_one would treat the error as a dropped connection)."""
    try:
        packing.parse_packs(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def list_arg(valid, what):
    """argparse type for --dig / --craft: comma list of `valid`, all or none."""
    def check(value):
        try:
            mine.parse_list(value, valid, what)
        except ValueError as e:
            raise argparse.ArgumentTypeError(str(e))
        return value
    return check


def raise_arg(value):
    try:
        pen.parse_raise(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def pines_arg(value):
    try:
        wood.parse_pines(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def workshop_arg(value):
    try:
        wood.parse_workshop(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def prices_arg(value):
    try:
        stall.parse_prices(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def range_arg(value):
    try:
        stall.parse_range(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def items_arg(value):
    try:
        handover.parse_items(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return value


def bottle_arg(value):
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a number")
    if not bee.RECIPE["use"] <= n <= bee.MAT_CAP:
        raise argparse.ArgumentTypeError(f"must be between {bee.RECIPE['use']} (one bottle) and {bee.MAT_CAP} (full bag)")
    return n


def is_on(value):
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--url", default=os.environ.get("TT_URL", "https://thitranonline.com"))
    common.add_argument("--token", default=os.environ.get("TT_TOKEN"), help="session token (or TT_TOKEN in .env)")
    common.add_argument("--min-energy", type=int, default=0, help="energy reserve that is never used up")
    common.add_argument("--pause", type=float, default=1.0, help="pause between actions in s")
    common.add_argument("--jitter", type=float, default=0.8, help="random extra pause in s")
    common.add_argument("--debug", action="store_true", help="print all server events")
    common.add_argument("--no-eat", dest="eat", action="store_false",
                        help="do NOT eat automatically when energy is low")
    common.add_argument("--food", default="ca_tuoi,any",
                        help="What to eat, several comma-separated in order of preference. Default ca_tuoi,any: "
                             "Khay cá tươi (+20; if there is none, it is packed from fish in the fish basket), then "
                             "anything else edible in the inventory, cheapest first. Khay only: --food ca_tuoi")
    common.add_argument("--refill-to", type=int, default=90, help="keep eating until this energy level is reached")
    common.add_argument("--pack", default=None, type=pack_arg,
                        help="pack fish in the fish basket: all, none or a comma list of ca_tuoi (Đóng khay cá tươi), "
                             "muc_tuoi (Đóng khay mực ống), hai_san_cao_cap (Đóng thùng hải sản đại dương). "
                             "Default: boat = all, pier/cage = none")
    common.add_argument("--min-money", type=int, default=0, help="money reserve that is never spent")
    common.add_argument("--toilet-at", type=int, default=needs.WARN, metavar="NEED",
                        help="go to the nearest toilet once the need reaches this (0–85, default %(default)s; 0 = never). "
                             "Holding it at 85+ for 5 min makes you sick (Đau bụng). Modes: dive, boat, pier, mine")
    common.add_argument("--run-speed", type=float, default=tt_client.RUN_SPEED, metavar="M/S",
                        help="run like Shift in the browser on every walk (browser: 9 m/s; default %(default)s). "
                             "Not with a cold or an urgent need; if the server keeps rejecting it the bot walks")
    common.add_argument("--no-run", dest="run_speed", action="store_const", const=0.0,
                        help="never run, always walk (4 m/s)")
    common.add_argument("--stall", default=None,
                        help="tend a Sạp chợ on the side: ID (e.g. C1, HN_C1) or auto (= your own). "
                             "Default: off (in stall mode: auto)")
    common.add_argument("--stall-prices", default=stall.DEFAULT_PRICES, type=prices_arg,
                        help="goods and prices for the Sạp, order = priority (default %(default)s; 40k works too). "
                             "With --stall-auto-price only the goods and their order count")
    common.add_argument("--stall-auto-price", action="store_true",
                        help="set the Sạp prices automatically from the stock (Sạp + inventory), the game hours "
                             "and the learned number of customers: a pile of goods -> cheaper, little -> dearer")
    common.add_argument("--stall-price-range", default=stall.DEFAULT_PRICE_RANGE, type=range_arg, metavar="MIN-MAX",
                        help="auto prices as multiples of the market value (default %(default)s; min >= 1, never below market value)")
    common.add_argument("--stall-cover", type=float, default=stall.DEFAULT_COVER, metavar="HOURS",
                        help="auto prices aim to sell the current supply within this many market hours "
                             "(default %(default)g = one market day 5:00–22:00)")
    common.add_argument("--stall-kind", default="hai_san", choices=list(stall.KINDS),
                        help="type of Sạp, in case the bot has to rent a new one (default hai_san)")
    common.add_argument("--no-stall-renew", dest="stall_renew", action="store_false",
                        help="do not renew the Sạp automatically")
    common.add_argument("--no-stall-rent", dest="stall_rent", action="store_false",
                        help="do not rent the Sạp again if it is free")
    common.add_argument("--handover-to", default=None, metavar="LABEL",
                        help="boat mode in a fleet: every --handover-every hours walk the goods to this account "
                             "(its TT_LABEL_<n>, e.g. GaCon), which pays --handover-pay for them. Default: off")
    common.add_argument("--handover-every", type=float, default=4.0, metavar="HOURS",
                        help="real hours between two handovers (default %(default)g)")
    common.add_argument("--handover-pay", type=int, default=10000, metavar="DONG",
                        help="what the receiving account pays for the whole delivery (default %(default)s; "
                             "the fisher gets 95 %% after the 5 %% trade tax)")
    common.add_argument("--handover-items", default=None, type=items_arg,
                        help="goods to hand over, at most 4 kinds. Default: what the receiver's Sạp sells "
                             "(its TT_STALL_PRICES_<n>), else ca_tuoi,muc_tuoi,hai_san_cao_cap")
    common.add_argument("--handover-keep", type=int, default=5, metavar="N",
                        help="Khay cá tươi the fisher keeps for eating (default %(default)s)")
    common.add_argument("--max-reconnect", type=int, default=0,
                        help="max. reconnects after a disconnect (0 = unlimited)")
    common.add_argument("--resume-after", type=float, default=10.0, metavar="MIN",
                        help="if a person logs into this account (the bot gets kicked), wait this many "
                             "minutes so they can play, then resume. 0 = stay stopped. Other accounts "
                             "keep working either way (default %(default)s)")

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="mode", required=True)

    sp = sub.add_parser("pier", parents=[common], help="Fishing at the pier")
    sp.add_argument("--spot", type=int, default=0, choices=range(4), help="fishing spot 0–3")
    sp.add_argument("--max-casts", type=int, default=0, help="0 = until bait/energy runs out")
    sp.add_argument("--buy-bait", action="store_true", help="buy more bait from Chú Hải when out of bait")
    sp.add_argument("--bait-packs", type=int, default=1, help="packs per purchase (10 bait each)")
    sp.add_argument("--sell", action="store_true", help="sell all fish to Chú Hải at the end")
    sp.add_argument("--hook-offset", type=int, default=200,
                    help="ms relative to the bite. Pentest: -2000 = too early, 3000 = too late")

    sb = sub.add_parser("boat", parents=[common], help="Cast nets from the boat")
    sb.add_argument("--ground", choices=list(boat.GROUNDS), default="ganbo", help="fishing ground")
    sb.add_argument("--trips", type=int, default=1, help="number of trips (0 = until energy runs out)")
    sb.add_argument("--hold", type=int, default=0, help="turn back earlier, e.g. at 10 fish (0 = full, 20)")
    sb.add_argument("--keep", action="store_true", help="keep up to 50%% of the fish when docking")
    sb.add_argument("--boat-speed", type=float, default=8.0, help="m/s, server maximum 10. Pentest: set higher")
    sb.add_argument("--haul-offset", type=int, default=150,
                    help="ms relative to the net timer. Pentest: -3000 = haul in too early")
    sb.add_argument("--weather-wait", type=float, default=30,
                    help="seconds to wait in rough seas before trying to set out again (instead of giving up)")

    sc = sub.add_parser("cage", parents=[common], help="Lồng bè: Giống thả, harvest, renew the lease")
    sc.add_argument("--cage", default="", help="LB1–LB10 (default: your own rented Lồng bè)")
    sc.add_argument("--recipe", choices=list(cage.RECIPES), default="tomhum",
                    help="tomhum (90,000đ → 3 Tôm hùm), cua, hau (needs Sò điệp), rong")
    sc.add_argument("--qty", type=int, default=cage.MAX_QTY, help="Lứa per Mẻ (1–4)")
    sc.add_argument("--batches", type=int, default=0, help="number of Mẻ (0 = endless)")
    sc.add_argument("--renew-days", type=float, default=1.9,
                    help="renew this many game days before expiry (server allows at most 2; 1 day = 12 min)")
    sc.add_argument("--no-renew", dest="renew", action="store_false", help="do not renew the lease automatically")
    sc.add_argument("--no-rent", dest="rent", action="store_false",
                    help="do NOT rent the spot again if it is free (e.g. after a missed renewal)")
    ss = sub.add_parser("stall", parents=[common], help="Only tend the Sạp chợ (stand at the Sạp, restock, renew)")
    ss.add_argument("--no-ferry", dest="stall_ferry", action="store_false",
                    help="don't take the Tàu cao tốc to a Sạp on Đảo Hải Ngọc (HN_C1–HN_C6) or back to Bình Minh")
    ss.add_argument("--stall-move", action="store_true",
                    help="if the account still rents another Sạp than --stall, give that one back first "
                         "(goods back into the bag, till into the wallet, the rest of its lease is lost)")

    sm = sub.add_parser("mine", parents=[common],
                        help="Mỏ Đá Quý Lâm Sơn: Giấy phép KS, dig Đá quý thô / Đất sét đỏ, rings and Bình gốm")
    sm.add_argument("--dig", default="gem,clay", type=list_arg(mine.GATHER, "dig"),
                    help="what to dig: gem (Đá quý thô, sometimes Kim cương thô; needs Giấy phép KS), "
                         "clay (Đất sét đỏ), all or none (default %(default)s)")
    sm.add_argument("--craft", default="kimcuong,nhan,gom", type=list_arg(mine.RECIPES, "craft"),
                    help="what Anh Tuấn makes: kimcuong (Mài nhẫn kim cương), "
                         "nhan (Mài nhẫn đá quý), gom (Nặn & nung bình gốm), all or none (default %(default)s)")
    sm.add_argument("--no-renew", dest="renew", action="store_false",
                    help="do not buy / renew the Giấy phép KS automatically (120,000đ per 14 game days)")

    sb = sub.add_parser("bee", parents=[common],
                        help="Tổ ong rừng Lâm Sơn: take honey from the hives O1–O6, have Cô Hương bottle it")
    sb.add_argument("--bottle-at", type=bottle_arg, default=bee.MAT_CAP, metavar="N",
                    help="walk to Cô Hương once the bag holds N Sáp mật ong (12 per bottle; default %(default)s = full)")

    sf = sub.add_parser("farm", parents=[common],
                        help="Ruộng thuê Bình Minh: rent a plot, plant / water / harvest the 6 beds, renew the lease")
    sf.add_argument("--plot", default=None,
                    help="plot A1-A12 (default auto: own plot, else rent a free one; A9-A12 are half price for level <= 8)")
    sf.add_argument("--crop", default="bap,dua_hau,trai_cay", type=list_arg(farm.CROPS, "crop"),
                    help="what to grow: bap, rau_cu, ca_chua, thao_moc, bi_do, dua_hau, trai_cay, all or none "
                         "(default %(default)s). A list rotates: the whole plot grows one crop, then the next")
    sf.add_argument("--mix", action="store_true",
                    help="plant the crop list all at once, round-robin per bed, instead of one crop per round")
    sf.add_argument("--no-renew", dest="renew", action="store_false",
                    help="do not renew the plot lease automatically (80,000đ / 40,000đ per 7 game days)")
    sf.add_argument("--no-rent", dest="rent", action="store_false",
                    help="do not rent a free plot (only tend a plot the account already owns)")
    sf.add_argument("--no-water", dest="water", action="store_false",
                    help="do not water (watering costs 1 energy per bed and cuts the grow time by 30%%)")

    sn = sub.add_parser("pen", parents=[common],
                        help="Chuồng gia súc Lâm Sơn: raise cattle / pigs / hill chickens, clean, TY, renew the lease")
    sn.add_argument("--pen", default="auto", metavar="CNLx",
                    help="CNL1–CNL8 (default auto: your own pen, else the nearest free one is rented)")
    sn.add_argument("--raise", dest="raise_", default="bo", type=raise_arg, metavar="LIST",
                    help="what to raise, in order of priority: bo (Bò thịt: 6 Bắp + 120,000đ -> 4 Thịt bò), "
                         "sua (Bò sữa: 4 Bắp + 40,000đ -> 6 Sữa tươi), heo (Heo bản: 5 Rau củ + 80,000đ -> 4 Thịt heo), "
                         "gado (Gà đồi: 3 Bắp + 35,000đ -> 3 Thịt gà) or all. Each batch takes the first one whose feed "
                         "and money are there (default %(default)s)")
    sn.add_argument("--qty", type=int, default=pen.MAX_QTY, choices=range(1, pen.MAX_QTY + 1),
                    help="Lứa per batch (default %(default)s)")
    sn.add_argument("--batches", type=int, default=0, help="number of batches (0 = endless)")
    sn.add_argument("--renew-days", type=float, default=1.9,
                    help="renew the lease this many game days before expiry (server allows at most 2; 1 day = 12 min)")
    sn.add_argument("--no-renew", dest="renew", action="store_false", help="do not renew the lease automatically")
    sn.add_argument("--no-rent", dest="rent", action="store_false",
                    help="do not rent a pen (only tend the pen the account already has)")
    sn.add_argument("--no-ty", dest="ty", action="store_false",
                    help="do not buy / renew the Giấy Kiểm dịch Thú y at Cô Hương (60,000đ per 14 game days, +25 %% yield)")

    sw = sub.add_parser("wood", parents=[common], help="Rừng thông Lâm Sơn: chop the pines P1–P20 for Khúc gỗ thông")
    sw.add_argument("--pines", default="all", type=pines_arg, metavar="LIST",
                    help="which pines: all (default), south (P1–P9), north (P10–P20) or a list like P1,P2,P3")
    sw.add_argument("--max-logs", type=int, default=0, metavar="N",
                    help="stop after N Khúc gỗ thông were chopped (default 0 = endless)")
    sw.add_argument("--saw-at", type=int, default=wood.MAT_CAP, choices=range(1, wood.MAT_CAP + 1), metavar="N",
                    help="walk to the Cụm xưởng and saw once the bag holds N Khúc gỗ thông (1–150, default %(default)s)")
    sw.add_argument("--workshop", default="auto", type=workshop_arg, metavar="Xn",
                    help="Xưởng for the Máy cưa xẻ gỗ: auto (own one, else X1, else the next free one; rented for "
                         "60,000đ / 7 game days), X1–X8, or none (no sawing). Default %(default)s")
    sw.add_argument("--no-renew", dest="renew", action="store_false",
                    help="do not renew the Xưởng lease automatically")

    sd = sub.add_parser("dive", parents=[common],
                        help="Bãi lặn sò điệp Hải Ngọc: dive for Sò điệp (and Ngọc trai) at V1–V8")
    sd.add_argument("--sell-at", type=int, default=None, choices=range(0, dive.MAT_CAP + 1), metavar="N",
                    help="walk to Chị Loan (ferry square, 5h–21h) and sell once the bag holds N Sò điệp "
                         "(0–150, default 150; with --pearls default 0 = never sell). Pearls are sold along with them")
    sd.add_argument("--trip-at", type=int, default=dive.MAT_CAP, choices=range(1, dive.MAT_CAP + 1), metavar="N",
                    help="with --pearls: first walk to the Lồng bè / Lán once the bag holds N Sò điệp (default %(default)s)")
    sd.add_argument("--keep", type=int, default=None, metavar="N",
                    help="Sò điệp that stay in the bag when selling (default 0; with --pearls 40)")
    sd.add_argument("--pearls", action="store_true",
                    help="pearl chain: with a full bag walk to a Lồng bè (rent it, 🦪 Nuôi hàu ngọc trai), then to a Lán "
                         "(rent it, 📿 Bàn kim hoàn: Trang sức ngọc trai), sell the Sò điệp above --keep")
    sd.add_argument("--cage", default="auto", metavar="LBn",
                    help="Lồng bè for the Hàu: auto (own one, else the first free, 90,000đ / 7 game days) or LB1–LB10")
    sd.add_argument("--shed", default="auto", metavar="Hn",
                    help="Lán for the Bàn kim hoàn: auto (own one, else the first free, 70,000đ / 7 game days) or H1–H6")
    sd.add_argument("--hau", type=int, default=4, choices=range(1, 5), metavar="N",
                    help="Lứa Hàu per Mẻ, 1–4 (45,000đ + 2 Sò điệp each, default %(default)s)")
    sd.add_argument("--no-renew", dest="renew", action="store_false",
                    help="do not renew the Lồng bè / Lán leases automatically")
    sd.add_argument("--sell-jewelry", action="store_true",
                    help="also sell the Trang sức ngọc trai to Chị Loan (210,000đ each) when selling")
    sd.add_argument("--max-dives", type=int, default=0, metavar="N", help="stop after N dives (default 0 = endless)")
    sd.add_argument("--no-ferry", dest="ferry", action="store_false",
                    help="do not take the ferry from Bình Minh to the island (stop instead)")
    return p


MODES = {"pier": pier, "boat": boat, "cage": cage, "stall": stall, "mine": mine, "farm": farm, "bee": bee, "pen": pen, "wood": wood, "dive": dive}


def _wait_stop(seconds, label=""):
    """Interruptible wait. Returns False if STOP (Ctrl+C) was set during the wait."""
    end = time.monotonic() + max(0.0, seconds)
    while not STOP.is_set() and time.monotonic() < end:
        time.sleep(0.5)
    return not STOP.is_set()


def run_one(args):
    """Connects one account and runs its mode. If the connection drops, a new session
    is set up automatically and the work continues (boat.run takes over a boat that is
    already out on its own). A kick (someone logged into this account) pauses only THIS
    account – the rest of the fleet keeps running; with --resume-after it comes back on
    its own once the person leaves. Exits on a regular finish, on STOP (Ctrl+C), on an
    invalid token, or on a kick when --resume-after is 0."""
    label = getattr(args, "label", "")
    attempts = 0
    while not STOP.is_set():
        c = GameClient(args.url, args.token, debug=args.debug, label=label)
        c.run_speed = getattr(args, "run_speed", tt_client.RUN_SPEED)
        kicked = False
        status.report(label, "connecting …")
        try:
            c.connect()
            handover.attach(c, label, args)  # lets fleet accounts find each other for handovers
            status.attach(label, c)          # its game state feeds the status table
            status.report(label, "running")
            attempts = 0  # connected successfully: reset the reconnect counter
            MODES[args.mode].run(c, args)
            if STOP.is_set():
                status.report(label, "stopped (Ctrl+C)")
                return
            kicked = bool(c.kicked)
            # Still connected and not kicked = finished normally (energy/bait used up).
            if not kicked and c.sio.connected:
                status.report(label, "finished – see the last line")
                return
            if not kicked:
                c.log("Connection lost during the run.")
        except Exception as e:  # dropped connection or similar – reconnect below
            msg = repr(e)
            kicked = bool(c.kicked)
            if not kicked and "unauthorized" in msg.lower():
                c.log("Token invalid – not reconnecting.")
                status.report(label, "stopped: token invalid")
                return
            if not kicked:
                c.log("Connection/run interrupted:", msg)
        finally:
            handover.detach(c, label)
            c.close()
        if STOP.is_set():
            return
        if kicked:
            # A person logged into this account. Do not fight them: wait, then resume.
            mins = getattr(args, "resume_after", 0) or 0
            if mins <= 0:
                log("Logged in elsewhere (a person is using it) – stopping this account. "
                    "The other accounts keep working. (set --resume-after to auto-resume)", label=label)
                status.report(label, "stopped: someone logged in")
                return
            log(f"Logged in elsewhere (a person is using it). Pausing {mins:g} min so they can play, then "
                f"resuming – the other accounts keep working.", label=label)
            status.report(label, f"paused: someone is playing – back at "
                                 f"{time.strftime('%H:%M', time.localtime(time.time() + mins * 60))}")
            if not _wait_stop(mins * 60, label):
                return
            attempts = 0
            continue
        attempts += 1
        if args.max_reconnect and attempts > args.max_reconnect:
            log(f"More than {args.max_reconnect} reconnects failed – stopping.", label=label)
            status.report(label, "stopped: cannot reconnect")
            return
        wait = min(30.0, 3.0 * attempts)  # gentle backoff up to 30 s
        log(f"Reconnecting in {wait:.0f}s (attempt {attempts}) …", label=label)
        status.report(label, f"reconnecting (try {attempts})")
        waited = 0.0
        while not STOP.is_set() and waited < wait:
            time.sleep(0.5)
            waited += 0.5


# ---------- Fleet: multiple accounts from .env ----------
def collect_accounts(default_mode, default_args):
    """Reads TT_TOKEN_<n> from the environment. Optional per account: TT_MODE_<n>,
    TT_ARGS_<n> (its own options) and TT_LABEL_<n> (name in the log)."""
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
            # The default command-line options only fit the default mode
            # (e.g. cage has no --ground) – otherwise start without options.
            args = default_args if mode == default_mode else ""
        # Sạp chợ per account: TT_STALL_<n>=C1, TT_STALL_PRICES_<n>=ca_tuoi=28000,…,
        # TT_STALL_AUTO_PRICE_<n>=1, TT_STALL_PRICE_RANGE_<n>=1.0-2.0
        if os.environ.get(f"TT_STALL_{n}"):
            args += " --stall " + shlex.quote(os.environ[f"TT_STALL_{n}"])
        if os.environ.get(f"TT_STALL_PRICES_{n}"):
            args += " --stall-prices " + shlex.quote(os.environ[f"TT_STALL_PRICES_{n}"])
        if is_on(os.environ.get(f"TT_STALL_AUTO_PRICE_{n}")):
            args += " --stall-auto-price"
        if os.environ.get(f"TT_STALL_PRICE_RANGE_{n}"):
            args += " --stall-price-range " + shlex.quote(os.environ[f"TT_STALL_PRICE_RANGE_{n}"])
        # Handover from a boat account to a Sạp account: TT_HANDOVER_TO_<n>=GaCon (+ _EVERY_, _PAY_)
        for var, opt in (("TO", "--handover-to"), ("EVERY", "--handover-every"), ("PAY", "--handover-pay")):
            if os.environ.get(f"TT_HANDOVER_{var}_{n}"):
                args += f" {opt} " + shlex.quote(os.environ[f"TT_HANDOVER_{var}_{n}"])
        accounts.append({
            "token": token,
            "label": os.environ.get(f"TT_LABEL_{n}", f"acc{n}"),
            "mode": mode,
            "args": args,
        })
    return accounts


def run_fleet(accounts, plain=False):
    parser = build_parser()
    threads = []
    seen = set()
    status.FILES = True   # full log in logs/<account>.log and logs/fleet.log
    os.makedirs(status.LOG_DIR, exist_ok=True)
    dash = None if plain or not status.can_draw() else status.Dashboard()
    for acc in accounts:
        if acc["token"] in seen:
            log(f"Token of {acc['label']} is a duplicate – skipped (otherwise the account would kick itself).")
            continue
        seen.add(acc["token"])
        argv = [acc["mode"], *shlex.split(acc["args"])]
        try:
            a = parser.parse_args(argv)
        except SystemExit:
            log(f"Invalid options for {acc['label']}: {acc['mode']} {acc['args']}")
            continue
        a.token = acc["token"]
        a.label = acc["label"]
        status.register(a.label, a.mode)
        t = threading.Thread(target=run_one, args=(a,), name=acc["label"], daemon=True)
        threads.append((t, a.label))

    if not threads:
        log("No account started.")
        return
    if dash:
        dash.start()
    try:
        for t, _ in threads:
            t.start()
            time.sleep(1.5)  # stagger the connections instead of opening all at once
        log(f"{len(threads)} account(s) started. Ctrl+C stops all of them.")
        while any(t.is_alive() for t, _ in threads):
            time.sleep(0.5)
    except KeyboardInterrupt:
        log("Stopping all accounts … (they finish their trip / sell first)")
        STOP.set()
        for t, label in threads:
            if t.is_alive():
                status.report(label, "stopping …")
        for t, _ in threads:
            if t.ident is not None:
                t.join(timeout=25)
    finally:
        if dash:
            dash.stop()
    log("Fleet finished.")


def pop_env_file(argv):
    """--env FILE / --env=FILE anywhere on the command line: read the accounts from FILE instead of .env."""
    rest, path, i = [], None, 0
    while i < len(argv):
        if argv[i] == "--env" and i + 1 < len(argv):
            path, i = argv[i + 1], i + 2
        elif argv[i].startswith("--env="):
            path, i = argv[i][len("--env="):], i + 1
        else:
            rest.append(argv[i])
            i += 1
    return rest, path


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    argv, env_file = pop_env_file(sys.argv[1:])
    if env_file:
        # only this file: the accounts from .env must not join the test
        if not os.path.exists(env_file) and os.path.exists(os.path.join(here, env_file)):
            env_file = os.path.join(here, env_file)
        if not os.path.exists(env_file):
            sys.exit(f"Account file not found: {env_file}")
    else:
        env_file = os.path.join(here, ".env")
    load_dotenv(env_file)
    status.no_quick_edit()   # Windows: a click into the console must not freeze the bots
    env_name = os.path.basename(env_file)

    plain = "--plain" in argv   # fleet: scrolling log instead of the status table
    argv = [x for x in argv if x != "--plain"]

    if argv and argv[0] == "fleet":
        rest = argv[1:]
        if not rest or rest[0] not in MODES:
            sys.exit(f"Usage: bot.py [--env FILE] fleet <{'|'.join(MODES)}> [default options]")
        default_mode = rest[0]
        default_args = " ".join(shlex.quote(x) for x in rest[1:])
        accounts = collect_accounts(default_mode, default_args)
        if not accounts:
            sys.exit(f"No accounts found in {env_name}. Add TT_TOKEN_1, TT_TOKEN_2, … there.")
        run_fleet(accounts, plain=plain)
        return

    args = build_parser().parse_args(argv)
    if not args.token:
        sys.exit(f"No token. Add TT_TOKEN to {env_name} or use --token.")
    args.label = ""
    run_one(args)


if __name__ == "__main__":
    main()
