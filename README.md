# thitran-bot

Ein Python-Client für **Thị Trấn Bình Minh** (thitranonline.com), mit dem du den eigenen Spielserver testen kannst. Er spricht direkt das Socket.IO-Protokoll des Servers und automatisiert zwei Arten zu angeln sowie die Lồng-bè-Zucht:

| Modus | Was passiert |
|---|---|
| `pier` | Angeln mit der Angel am Steg (Bến câu cá): auswerfen, auf den Biss warten, anschlagen |
| `boat` | Bei Bác Lâm ein Boot holen, zum Fanggrund fahren, Netze auswerfen, zurückfahren und an die Fangflotte verkaufen |
| `cage` | Lồng bè auf Đảo Hải Ngọc: Tôm hùm einsetzen, ernten, sofort nachsetzen und die Miete rechtzeitig verlängern |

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

**Pro Account etwas anderes:** in der `.env` mit `TT_MODE_<n>` und `TT_ARGS_<n>` überschreiben. Beispiel: Account 1 fährt Boot, Account 2 züchtet Tôm hùm im Lồng bè LB5.

```
# Account 1: Boot. Modus und Optionen kommen aus der fleet-Befehlszeile.
TT_TOKEN_1=...
TT_LABEL_1=Boot

# Account 2: Tôm hùm im Lồng bè LB5 (der Account muss LB5 gemietet haben und auf Đảo Hải Ngọc stehen)
TT_TOKEN_2=...
TT_LABEL_2=Lobster
TT_MODE_2=cage
TT_ARGS_2=--cage LB5 --recipe tomhum --qty 4
```

Starten:

```bash
.venv/bin/python bot.py fleet boat --ground xakhoi --keep --trips 0 --refill-to 30
```

Account 1 nimmt den Standard-Modus `boat` mit den Optionen aus der Befehlszeile. Account 2 läuft wegen `TT_MODE_2=cage` mit seinen eigenen `TT_ARGS_2`. Die Standard-Optionen der Befehlszeile gelten nur für Accounts im Standard-Modus. Fehlt bei einem anderen Modus `TT_ARGS_<n>`, startet er mit den Voreinstellungen (bei `cage`: der eigene Lồng bè, 4 Lứa Tôm hùm). Ist ein `TT_TOKEN_<n>` leer, wird der Account übersprungen. Dasselbe Token zweimal wird ebenfalls übersprungen, damit sich ein Konto nicht selbst auswirft.

Weiteres Beispiel, ein Angler am Steg:

```
TT_LABEL_3=Angler
TT_MODE_3=pier
TT_ARGS_3=--spot 0 --buy-bait --sell
```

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

### Lồng bè (Đảo Hải Ngọc)

```bash
python bot.py cage                       # eigener Lồng bè, 4 Lứa Tôm hùm pro Mẻ, endlos, Miete automatisch verlängern
python bot.py cage --cage LB5 --qty 2    # LB5, nur 2 Lứa pro Mẻ
python bot.py fleet cage                 # alle Accounts aus der .env, jeder mit seinem eigenen Lồng bè
```

Der Bot läuft zum Stehplatz vor dem Lồng bè und wiederholt dann:

1. **Leer** → Giống thả (`ls:shop:process`). Bei Tôm hùm kostet 1 Lứa 90.000đ und 2 Energie und bringt 3 Tôm hùm. 4 Lứa pro Mẻ = 360.000đ.
2. **Fertig** → ernten (`ls:shop:collect`). Tôm hùm und Cua kommen in den Fischkorb.
3. **Miete läuft aus** → verlängern (`ls:shop:renew`, 90.000đ für +7 Spieltage). Standardmäßig 1,9 Spieltage vor Ablauf, denn der Server erlaubt es erst ab 2 Tagen davor.
4. **Platz frei** (z. B. Verlängerung verpasst, Gnadenfrist von 1 Tag vorbei) → den Platz neu mieten (`ls:shop:rent`).

Zeiten in echt (1 Spieltag = 12 min): 1 Lứa Tôm hùm = 480 Spielminuten = 4 min. Die Lứa einer Mẻ laufen nacheinander. 4 Lứa dauern deshalb ≈ 12,8 min (mit Đê chắn sóng −20 %). Die Miete läuft 84 min, das Verlängerungsfenster ist 24 min lang.

| Option | Bedeutung |
|---|---|
| `--cage LB1–LB10` | Welcher Lồng bè (Standard: der eigene gemietete). Ist der Platz frei, wird er gemietet. |
| `--recipe` | `tomhum` (Standard), `cua` (Cua biển), `hau` (Ngọc trai, braucht 2 Sò điệp pro Lứa), `rong` (Rong nho) |
| `--qty N` | Lứa pro Mẻ (1–4, Standard 4) |
| `--batches N` | Nach N Mẻ aufhören (0 = endlos) |
| `--renew-days X` | So viele Spieltage vor Ablauf verlängern (Standard 1,9, höchstens 2) |
| `--no-renew` / `--no-rent` | Nicht verlängern / einen frei gewordenen Platz nicht neu mieten |
| `--min-money N` | Geld-Reserve, die der Bot nicht ausgibt |

Voraussetzung: Die Figur steht schon auf **Đảo Hải Ngọc**. Die Fähre fährt der Bot nicht. Fahr einmal im Browser rüber, danach speichert der Server die Position. Für die Energie (8 pro Mẻ) isst der Bot wie bei den anderen Modi Bánh mì aus dem Inventar. Die Tôm hùm verkauft er nicht, sie sammeln sich im Fischkorb.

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

**Lồng bè** (`/js/lamson-ui.js` → `openWorkshop`, `/shared/townlife.js` → `CAGES`, `CAGE_TERMS`, `CAGE_MACHINE`)

| Aktion | Payload | Bemerkung |
|---|---|---|
| `ls:shop:process` | `{shop: "LB5", kind: "longbe", recipe, qty}` | max. 4 Lứa. Läuft schon etwas, kommt „Lồng bè đang chạy, chưa xong mẻ trước.“ |
| `ls:shop:collect` | `{shop}` | wenn `longbe.readyAt <= clock` |
| `ls:shop:renew` | `{shop}` | erst wenn `until − clock <= 2 × 1440`, 90.000đ |
| `ls:shop:rent` | `{shop}` | 90.000đ, 7 Spieltage, 1 Lồng bè pro Person |

Zustand: `you.lamson.shops.LB5 = {owner, name, since, until, longbe: {recipe, qty, out, readyAt} | null}`. Er kommt mit `you` und als Teil-Update `ls`. Die Spielzeit (`clock.c` bzw. `init.clock`) ist in Spielminuten, 2 pro echter Sekunde. Die Insel liegt in derselben Welt wie die Stadt, aber um 180° gedreht: Welt = (168 − x, −340 − z). Stehplatz LB5: (331, −356), Reichweite 3 m.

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
| `bot.py` | Einstiegspunkt mit den Kommandos `pier`, `boat`, `cage` und `fleet` |
| `tt_client.py` | Verbindung, `act()`, Bewegung, Spielstand |
| `pier.py` | Ablauf beim Angeln am Steg |
| `boat.py` | Ablauf beim Bootsfischen |
| `cage.py` | Ablauf beim Lồng bè (einsetzen, ernten, verlängern) |
