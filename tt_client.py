"""
tt_client.py – gemeinsame Socket.IO-Verbindung zum Spielserver.

Protokoll (aus dem Browser-Client ausgelesen, Stand Build 25c53cc730a7 / CLIENT_REV 2):
  Verbindung : wss://<host>/socket.io/?EIO=4&transport=websocket, auth = {token, tab, rev}
  Aktionen   : emit('act', {type, ...payload}, ack) -> {ok: true, ...} | {ok: false, error}
  Bewegung   : emit('move', {x, z, ry, a, space})
  Spielstand : 'init' (einmal, komplette Welt) und 'you' (eigener Spielstand bei jeder Änderung)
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


def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)


class GameClient:
    def __init__(self, url, token, debug=False):
        self.url = url.rstrip("/")
        self.token = token
        self.debug = debug
        self.sio = socketio.Client(reconnection=False, logger=False, engineio_logger=False)
        self.you = None
        self.x = self.z = None
        self.ry = math.pi
        self.space = "town"
        self.kicked = None
        self.corrections = 0
        self._ready = threading.Event()
        self._wire()

    # ---------- Events ----------
    def _wire(self):
        sio = self.sio

        @sio.event
        def connect():
            log("Verbunden mit", self.url)

        @sio.event
        def connect_error(err):
            log("Verbindungsfehler:", err)

        @sio.event
        def disconnect(*_):
            log("Verbindung getrennt.")

        @sio.on("init")
        def on_init(data):
            log(f"init erhalten (build {data.get('build')})")
            self._set_you(data.get("you"))

        @sio.on("you")
        def on_you(data):
            self._set_you(data)

        @sio.on("pos")
        def on_pos(data):
            self.corrections += 1
            self.x, self.z = data.get("x", self.x), data.get("z", self.z)
            self.space = data.get("space") or self.space
            log(f"Server setzt Position -> ({self.x:.1f}, {self.z:.1f})")

        @sio.on("kicked")
        def on_kicked(msg):
            self.kicked = msg
            log("Vom Server gekickt:", msg)

        if self.debug:
            @sio.on("*")
            def catch_all(event, *data):
                if event not in ("snap", "clock"):
                    log("<-", event, str(data)[:200])

    def _set_you(self, you):
        if not you:
            return
        first = self.you is None
        self.you = you
        if first:
            self.x, self.z = you.get("x"), you.get("z")
            self.ry = you.get("ry", self.ry)
        self._ready.set()

    # ---------- Verbindung ----------
    def connect(self):
        auth = {"token": self.token, "tab": str(uuid.uuid4()), "rev": CLIENT_REV}
        headers = {"User-Agent": UA, "Origin": self.url}
        self.sio.connect(self.url, auth=auth, headers=headers, transports=["websocket"],
                         socketio_path="socket.io", wait_timeout=15)
        if not self._ready.wait(15):
            raise RuntimeError("Kein Spielstand vom Server erhalten – Token ungültig oder abgelaufen?")
        y = self.you
        log(f"Eingeloggt als {y.get('name')} · Geld {y.get('money'):,} · Energie {y.get('energy')} · "
            f"Position ({self.x:.1f}, {self.z:.1f})")

    def close(self):
        if self.sio.connected:
            self.sio.disconnect()

    @property
    def alive(self):
        return self.sio.connected and not self.kicked

    # ---------- Aktionen ----------
    def act(self, type_, quiet=False, **payload):
        """Wie net.js: emit('act') mit Ack. Gibt das Ergebnis-Dict oder None zurück."""
        try:
            res = self.sio.call("act", {**payload, "type": type_}, timeout=8)
        except socketio.exceptions.TimeoutError:
            log(f"{type_}: keine Antwort (Timeout)")
            return None
        if not isinstance(res, dict) or res.get("ok") is not True:
            if not quiet:
                err = res.get("error") if isinstance(res, dict) else res
                log(f"{type_}: abgelehnt -> {err}")
            return None
        if self.debug:
            log(f"{type_} ->", res)
        if res.get("msg"):
            log(f"{type_}: {res['msg']}")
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

    def energy(self):
        return (self.you or {}).get("energy") or 0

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
                log(f"Kein {food} mehr im Inventar.")
                break
            before = self.energy()
            if not self.act("item:use", item=food):
                break
            time.sleep(0.6)  # auf 'you' warten
            after = self.energy()
            log(f"{food} gegessen: Energie {before} -> {after} (noch {self.inv(food)} übrig)")
            if after <= before:  # Maximum erreicht oder Server zieht nicht nach
                break
        return self.energy() >= need
