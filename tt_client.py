"""
tt_client.py – gemeinsame Socket.IO-Verbindung zum Spielserver.

Protokoll (aus dem Browser-Client ausgelesen, Stand Build 25c53cc730a7 / CLIENT_REV 2):
  Verbindung : wss://<host>/socket.io/?EIO=4&transport=websocket, auth = {token, tab, rev}
  Aktionen   : emit('act', {type, ...payload}, ack) -> {ok: true, ...} | {ok: false, error}
  Bewegung   : emit('move', {x, z, ry, a, space})
  Spielstand : 'init' (einmal, komplette Welt) und 'you' (eigener Spielstand bei jeder Änderung)
               dazu Teil-Updates: 'energy' {e} und 'ls' (= you.lamson: Werkstätten, Lồng bè, Thửa đồi)
  Spielzeit  : 'clock' {c, ...} bzw. init.clock – Spielminuten, 2 Spielminuten pro echter Sekunde
  Korrektur  : 'pos' {x, z, space} – der Server setzt die Position (Teleport, Bootsstart, Anti-Cheat)
  Sitzung    : 'kicked' – nur eine Sitzung pro Konto erlaubt
"""
import math
import random
import threading
import time
import uuid

import socketio

CLIENT_REV = 2
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# Animationscodes, wie der Browser sie im move-Paket schickt
ANIM_IDLE, ANIM_WALK, ANIM_BOAT = 0, 1, 7
# /shared/world.js TIME.GAME_MIN_PER_SEC: 1 Spieltag = 12 echte Minuten
GAME_MIN_PER_SEC = 2

# Globaler Stopp für den Fleet-Modus: Strg+C im Hauptthread setzt das Event,
# alle Account-Threads beenden sich dann über die alive-Prüfung.
STOP = threading.Event()
_print_lock = threading.Lock()


def log(*a, label=None):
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
        self.last_error = None  # Grund der letzten abgelehnten Aktion (z. B. Wetter)
        self._clock = None      # letzte Spielzeit vom Server (Spielminuten)
        self._clock_at = 0.0    # time.monotonic() beim Empfang
        self._ready = threading.Event()
        self._wire()

    def log(self, *a):
        log(*a, label=self.label)

    # ---------- Events ----------
    def _wire(self):
        sio = self.sio

        @sio.event
        def connect():
            self.log("Verbunden mit", self.url)

        @sio.event
        def connect_error(err):
            self.log("Verbindungsfehler:", err)

        @sio.event
        def disconnect(*_):
            self.log("Verbindung getrennt.")

        @sio.on("init")
        def on_init(data):
            self.log(f"init erhalten (build {data.get('build')})")
            self._set_clock(data.get("clock"))
            self._set_you(data.get("you"))

        @sio.on("you")
        def on_you(data):
            self._set_you(data)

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
            # Teil-Update: Werkstätten / Lồng bè / Thửa đồi (der Browser ersetzt damit state.you.lamson)
            if self.you is not None and isinstance(data, dict):
                self.you["lamson"] = data

        @sio.on("pos")
        def on_pos(data):
            self.corrections += 1
            self.x, self.z = data.get("x", self.x), data.get("z", self.z)
            self.space = data.get("space") or self.space
            self.log(f"Server setzt Position -> ({self.x:.1f}, {self.z:.1f})")

        @sio.on("kicked")
        def on_kicked(msg):
            self.kicked = msg
            self.log("Vom Server gekickt:", msg)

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
        """Aktuelle Spielzeit in Spielminuten (wie clockNow() im Browser). None, solange keine Zeit da ist."""
        if self._clock is None:
            return None
        return self._clock + (time.monotonic() - self._clock_at) * GAME_MIN_PER_SEC

    # ---------- Verbindung ----------
    def connect(self):
        auth = {"token": self.token, "tab": str(uuid.uuid4()), "rev": CLIENT_REV}
        headers = {"User-Agent": UA, "Origin": self.url}
        self.sio.connect(self.url, auth=auth, headers=headers, transports=["websocket"],
                         socketio_path="socket.io", wait_timeout=15)
        if not self._ready.wait(15):
            raise RuntimeError("Kein Spielstand vom Server erhalten – Token ungültig oder abgelaufen?")
        y = self.you
        self.log(f"Eingeloggt als {y.get('name')} · Geld {y.get('money'):,} · Energie {y.get('energy')} · "
                 f"Position ({self.x:.1f}, {self.z:.1f})")

    def close(self):
        if self.sio.connected:
            self.sio.disconnect()

    @property
    def alive(self):
        return self.sio.connected and not self.kicked and not STOP.is_set()

    # ---------- Aktionen ----------
    def act(self, type_, quiet=False, **payload):
        """Wie net.js: emit('act') mit Ack. Gibt das Ergebnis-Dict oder None zurück."""
        try:
            res = self.sio.call("act", {**payload, "type": type_}, timeout=8)
        except socketio.exceptions.TimeoutError:
            self.log(f"{type_}: keine Antwort (Timeout)")
            return None
        if not isinstance(res, dict) or res.get("ok") is not True:
            err = res.get("error") if isinstance(res, dict) else res
            self.last_error = err if isinstance(err, str) else None
            if not quiet:
                self.log(f"{type_}: abgelehnt -> {err}")
            return None
        self.last_error = None
        if self.debug:
            self.log(f"{type_} ->", res)
        if res.get("msg"):
            self.log(f"{type_}: {res['msg']}")
        return res

    def send_pos(self, anim=ANIM_IDLE):
        self.sio.emit("move", {"x": self.x, "z": self.z, "ry": self.ry, "a": anim, "space": self.space})

    def travel(self, tx, tz, speed, anim, tick=0.1):
        """Fährt/läuft in kleinen Schritten zum Ziel, so wie der Browser alle ~100 ms ein move schickt.
        speed in m/s – unter dem Server-Limit halten, sonst setzt der Server per 'pos' zurück."""
        step = speed * tick
        while self.alive:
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
        self.send_pos(ANIM_IDLE if anim != ANIM_BOAT else ANIM_BOAT)

    def sleep(self, seconds, step=0.5):
        """Wartet, bricht aber sofort ab, wenn die Verbindung weg ist oder Strg+C gedrückt wurde."""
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

    def ensure_energy(self, need, food="banh_mi", refill_to=90, enabled=True):
        """Isst bei zu wenig Energie aus dem Inventar (act item:use), bis refill_to erreicht ist.
        Bánh mì thịt (banh_mi) = +25 Energie, laut /shared/world.js ITEMS.
        Gibt True zurück, wenn danach mindestens `need` Energie da ist."""
        if self.energy() >= need:
            return True
        if not enabled:
            return False
        while self.alive and self.energy() < max(need, refill_to):
            if self.inv(food) <= 0:
                self.log(f"Kein {food} mehr im Inventar.")
                break
            before = self.energy()
            if not self.act("item:use", item=food):
                break
            time.sleep(0.6)  # auf 'you' warten
            after = self.energy()
            self.log(f"{food} gegessen: Energie {before} -> {after} (noch {self.inv(food)} übrig)")
            if after <= before:  # Maximum erreicht oder Server zieht nicht nach
                break
        return self.energy() >= need
