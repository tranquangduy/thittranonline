"""
packing.py – Pack fish into goods (Sơ chế đóng khay) and eat from them.

Packing: act fish:pack {pack, qty} – works anywhere (in-game: Túi đồ, key I).
Recipes from /shared/farming.js FISH_PACKS (cost and energy are per unit):
  ca_tuoi          Đóng khay cá tươi             1 Cá thu / Cá lóc / Cá hồng, 2 Cá chép / Cá rô / Cá trích /
                                                 Cá rô phi or 3 Cá bống -> 1 Khay cá tươi       3,000đ, 2 energy
  muc_tuoi         Đóng khay mực ống             1 Mực -> 1 Mực ống tươi                         5,000đ, 2 energy
  hai_san_cao_cap  Đóng thùng hải sản đại dương  1 Tôm hùm / Cá ngừ / Cá kiếm / Cá mú / Cua biển
                                                 or 2 Ghẹ -> 1 Hải sản đại dương                15,000đ, 5 energy
The fish come from the fish basket (you.fish), the goods end up in the inventory (you.inv).

Eating: act item:use {item} – energy as per /shared/world.js ITEMS (EDIBLE table below).
Default --food ca_tuoi,any:
  1. Khay cá tươi from the inventory (+20; packing it costs 2 energy and 3,000đ)
  2. no Khay left -> pack fresh ones from matching fish in the basket
  3. that is not possible either -> anything else edible in the inventory, cheapest (market value per energy) first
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
PACK_ORDER = ("ca_tuoi", "muc_tuoi", "hai_san_cao_cap")  # Khay cá tươi first: that is the food

MAX_ENERGY = 100  # Năng lượng x/100; regenerates while resting, RULES.ENERGY_REGEN_PER_HOUR = 2 per game hour
# Everything edible from /shared/world.js ITEMS (build 25c53cc730a7): id -> (energy, market value, name),
# sorted by market value per energy – the "any" fallback eats in this order.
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
ANY_FOOD = ("any", "*")  # placeholder in --food: anything else edible in the inventory


def _split(value):
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in str(value or "").split(",") if v.strip()]


def parse_packs(value, default="none"):
    """'all' / 'none' / 'ca_tuoi,muc_tuoi' -> list in fixed order (Khay cá tươi first)."""
    names = _split(default if value is None else value)
    if not names or names == ["none"]:
        return []
    if "all" in names:
        return list(PACK_ORDER)
    bad = [n for n in names if n not in FISH_PACKS]
    if bad:
        raise ValueError(f"unknown packing recipe {', '.join(bad)} (valid: all, none, {', '.join(PACK_ORDER)})")
    return [p for p in PACK_ORDER if p in names]


def foods(args):
    return _split(getattr(args, "food", "ca_tuoi")) or ["ca_tuoi"]


def menu(args):
    """--food -> (preferred items in order, fall back to anything edible yes/no)."""
    names = foods(args)
    preferred = [n for n in names if n not in ANY_FOOD]
    return preferred, len(preferred) != len(names)


def food_name(item):
    return EDIBLE[item][2] if item in EDIBLE else item


def menu_text(args):
    preferred, anything = menu(args)
    keep = protected_goods(args) - set(preferred)
    return ("/".join(food_name(f) for f in preferred) + (", then anything edible in the inventory" if anything else "")
            + (f" (except {', '.join(food_name(i) for i in sorted(keep))})" if anything and keep else ""))


def stall_goods(args):
    """Goods meant for the Sạp (--stall active): the 'any' fallback does not eat these."""
    if not getattr(args, "stall", None) or str(args.stall).lower() in ("none", "off"):
        return set()
    names = set()
    for part in str(getattr(args, "stall_prices", "") or "").split(","):
        item = part.replace(":", "=").partition("=")[0].strip()
        if item:
            names.add(item)
    return names


def protected_goods(args):
    """Goods the 'any' fallback never eats: the Sạp goods and what the mode produces (args.keep_goods,
    e.g. the bottled honey in bee mode). Naming one in --food still eats it."""
    return stall_goods(args) | set(getattr(args, "keep_goods", None) or ())


def _fallback_food(c, skip):
    """Cheapest edible item in the inventory (market value per energy) that is not in `skip`."""
    inv = (c.you or {}).get("inv") or {}
    have = [i for i, q in inv.items() if i in EDIBLE and i not in skip and (q or 0) > 0]
    return min(have, key=lambda i: (EDIBLE[i][1] / EDIBLE[i][0], i), default=None)


def fish_bag(c):
    return (c.you or {}).get("fish") or {}


def packable(c, pack_id):
    """Like packableCount() in the browser: how many units the fish in the basket yield."""
    bag = fish_bag(c)
    return sum(int(bag.get(fid) or 0) // need for fid, need in FISH_PACKS[pack_id]["sources"])


def _money_limit(c, args, spec):
    return max(0, (c.money() - getattr(args, "min_money", 0)) // spec["cost"])


def pack(c, pack_id, qty):
    """Packs qty units. Returns the number of units newly added to the inventory (0 = rejected)."""
    spec = FISH_PACKS[pack_id]
    before = c.inv(pack_id)
    if not c.act("fish:pack", pack=pack_id, qty=int(qty)):
        return 0
    time.sleep(0.6)  # wait for 'you'
    got = c.inv(pack_id) - before
    got = got if got > 0 else int(qty)
    c.log(f"Packed: {got}× {spec['name']} ({spec['cost'] * got:,}đ, {spec['energy'] * got} energy) · "
          f"in inventory {c.inv(pack_id)} · energy {c.energy()}")
    return got


def _eat(c, item):
    before = c.energy()
    if not c.act("item:use", item=item):
        return False
    time.sleep(0.6)  # wait for 'you' / 'energy'
    after = c.energy()
    c.log(f"Ate {food_name(item)}: energy {before} -> {after} ({c.inv(item)} left)")
    return after > before  # otherwise the maximum is reached or the server has not caught up


def _pack_food(c, args, target):
    """No food goods left in the inventory: pack fresh Khay cá tươi (or similar) from the fish basket."""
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
    """Eats when energy is too low, until --refill-to is reached (never above 100).
    Order (default --food ca_tuoi,any): Khay cá tươi from the inventory -> pack fresh Khay from
    fish in the basket -> anything else edible in the inventory, cheapest first.
    True if at least `need` energy is available afterwards."""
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
            # first pack fresh Khay from our own catch before starting on other food
            pack_rounds += 1
            if pack_rounds <= 5 and _pack_food(c, args, target):
                continue
            can_pack = False
        if not item and anything:
            item = _fallback_food(c, set(preferred) | protected_goods(args))
        if not item:
            if c.energy() < need and not getattr(c, "_hungry_logged", False):
                c._hungry_logged = True  # report only once, until something has been eaten again
                c.log(f"Nothing left to eat in the inventory and no matching fish in the basket (food: {menu_text(args)}).")
            break
        if c.energy() >= need and c.energy() + FOOD_ENERGY.get(item, 0) > MAX_ENERGY:
            break  # enough for now, more would be wasted above 100
        if not _eat(c, item):
            break
        c._hungry_logged = False
    return c.energy() >= need


def pack_all(c, args, packs, reserve=0):
    """Packs all matching fish in the basket using the recipes in `packs`.
    Energy for packing comes from food (ensure_energy); `reserve` energy is kept back,
    e.g. for the next trip. Returns {pack_id: units}."""
    done = {}
    for pid in packs:
        spec = FISH_PACKS[pid]
        while c.alive:
            n = packable(c, pid)
            if n <= 0:
                break
            n = min(n, _money_limit(c, args, spec))
            if n <= 0:
                c.log(f"Not enough money to pack ({spec['label']}, {spec['cost']:,}đ per unit).")
                return done
            fit = (c.energy() - reserve) // spec["energy"]
            if fit < 1:
                if not ensure_energy(c, args, spec["energy"] + reserve) or \
                        (c.energy() - reserve) // spec["energy"] < 1:
                    c.log(f"Not enough energy to pack ({c.energy()}) – {packable(c, pid)}× "
                          f"{spec['name']} stay in the basket.")
                    return done
                continue
            got = pack(c, pid, min(n, fit))
            if not got:
                break
            done[pid] = done.get(pid, 0) + got
    return done
