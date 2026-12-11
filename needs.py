"""
needs.py – going to the toilet when the bladder is full, and curing the sicknesses that come from neglecting it.

The need meter (/shared/needs.js NEED, /shared/health.js HEALTH):
  you.need rises by 1.2 per game hour (= 1 per 25 real s, 0 -> 100 in ~42 min), drinks add more.
  From 60 (WARN) the browser shows the nearest toilet, from 85 (URGENT) you can no longer run.
  Holding it at ≥ 85 for 300 real s -> sickness 'stomach' (Đau bụng, 20 real min): the need rises 3× as fast.
  Working down to 0 energy -> sickness 'strain' (Kiệt sức, 15 real min): work costs double energy.
  Cures from the inventory (act item:use {item}): men_tieu_hoa (Đau bụng), dau_xoa_bop (Kiệt sức), thuoc_cam (Cảm lạnh).

Toilet: stand within NEED.REACH 3.5 m of its front and act toilet:use {id} -> {ms} (3 s), the need drops to 0.
The front is 2.3 m (WC.D / 2 + 1) in front of the 3.4 × 2.6 m hut, on its door side (/shared/needs.js TOILETS).

Only toilets that need no project, are not in the jail and are not inside the zoo / fun park are listed here.
"""
import math

import pathing

WARN, URGENT = 60, 85
USE_MS = 3000
REACH = 3.5
WC_W, WC_D = 3.4, 2.6

CURES = {"stomach": "men_tieu_hoa", "strain": "dau_xoa_bop", "cold": "thuoc_cam"}
SICK_NAMES = {"stomach": "Đau bụng", "strain": "Kiệt sức", "cold": "Cảm lạnh"}
CURE_NAMES = {"men_tieu_hoa": "Men tiêu hoá", "dau_xoa_bop": "Dầu xoa bóp", "thuoc_cam": "Thuốc cảm"}

H = math.pi / 2
# (id, name, x, z, ry) in each town's own coordinates (/shared/needs.js LAYOUT, TOWN_LAYOUT)
_BINHMINH = [
    ("quangtruong", "Nhà vệ sinh Công viên", -9.3, 29, H),
    ("chocang", "Nhà vệ sinh Chợ – Cảng", 58, -38.5, math.pi),
    ("bentay", "Nhà vệ sinh bến phía tây", -57.5, -38.5, math.pi),
    ("sanvandong", "Nhà vệ sinh Sân vận động", 73.5, 91, math.pi),
    ("nongtrai", "Nhà vệ sinh Nông trại", -152.5, 9.6, H),
    ("dongoto", "Nhà vệ sinh Khu Ô tô", 150, 68, H),
    ("dongngoai", "Nhà vệ sinh Vành Đai Đông", 148, 118.6, H),
    ("dongnam", "Nhà vệ sinh đầu Đường Cảng", 175, -30, -H),
    ("dongbac", "Nhà vệ sinh Vành Đai Nam", 130, 152, math.pi),
    ("hanhchinh", "Nhà vệ sinh Khu Công vụ", 86, 152, math.pi),
    ("trungbac", "Nhà vệ sinh giữa Vành Đai Nam", -50.8, 131.6, 0),
    ("ngoaio_bac", "Nhà vệ sinh đường vào Trại giam", -287.5, -22, -H),
    ("ngoaio_sathach", "Nhà vệ sinh Trung tâm Sát hạch", -268, 10.5, math.pi),
    ("ngoaio_nam", "Nhà vệ sinh cuối sân sát hạch", -288, 104, math.pi),
    ("taybac", "Nhà vệ sinh Tây Bắc", -200, 141.5, math.pi),
    ("taytrung", "Nhà vệ sinh Hồ Bình An", -116.5, 9.6, math.pi),
    ("taynam", "Nhà vệ sinh bờ tây sông Bình An", -146, -21.2, H),
    ("doanhnghiep", "Nhà vệ sinh Phố Doanh Nghiệp", -222, -13, 0),
]
_HAINGOC = [
    ("hn_wc_pho", "Nhà vệ sinh Đường Làng Nghề", -24.5, -38, 0),
    ("hn_wc_congvien", "Nhà vệ sinh Bãi Dừa", 143, -7, -H),
    ("hn_wc_vinhngoc", "Nhà vệ sinh Công viên Vịnh Ngọc", 12.5, 40, -H),
    ("hn_wc_quangtruong", "Nhà vệ sinh Quảng trường Lửa Trại", 90, -38, H),
    ("hn_wc_bien", "Nhà vệ sinh Phố Biển", 83, -114.5, 0),
    ("hn_wc_choca", "Nhà vệ sinh Chợ Cá – lồng bè", -120, -40, 0),
    ("hn_wc_doi", "Nhà vệ sinh Đồi Hải Đăng", 4, 92, math.pi),
]
_LAMSON = [
    ("ls_wc_pho", "Nhà vệ sinh Phố Chợ Núi", -14, -18, 0),
    ("ls_wc_thunglung", "Nhà vệ sinh Thung Lũng Thông", -36, -52, -H),
    ("ls_wc_rungthong", "Nhà vệ sinh đầu phố Thung Lũng Thông (bìa rừng)", -126.5, -45, H),
    ("ls_wc_xuong", "Nhà vệ sinh Cụm Xưởng", 152, 2, -H),
    ("ls_wc_mo", "Nhà vệ sinh Mỏ Đá Quý", 126, 80, H),
    ("ls_wc_doi", "Nhà vệ sinh Đồi Thông", -124.5, 115.5, math.pi),
    ("ls_wc_doiche", "Nhà vệ sinh Vườn Hoa Khúc Cua (Phố Chợ Núi)", -11, 30.6, math.pi),
    ("ls_wc_quangtruong", "Nhà vệ sinh Quảng trường Miếu Sơn Thần", 40, 103, -H),
]


def _to_world(region, x, z, ry):
    if region == "haingoc":
        return 168 - x, -340 - z, ry + math.pi        # /shared/world-map.js islePoint
    if region == "lamson":
        return x + 1000, z + 170, ry                   # lsPoint
    return x, z, ry


def _toilet(region, tid, name, x, z, ry):
    wx, wz, wry = _to_world(region, x, z, ry)
    sin, cos = round(math.sin(wry)), round(math.cos(wry))
    reach = WC_D / 2 + 1
    across = WC_W / 2 if abs(cos) else WC_D / 2
    along = WC_D / 2 if abs(cos) else WC_W / 2
    return {"id": tid, "name": name, "region": region,
            "front": (wx + sin * reach, wz + cos * reach),
            "box": (wx - across, wx + across, wz - along, wz + along)}


TOILETS = {t[0]: _toilet(region, *t) for region, rows in
           (("binhminh", _BINHMINH), ("haingoc", _HAINGOC), ("lamson", _LAMSON)) for t in rows}
BOXES = [t["box"] for t in TOILETS.values()]


def level(c):
    return float((c.you or {}).get("need") or 0)


def sick(c):
    return list((c.you or {}).get("sickness") or [])


def nearest(c, region=None, among=None):
    """Nearest toilet (dict) in the region, optionally only among the given ids."""
    pool = [TOILETS[i] for i in among] if among else [t for t in TOILETS.values() if not region or t["region"] == region]
    return min(pool, key=lambda t: math.dist(t["front"], (c.x, c.z)), default=None)


def threshold(args):
    """--toilet-at (0 = off)."""
    return max(0, min(URGENT, int(getattr(args, "toilet_at", WARN) or 0)))


def due(c, args):
    t = threshold(args)
    return bool(t) and level(c) >= t


def cure(c, args=None):
    """Takes a cure from the inventory for Đau bụng / Kiệt sức / Cảm lạnh, if there is one. True if one was taken."""
    took = False
    for kind in sick(c):
        item = CURES.get(kind)
        if not item or int(((c.you or {}).get("inv") or {}).get(item) or 0) <= 0:
            continue
        if c.act("item:use", item=item):
            took = True
            c.log(f"💊 {SICK_NAMES[kind]}: took {CURE_NAMES[item]}.")
    return took


def use(c, toilet, walk):
    """Walk to the toilet (walk(spot, what) -> bool) and use it. True if the need went down."""
    before = level(c)
    c.report(f"walking to the toilet ({before:.0f}/100)")
    c.log(f"🚻 Need {before:.0f}/100 – going to the {toilet['name']} ({math.dist(toilet['front'], (c.x, c.z)):.0f} m).")
    if not walk(toilet["front"], toilet["name"]) or math.dist(toilet["front"], (c.x, c.z)) > REACH - 0.3:
        c.log(f"Could not reach the {toilet['name']}.")
        return False
    r = c.act("toilet:use", id=toilet["id"])
    if not r:
        return False
    c.sleep((r.get("ms") or USE_MS) / 1000 + 0.6)
    c.log(f"🚻 Used the {toilet['name']}: need {before:.0f} -> {level(c):.0f}.")
    return True


def walk_simple(c, obstacles, memory=None):
    """A walk(spot, what) for use(): one leg around the known boxes (and the toilet huts themselves)."""
    def walk(spot, what):
        return pathing.walk(c, spot, list(obstacles) + BOXES, what, tol=0.6, planner=pathing.route, memory=memory)
    return walk
