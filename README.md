# thitran-bot

Ein Python-Client für **Thị Trấn Bình Minh** (thitranonline.com), mit dem du den eigenen Spielserver testen kannst. Er spricht direkt das Socket.IO-Protokoll des Servers und automatisiert zwei Arten zu angeln:

| Modus | Was passiert |
|---|---|
| `pier` | Angeln mit der Angel am Steg (Bến câu cá): auswerfen, auf den Biss warten, anschlagen |
| `boat` | Bei Bác Lâm ein Boot holen, zum Fanggrund fahren, Netze auswerfen, zurückfahren und an die Fangflotte verkaufen |

> Nur gegen den eigenen Server bzw. mit Erlaubnis des Betreibers einsetzen.

## Installation

```bash
cd thitran-bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Dann den Token in `.env` eintragen. So bekommst du ihn: Im Browser einloggen, mit **F12** die Entwicklertools öffnen und in der **Konsole** `localStorage.getItem('token')` eingeben.

⚠️ Der Server erlaubt **nur eine Sitzung pro Konto**. Sobald der Bot sich verbindet, wird der Browser ausgeloggt (Ereignis `kicked`), und umgekehrt. Für mehrere Accounts brauchst du also mehrere **getrennte Spielkonten** mit je eigenem Token.

## Mehrere Accounts gleichzeitig (fleet)

Trage in der `.env` ein Token pro Konto ein:

```
TT_TOKEN_1=...
TT_TOKEN_2=...
TT_TOKEN_3=...
```

Dann startest du alle parallel mit einem Standard-Modus:

```bash
python bot.py fleet boat --ground xakhoi --keep --trips 0 --refill-to 30
```

Jeder Account läuft in einem eigenen Thread, bekommt einen eigenen Namen im Log (`[acc1]`, `[acc2]`, …) und macht dasselbe. **Strg+C** beendet alle sauber (sie fahren noch zu Ende und verkaufen).

**Pro Account etwas anderes** (z. B. einer Boot, einer Angeln): in der `.env` überschreiben.

```
TT_LABEL_1=Boot-Haupt
TT_MODE_1=boat
TT_ARGS_1=--ground xakhoi --keep --trips 0 --refill-to 30

TT_LABEL_2=Angler
TT_MODE_2=pier
TT_ARGS_2=--spot 0 --buy-bait --sell
```

`TT_MODE_<n>` / `TT_ARGS_<n>` haben Vorrang vor dem, was hinter `fleet` steht; wo sie fehlen, gilt der Standard aus der Befehlszeile. Dasselbe Token zweimal wird übersprungen, damit sich ein Konto nicht selbst auswirft.

## Benutzung

### Angeln am Steg

```bash
python bot.py pier                          # Angelplatz 0, bis Köder oder Energie leer sind
python bot.py pier --spot 2 --max-casts 30  # 30 Würfe an Platz 2
python bot.py pier --buy-bait --sell        # Köder automatisch nachkaufen, am Ende alles verkaufen
```

| Option | Bedeutung |
|---|---|
| `--spot 0-3` | Angelplatz auf dem Steg |
| `--max-casts N` | Höchstzahl der Würfe (0 = unbegrenzt) |
| `--buy-bait`, `--bait-packs N` | Köder bei Chú Hải nachkaufen (10 Stück pro Packung, 2.000 đ) |
| `--sell` | Am Ende alle Fische bei Chú Hải verkaufen |
| `--hook-offset MS` | Wann angeschlagen wird, relativ zum Biss (Standard +200 ms) |

### Mit dem Boot

```bash
python bot.py boat                              # 1 Ausfahrt zum nahen Fanggrund
python bot.py boat --ground xakhoi --trips 3    # 3 Ausfahrten zum fernen Fanggrund
python bot.py boat --keep                       # beim Anlegen bis zu 50 % der Fische behalten
```

| Option | Bedeutung |
|---|---|
| `--ground` | `ganbo` (nah, 2–3 Fische pro Netz), `ransanho` (Korallenriff, 2–4), `xakhoi` (weit draußen, 3–5, mehr seltene Fische) |
| `--trips N` | Anzahl der Ausfahrten (0 = bis die Energie leer ist) |
| `--hold N` | Schon bei N Fischen umkehren (Standard: voller Laderaum, 20) |
| `--keep` | Fische teilweise behalten statt alles zu verkaufen |
| `--boat-speed` | Fahrgeschwindigkeit in m/s (Standard 8, im Spiel höchstens 10) |
| `--haul-offset MS` | Wann das Netz eingeholt wird, relativ zur Netzzeit (Standard +150 ms) |

Voraussetzungen im Spiel: mindestens Level 2, 10 Energie für die Ausfahrt und 3 pro Netz. Bei Regen (`drizzle`) lässt der Server keine Ausfahrt zu.

### Energie automatisch aufladen

Wenn die Energie nicht mehr für den nächsten Wurf, das nächste Netz oder die nächste Ausfahrt reicht, isst der Bot **Bánh mì thịt** aus dem Inventar (`act item:use {item: "banh_mi"}`, +25 Energie). Er isst so lange, bis `--refill-to` erreicht ist (Standard 90). Er hört auf, wenn keine Brote mehr da sind oder die Energie nicht mehr steigt, weil das Maximum erreicht ist. Auf dem Boot isst er direkt an Bord. Lehnt der Server das ab, fährt er zurück und verkauft.

| Option | Bedeutung |
|---|---|
| `--no-eat` | Nicht automatisch essen, bei wenig Energie einfach stoppen |
| `--food ID` | Anderes Essen verwenden, z. B. `com_tam` (+45), `ca_phe` (+15) |
| `--refill-to N` | So lange essen, bis diese Energie erreicht ist |

Gekauft werden die Brote nicht automatisch. Sie müssen schon im Inventar sein.

### Optionen für beide Modi

`--min-energy N` (Energie-Reserve, die nicht verbraucht wird), `--pause` und `--jitter` (Wartezeit zwischen Aktionen), `--debug` (alle Server-Ereignisse anzeigen), `--url` und `--token`.

## Protokoll

Ausgelesen aus dem Browser-Client (Build `25c53cc730a7`, `CLIENT_REV = 2`).

**Verbindung**
- Adresse: `wss://thitranonline.com/socket.io/?EIO=4&transport=websocket`
- Beim Verbinden mitgeschickt: `auth = { token, tab: <uuid>, rev: 2 }`
- Der Token ist eine zufällige Zeichenfolge aus 64 Hex-Zeichen (kein JWT). Er stammt aus `POST /api/login`.

**Nachrichten**
- `emit('act', {type, ...payload}, ack)`: Antwort `{ok: true, ...}` oder `{ok: false, error}`
- `emit('move', {x, z, ry, a, space})`: der Browser schickt das alle ~100 ms. `a` ist die Animation: 0 = steht, 7 = Boot.
- Vom Server kommen:
  - `init`: die ganze Welt beim Verbinden
  - `you`: der komplette eigene Spielstand, bei jeder Änderung neu
  - `pos`: der Server setzt die Position
  - `snap`: die Positionen der anderen Spieler
  - `clock`: Uhrzeit, Wetter und Stadt

**Angeln am Steg** (`/js/fishing.js`, `/shared/world.js` → `FISHING`)

| Aktion | Payload | Antwort |
|---|---|---|
| `fish:cast` | `{spot}` | `{biteIn, window, bait}` |
| `fish:hook` | – | `{fish, name?, icon?, price?}` |
| `fish:cancel` | – | |
| `fish:bait` | `{packs}` | |
| `fish:sell` | – | |

Werte im Spiel: Biss nach 3–9 s, 1.400 ms Zeit zum Anschlagen, 600 ms Toleranz für Verzögerung, 3 Energie pro Wurf. Angelplätze: x ∈ {-64, -60.5, -57, -53.5}, z = -73.4. Chú Hải steht bei (-46.5, -72).

**Boot** (`/js/main.js`, `/shared/sea.js` → `SEA`, `FISHING_GROUNDS`)

| Aktion | Payload | Bemerkung |
|---|---|---|
| `boat:start` | – | bei Bác Lâm (62, -71.6), Level ≥ 2, 10 Energie |
| `boat:cast` | – | Boot muss stehen; Antwort `{ms}` (4.000 ms) |
| `boat:haul` | – | Boot darf seit dem Auswerfen höchstens 2,5 m getrieben sein |
| `boat:end` | `{keep?}` | am Anleger (51.5, -82), Reichweite 12 m |

**Inventar** (`/js/panels.js`, `/shared/world.js` → `ITEMS`)

| Aktion | Payload | Bemerkung |
|---|---|---|
| `item:use` | `{item}` | Essen gibt Energie: `banh_mi` +25, `com_tam` +45, `ca_phe` +15, `tra_sua` +12, `nuoc_ngot` +8 |

Der Laderaum fasst 20 Fische. Die Fangflotte zahlt 65 % des Marktpreises. Die höchste Geschwindigkeit ist 10 m/s. Auf dem Hinweg fährt der Bot erst gerade nach (51.5, -100), damit er den Steg (x 56.2–61.8) umfährt.

## Ideen für den Pentest

| Test | Befehl | Erwartet bei einem sicheren Server |
|---|---|---|
| Zu früh anschlagen | `pier --hook-offset -2000` | `fish:hook` wird abgelehnt |
| Zu spät anschlagen | `pier --hook-offset 3000` | kein Fang |
| Netz zu früh einholen | `boat --haul-offset -3000` | `boat:haul` wird abgelehnt |
| Zu schnell fahren | `boat --boat-speed 40` | `pos`-Korrekturen; der Zähler steht in der Zusammenfassung |
| Ohne Pause spammen | `--pause 0 --jitter 0` | Rate-Limit greift |
| Weit weg vom NPC kaufen oder verkaufen | `CHU_HAI` bzw. `BAC_LAM` im Code ändern | Server lehnt ab |
| Am falschen Ort angeln | `SPOTS` bzw. `GROUNDS` im Code ändern | Server lehnt ab |

**Bekannte Schwachstelle:** Die Antwort auf `fish:cast` enthält schon `biteIn`. Ein Bot weiß also im Voraus genau, wann der Fisch beißt. Besser wäre es, wenn der Server zum Biss-Zeitpunkt ein Ereignis `fish:bite` schickt und die Reaktionszeit selbst misst.

## Dateien

| Datei | Inhalt |
|---|---|
| `bot.py` | Einstiegspunkt mit den Kommandos `pier` und `boat` |
| `tt_client.py` | Verbindung, `act()`, Bewegung, Spielstand |
| `pier.py` | Ablauf beim Angeln am Steg |
| `boat.py` | Ablauf beim Bootsfischen |
