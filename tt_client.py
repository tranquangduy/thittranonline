"""
tt_client.py – shared Socket.IO connection to the game server.

Protocol (read from the browser client, as of build 25c53cc730a7 / CLIENT_REV 2):
  Connection : wss://<host>/socket.io/?EIO=4&transport=websocket, auth = {token, tab, rev}
  Actions    : emit('act', {type, ...payload}, ack) -> {ok: true, ...} | {ok: false, error}
  Movement   : emit('move', {x, z, ry, a, space})
  Game state : 'init' (once, the complete world) and 'you' (own game state on every change)
               or 'youd' {s: changed keys, d: removed keys} (delta of the own game state, merged into you),
               plus partial updates: 'energy' {e} and 'ls' (= you.lamson: workshops, Lồng bè, Thửa đồi)
  Game time  : 'clock' {c, ...} or init.clock – game minutes, 2 game minutes per real second
  Correction : 'pos' {x, z, space} – the server sets the position (teleport, boat launch, anti-cheat)
  Session    : 'kicked' – only one session per account is allowed
  Notices    : 'notice' {kind, ...} – e.g. kind 'trade-invite' {from, name} (/js/main.js onNotice)
  Trade      : 'trade' {id, with, mine, theirs, bothLocked, readyAt, now, warn} or {id, closed, done, reason}
               (/js/p2p-ui.js onTrade) – see handover.py
"""
import math
import random
import threading
import time
import uuid

import socketio

import status

CLIENT_REV = 2
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# Animation codes, as the browser sends them in the move packet
ANIM_IDLE, ANIM_WALK, ANIM_RUN, ANIM_BOAT = 0, 1, 2, 7
# Browser (js/view-mode.js PACE.third): walk 5.2 m/s, run (Shift) 9 m/s. No running with a cold or an urgent need
# (shared/needs.js NEED.URGENT 85), exactly like the browser.
RUN_SPEED = 8.5
NEED_URGENT = 85
RUN_STRIKES = 3
RUN_RETRY = 300                     # s: after the server rejected running, walk this long, then run again
WALK_FALLBACK = 4.0
# /shared/world.js TIME.GAME_MIN_PER_SEC: 1 game day = 12 real minutes
GAME_MIN_PER_SEC = 2

# Global stop for fleet mode: Ctrl+C in the main thread sets the event,
# and all account threads then exit via the alive check.
STOP = threading.Event()
_print_lock = threading.Lock()


def log(*a, label=None):
    if status.capture(label, " ".join(str(x) for x in a)):
        return   # the fleet status table is on screen: the line went to logs/ only
    stamp = time.strftime("[%H:%M:%S]")
    prefix = f"[{label}]" if label else ""
    with _print_lock:
        print(stamp, prefix, *a, flush=True)


class GameClient:
    def __init__(self, url, token, debug=False, label=""):
        self.url = url.rstrip("/")
        self.token = token
        self.debug = debug
        self.label = label
        self.sio = socketio.Client(reconnection=False, logger=False, engineio_logger=False)
        self.you = None
        self.x = self.z = None
        self.ry = math.pi
        self.space = "town"
        self.kicked = None
        self.corrections = 0
        self.run_speed = RUN_SPEED   # 0 = never run (--no-run); set to 0 when the server keeps rejecting it
        self.run_strikes = 0
        self.run_pause_until = 0.0   # time.monotonic() until which the bot walks (server rejected running)
        self.last_error = None  # reason for the last rejected action (e.g. weather)
        self._clock = None      # last game time from the server (game minutes)
        self._clock_at = 0.0    # time.monotonic() when it was received
        self.moved_at = time.monotonic()   # last time the bot sent a new position
        self.notice_hooks = []  # callables(notice dict), run for every 'notice' (handover.py: trade invites)
        self.trade = None       # last 'trade' view from the server (handover.py)
        self.trade_changed = threading.Condition()
        self._ready = threading.Event()
        self._wire()

    def log(self, *a):
        log(*a, label=self.label)

    def report(self, state=None, **parts):
        """Fleet status table (status.py): what the bot is doing now (state) and what it has achieved so far
        (each keyword is one part of the Sold / done column, e.g. boat="3 trips · 41 fish")."""
        status.report(self.label, state, **parts)

    # ---------- Events ----------
    def _wire(self):
        sio = self.sio

        @sio.event
        def connect():
            self.log("Connected to", self.url)

        @sio.event
        def connect_error(err):
            self.log("Connection error:", err)

        @sio.event
        def disconnect(*_):
            self.log("Disconnected.")

        @sio.on("init")
        def on_init(data):
            self.log(f"init received (build {data.get('build')})")
            self._set_clock(data.get("clock"))
            self._set_you(data.get("you"))

        @sio.on("you")
        def on_you(data):
            self._set_you(data)

        @sio.on("youd")
        def on_youd(data):
            # Delta of the own game state (/js/main.js): s = changed keys, d = removed keys. Without this the bot
            # keeps a stale state (boat hold, fish basket, energy, need …) once the server sends only deltas.
            if self.you is None or not isinstance(data, dict):
                return
            you = {**self.you, **(data.get("s") or {})}
            for k in data.get("d") or []:
                you.pop(k, None)
            self.you = you

        @sio.on("clock")
        def on_clock(data):
            if isinstance(data, dict):
                self._set_clock(data.get("c"))

        @sio.on("energy")
        def on_energy(data):
            if self.you is not None and isinstance(data, dict) and isinstance(data.get("e"), (int, float)):
                self.you["energy"] = data["e"]

        @sio.on("ls")
        def on_ls(data):
            # Partial update: workshops / Lồng bè / Thửa đồi (the browser replaces state.you.lamson with it)
            if self.you is not None and isinstance(data, dict):
                self.you["lamson"] = data

        @sio.on("pos")
        def on_pos(data):
            self.corrections += 1
            self.x, self.z = data.get("x", self.x), data.get("z", self.z)
            self.space = data.get("space") or self.space
            self.log(f"Server sets position -> ({self.x:.1f}, {self.z:.1f})")

        @sio.on("notice")
        def on_notice(n):
            if isinstance(n, dict):
                for hook in list(self.notice_hooks):
                    try:
                        hook(n)
                    except Exception as e:   # a hook must never break the event loop
                        self.log("notice hook failed:", repr(e))

        @sio.on("trade")
        def on_trade(v):
            if isinstance(v, dict):
                with self.trade_changed:
                    self.trade = {**v, "_at": time.monotonic()}
                    self.trade_changed.notify_all()

        @sio.on("kicked")
        def on_kicked(msg):
            self.kicked = msg
            self.log("Kicked by the server:", msg)

        if self.debug:
            @sio.on("*")
            def catch_all(event, *data):
                if event not in ("snap", "clock"):
                    self.log("<-", event, str(data)[:200])

    def _set_you(self, you):
        if not you:
            return
        first = self.you is None
        self.you = you
        if first:
            self.x, self.z = you.get("x"), you.get("z")
            self.ry = you.get("ry", self.ry)
        self._ready.set()

    def _set_clock(self, c):
        if isinstance(c, (int, float)):
            self._clock = float(c)
            self._clock_at = time.monotonic()

    def clock_now(self):
        """Current game time in game minutes (like clockNow() in the browser). None until a time has arrived."""
        if self._clock is None:
            return None
        return self._clock + (time.monotonic() - self._clock_at) * GAME_MIN_PER_SEC

    # ---------- Connection ----------
    def connect(self):
        auth = {"token": self.token, "tab": str(uuid.uuid4()), "rev": CLIENT_REV}
        headers = {"User-Agent": UA, "Origin": self.url}
        self.sio.connect(self.url, auth=auth, headers=headers, transports=["websocket"],
                         socketio_path="socket.io", wait_timeout=15)
        if not self._ready.wait(15):
            raise RuntimeError("No game state received from the server – token invalid or expired?")
        y = self.you
        self.log(f"Logged in as {y.get('name')} · Money {y.get('money'):,} · Energy {y.get('energy')} · "
                 f"Position ({self.x:.1f}, {self.z:.1f})")

    def close(self):
        if self.sio.connected:
            self.sio.disconnect()

    @property
    def alive(self):
        return self.sio.connected and not self.kicked and not STOP.is_set()

    # ---------- Actions ----------
    def act(self, type_, quiet=False, **payload):
        """Like net.js: emit('act') with ack. Returns the result dict or None."""
        try:
            res = self.sio.call("act", {**payload, "type": type_}, timeout=8)
        except socketio.exceptions.TimeoutError:
            self.log(f"{type_}: no response (timeout)")
            self.last_error = "timeout"
            return None
        if not isinstance(res, dict) or res.get("ok") is not True:
            err = res.get("error") if isinstance(res, dict) else res
            self.last_error = err if isinstance(err, str) else None
            if not quiet:
                self.log(f"{type_}: rejected -> {err}")
            return None
        self.last_error = None
        if self.debug:
            self.log(f"{type_} ->", res)
        if res.get("msg"):
            self.log(f"{type_}: {res['msg']}")
        return res

    def send_pos(self, anim=ANIM_IDLE):
        if anim != ANIM_IDLE:
            self.moved_at = time.monotonic()
        self.sio.emit("move", {"x": self.x, "z": self.z, "ry": self.ry, "a": anim, "space": self.space})

    def travel(self, tx, tz, speed, anim, tick=0.1, max_corrections=None):
        """Drives/walks to the target in small steps, just like the browser sends a move every ~100 ms.
        speed in m/s – keep it below the server limit, otherwise the server resets the position via 'pos'.
        max_corrections: give up after this many 'pos' resets on the way (e.g. walking into a wall)."""
        running = anim == ANIM_WALK and self.can_run(speed)
        if running:
            speed, anim = self.run_speed, ANIM_RUN
        step = speed * tick
        start = self.corrections
        reset_running = False
        while self.alive:
            if running and self.corrections > start:
                # Reset while running: walk the rest of this leg. If it then gets through without a reset, the
                # server did not accept the running speed (a wall would stop the walking just the same).
                running, reset_running = False, True
                speed, anim = speed if speed < self.run_speed else WALK_FALLBACK, ANIM_WALK
                step, start = speed * tick, self.corrections
            if max_corrections is not None and self.corrections - start >= max_corrections:
                break
            dx, dz = tx - self.x, tz - self.z
            dist = math.hypot(dx, dz)
            if dist < 0.3:
                break
            k = min(1.0, step / dist)
            self.x += dx * k
            self.z += dz * k
            self.ry = math.atan2(dx, dz)
            self.send_pos(anim)
            time.sleep(tick + random.uniform(0, 0.02))
        if reset_running and self.corrections == start and math.hypot(tx - self.x, tz - self.z) < 0.3:
            self.run_strikes += 1
            if self.run_strikes >= RUN_STRIKES:
                self.log(f"The server keeps resetting the position while running ({self.run_speed} m/s) – "
                         f"walking for {RUN_RETRY // 60} min, then running again.")
                self.run_pause_until = time.monotonic() + RUN_RETRY
                self.run_strikes = 0
        elif running and self.corrections == start:
            self.run_strikes = 0
        self.send_pos(ANIM_IDLE if anim != ANIM_BOAT else ANIM_BOAT)

    def can_run(self, speed):
        y = self.you or {}
        return self.run_speed > speed and time.monotonic() >= self.run_pause_until and (y.get("need") or 0) < NEED_URGENT and "cold" not in (y.get("sickness") or [])

    def sleep(self, seconds, step=0.5):
        """Waits, but returns immediately once the connection is gone or Ctrl+C was pressed."""
        end = time.monotonic() + max(0.0, seconds)
        while self.alive:
            left = end - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(step, left))

    def energy(self):
        return (self.you or {}).get("energy") or 0

    def money(self):
        return int((self.you or {}).get("money") or 0)

    def inv(self, item):
        return int(((self.you or {}).get("inv") or {}).get(item) or 0)
