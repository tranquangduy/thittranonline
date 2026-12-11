"""
status.py – Live status table for the fleet instead of a scrolling log.

One block per account, redrawn every 2 s:
  Account | State (since) | Energy | Money (change since start, per hour) | Goods | Sold / done
          └ last log line (age)
plus a header (accounts, run time, game time, total money) and the last warnings of all accounts.

The full log is not lost: every line goes to logs/<label>.log and, for all accounts together, logs/fleet.log
(each file is rotated to *.1 at 5 MB).

Modes report what they are doing with c.report(state="sailing to xakhoi", boat="3 trips · 41 fish"): `state` fills
the State column, every other keyword is one part of the Sold / done column. Energy, money and goods come
straight from the game state (c.you), the Sạp numbers from the stall.Keeper (c.keeper).

python bot.py fleet … --plain keeps the old scrolling log (the log files are written either way).
"""
import os
import re
import shutil
import sys
import threading
import time
import unicodedata
from collections import deque

LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
REFRESH = 2.0
MAX_LOG_BYTES = 5_000_000
WARN_KEEP = 6
HOLD = 20   # boat hold (boat.HOLD)

# Log lines that are worth a look: shown in the warning list under the table.
WARN_RE = re.compile(r"rejected|failed|not enough|could not|cannot|can't|no way|blocked|too low|stopping|aborting|"
                     r"kicked|connection lost|interrupted|invalid|error|timeout|no response|logged in elsewhere|"
                     r"not reachable|sold out|nothing left|expired|keeps getting|postponed|did not arrive", re.I)

# Short names for the goods column
SHORT = {
    "ca_tuoi": "Khay", "muc_tuoi": "Mực", "hai_san_cao_cap": "Hải sản",
    "mat_ong_tho": "Sáp", "mat_ong_rung": "Mật ong",
    "da_quy_tho": "Đá quý", "kim_cuong_tho": "KC thô", "dat_set": "Đất sét",
    "nhan_da_quy": "Nhẫn", "nhan_kim_cuong_ls": "Nhẫn KC", "binh_gom": "Bình gốm",
    "bap": "Bắp", "rau_cu": "Rau củ", "ca_chua": "Cà chua", "thao_moc": "Thảo mộc", "bi_do": "Bí đỏ",
    "dua_hau": "Dưa hấu", "trai_cay": "Trái cây",
    "go_thong": "Khúc gỗ",
    "sua_tuoi": "Sữa", "thit_bo": "Thịt bò", "thit_heo": "Thịt heo", "thit_ga": "Thịt gà",
}
FISH_GOODS = ("ca_tuoi", "muc_tuoi", "hai_san_cao_cap")

_lock = threading.RLock()
BOARDS = {}                      # label -> Board, in start order
WARNINGS = deque(maxlen=50)      # (time, label, text)
FILES = False                    # write logs/*.log
ACTIVE = False                   # the table is on screen: log lines don't go to the terminal
_STARTED = time.time()


class Board:
    def __init__(self, label, mode):
        self.label, self.mode = label, mode
        self.c = None
        self.state, self.state_at = "starting …", time.time()
        self.parts = {}                 # key -> text for the Sold / done column
        self.last, self.last_at = "", None
        self.start_money = None
        self.money_seen = None          # last known money (also while offline)
        self.summary, self.in_summary = [], False
        self.stall = {"keeper": None, "units0": 0, "till0": 0, "stocked0": 0, "taken0": 0,
                      "carry_units": 0, "carry_rev": 0, "units": 0, "rev": 0}


# ---------- Registry ----------
def register(label, mode):
    with _lock:
        if label not in BOARDS:
            BOARDS[label] = Board(label, mode)
        return BOARDS[label]


def attach(label, c):
    """A (re)connected client: its game state feeds the table."""
    if not label:
        return
    with _lock:
        b = register(label, getattr(c, "mode", "?"))
        b.c = c
        money = int((c.you or {}).get("money") or 0) if c.you else None
        if b.start_money is None and money is not None:
            b.start_money = money


def report(label, state=None, **parts):
    if not label:
        return
    with _lock:
        b = BOARDS.get(label)
        if not b:
            return
        if state is not None and state != b.state:
            b.state, b.state_at = state, time.time()
        for k, v in parts.items():
            if v:
                b.parts[k] = v
            else:
                b.parts.pop(k, None)


# ---------- Log lines ----------
def _safe(label):
    return re.sub(r"[^\w.-]+", "_", label, flags=re.UNICODE).strip("_") or "account"


def _write(name, line):
    path = os.path.join(LOG_DIR, name)
    try:
        if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
            os.replace(path, path + ".1")
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def capture(label, text):
    """Every log line passes here (tt_client.log). Writes the log files and keeps the last line / warnings for
    the table. True if the line must not be printed (the table is on screen)."""
    if not FILES and not ACTIVE:
        return False
    now = time.time()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    with _lock:
        if FILES:
            _write("fleet.log", f"{stamp} [{label or 'fleet'}] {text}")
            if label:
                _write(f"{_safe(label)}.log", f"{stamp} {text}")
        b = BOARDS.get(label) if label else None
        line = text.strip()
        if b and line:
            if line.startswith("====="):
                b.in_summary, b.summary = True, []
            elif b.in_summary:
                b.summary.append(line)
            else:
                b.last, b.last_at = line, now
        if line and not line.startswith("=====") and WARN_RE.search(line):
            WARNINGS.append((now, label or "fleet", line))
    return ACTIVE


# ---------- Numbers ----------
def _you(b):
    return (b.c.you if b.c else None) or {}


def _inv(y, item):
    return int((y.get("inv") or {}).get(item) or 0)


def _mat(y, item):
    return int((y.get("mats") or {}).get(item) or 0)


def money_text(n):
    return f"{n:,}đ"


def short_money(n):
    a = abs(n)
    s = f"{a / 1e6:.2f}M" if a >= 1e6 else f"{a / 1e3:.0f}k" if a >= 1e3 else f"{a}"
    return ("-" if n < 0 else "+") + s


def ago(t, now=None):
    if not t:
        return ""
    s = max(0, int((now or time.time()) - t))
    return f"{s}s" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h{s % 3600 // 60:02d}"


def _keeper(b):
    k = getattr(b.c, "keeper", None) if b.c else None
    return k if k is not None and getattr(k, "want", None) and getattr(k, "view", None) else None


def _stall_numbers(b, k):
    """Units sold and money taken at the Sạp since the table first saw it: stock then + stocked since - stock now;
    till emptied since + till now - till then. Carried over when the account reconnects (new Keeper)."""
    s = b.stall
    total = k.total()
    till = int((k.view or {}).get("till") or 0)
    stocked = sum((k.stats.get("stocked") or {}).values())
    taken = int(k.stats.get("till") or 0)
    if s["keeper"] is not k:
        s["carry_units"] += s["units"]
        s["carry_rev"] += s["rev"]
        s.update(keeper=k, units0=total, till0=till, stocked0=stocked, taken0=taken, units=0, rev=0)
    s["units"] = max(0, s["units0"] + stocked - s["stocked0"] - total)
    s["rev"] = max(0, taken - s["taken0"] + till - s["till0"])
    return s["carry_units"] + s["units"], s["carry_rev"] + s["rev"]


def goods_text(b):
    y = _you(b)
    if not y:
        return ""
    out = []
    need = int(y.get("need") or 0)
    if need >= 60:
        out.append(f"🚻 {need}")
    sick = [{"stomach": "Đau bụng", "strain": "Kiệt sức", "cold": "Cảm lạnh"}.get(s, s) for s in (y.get("sickness") or [])]
    if sick:
        out.append("🤒 " + ", ".join(sick))
    if b.mode in ("boat", "pier", "cage"):
        boat = y.get("boat") or {}
        if boat:
            out.append(f"hold {int(boat.get('count') or 0)}/{HOLD}")
        fish = sum(int(v or 0) for v in (y.get("fish") or {}).values() if isinstance(v, (int, float)))
        if fish:
            out.append(f"basket {fish}")
        out += [f"{SHORT[i]} {_inv(y, i)}" for i in FISH_GOODS if _inv(y, i)]
        if b.mode == "cage":
            try:
                import cage
                for r in cage.RECIPES.values():
                    n = _inv(y, r["item"]) if r.get("bag") == "inv" else _mat(y, r["item"])
                    if n and r["item"] not in FISH_GOODS:
                        out.append(f"{r.get('name', r['item'])} {n}")
            except Exception:
                pass
    elif b.mode == "bee":
        out.append(f"Sáp {_mat(y, 'mat_ong_tho')}/150")
        out.append(f"Mật ong {_inv(y, 'mat_ong_rung')}")
    elif b.mode == "mine":
        out += [f"{SHORT[i]} {_mat(y, i)}" for i in ("da_quy_tho", "kim_cuong_tho", "dat_set") if _mat(y, i)]
        out += [f"{SHORT[i]} {_inv(y, i)}" for i in ("nhan_da_quy", "nhan_kim_cuong_ls", "binh_gom") if _inv(y, i)]
    elif b.mode == "farm":
        out += [f"{SHORT[i]} {_inv(y, i)}" for i in ("bap", "rau_cu", "ca_chua", "thao_moc", "bi_do", "dua_hau",
                                                     "trai_cay") if _inv(y, i)]
    elif b.mode == "wood":
        out.append(f"Khúc gỗ {_mat(y, 'go_thong')}/150")
        if _mat(y, "go_xe"):
            out.append(f"Gỗ xẻ {_mat(y, 'go_xe')}/150")
    elif b.mode == "dive":
        out.append(f"Sò điệp {_mat(y, 'so_diep')}/150")
        if _mat(y, "ngoc_trai"):
            out.append(f"Ngọc trai {_mat(y, 'ngoc_trai')}")
        if _inv(y, "trang_suc_ngoc"):
            out.append(f"Trang sức {_inv(y, 'trang_suc_ngoc')}")
    elif b.mode == "pen":
        pid = next((p for p, sh in (((y.get("lamson") or {}).get("shops")) or {}).items()
                    if p.startswith("CNL") and (sh or {}).get("owner") == y.get("id")), None)
        if pid:
            clean = (((y.get("lamson") or {}).get("shops") or {}).get(pid) or {}).get("clean")
            out.append(f"{pid} sạch {100 if clean is None else int(clean)}%")
        out += [f"{SHORT[i]} {_inv(y, i)}" for i in ("bap", "rau_cu", "sua_tuoi", "thit_bo", "thit_heo", "thit_ga")
                if _inv(y, i)]
    k = _keeper(b)
    if k:
        stock = k.stock()
        on = " · ".join(f"{SHORT.get(i, i)} {int((st or {}).get('qty') or 0)}" for i, st in stock.items()
                        if int((st or {}).get("qty") or 0) > 0) or "empty"
        out.append(f"Sạp {k.sid()}: {on}")
        if b.mode == "stall":
            bag = " · ".join(f"{SHORT.get(i, i)} {_inv(y, i)}" for i, _ in k.wanted_items() if _inv(y, i))
            if bag:
                out.append(f"bag: {bag}")
    return " · ".join(out)


def sold_text(b):
    out = []
    k = _keeper(b)
    if k:
        units, rev = _stall_numbers(b, k)
        out.append(f"sold {units} · {rev / 1000:,.0f}k")
    out += list(b.parts.values())
    return " · ".join(out)


# ---------- Drawing ----------
def width(s):
    w = 0
    for ch in s:
        if unicodedata.combining(ch):
            continue
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def fit(s, n, pad=True):
    """Cut s to display width n (with …) and pad it with spaces."""
    s = s.replace("\n", " ")
    if width(s) > n:
        out, w = "", 0
        for ch in s:
            cw = 0 if unicodedata.combining(ch) else 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
            if w + cw > n - 1:
                break
            out, w = out + ch, w + cw
        s = out + "…"
    return s + " " * (n - width(s)) if pad else s


C = {"bold": "\x1b[1m", "dim": "\x1b[2m", "red": "\x1b[31m", "green": "\x1b[32m", "yellow": "\x1b[33m",
     "cyan": "\x1b[36m", "off": "\x1b[0m"}


def _seg(text, n, style=None, color=True):
    t = fit(text, n)
    return f"{C[style]}{t}{C['off']}" if style and color else t


def frame(cols=None, rows=None, color=True):
    """The whole table as a list of lines (ANSI colors if color)."""
    if cols is None or rows is None:
        size = shutil.get_terminal_size((140, 40))
        cols, rows = cols or size.columns, rows or size.lines
    cols = max(60, cols)
    now = time.time()
    with _lock:
        boards = list(BOARDS.values())
        warns = list(WARNINGS)[-WARN_KEEP:]
    for b in boards:
        y = _you(b)
        if y:
            b.money_seen = int(y.get("money") or 0)
    # header
    clock = next((b.c.clock_now() for b in boards if b.c and b.c.clock_now() is not None), None)
    game = f"game day {int(clock // 1440)}, {int(clock % 1440 // 60):02d}:{int(clock % 60):02d}" if clock else "game time ?"
    money = [(b.money_seen, b.start_money) for b in boards]
    total = sum(m for m, _ in money if m is not None)
    start = sum(s for m, s in money if m is not None and s is not None)
    hours = (now - _STARTED) / 3600
    delta = total - start
    rate = f", {short_money(int(delta / hours))}/h" if hours > 0.08 else ""
    head = (f"thitran-bot · {len(boards)} account(s) · running {ago(_STARTED, now)} · {game} · "
            f"money {money_text(total)} ({short_money(delta)}{rate})")
    lines = [_seg(head, cols, "bold", color), _seg("Ctrl+C stops all · full log: logs/<account>.log", cols, "dim", color)]

    lw = max([7] + [width(b.label) for b in boards]) + 1
    ws, we, wm = (28 if cols >= 150 else 22), 3, 20
    rest = cols - (lw + ws + we + wm) - 5 * 3   # five ' │ ' separators
    wg = max(16, rest * 3 // 5)
    wd = max(10, rest - wg)
    sep = " │ "
    hdr = sep.join([fit("Account", lw), fit("State", ws), fit("En", we), fit("Money  (since start)", wm),
                    fit("Goods", wg), fit("Sold / done", wd, pad=False)])
    lines.append(_seg(hdr, cols, "bold", color))
    lines.append("─" * cols)
    for b in boards:
        y = _you(b)
        online = bool(b.c and getattr(b.c, "alive", False))
        en =str(int(y.get("energy") or 0)) if y and online else "–"
        m = b.money_seen
        if m is None:
            mt, mstyle = "–", None
        else:
            d = m - (b.start_money if b.start_money is not None else m)
            mt = f"{m:,}đ {short_money(d)}"
            mstyle = "green" if d > 0 else "red" if d < 0 else None
        state = f"{b.state} ({ago(b.state_at, now)})"
        sstyle = None if online else "yellow"
        row = sep.join([_seg(b.label, lw, "cyan", color), _seg(state, ws, sstyle, color), _seg(en, we, None, color),
                        _seg(mt, wm, mstyle, color), _seg(goods_text(b), wg, None, color),
                        _seg(sold_text(b), wd, None, color)])
        lines.append(row)
        last = f"{time.strftime('%H:%M:%S', time.localtime(b.last_at))} {b.last}" if b.last_at else ""
        lines.append(_seg(" " * lw + " └ " + last, cols, "dim", color))
    lines.append("─" * cols)
    room = rows - len(lines) - 2
    if warns and room > 1:
        lines.append(_seg("Warnings", cols, "bold", color))
        for t, label, text in warns[-max(1, room - 1):]:
            lines.append(_seg(f"{time.strftime('%H:%M:%S', time.localtime(t))} {label}: {text}", cols, "yellow", color))
    return lines


# ---------- Screen ----------
def _enable_vt():
    """ANSI escape codes: on by default on macOS / Linux; Windows 10+ needs the console switched to VT mode."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        return bool(k.SetConsoleMode(h, mode.value | 0x0004))   # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        return False


def no_quick_edit():
    """Windows console: switch off QuickEdit. With it on, one click into the window selects text and freezes every
    write to the console – all accounts stop until Esc / Enter is pressed."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)   # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)   # - ENABLE_QUICK_EDIT_MODE, + ENABLE_EXTENDED_FLAGS
    except Exception:
        pass


def can_draw():
    return sys.stdout.isatty() and _enable_vt()


class Dashboard:
    def __init__(self):
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="status", daemon=True)

    def start(self):
        global ACTIVE
        ACTIVE = True
        sys.stdout.write("\x1b[?1049h\x1b[?25l")   # alternate screen, hide the cursor
        sys.stdout.flush()
        self.thread.start()

    def _loop(self):
        while not self.stop_ev.is_set():
            try:
                text = "\x1b[H" + "\x1b[K\n".join(frame()) + "\x1b[K\x1b[J"
                sys.stdout.write(text)
                sys.stdout.flush()
            except Exception as e:   # never let drawing break the bot
                _write("fleet.log", f"status table failed: {e!r}")
            self.stop_ev.wait(REFRESH)

    def stop(self):
        """Back to the normal screen; print the last table and the end summaries of the accounts."""
        global ACTIVE
        self.stop_ev.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5)
        ACTIVE = False
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        final()


def final():
    """Last table plus every account's end summary, in the normal terminal (also with --plain: not needed)."""
    print("\n".join(frame(rows=200)))
    with _lock:
        for b in BOARDS.values():
            if b.summary:
                print(f"{C['bold']}{b.label}{C['off']}")
                for line in b.summary[-8:]:
                    print("  " + line)
    print(f"Full logs: {LOG_DIR}")
