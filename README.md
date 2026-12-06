# thitran-bot

Ein Python-Client für **Thị Trấn Bình Minh** (thitranonline.com), mit dem du den eigenen Spielserver testen kannst. Er spricht direkt das Socket.IO-Protokoll des Servers und automatisiert zwei Arten zu angeln sowie die Lồng-bè-Zucht:

| Modus | Was passiert |
|---|---|
| `pier` | Angeln mit der Angel am Steg (Bến câu cá): auswerfen, auf den Biss warten, anschlagen |
| `boat` | Bei Bác Lâm ein Boot holen, zum Fanggrund fahren, Netze auswerfen, zurückfahren, an die Fangflotte verkaufen und die behaltenen Fische verpacken |
| `cage` | Lồng bè auf Đảo Hải Ngọc: Tôm hùm einsetzen, ernten, sofort nachsetzen und die Miete rechtzeitig verlängern |
| `stall` | Nur die eigene Sạp chợ (Marktstand) betreuen: auffüllen, Preise setzen, Kasse leeren, verlängern |

Jeder Modus kann die Sạp mit `--stall <ID>` (bzw. `TT_STALL_<n>` in der `.env`) nebenbei betreuen.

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
# Sạp chợ nebenbei betreuen (siehe Abschnitt "Sạp chợ")
TT_STALL_2=C1
TT_STALL_PRICES_2=muc_tuoi=40000,ca_tuoi=28000,hai_san_cao_cap=110000
```

Starten:

```bash
.venv/bin/python bot.py fleet boat --ground xakhoi --keep --trips 0 --refill-to 30
```

Account 1 nimmt den Standard-Modus `boat` mit den Optionen aus der Befehlszeile: Er verpackt nach jeder Ausfahrt die behaltenen Fische und isst Khay cá tươi. Account 2 läuft wegen `TT_MODE_2=cage` mit seinen eigenen `TT_ARGS_2`. Die Standard-Optionen der Befehlszeile gelten nur für Accounts im Standard-Modus. Fehlt bei einem anderen Modus `TT_ARGS_<n>`, startet er mit den Voreinstellungen (bei `cage`: der eigene Lồng bè, 4 Lứa Tôm hùm). `TT_STALL_<n>` und `TT_STALL_PRICES_<n>` hängen `--stall` und `--stall-prices` an die Optionen des Accounts an, egal in welchem Modus. Ist ein `TT_TOKEN_<n>` leer oder auskommentiert, wird der Account übersprungen. Dasselbe Token zweimal wird ebenfalls übersprungen, damit sich ein Konto nicht selbst auswirft.

Account 2 nur an der Sạp verkaufen lassen, ohne Lồng bè (der Account muss dafür im selben Gebiet wie die Sạp stehen, bei C1 also in Bình Minh):

```
TT_TOKEN_2=...
TT_LABEL_2=GaCon
TT_MODE_2=stall
TT_STALL_2=C1
TT_STALL_PRICES_2=muc_tuoi=40000,ca_tuoi=28000,hai_san_cao_cap=110000
```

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
| `--pack LISTE` | Am Ende Fische verpacken, vor `--sell` (Standard `none`, siehe [Fische verpacken](#fische-verpacken)) |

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
| `--pack LISTE` | Was nach jeder Ausfahrt verpackt wird (Standard `all`, `none` schaltet es ab) |

Voraussetzungen im Spiel: mindestens Level 2, 10 Energie für die Ausfahrt und 3 pro Netz. Bei Regen (`drizzle`) lässt der Server keine Ausfahrt zu.

Nach jedem Anlegen verpackt der Bot alles, was im Fischkorb passt (siehe [Fische verpacken](#fische-verpacken)). Er macht das auch einmal beim Start, falls noch Fische von früher im Korb liegen. Verpackt wird nur, was im Korb landet, also nur mit `--keep`. Ohne `--keep` verkauft die Fangflotte alles.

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
| `--pack hai_san_cao_cap` | Geerntete Tôm hùm sofort zu Hải sản đại dương verpacken (Standard `none`) |

Voraussetzung: Die Figur steht schon auf **Đảo Hải Ngọc**. Die Fähre fährt der Bot nicht. Fahr einmal im Browser rüber, danach speichert der Server die Position.

Für die Energie (8 pro Mẻ) isst der Bot wie in den anderen Modi zuerst **Khay cá tươi**, danach alles andere Essbare im Inventar (siehe [Energie automatisch aufladen](#energie-automatisch-aufladen)). Der Lobster-Account fängt selbst keine Fische, also packt er auch keine frischen Khay. Hat er gar nichts mehr zu essen, hört er **nicht** auf: Er wartet, bis die Energie von selbst wieder steigt (laut Spielcode 2 pro Spielstunde beim Ausruhen) oder neues Essen im Inventar liegt. Die Miete verlängert er dabei weiter.

Die Tôm hùm verkauft er nicht, sie sammeln sich im Fischkorb. Mit `--pack hai_san_cao_cap` werden sie nach jeder Ernte zu Hải sản đại dương verpackt. Das kostet 15.000đ und 5 Energie pro Thùng. Bei 12 Tôm hùm pro Mẻ sind das 60 Energie, also 3 Khay cá tươi. Deshalb ist es standardmäßig aus.

### Sạp chợ (Marktstand)

Der Bot betreut die Sạp des Accounts: verlängern, öffnen, Preise setzen, Ware aus dem Inventar einräumen und die Kasse leeren. Verkauft wird an Kunden des Spiels, die kaufen von 5 bis 22 Uhr, auch wenn niemand online ist. Ist Platz auf der Sạp, füllt der Bot bis zur Höchstmenge von **40 Stück** auf. Das wiederholt er, bis die Ware im Inventar alle ist.

Eigener Modus (nur verkaufen):

```bash
python bot.py stall --stall C1
```

Nebenbei in jedem anderen Modus, z. B. beim Lobster-Account in der `.env`:

```
TT_STALL_2=C1
TT_STALL_PRICES_2=muc_tuoi=40000,ca_tuoi=28000,hai_san_cao_cap=110000
```

Was wann passiert:

| Was | Wann | Wo |
|---|---|---|
| Verlängern (`stall:renew`) | ab 1,9 Spieltagen vor Ablauf (Server erlaubt 2), auch in der Gnadenfrist von 1 Tag | aus der Ferne |
| Öffnen (`stall:open`) | wenn die Sạp zu ist | aus der Ferne |
| Preise (`stall:price`) | wenn ein Preis von `--stall-prices` abweicht | aus der Ferne |
| Auffüllen (`stall:stock`) | wenn eine Ware auf der Sạp leer ist oder 10+ Plätze frei sind; freie Plätze werden gleichmäßig auf die Waren verteilt, höchstens 3 Sorten gleichzeitig | nur an der Sạp |
| Kasse leeren (`stall:collect`) | bei jedem Besuch, ab 100.000đ auch mit Extra-Gang | nur an der Sạp |
| Neu mieten (`stall:rent`) | wenn die Sạp frei ist (z. B. Verlängerung verpasst), mit `--stall-kind` (Standard `hai_san`) | nur an der Sạp |

Wo der Bot steht:
- `stall`: immer an der Sạp. Steht der Besitzer höchstens 5 m daneben, kommen 1,5× so viele Kunden.
- `cage`: in der Wartezeit an der Sạp, zum Ernten und Nachsetzen am Lồng bè. Ist der Lồng bè nicht erreichbar, betreut er nur noch die Sạp.
- `boat`: nach jeder Ausfahrt, aber nur wenn Auffüllen oder Kasse leeren ansteht.
- `pier`: zwischen zwei Würfen, wenn nötig, danach zurück zum Angelplatz.

**Gebiete:** Hinlaufen kann der Bot nur im selben Gebiet. Bình Minh (C1–C3 Chợ cảng, P1–P3 Phố Thương Mại, V1–V3 sân vận động, M1–M2 Chợ Đầu Mối), Đảo Hải Ngọc (HN_C1–HN_C3 Chợ Cá, ca. 80 m von LB5, HN_C4–HN_C6 Chợ Du lịch bến phà) und Lâm Sơn (LS_C1–LS_C6) sind durch Fähre bzw. Zug getrennt. Die fährt der Bot nicht. Liegt die Sạp in einem anderen Gebiet als der Account, laufen nur Verlängern, Öffnen und Preise. Das Log meldet das einmal.

**Ware:** Welche Waren, in welcher Reihenfolge und zu welchem Preis, steht in `--stall-prices`. `40k` geht auch. Der Lobster-Account bekommt Hải sản đại dương nur mit `--pack hai_san_cao_cap` aus seinen Tôm hùm. Khay cá tươi und Mực ống tươi kommen nur vom Fischen. Ist eine Sạp eingestellt, isst der Essens-Fallback `alles` die Sạp-Ware nicht. Khay cá tươi bleibt trotzdem das erste Essen, solange sie in `--food` steht.

| Option | Bedeutung |
|---|---|
| `--stall ID` | Sạp-ID oder `auto` (= die eigene). Ohne Angabe aus, im Modus `stall` `auto` |
| `--stall-prices LISTE` | Standard `ca_tuoi=28000,muc_tuoi=40000,hai_san_cao_cap=110000` |
| `--stall-kind` | `hai_san` (Standard), `an_uong`, `tap_hoa`, `hoa_cay`; nur fürs Neu-Mieten |
| `--no-stall-renew` / `--no-stall-rent` | Nicht verlängern / eine frei gewordene Sạp nicht neu mieten |

### Fische verpacken

Fische aus dem Fischkorb werden zu Ware im Inventar verpackt (`act fish:pack {pack, qty}`). Das geht überall, im Spiel über das Inventar (Taste I). Die Rezepte stammen aus `/shared/farming.js` (`FISH_PACKS`):

| `--pack` | Im Spiel | Zutaten (eines davon) | Ergebnis | Kosten pro Stück |
|---|---|---|---|---|
| `ca_tuoi` | Đóng khay cá tươi | 1 Cá thu / Cá lóc / Cá hồng, 2 Cá chép / Cá rô / Cá trích / Cá rô phi oder 3 Cá bống | Khay cá tươi (+20 Energie) | 3.000đ, 2 Energie |
| `muc_tuoi` | Đóng khay mực ống | 1 Mực | Mực ống tươi (+26) | 5.000đ, 2 Energie |
| `hai_san_cao_cap` | Đóng thùng hải sản đại dương | 1 Tôm hùm / Cá ngừ / Cá kiếm / Cá mú / Cua biển oder 2 Ghẹ | Hải sản đại dương (+45) | 15.000đ, 5 Energie |

`--pack all` nimmt alle drei, `--pack none` keins. Einzelne Rezepte kombinierst du mit Komma, z. B. `--pack ca_tuoi,muc_tuoi`. Standard: `boat` = `all`, `pier` und `cage` = `none`.

Die Reihenfolge ist fest: zuerst Khay cá tươi, denn die wird gegessen. Fehlt Energie zum Verpacken, isst der Bot. Er lässt dabei genug Energie für die nächste Ausfahrt bzw. die nächste Mẻ übrig. Reicht Geld (`--min-money`) oder Essen nicht, bleibt der Rest im Korb und wird beim nächsten Mal verpackt. Schrott wie Vỏ sò oder Sao biển passt in kein Rezept und bleibt liegen.

### Energie automatisch aufladen

Wenn die Energie nicht mehr für den nächsten Wurf, das nächste Netz, die nächste Ausfahrt oder die nächste Mẻ reicht, isst der Bot (`act item:use {item}`). Er isst so lange, bis `--refill-to` erreicht ist (Standard 90), aber nie über 100 hinaus. Die Reihenfolge:

1. **Khay cá tươi** aus dem Inventar (+20 Energie).
2. Keine Khay mehr: aus passenden Fischen im Korb frische packen (2 Energie und 3.000đ pro Khay) und essen. Das passiert auch beim Angeln am Steg und mit `--pack none`.
3. Auch das geht nicht: **alles andere Essbare im Inventar**. Das Günstigste (Marktwert pro Energie) kommt zuerst, z. B. Bánh mì, Cơm tấm, Nước tăng lực. Teures wie Hải sản đại dương, Mực một nắng oder die Đặc-sản-Gerichte kommt zuletzt. Die Liste der 42 essbaren Items steht in `packing.py` (`EDIBLE`, aus `/shared/world.js` `ITEMS`).

Auf dem Boot isst er direkt an Bord. Lehnt der Server das ab, fährt er zurück und verkauft.

| Option | Bedeutung |
|---|---|
| `--no-eat` | Nicht automatisch essen, bei wenig Energie einfach stoppen |
| `--food LISTE` | Was gegessen wird, mehrere mit Komma in dieser Reihenfolge. `alles` steht für alles andere Essbare im Inventar. Standard `ca_tuoi,alles`. Nur Khay: `--food ca_tuoi`. Eigene Reihenfolge, z. B. `--food ca_tuoi,banh_mi,alles` |
| `--refill-to N` | So lange essen, bis diese Energie erreicht ist |

Essen kauft der Bot nicht. Es muss im Inventar liegen oder aus dem eigenen Fang verpackt werden.

### Optionen für alle Modi

`--min-energy N` (Energie-Reserve, die nicht verbraucht wird), `--min-money N` (Geld-Reserve für Verpacken, Giống und Miete), `--pack`, `--food`, `--stall` und die anderen Sạp-Optionen, `--pause` und `--jitter` (Wartezeit zwischen Aktionen), `--debug` (alle Server-Ereignisse anzeigen), `--url` und `--token`.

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

**Sạp chợ** (`/js/panels.js` → `openStall`, `/shared/stalls.js` → `STALL`, `STALLS`, `STALL_KINDS`)

| Aktion | Payload | Bemerkung |
|---|---|---|
| `stall:view` | `{stall}` | Antwort `{stall: {id, kind, name, own, empty, open, stock: {item: {qty, price}}, till, lease: {status, left, canRenew}, until}}` |
| `stall:renew` | `{stall}` | aus der Ferne, ab 2 Spieltagen vor Ablauf oder in der Gnadenfrist; 70.000đ (Hải Ngọc 60.000đ, Lâm Sơn 55.000đ) für 7 Spieltage |
| `stall:open` | `{stall, open}` | aus der Ferne |
| `stall:price` | `{stall, item, price}` | aus der Ferne |
| `stall:stock` | `{stall, item, qty}` | an der Sạp; `qty < 0` räumt zurück ins Inventar. Höchstens 40 Stück, 3 Sorten |
| `stall:collect` | `{stall}` | an der Sạp, leert die Kasse |
| `stall:rent` | `{stall, kind}` | an der Sạp, 1 Sạp pro Person |

Stehplatz vor der Theke: 2 m vor der Sạp-Mitte, z. B. C1 (18, −53.6), HN_C1 (266, −311). `you.stall` ist die ID der eigenen Sạp.

**Inventar** (`/js/panels.js`, `/shared/world.js` → `ITEMS`)

| Aktion | Payload | Bemerkung |
|---|---|---|
| `item:use` | `{item}` | Essen gibt Energie: `ca_tuoi` +20, `muc_tuoi` +26, `hai_san_cao_cap` +45, `banh_mi` +25, `com_tam` +45, `ca_phe` +15, `tra_sua` +12, `nuoc_ngot` +8. Höchstens 100. |
| `fish:pack` | `{pack, qty}` | Fische aus `you.fish` zu Ware in `you.inv` verpacken: `ca_tuoi`, `muc_tuoi`, `hai_san_cao_cap` |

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
| `bot.py` | Einstiegspunkt mit den Kommandos `pier`, `boat`, `cage`, `stall` und `fleet` |
| `tt_client.py` | Verbindung, `act()`, Bewegung, Spielstand |
| `pier.py` | Ablauf beim Angeln am Steg |
| `boat.py` | Ablauf beim Bootsfischen |
| `cage.py` | Ablauf beim Lồng bè (einsetzen, ernten, verlängern) |
| `packing.py` | Fische verpacken (`fish:pack`) und essen (Khay cá tươi) |
| `stall.py` | Sạp chợ betreuen (Modus `stall` und `--stall` in den anderen Modi) |
