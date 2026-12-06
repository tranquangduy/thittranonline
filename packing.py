"""
packing.py – Fische zu Ware verpacken (Sơ chế đóng khay) und davon essen.

Verpacken: act fish:pack {pack, qty} – geht überall (im Spiel: Túi đồ, Taste I).
Rezepte aus /shared/farming.js FISH_PACKS (Kosten und Energie jeweils pro Stück):
  ca_tuoi          Đóng khay cá tươi             1 Cá thu / Cá lóc / Cá hồng, 2 Cá chép / Cá rô / Cá trích /
                                                 Cá rô phi oder 3 Cá bống -> 1 Khay cá tươi     3.000đ, 2 Energie
  muc_tuoi         Đóng khay mực ống             1 Mực -> 1 Mực ống tươi                         5.000đ, 2 Energie
  hai_san_cao_cap  Đóng thùng hải sản đại dương  1 Tôm hùm / Cá ngừ / Cá kiếm / Cá mú / Cua biển
                                                 oder 2 Ghẹ -> 1 Hải sản đại dương              15.000đ, 5 Energie
Die Fische kommen aus dem Fischkorb (you.fish), die Ware landet im Inventar (you.inv).

Essen: act item:use {item} – Energie laut /shared/world.js ITEMS (Tabelle EDIBLE unten).
Standard --food ca_tuoi,alles:
  1. Khay cá tươi aus dem Inventar (+20; kostet beim Verpacken 2 Energie und 3.000đ)
  2. keine Khay mehr -> aus passenden Fischen im Korb frische packen
  3. auch das geht nicht -> alles andere Essbare im Inventar, das Günstigste (Marktwert pro Energie) zuerst
"""
import math
import time

FISH_PACKS = {
    "ca_tuoi": {
        "name": "Khay cá tươi", "label": "Đóng khay cá tươi", "cost": 3000, "energy": 2,
        "sources": (("ca_thu", 1), ("ca_loc", 1), ("ca_hong", 1), ("ca_chep", 2), ("ca_ro", 2),
                    ("ca_trich", 2), ("ca_ro_phi", 2), ("ca_bong", 3)),
    },
    "muc_tuoi": {
        "name": "Mực ống tươi", "label": "Đóng khay mực ống", "cost": 5000, "energy": 2,
        "sources": (("muc", 1),),
    },
    "hai_san_cao_cap": {
        "name": "Hải sản đại dương", "label": "Đóng thùng hải sản đại dương", "cost": 15000, "energy": 5,
        "sources": (("ca_ngu", 1), ("tom_hum", 1), ("ca_kiem", 1), ("ca_mu", 1), ("cua_bien", 1), ("ghe", 2)),
    },
}
PACK_ORDER = ("ca_tuoi", "muc_tuoi", "hai_san_cao_cap")  # Khay cá tươi zuerst: das ist das Essen

MAX_ENERGY = 100  # Năng lượng x/100; regeneriert beim Ausruhen RULES.ENERGY_REGEN_PER_HOUR = 2 pro Spielstunde
# Alles Essbare aus /shared/world.js ITEMS (Build 25c53cc730a7): id -> (Energie, Marktwert, Name),
# sortiert nach Marktwert pro Energie – in dieser Reihenfolge isst der Fallback "alles".
EDIBLE = {
    "banh_mi": (25, 15000, "Bánh mì thịt"),
    "com_tam": (45, 30000, "Cơm tấm"),
    "nuoc_tang_luc": (30, 20000, "Nước tăng lực Neon"),
    "ca_phe": (15, 12000, "Cà phê sữa đá"),
    "bap": (12, 10000, "Bắp nếp luộc"),
    "bi_do_ham": (35, 30000, "Bí đỏ hầm"),
    "xien_nuong": (28, 25000, "Xiên nướng than hoa"),
    "banh_trang_nuong": (20, 18000, "Bánh tráng nướng"),
    "muc_xao": (38, 36000, "Mực xào rau củ"),
    "canh_chua": (40, 38000, "Canh chua cá"),
    "sua_dau_nong": (12, 12000, "Sữa đậu nành nóng"),
    "lau_hai_san": (55, 58000, "Lẩu hải sản"),
    "rong_nho": (14, 15000, "Rong nho Hải Ngọc"),
    "ca_tuoi": (20, 22000, "Khay cá tươi"),
    "ca_hop": (22, 26000, "Cá hộp sốt cà Hải Ngọc"),
    "com_tam_suon": (45, 55000, "Cơm tấm sườn trứng"),
    "dua_hau": (28, 35000, "Dưa hấu đỏ"),
    "nuoc_ngot": (8, 10000, "Nước ngọt"),
    "bi_do": (22, 28000, "Bí đỏ hồ lô"),
    "ca_chua": (12, 16000, "Cà chua chín mọng"),
    "trai_cay": (30, 40000, "Giỏ trái cây"),
    "muc_tuoi": (26, 36000, "Mực ống tươi"),
    "mocktail": (20, 28000, "Mocktail Nhiệt Đới"),
    "bi_do_ham_dac_san": (40, 60000, "Bí đỏ hầm vườn nhà (đặc sản)"),
    "sua_tuoi": (10, 15000, "Sữa tươi cao nguyên"),
    "ca_phe_lam_son": (22, 36000, "Cà phê Lâm Sơn rang xay"),
    "ca_kho": (18, 30000, "Cá khô Hải Ngọc"),
    "canh_chua_dac_san": (45, 76000, "Canh chua cá tươi (đặc sản)"),
    "muc_xao_dac_san": (42, 72000, "Mực tươi xào rau (đặc sản)"),
    "bia_thu_cong": (18, 32000, "Bia thủ công mát lạnh"),
    "cocktail": (25, 45000, "Cocktail Ánh Sao"),
    "rau_cu": (10, 18000, "Rổ rau củ"),
    "tra_lam_son": (15, 28000, "Trà xanh Lâm Sơn"),
    "bo_ham": (50, 95000, "Bò hầm thảo mộc"),
    "lau_hai_san_dac_san": (60, 116000, "Lẩu hải sản tươi sống (đặc sản)"),
    "mat_ong_rung": (30, 60000, "Mật ong rừng Lâm Sơn"),
    "tra_sua": (12, 25000, "Trà sữa"),
    "hai_san_cao_cap": (45, 95000, "Hải sản đại dương"),
    "com_tam_suon_dac_san": (50, 110000, "Cơm tấm sườn trứng tươi (đặc sản)"),
    "cao_duoc_lieu": (20, 45000, "Cao hồi lực thảo dược"),
    "muc_mot_nang": (30, 70000, "Mực một nắng Hải Ngọc"),
    "bo_ham_dac_san": (55, 190000, "Bò hầm thảo mộc tươi (đặc sản)"),
}
FOOD_ENERGY = {k: v[0] for k, v in EDIBLE.items()}
ANY_FOOD = ("alles", "any", "*")  # Platzhalter in --food: alles andere Essbare im Inventar


def _split(value):
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value or "").split(",") if v.strip()]


def parse_packs(value, default="none"):
    """'all' / 'none' / 'ca_tuoi,muc_tuoi' -> Liste in fester Reihenfolge (Khay cá tươi zuerst)."""
    names = _split(default if value is None else value)
    if not names or names == ["none"]:
        return []
    if "all" in names:
        return list(PACK_ORDER)
    bad = [n for n in names if n not in FISH_PACKS]
    if bad:
        raise ValueError(f"unbekanntes Verpackungsrezept {', '.join(bad)} (gültig: all, none, {', '.join(PACK_ORDER)})")
    return [p for p in PACK_ORDER if p in names]


def foods(args):
    return _split(getattr(args, "food", "ca_tuoi")) or ["ca_tuoi"]


def menu(args):
    """--food -> (bevorzugte Items in Reihenfolge, Fallback auf alles Essbare ja/nein)."""
    names = foods(args)
    preferred = [n for n in names if n not in ANY_FOOD]
    return preferred, len(preferred) != len(names)


def food_name(item):
    return EDIBLE[item][2] if item in EDIBLE else item


def menu_text(args):
    preferred, anything = menu(args)
    keep = stall_goods(args) - set(preferred)
    return ("/".join(food_name(f) for f in preferred) + (", danach alles Essbare im Inventar" if anything else "")
            + (f" (außer Sạp-Ware {', '.join(food_name(i) for i in sorted(keep))})" if anything and keep else ""))


def stall_goods(args):
    """Waren, die für die Sạp bestimmt sind (--stall aktiv): die isst der Fallback 'alles' nicht."""
    if not getattr(args, "stall", None) or str(args.stall).lower() in ("none", "off", "nein"):
        return set()
    names = set()
    for part in str(getattr(args, "stall_prices", "") or "").split(","):
        item = part.replace(":", "=").partition("=")[0].strip()
        if item:
            names.add(item)
    return names


def _fallback_food(c, skip):
    """Günstigstes essbares Item im Inventar (Marktwert pro Energie), das nicht in `skip` steht."""
    inv = (c.you or {}).get("inv") or {}
    have = [i for i, q in inv.items() if i in EDIBLE and i not in skip and (q or 0) > 0]
    return min(have, key=lambda i: (EDIBLE[i][1] / EDIBLE[i][0], i), default=None)


def fish_bag(c):
    return (c.you or {}).get("fish") or {}


def packable(c, pack_id):
    """Wie packableCount() im Browser: wie viele Stück die Fische im Korb hergeben."""
    bag = fish_bag(c)
    return sum(int(bag.get(fid) or 0) // need for fid, need in FISH_PACKS[pack_id]["sources"])


def _money_limit(c, args, spec):
    return max(0, (c.money() - getattr(args, "min_money", 0)) // spec["cost"])


def pack(c, pack_id, qty):
    """Verpackt qty Stück. Gibt die Zahl der neu im Inventar gelandeten Stück zurück (0 = abgelehnt)."""
    spec = FISH_PACKS[pack_id]
    before = c.inv(pack_id)
    if not c.act("fish:pack", pack=pack_id, qty=int(qty)):
        return 0
    time.sleep(0.6)  # auf 'you' warten
    got = c.inv(pack_id) - before
    got = got if got > 0 else int(qty)
    c.log(f"Verpackt: {got}× {spec['name']} ({spec['cost'] * got:,}đ, {spec['energy'] * got} Energie) · "
          f"im Inventar {c.inv(pack_id)} · Energie {c.energy()}")
    return got


def _eat(c, item):
    before = c.energy()
    if not c.act("item:use", item=item):
        return False
    time.sleep(0.6)  # auf 'you' / 'energy' warten
    after = c.energy()
    c.log(f"{food_name(item)} gegessen: Energie {before} -> {after} (noch {c.inv(item)} übrig)")
    return after > before  # sonst Maximum erreicht oder Server zieht nicht nach


def _pack_food(c, args, target):
    """Keine Ware zum Essen mehr im Inventar: aus dem Fischkorb frische Khay cá tươi (o. ä.) nachpacken."""
    for item in menu(args)[0]:
        spec = FISH_PACKS.get(item)
        if not spec:
            continue
        gain = FOOD_ENERGY.get(item, 0) - spec["energy"]
        if gain <= 0:
            continue
        k = min(packable(c, item),
                max(1, math.ceil((target - c.energy()) / gain)),
                _money_limit(c, args, spec),
                c.energy() // spec["energy"])
        if k >= 1 and pack(c, item, k):
            return True
    return False


def ensure_energy(c, args, need):
    """Isst bei zu wenig Energie, bis --refill-to erreicht ist (nie über 100).
    Reihenfolge (Standard --food ca_tuoi,alles): Khay cá tươi aus dem Inventar -> frische Khay aus
    Fischen im Korb packen -> alles andere Essbare im Inventar, das Günstigste zuerst.
    True, wenn danach mindestens `need` Energie da ist."""
    if c.energy() >= need:
        return True
    if not getattr(args, "eat", True):
        return False
    preferred, anything = menu(args)
    target = max(need, args.refill_to)
    pack_rounds, can_pack = 0, True
    while c.alive and c.energy() < target:
        item = next((f for f in preferred if c.inv(f) > 0), None)
        if not item and can_pack:
            # erst frische Khay aus dem eigenen Fang packen, bevor anderes Essen angebrochen wird
            pack_rounds += 1
            if pack_rounds <= 5 and _pack_food(c, args, target):
                continue
            can_pack = False
        if not item and anything:
            item = _fallback_food(c, set(preferred) | stall_goods(args))
        if not item:
            if c.energy() < need and not getattr(c, "_hungry_logged", False):
                c._hungry_logged = True  # nur einmal melden, bis wieder gegessen wurde
                c.log(f"Nichts mehr zu essen im Inventar und keine passenden Fische im Korb (Essen: {menu_text(args)}).")
            break
        if c.energy() >= need and c.energy() + FOOD_ENERGY.get(item, 0) > MAX_ENERGY:
            break  # genug für jetzt, mehr würde über 100 verpuffen
        if not _eat(c, item):
            break
        c._hungry_logged = False
    return c.energy() >= need


def pack_all(c, args, packs, reserve=0):
    """Verpackt alle passenden Fische im Korb nach den Rezepten in `packs`.
    Energie für das Verpacken kommt aus dem Essen (ensure_energy); `reserve` Energie bleibt übrig,
    z. B. für die nächste Ausfahrt. Gibt {pack_id: Stück} zurück."""
    done = {}
    for pid in packs:
        spec = FISH_PACKS[pid]
        while c.alive:
            n = packable(c, pid)
            if n <= 0:
                break
            n = min(n, _money_limit(c, args, spec))
            if n <= 0:
                c.log(f"Zu wenig Geld zum Verpacken ({spec['label']}, {spec['cost']:,}đ pro Stück).")
                return done
            fit = (c.energy() - reserve) // spec["energy"]
            if fit < 1:
                if not ensure_energy(c, args, spec["energy"] + reserve) or \
                        (c.energy() - reserve) // spec["energy"] < 1:
                    c.log(f"Zu wenig Energie zum Verpacken ({c.energy()}) – {packable(c, pid)}× "
                          f"{spec['name']} bleiben im Korb.")
                    return done
                continue
            got = pack(c, pid, min(n, fit))
            if not got:
                break
            done[pid] = done.get(pid, 0) + got
    return done
