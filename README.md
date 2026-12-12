# thitran-bot

A Python client for **Thị Trấn Bình Minh** (thitranonline.com) for testing your own game server. It speaks the server's Socket.IO protocol directly and automates two ways of fishing, Lồng bè farming, the gem mine, the bee yard, the pine forest and the cattle pens in Lâm Sơn and rented farm plots in Bình Minh:

| Mode | What it does |
|---|---|
| `pier` | Rod fishing on the pier (Bến câu cá): cast, wait for the bite, hook |
| `boat` | Get a boat from Bác Lâm, sail to the fishing ground, cast nets, sail back, sell to the fishing fleet and pack the kept fish |
| `cage` | Lồng bè on Đảo Hải Ngọc: put in Tôm hùm, harvest, immediately start the next batch and renew the lease in time |
| `stall` | Only manage your own Sạp chợ (market stall): restock, set prices, empty the till, renew |
| `mine` | Mỏ Đá Quý in Ga Lâm Sơn: keep the Giấy phép KS renewed, dig Đá quý thô / Đất sét đỏ, have Anh Tuấn cut rings and fire Bình gốm |
| `farm` | Ruộng thuê in Bình Minh: rent a plot, plant / water / harvest the 6 beds (bắp, dưa hấu, giỏ trái cây …), renew the lease |
| `bee` | Tổ ong rừng in Ga Lâm Sơn: take honey from the hives, eat when energy runs out, have Cô Hương bottle it once the bag is full |
| `wood` | Rừng thông in Ga Lâm Sơn: chop the pines P1–P20 for Khúc gỗ thông, then walk to the Cụm xưởng, rent a Xưởng and saw the logs into Gỗ xẻ |
| `dive` | Bãi lặn sò điệp on Đảo Hải Ngọc: dive for Sò điệp (sometimes a Ngọc trai) at V1–V8, sell them to Chị Loan, go to the toilet, eat; takes the ferry from Bình Minh by itself |
| `pen` | Chuồng gia súc in Ga Lâm Sơn: raise Bò thịt / Bò sữa / Heo bản / Gà đồi, keep the pen 100 % clean, keep the Giấy Kiểm dịch Thú y and the lease renewed |

Every mode can also manage the Sạp on the side with `--stall <ID>` (or `TT_STALL_<n>` in `.env`). In a fleet, a boat account can bring its goods to a Sạp account every few hours (see [Handover](#handover-boat-account--sạp-account)).

> Only use this against your own server or with the operator's permission.

## Installation

```bash
cd thitran-bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Then enter the token in `.env`. To get it: log in in the browser, open the developer tools with **F12** and enter `localStorage.getItem('token')` in the **Console**.

### Windows: start wizard (`start.bat`)

For two accounts, **account 1 by boat** and **account 2 in the Mỏ Đá Quý** (Lâm Sơn), just double-click `start.bat`:

1. On the first start it creates the Python environment and installs the requirements. Python 3.8+ must be installed from python.org with "Add python.exe to PATH" ticked.
2. It asks for the name and token of both accounts and writes `.env` (account 2 gets `TT_MODE_2=mine`). An existing `.env` is never changed: the bot starts with it right away (e.g. after unpacking a new version over the old folder). To enter new accounts, delete or rename `.env` first.
3. It starts both: `bot.py fleet boat --ground xakhoi --keep --trips 0 --pack none`.

The options are at the top of the file: `BOAT_ARGS` for the boat, `MINE_ARGS` for the mine (e.g. `--dig gem --craft kimcuong,nhan`). Ctrl+C stops the bots; the window stays open afterwards so you can read the log. The mine account must already be in Lâm Sơn.

⚠️ The server allows **only one session per account**. As soon as the bot connects, the browser is logged out (event `kicked`), and vice versa. So for several accounts you need several **separate game accounts**, each with its own token.

## Multiple accounts at once (fleet)

Enter one token per account in `.env`:

```
TT_TOKEN_1=...
TT_TOKEN_2=...
TT_TOKEN_3=...
```

Then start them all in parallel with a default mode:

```bash
python bot.py fleet boat --ground xakhoi --keep --trips 0 --refill-to 30
```

Each account runs in its own thread and does the same thing. **Ctrl+C** stops all of them cleanly (they finish the current trip and sell).

**Status table.** Instead of a scrolling log, the fleet shows a live table, redrawn every 2 seconds, with one block per account:

```
thitran-bot · 6 account(s) · running 1h12 · game day 11, 14:32 · money 5,419,000đ (+95k, +79k/h)
Account  │ State                  │ En  │ Money  (since start) │ Goods                           │ Sold / done
GaCon    │ at Sạp C1 · open (4m)  │ 100 │ 1,326,000đ +86k      │ Sạp C1: Khay 27 · Mực 12 · bag… │ sold 14 · 120k
         └ 14:02:11 Sạp C1: stocked 10× Khay cá tươi (27 on the Sạp, 30 left in inventory) · total 39/40
MeoCon   │ fishing · hold 12/20   │ 64  │ 365,000đ +55k        │ hold 12/20 · basket 9 · Khay 25 │ 3 trips · 41 fish · 1× to HeoCon
         └ 14:05:40 -> +4 catch · hold 12/20 · value ~180,000 đ
Biene    │ walking to Cô Hương    │ 49  │ 128,000đ -36k        │ Sáp 97/150 · Mật ong 15         │ +97 Sáp · 12 bottled
         └ 14:05:52 Blocked on the way to Cô Hương (Hợp tác xã) at (1039.3, 261.5) – trying a way around.
Warnings
14:03:20 Tieu Kê: Handover to GaCon postponed: GaCon has only 4,000đ cash (needs 10,000đ).
```

| Column | Content |
|---|---|
| State | What the account is doing right now and for how long (at the Sạp, fishing, sailing back, handover, waiting for energy, reconnecting, paused because someone logged in …) |
| En | Energy |
| Money | Cash now and the change since the start (header: all accounts together, also per hour) |
| Goods | Depending on the mode: hold and fish basket, packed goods, Sạp stock and what is left in the bag, Sáp / Mật ong, gems and rings, harvest |
| Sold / done | Sạp: units sold and money taken since the start; plus trips and fish, handovers (given / received), bottles, rings, harvests |
| └ line | The latest log line of the account, with its time |

Below the table: the last warnings of all accounts (rejections, blocked ways, too little money, lost connections, sold out …).

The full log is still written, every line with date and time: `logs/<account>.log` per account and `logs/fleet.log` for all accounts together (rotated to `*.1` at 5 MB; `logs/` is not committed). When the fleet stops, the last table and every account's end summary are printed in the normal terminal.

`--plain` (anywhere on the command line, e.g. `python bot.py fleet boat … --plain`) keeps the old scrolling log with the account name in front of every line. The fleet also falls back to it when the output is not a terminal (e.g. redirected into a file). Single-account runs (`python bot.py boat …`) always scroll.

**Something different per account:** override it in `.env` with `TT_MODE_<n>` and `TT_ARGS_<n>`. Example: account 1 goes out by boat, account 2 farms Tôm hùm in Lồng bè LB5.

```
# Account 1: boat. Mode and options come from the fleet command line.
TT_TOKEN_1=...
TT_LABEL_1=Boat

# Account 2: Tôm hùm in Lồng bè LB5 (the account must have rented LB5 and be on Đảo Hải Ngọc)
TT_TOKEN_2=...
TT_LABEL_2=Lobster
TT_MODE_2=cage
TT_ARGS_2=--cage LB5 --recipe tomhum --qty 4
# Manage the Sạp chợ on the side (see section "Sạp chợ")
TT_STALL_2=C1
TT_STALL_PRICES_2=muc_tuoi=40000,ca_tuoi=28000,hai_san_cao_cap=110000
```

Start:

```bash
.venv/bin/python bot.py fleet boat --ground xakhoi --keep --trips 0 --refill-to 30
```

Account 1 uses the default mode `boat` with the options from the command line: after every trip it packs the kept fish and eats Khay cá tươi. Account 2 runs with its own `TT_ARGS_2` because of `TT_MODE_2=cage`. The default command-line options only apply to accounts in the default mode. If an account with a different mode has no `TT_ARGS_<n>`, it starts with the defaults (for `cage`: your own Lồng bè, 4 Lứa Tôm hùm). `TT_HANDOVER_TO_<n>`, `TT_HANDOVER_EVERY_<n>` and `TT_HANDOVER_PAY_<n>` append `--handover-to`, `--handover-every` and `--handover-pay`. `TT_STALL_<n>`, `TT_STALL_PRICES_<n>`, `TT_STALL_AUTO_PRICE_<n>=1` and `TT_STALL_PRICE_RANGE_<n>` append `--stall`, `--stall-prices`, `--stall-auto-price` and `--stall-price-range` to the account's options, whatever its mode. If a `TT_TOKEN_<n>` is empty or commented out, the account is skipped. A token that appears twice is skipped as well, so an account doesn't kick itself out.

To have account 2 only sell at the Sạp, without Lồng bè (the account must be in the same area as the Sạp, i.e. in Bình Minh for C1):

```
TT_TOKEN_2=...
TT_LABEL_2=GaCon
TT_MODE_2=stall
TT_STALL_2=C1
TT_STALL_PRICES_2=muc_tuoi=40000,ca_tuoi=28000,hai_san_cao_cap=110000
```

Another example, an angler on the pier:

```
TT_LABEL_3=Angler
TT_MODE_3=pier
TT_ARGS_3=--spot 0 --buy-bait --sell
```

## Usage

### Pier fishing

```bash
python bot.py pier                          # fishing spot 0, until bait or energy runs out
python bot.py pier --spot 2 --max-casts 30  # 30 casts at spot 2
python bot.py pier --buy-bait --sell        # buy more bait automatically, sell everything at the end
```

| Option | Meaning |
|---|---|
| `--spot 0-3` | Fishing spot on the pier |
| `--max-casts N` | Maximum number of casts (0 = unlimited) |
| `--buy-bait`, `--bait-packs N` | Buy more bait from Chú Hải (10 per pack, 2,000đ) |
| `--sell` | Sell all fish to Chú Hải at the end |
| `--hook-offset MS` | When to hook, relative to the bite (default +200 ms) |
| `--pack LIST` | Pack fish at the end, before `--sell` (default `none`, see [Packing fish](#packing-fish)) |

### Boat fishing

```bash
python bot.py boat                              # 1 trip to the near fishing ground
python bot.py boat --ground xakhoi --trips 3    # 3 trips to the far fishing ground
python bot.py boat --keep                       # keep up to 50% of the fish when docking
```

| Option | Meaning |
|---|---|
| `--ground` | `ganbo` (near, 2–3 fish per net), `ransanho` (coral reef, 2–4), `xakhoi` (far offshore, 3–5, more rare fish) |
| `--trips N` | Number of trips (0 = until energy runs out) |
| `--hold N` | Turn back as soon as there are N fish (default: full hold, 20) |
| `--keep` | Keep some of the fish instead of selling everything |
| `--boat-speed` | Sailing speed in m/s (default 8, at most 10 in the game) |
| `--haul-offset MS` | When to haul in the net, relative to the net time (default +150 ms) |
| `--pack LIST` | What to pack after each trip (default `all`, `none` turns it off) |

In-game requirements: at least level 2, 10 energy for the trip and 3 per net. In rain (`drizzle`) the server doesn't allow trips.

After every docking the bot packs everything in the fish basket that fits a recipe (see [Packing fish](#packing-fish)). It also does this once at startup in case fish from earlier are still in the basket. Only what ends up in the basket gets packed, so only with `--keep`. Without `--keep` the fishing fleet buys everything.

### Lồng bè (Đảo Hải Ngọc)

```bash
python bot.py cage                       # your own Lồng bè, 4 Lứa Tôm hùm per Mẻ, endless, renew the lease automatically
python bot.py cage --cage LB5 --qty 2    # LB5, only 2 Lứa per Mẻ
python bot.py fleet cage                 # all accounts from .env, each with its own Lồng bè
```

The bot walks to the standing spot in front of the Lồng bè and then repeats:

1. **Empty** → Giống thả (`ls:shop:process`). For Tôm hùm, 1 Lứa costs 90,000đ and 2 energy and yields 3 Tôm hùm. 4 Lứa per Mẻ = 360,000đ.
2. **Ready** → harvest (`ls:shop:collect`). Tôm hùm and Cua go into the fish basket.
3. **Lease expiring** → renew (`ls:shop:renew`, 90,000đ for +7 game days). By default 1.9 game days before expiry, because the server only allows it from 2 days before.
4. **Spot free** (e.g. renewal missed, 1-day grace period over) → rent the spot again (`ls:shop:rent`).

Real-time durations (1 game day = 12 min): 1 Lứa Tôm hùm = 480 game minutes = 4 min. The Lứa of a Mẻ run one after another, so 4 Lứa take ≈ 12.8 min (with Đê chắn sóng −20%). The lease runs for 84 min, the renewal window is 24 min long.

| Option | Meaning |
|---|---|
| `--cage LB1–LB10` | Which Lồng bè (default: your own rented one). If the spot is free, it gets rented. |
| `--recipe` | `tomhum` (default), `cua` (Cua biển), `hau` (Ngọc trai, needs 2 Sò điệp per Lứa), `rong` (Rong nho) |
| `--qty N` | Lứa per Mẻ (1–4, default 4) |
| `--batches N` | Stop after N Mẻ (0 = endless) |
| `--renew-days X` | Renew this many game days before expiry (default 1.9, at most 2) |
| `--no-renew` / `--no-rent` | Don't renew / don't re-rent a spot that has become free |
| `--min-money N` | Money reserve the bot won't spend |
| `--pack hai_san_cao_cap` | Pack harvested Tôm hùm into Hải sản đại dương right away (default `none`) |

Requirement: the character is already on **Đảo Hải Ngọc**. The bot doesn't take the ferry. Cross over once in the browser; the server then saves the position.

For energy (8 per Mẻ) the bot eats, as in the other modes, **Khay cá tươi** first, then anything else edible in the inventory (see [Automatic energy refill](#automatic-energy-refill)). The lobster account doesn't catch any fish itself, so it doesn't pack any fresh Khay either. If it has nothing left to eat at all, it does **not** stop: it waits until energy regenerates on its own (according to the game code, 2 per game hour while resting) or new food shows up in the inventory. It keeps renewing the lease in the meantime.

It doesn't sell the Tôm hùm; they pile up in the fish basket. With `--pack hai_san_cao_cap` they are packed into Hải sản đại dương after every harvest. That costs 15,000đ and 5 energy per Thùng. At 12 Tôm hùm per Mẻ that is 60 energy, i.e. 3 Khay cá tươi. That's why it is off by default.

### Mỏ Đá Quý (Ga Lâm Sơn)

```bash
python bot.py mine                          # dig Đá quý thô + Đất sét đỏ, make all three, renew Giấy phép KS
python bot.py mine --dig gem --craft kimcuong,nhan   # gems and rings only
python bot.py mine --craft none             # only dig, craft by hand later
```

In fleet mode: `TT_MODE_<n>=mine` (and options, if any, in `TT_ARGS_<n>`).

The bot repeats, endlessly until Ctrl+C:

1. **Giấy phép Khai thác Khoáng sản (KS)** missing or in its last 3 game days → buy / renew it at Anh Tuấn (`town:permit`, 120,000đ for 14 game days = 2.8 h; the new term is added on top). Not while the Đá quý thô bag is full (150): then no gem can be dug anyway, and an expired KS can be bought again at any time. Without a valid KS the bot only digs Đất sét đỏ.
2. **Dig** a spot that has grown back (`ls:gather`), standing next to it with the shovel animation for the dig time, like the browser. The order in `--dig` is the priority: by default it digs a Mỏm đá quý whenever one has grown back and Đất sét in between.
   - Mỏm đá quý G1–G8 in front of the mine wall: 3 energy, 9 s, +1 Đá quý thô, 4% chance of an extra Kim cương thô.
   - Gò đất sét C1–C12 in the clay pit west of the mine: 2 energy, 6.5 s, +1 Đất sét đỏ.
3. **Craft** at Anh Tuấn (`ls:gemcut`, Xưởng mài open 6h–22h game time) when the bot is near him anyway, has nothing else to do, or a bag is almost full (max. 150 per material):

| `--craft` | In game | Needs | Result |
|---|---|---|---|
| `kimcuong` | 💎 Mài nhẫn kim cương | 1 Kim cương thô + 2 Đá quý thô, 40,000đ, 3 energy | Nhẫn kim cương Lâm Sơn (base 320,000đ) |
| `nhan` | 💍 Mài nhẫn đá quý | 3 Đá quý thô, 15,000đ, 2 energy | Nhẫn đá quý Lâm Sơn (base 90,000đ) |
| `gom` | 🏺 Nặn & nung bình gốm | 4 Đất sét đỏ, 8,000đ, 3 energy | Bình gốm đất đỏ Lâm Sơn (base 60,000đ) |

For every Kim cương thô still waiting for its ring, 2 Đá quý thô are kept back instead of going into a Nhẫn đá quý. The rings and Bình gốm stay in the inventory; the bot doesn't sell anything (NPCs don't buy Bình gốm, only player shops do).

| Option | Meaning |
|---|---|
| `--dig LIST` | `gem`, `clay`, `all` or `none`; order = priority (default `gem,clay`) |
| `--craft LIST` | `kimcuong`, `nhan`, `gom`, `all` or `none` (default all three) |
| `--no-renew` | Don't buy / renew the Giấy phép KS |
| `--min-money N` | Money reserve the bot won't spend on KS and fees. Crafting also keeps 120,000đ back for the next KS. |

Requirement: the character is already in **Ga Lâm Sơn**. The bot doesn't take the train. Ride over once in the browser; the server then saves the position.

Energy is the real limit (one Nhẫn đá quý costs 11 energy all in). The bot eats from the inventory as in the other modes (see [Automatic energy refill](#automatic-energy-refill)). With nothing left to eat it digs at the pace of regeneration (1 energy per 15 s, i.e. one Đá quý every 45 s). It always keeps at least 1 energy, because working down to 0 gives the sickness Kiệt sức (double energy cost for 15 min).

Walking: the bot walks straight lines like the other modes, but around the Lâm Sơn colliders (workshops, container yard, the mine site with wall, cart, rail end-stop, gem-cutting workshop, sluice, barrels and spoil heaps, Anh Tuấn and the spots themselves). It stands on the side of a spot it comes from. If the server keeps resetting the position on the way (5 walks in a row), it stops and asks you to walk the character to Anh Tuấn once in the browser. A spot or a KS purchase the server rejects (e.g. Mỏm đá quý buried by a landslide) is skipped for 1 min, then 2, 4, … up to 30 min.

### Tổ ong rừng (honey, Ga Lâm Sơn)

```bash
python bot.py bee                            # take honey, bottle it at Cô Hương once 150 Sáp mật ong are in the bag
python bot.py bee --bottle-at 60             # bottle earlier (every 5 bottles)
python bot.py --env .env.biene fleet bee     # test ONE account from its own file (see below)
```

In fleet mode: `TT_MODE_<n>=bee` (and options, if any, in `TT_ARGS_<n>`).

The bot repeats, endlessly until Ctrl+C:

1. **Take honey** (`ls:gather`, 🐝 Lấy mật ong) at a hive O1–O6 that has grown back, the nearest first: stand next to it with the smoke animation for 7 s, like the browser. 2 energy, +1 Sáp mật ong (farming skill 3 / 6 / 9: 25 / 50 / 100 % chance of 2). A hive grows back after 360 game minutes (3 real minutes); while all six are growing back, the bot waits at the one that is ready next.
2. **Eat** when energy runs out, as in the other modes (see [Automatic energy refill](#automatic-energy-refill)). The bot never eats its own Mật ong rừng Lâm Sơn unless you name it in `--food` (`mat_ong_rung`). With nothing left to eat it works at the pace of regeneration.
3. **Bottle** once the bag holds `--bottle-at` Sáp mật ong (default 150 = full): walk to Cô Hương in front of the Hợp tác xã (`ls:coop`, open 6h–22h game time; at night the bot waits there until 6h):

| In game | Needs | Result |
|---|---|---|
| 🍯 Lọc & đóng chai mật ong | 12 Sáp mật ong, 3,000đ, 1 energy | Mật ong rừng Lâm Sơn (base 60,000đ, 30 energy) |

   150 Sáp make 12 bottles (36,000đ, 12 energy); 6 Sáp stay in the bag. Then the bot walks back to the hives. The bottles stay in the inventory; the bot doesn't sell anything.

| Option | Meaning |
|---|---|
| `--bottle-at N` | Walk to Cô Hương once the bag holds N Sáp mật ong, 12–150 (default 150) |
| `--min-money N` | Money reserve the bot won't spend on the bottling fee |

Requirement: the character stands at the hives on the **summit of Phố Chợ Núi** in Ga Lâm Sơn (the bee yard in the east half of the herb garden, next to the Bãi đỗ Đỉnh Đèo car park). The bot doesn't take the train or walk up the pass road. Walk there once in the browser.

Walking: the 20–30 m between the hives and Cô Hương are full of obstacles: the bamboo fence around the garden (only a 2 m gate to the square in the south fence and one to the car park in the west fence), the hives and herb clumps, the drying rack and honey shed, the stone railing on the east edge, the pond right in front of the gate, the stone benches, the toilet hut between pond and Hợp tác xã, the Hợp tác xã itself, the shrine with incense burner and lanterns, and the car bollards. The simple corner detour of the other modes can't find the gates, so this mode plans on a 25 cm grid (A*, then straightened); the usual way goes through the south gate, east around the pond and between pond and toilet hut to Cô Hương. If something that is not on the map blocks the way (a parked motorbike, a new prop), the server resets the position, the bot blocks that spot, plans around it and remembers it for 30 minutes. After 5 walks in a row that don't arrive it stops and asks you to walk the character to the hives once in the browser.

**Testing one account on its own:** `python bot.py --env .env.biene fleet bee` reads only `.env.biene` (not `.env`), so none of the other accounts start. `.env.biene` holds a single account (`TT_TOKEN_1`, `TT_LABEL_1`, `TT_MODE_1=bee`). Don't run the same token in the main fleet at the same time: the server allows one session per account. `--env FILE` works with every command.

### Rừng thông (Khúc gỗ thông, Ga Lâm Sơn)

```bash
python bot.py wood                             # chop all 20 pines, nearest grown-back one first
python bot.py wood --pines north               # only P10–P20 (along the Đường Vòng Đồi)
python bot.py --env .env.wood fleet wood       # test ONE account from its own file
```

In fleet mode: `TT_MODE_<n>=wood` (and options, if any, in `TT_ARGS_<n>`).

The bot repeats, endlessly until Ctrl+C:

1. **Chop** (`ls:gather`, 🪓 Chặt cây thông) the nearest pine that has grown back: stand next to the trunk with the axe animation for 8 s, like the browser. 2 energy, +1 Khúc gỗ thông (labor skill 3 / 6 / 9: 25 / 50 / 100 % chance of 2). A pine grows back after 240 game minutes (2 real minutes); while all chosen pines are growing back, the bot waits at the one that is ready next.
2. **Eat** when energy runs out, as in the other modes (see [Automatic energy refill](#automatic-energy-refill)). With nothing left to eat it chops at the pace of regeneration.
3. **Saw** once the bag holds `--saw-at` Khúc gỗ thông (default 150 = full): walk to the 🏭 Cụm xưởng Lâm Sơn, rent the Xưởng (`--workshop`, default `auto`: the own one, else X1, else the next free one; `ls:shop:rent`, 60,000đ for 7 game days, one per person) and run the 🪚 Máy cưa xẻ gỗ (`ls:shop:process`):

| In game | Needs | Result |
|---|---|---|
| 🪚 Máy cưa xẻ gỗ | 1 Khúc gỗ thông, no energy, 10 game min each, at most 20 per batch | 1 Gỗ xẻ (material bag, max. 150) |

   A batch of 20 takes 100 real seconds. The bot collects the finished batch (`ls:shop:collect`) and loads the next one until every log is in; the last batch keeps running and is collected on the next visit. Then it walks back to the forest.
4. **Lease:** on every visit the bot renews the Xưởng in its last 2 game days (`ls:shop:renew`, 60,000đ). If a renewal is due before the next sawing trip, it makes an extra trip for it.

Gỗ xẻ stays in the material bag; Chú Kiên in Bình Minh buys it (the bot does not take the train). When 150 Gỗ xẻ are in the bag the bot stops sawing (a finished batch stays in the Xưởng) and says so; with the log bag full as well it waits. With `--workshop none` the bot only chops and waits with a full bag.

| Option | Meaning |
|---|---|
| `--pines LIST` | `all` (default), `south` (P1–P9, between Phố Ga and Phố Thung Lũng Thông), `north` (P10–P20, along the Đường Vòng Đồi) or a list like `P1,P2,P3` |
| `--saw-at N` | Walk to the Cụm xưởng once the bag holds N Khúc gỗ thông, 1–150 (default 150) |
| `--workshop Xn` | Xưởng for the Máy cưa: `auto` (default: own one, else X1, else the next free one), `X1`–`X8`, or `none` (no sawing) |
| `--no-renew` | Don't renew the Xưởng lease |
| `--max-logs N` | Stop after N chopped Khúc gỗ thông (default 0 = endless) |
| `--min-money N` | Money reserve the bot won't spend on the Xưởng |

Requirement: the character is in Ga Lâm Sơn, best in the pine forest on the west slope. Walk there once in the browser.

Walking to the Cụm xưởng: the way is long (about 230 m from the south pines, up to 340 m from the north ones, about 30–40 seconds each way at running speed). A grid over all of it would be too slow, so the bot walks in stages: through the forest to the Đường Vòng Đồi at the west end of the Đường Chân Đồi, then along the middle of the Đường Chân Đồi in 20 m legs straight to the Cụm xưởng. X1–X4 open onto the street, X5–X8 onto the yard behind it. Each leg is planned on the grid on its own. On the way: the stone benches on both pavements, the Sạp LS_C4–LS_C6 of the Chợ Cụm Xưởng, Bác Minh, the Chung cư Phố Thông and the Nhà Trọ Thông Xanh. When a parked car or a lamp post stands on the middle of the street, the bot tries the lanes beside it and skips a spot that is blocked completely. If the blocks it has learned close every way, it forgets them and plans again. If the way fails anyway, it goes back to chopping and tries again 2 minutes later.

Walking in the forest: between the trees the bot plans on the 25 cm grid around the trunks, the house lots along Phố Thung Lũng Thông, the walled Suối Khoáng terrace and villa block, the Bãi đỗ Đầu Cao Tốc car park, the spring at the head of the stream and the west edge of the map. It walks straight across the Suối Thông and the Đường Vòng Đồi. If something not on the map blocks the way (a parked car), it plans around it, as in the bee mode.

### Chuồng gia súc (cattle pens, Ga Lâm Sơn)

```bash
python bot.py pen                              # own pen (else rent the nearest free one), Bò thịt, 2 Lứa per batch
python bot.py pen --pen CNL3 --raise heo       # Heo bản in pen CNL3
python bot.py pen --raise bo,heo               # Bò thịt while there is Bắp, else Heo bản with Rổ rau củ
```

In fleet mode: `TT_MODE_<n>=pen` and the options in `TT_ARGS_<n>` (e.g. `TT_ARGS_6=--raise bo,heo`).

The bot repeats, endlessly until Ctrl+C:

1. **Rent** the pen if it isn't rented (`ls:shop:rent`, 80,000đ for 7 game days; one pen per person in both towns) and **renew** it in the last 2 game days (`ls:shop:renew`).
2. **Clean** (`ls:pen:clean`, 🧹 Dọn chuồng, 2 energy each) until 🧹 Chuồng sạch is back at 100 %, every time it drops below. Every Lứa makes the pen 20 % dirtier; below 50 % disease costs 30 % of the yield, at 90 % or more the batch gives +20 % when it is collected. The bot always cleans before collecting.
3. **Collect** a finished batch (`ls:shop:collect`); the products go to the inventory.
4. **Start** the next batch (`ls:shop:process`): the first recipe in `--raise` whose feed and money are there, up to 2 Lứa (`--qty`). The Lứa run one after another.
5. **Giấy Chứng nhận Kiểm dịch Thú y (TY)**: while a batch runs, the bot walks up to Cô Hương in front of the Hợp tác xã and buys it (`town:permit`, 60,000đ for 14 game days, +25 % yield, needs the pen ≥ 80 % clean). It renews it in the last 3 game days. If the way up fails, it keeps raising without TY and tries again later. In the game, Dịch vụ công can also renew the TY automatically from the bank account.

| `--raise` | In game | Per Lứa | Time per Lứa | Result per Lứa (without bonus) |
|---|---|---|---|---|
| `bo` | Nuôi bò thịt | 6 Bắp nếp luộc, 120,000đ, 3 energy | 720 game min (6 real min) | 4 Thịt bò cao nguyên (60,000đ) |
| `sua` | Nuôi bò sữa | 4 Bắp nếp luộc, 40,000đ, 2 energy | 300 game min (2.5 real min) | 6 Sữa tươi cao nguyên (15,000đ) |
| `heo` | Nuôi heo bản | 5 Rổ rau củ, 80,000đ, 3 energy | 600 game min (5 real min) | 4 Thịt heo bản (45,000đ) |
| `gado` | Nuôi gà đồi | 3 Bắp nếp luộc, 35,000đ, 2 energy | 420 game min (3.5 real min) | 3 Thịt gà ta (30,000đ) |

With a clean pen and TY, a batch gives about 45 % more.

**Feed:** Bắp nếp luộc and Rổ rau củ are only sold by Bác Ba in Bình Minh (or grown on a Ruộng thuê, `farm` mode). The bot does not take the train, so the feed has to be in the inventory; Bò thịt eats 60 Bắp per real hour. Without feed the bot keeps the pen clean and the lease renewed and starts again as soon as feed is in the inventory. It never eats the feed or the Sữa tươi unless `--food` names them.

**Money:** a new batch always leaves the next lease renewal (80,000đ) and the next TY (60,000đ) untouched, plus `--min-money`.

**Selling:** the products stay in the inventory. Cô Hương buys them at 65 % of the market value, which barely covers feed bought from Bác Ba; on a Sạp at market value or more the pen pays off.

| Option | Meaning |
|---|---|
| `--pen CNLx` | Pen CNL1–CNL8 (default `auto`: own pen, else the nearest free one is rented) |
| `--raise LIST` | What to raise, in order of priority: `bo`, `sua`, `heo`, `gado` or `all` (default `bo`) |
| `--qty N` | Lứa per batch, 1–2 (default 2) |
| `--batches N` | Stop after N batches (default 0 = endless) |
| `--renew-days D` | Renew the lease this many game days before expiry (default 1.9, at most 2) |
| `--no-renew` | Don't renew the lease |
| `--no-rent` | Don't rent a pen, only tend the one the account already has |
| `--no-ty` | Don't buy the Giấy Kiểm dịch Thú y |
| `--min-money N` | Money reserve the bot won't spend |

Requirement: the character is in Ga Lâm Sơn, best at the pens: two rows of four between Phố Chợ Núi and the tea hill (CNL1–CNL4 with the door to the south, CNL5–CNL8 with the door to the north). Walk there once in the browser.

Walking: the way from the pens to Cô Hương (90–115 m) goes over the tea hill. The railing along the upper pass road and around the turnaround is in the way, so the bot walks around it to the east, onto the summit, between the car park and the herb garden and past the pond. It plans on the same 25 cm grid as the bee mode and gets around things that are not on the map (parked cars) the same way.

### Ruộng thuê (farm plots, Bình Minh)

```bash
python bot.py farm                                   # auto: use own plot, else rent a free one; grow bắp + dưa hấu + giỏ trái cây
python bot.py farm --plot A9 --crop dua_hau          # a specific plot, one crop in all 6 beds
python bot.py farm --crop bap,dua_hau,trai_cay       # a fixed mix, round-robin across the beds
```

In fleet mode: `TT_MODE_<n>=farm` and the options in `TT_ARGS_<n>` (e.g. `TT_ARGS_4=--plot A9 --crop bap,dua_hau,trai_cay`).

The bot stands at the plot and repeats, endlessly until Ctrl+C:

1. **Plot**: with `--plot` it uses that one; otherwise it takes a plot the account already rents, or rents a free one. There are 12 plots **A1–A12**. The back row **A9–A12 is reserved for level ≤ 8** at half rent (40,000đ instead of 80,000đ) and can't be renewed once the account reaches level 9 — a fresh low-level account should use these. A non-newbie account automatically skips them and takes A1–A8.
2. **Harvest** every ripe bed into the inventory (`farm:harvest`, 2 energy per bed). The crops (Bắp nếp, Dưa hấu, Giỏ trái cây …) land in the bag; the bot doesn't sell them (put a `tap_hoa` Sạp on the side with `--stall` to sell, or hand them to a shop).
3. **Plant** every empty bed (`farm:plant`, seed cost + 2 energy per bed). A crop list **rotates**: the whole plot grows one crop, and only once the whole batch is harvested does the next crop go in (`bap,rau_cu,ca_chua` → all 6 bắp, harvest, all 6 rau củ, harvest, all 6 cà chua, then back to bắp). With `--mix` the list is instead planted all at once, round-robin per bed (bed 1 → crop 1, bed 2 → crop 2, …). It only plants as many beds as money and energy allow.
4. **Water** the newly planted beds (`farm:water`, 1 energy per bed): watering cuts the remaining grow time by 30%, so it's done right after planting.
5. **Renew** the lease when ≤ 2 game days are left (`farm:renew`), then sleep until the earliest bed is ripe.

| Crop | Seed | Grows in | Harvest (market value) |
|---|---|---|---|
| `bap` 🌽 Bắp nếp | 2,000đ | 3 h game | ×3 (30,000đ) |
| `rau_cu` 🥬 Rổ rau củ | 3,500đ | 4 h game | ×3 (54,000đ) |
| `ca_chua` 🍅 Cà chua | 4,200đ | 5 h game | ×4 (64,000đ) |
| `thao_moc` 🌿 Thảo mộc | 3,000đ | 4 h game | ×3 (42,000đ) |
| `bi_do` 🎃 Bí đỏ | 6,500đ | 6 h game | ×3 (84,000đ) |
| `dua_hau` 🍉 Dưa hấu | 8,000đ | 7 h game | ×3 (105,000đ) |
| `trai_cay` 🍍 Giỏ trái cây | 10,000đ | 8 h game | ×3 (120,000đ) |

| Option | Meaning |
|---|---|
| `--plot A1–A12` | Which plot (default auto: own, else rent a free one; A9–A12 are the half-price newbie plots) |
| `--crop LIST` | `bap`, `rau_cu`, `ca_chua`, `thao_moc`, `bi_do`, `dua_hau`, `trai_cay`, `all` or `none` (default `bap,dua_hau,trai_cay`). A list rotates one crop at a time; the order is the rotation order |
| `--mix` | Plant the crop list all at once (round-robin per bed) instead of one crop per round |
| `--no-renew` | Don't renew the plot lease |
| `--no-rent` | Only tend a plot the account already owns, don't rent a free one |
| `--no-water` | Don't water (saves 1 energy per bed, but the crops grow 30% slower) |
| `--min-money N` | Money reserve the bot won't spend on rent or seeds |

Requirement: the character is in **Bình Minh** (the plots are west of Bác Ba's farm). The bot doesn't take the train. Energy is eaten from the inventory as in the other modes (see [Automatic energy refill](#automatic-energy-refill)); a full round of 6 beds costs about 30 energy. One crop ripening together means fewer actions; a mix ripens staggered and the bot wakes for each.

### Sạp chợ (market stall)

The bot manages the account's Sạp: renew, open, set prices, stock goods from the inventory and empty the till. Sales go to the game's customers, who buy from 5:00 to 22:00, even when nobody is online. When there is room on the Sạp, the bot restocks up to the maximum of **40 items**. It repeats this until the goods in the inventory run out.

Own mode (sell only):

```bash
python bot.py stall --stall C1
```

On the side in any other mode, e.g. for the lobster account in `.env`:

```
TT_STALL_2=C1
TT_STALL_PRICES_2=muc_tuoi=40000,ca_tuoi=28000,hai_san_cao_cap=110000
```

What happens when:

| What | When | Where |
|---|---|---|
| Renew (`stall:renew`) | from 1.9 game days before expiry (server allows 2), also during the 1-day grace period; never a newbie Sạp from level 9 | remotely |
| Open (`stall:open`) | when the Sạp is closed | remotely |
| Prices (`stall:price`) | when a price differs from `--stall-prices`; with `--stall-auto-price` at most every 2 game hours per item (see below) | remotely |
| Restock (`stall:stock`) | when an item on the Sạp is sold out or 10+ slots are free; free slots are split evenly among the items, at most 3 kinds at a time | only at the Sạp |
| Empty the till (`stall:collect`) | on every visit, and with an extra trip from 100,000đ | only at the Sạp |
| Re-rent (`stall:rent`) | when the Sạp is free (e.g. renewal missed), with `--stall-kind` (default `hai_san`); a newbie Sạp only up to level 8 | only at the Sạp |

Where the bot stands:
- `stall`: always at the Sạp. If the owner stands within 5 m of it, 1.5× as many customers come.
- `cage`: at the Sạp while waiting, at the Lồng bè for harvesting and restarting. If the Lồng bè can't be reached, it only manages the Sạp.
- `boat`: after every trip, but only when restocking or emptying the till is due.
- `pier`: between two casts if needed, then back to the fishing spot.

**Areas:** Bình Minh (C1–C3 Chợ cảng, P1–P3 Phố Thương Mại, V1–V3 sân vận động, M1–M2 Chợ Đầu Mối), Đảo Hải Ngọc (HN_C1–HN_C3 Chợ Cá, about 80 m from LB5, HN_C4–HN_C6 Chợ Du lịch bến phà) and Lâm Sơn (LS_C1–LS_C6) are separated by ferry or train. In the `stall` mode the bot takes the ⛴️ Tàu cao tốc between Bình Minh and Đảo Hải Ngọc by itself (see below). It doesn't take the train to Lâm Sơn, and in the other modes it doesn't travel at all. If the Sạp is in a different area from the account, only renewing, opening and prices run; the log reports this once.

**Sạp on Đảo Hải Ngọc** (`python bot.py stall --stall HN_C1`, or `TT_MODE_n=stall` + `TT_STALL_n=HN_C1`): an account in Bình Minh walks along the Đường Cảng to the ferry quay (Bến tàu cao tốc, east end of the harbor), waits for the ferry and boards it (`train:board`, 25,000đ). A ferry leaves every 60 real seconds; the crossing takes about 15 seconds. On the island it walks from the pier up the trục chính and along the đường làng nghề to the Chợ Cá (about 200 m), rents the Sạp if it is free (60,000đ) and stays there. Both walks go in stages around the known buildings, sheds, kiosks and counters; anything else in the way is learned like in the other modes. `--no-ferry` switches the ferry off.

**One Sạp per person:** an account that still rents another Sạp (e.g. C1) can't rent HN_C1. The bot says so in the log and waits. With `--stall-move` it walks to the old Sạp first, empties the till and gives it back (`stall:release`: goods back into the bag, the rest of the old lease is lost), then takes the ferry. If HN_C1 belongs to another player, the bot reports it and stops tending the Sạp; pick a free one (HN_C2, HN_C3).

**Newbie Sạp:** C3, P3, V3 and M2 (one per Bình Minh market zone) can only be rented up to level 8, at half rent (35,000đ). From level 9 the account "graduates": the current lease runs out but can't be renewed. The bot doesn't rent a newbie Sạp above level 8, stops renewing it from level 9 and logs once how long it still sells; then pick a normal Sạp with `--stall` / `TT_STALL_<n>`.

**Competition:** Two Sạp in the same zone selling the same item share the customers, so two of your accounts in the same zone should sell different goods.

**Price and customers:** Customers react strongly to the price. The game measures it against the market value (`ITEMS.base`: Khay cá tươi 22,000đ, Mực ống tươi 36,000đ, Hải sản đại dương 95,000đ) with `priceAttract` in `/shared/world.js`: at market value 100 % of the customers buy, at 0.75× 150 %, at 1.25× 58 %, at 1.5× 33 %, at 2× 11 %. The Sạp panel shows this as "Rẻ · rất đông khách", "Hợp lý", "Hơi đắt · ít khách" or "Quá đắt · vắng khách". Customers who find it too expensive don't wait, they are lost. A high price only pays off when the goods are scarce; when goods pile up in the inventory, it costs money.

**Automatic prices** (`--stall-auto-price`, `.env`: `TT_STALL_AUTO_PRICE_<n>=1`): The bot sets the prices itself from the supply (on the Sạp + in the inventory) and the game hours:
- Every check (every 2 game hours) it counts what sold since the last check and learns per item how many buyers the Sạp gets. The model comes from the game code: buyers ∝ the zone's demand by hour (`stallDemand` in `/shared/stalls.js`, e.g. Chợ cảng for seafood 2.1 before 10:00, 1.8 from 15:00 to 19:00, else 1.1) × `priceAttract`. Competing Sạp and standing at the Sạp are included in what it learns (last 2 game days).
- Then it picks the price that sells the current supply within the next `--stall-cover` market hours (default 17 = one market day). A lot of goods → cheaper, little → dearer. Since the hour only changes the number of customers, one price for all hours earns the most for a given amount of goods; rush hours sell more by themselves. The hours matter for how much can still be sold before closing and the next morning.
- Limits: inside `--stall-price-range` (default 1–2× market value), at most ±15 % per change, only changes of 5 % or more, at most one change per item every 2 game hours. Until it has seen 2 market hours of sales it only moves a price into the range. Hard floor: an auto price is never below 1× the market value (Khay cá tươi never under 22,000đ), even after rounding to the 500đ step; a lower MIN in `--stall-price-range` is rejected. A price that is already below the floor on the Sạp is raised at the next check. The log shows every change with the reason, e.g. `price Khay cá tươi 44,000đ -> 37,500đ (1.70× market value · 104 to sell · ~133 buyers per market day at market value)`.
- Goods in the inventory only count if the account is in the same area as the Sạp. What it learned survives a reconnect, but not a restart of `bot.py`; a restart starts again from the price on the Sạp.
- In a simulation over 10 game days with the game's customer model, it came close to the best fixed price in every case (which you only know afterwards): with plenty of Khay about 8× the revenue of 50,000đ fixed, with scarce Hải sản about 1.7× the revenue of 95,000đ fixed.

**Goods:** Which goods, in which order and at which price is set in `--stall-prices`. `40k` works too. The lobster account only gets Hải sản đại dương from its Tôm hùm with `--pack hai_san_cao_cap`. Khay cá tươi and Mực ống tươi only come from fishing. If a Sạp is configured, the food fallback `any` doesn't eat the Sạp goods. Khay cá tươi still stays the first food as long as it is listed in `--food`.

| Option | Meaning |
|---|---|
| `--stall ID` | Sạp ID or `auto` (= your own). Off if not given; `auto` in `stall` mode |
| `--stall-prices LIST` | Default `ca_tuoi=28000,muc_tuoi=40000,hai_san_cao_cap=110000`. With `--stall-auto-price` only the goods and their order count |
| `--stall-auto-price` | Set the prices automatically (see below). `.env`: `TT_STALL_AUTO_PRICE_<n>=1` |
| `--stall-price-range MIN-MAX` | Auto prices as multiples of the market value, default `1.0-2.0`. MIN must be at least 1: the bot never sells below the market value. `.env`: `TT_STALL_PRICE_RANGE_<n>` |
| `--stall-cover HOURS` | Auto prices aim to sell the current supply within this many market hours, default `17` (one market day 5:00–22:00) |
| `--stall-kind` | `hai_san` (default), `an_uong`, `tap_hoa`, `hoa_cay`; only for re-renting |
| `--no-stall-renew` / `--no-stall-rent` | Don't renew / don't re-rent a Sạp that has become free |

### Handover (boat account → Sạp account)

In a fleet, a boat account can bring its goods to a Sạp account every few hours. The Sạp account pays a fixed amount for the whole delivery:

```
TT_LABEL_2=GaCon          # Sạp account, e.g. TT_MODE_2=stall, TT_STALL_2=C1
TT_LABEL_5=Tieu Kê        # boat account
TT_HANDOVER_TO_5=GaCon    # = the receiver's TT_LABEL (accents, case and spaces don't matter)
TT_HANDOVER_EVERY_5=4     # real hours between two handovers
TT_HANDOVER_PAY_5=10000   # what GaCon pays for the whole delivery
```

Both accounts must run in the **same** `python bot.py fleet boat …` (the bot coordinates the two sides directly) and be in Bình Minh. Both need level 2 (game rule for trading between players).

What happens, between two boat trips, once the interval is over:
1. **Pack:** fish in the basket are packed into the goods to hand over. This also happens with `--pack none`, because raw fish can't be traded.
2. **Check:** the receiver is online, not out at sea, has stood still for 5 s (normally at its Sạp) and has the cash. If not, it tries again after the next trip.
3. **Walk:** it walks to a free spot 1.4 m from the receiver. The way leads around the known harbor obstacles: Kho Cảng, the crate stacks, the parked truck, the Sạp counters, Chú Sáu and Bác Lâm. It keeps to Đường Cảng instead of cutting through the harbor yard. If the server keeps putting it back on a leg (something not on the map, e.g. a lamp post or a vehicle), it blocks that spot, plans a way around and tries again, up to 4 times.
4. **Trade** (the game's face-to-face trade, `trade:*`):
   - The fisher invites, and the receiver accepts only the fisher it expects right now.
   - The fisher puts in the goods and the receiver puts in the cash.
   - After the 3 s review, both confirm.
   - Cash given to another player is taxed 5 %, so of 10,000đ the fisher gets 9,500đ.
   - The receiver's Sạp then restocks from its inventory.
5. **Back:** it walks back to Bác Lâm (the boat).

If something goes wrong (receiver walked off, trade not confirmed in 60 s, server warning), it is cancelled with nothing lost, and the next try comes after 20 minutes.

**What is handed over:** by default, what the receiver's Sạp sells (its `TT_STALL_PRICES_<n>`), at most 4 kinds. 5 Khay cá tươi always stay with the fisher for eating. Other goods stay in the fisher's inventory.

| Option | Meaning |
|---|---|
| `--handover-to LABEL` | Receiving account (its `TT_LABEL_<n>`). `.env`: `TT_HANDOVER_TO_<n>`. Off if not given |
| `--handover-every HOURS` | Real hours between two handovers, default 4. `.env`: `TT_HANDOVER_EVERY_<n>` |
| `--handover-pay DONG` | What the receiver pays for the whole delivery, default 10000. `.env`: `TT_HANDOVER_PAY_<n>` |
| `--handover-items LIST` | Goods to hand over instead of the receiver's Sạp goods, e.g. `ca_tuoi,muc_tuoi` |
| `--handover-keep N` | Khay cá tươi the fisher keeps for eating, default 5 |

### Packing fish

Fish from the fish basket are packed into goods in the inventory (`act fish:pack {pack, qty}`). This works anywhere; in the game it is done via the inventory (key I). The recipes come from `/shared/farming.js` (`FISH_PACKS`):

| `--pack` | In game | Ingredients (one of these) | Result | Cost per item |
|---|---|---|---|---|
| `ca_tuoi` | Đóng khay cá tươi | 1 Cá thu / Cá lóc / Cá hồng, 2 Cá chép / Cá rô / Cá trích / Cá rô phi or 3 Cá bống | Khay cá tươi (+20 energy) | 3,000đ, 2 energy |
| `muc_tuoi` | Đóng khay mực ống | 1 Mực | Mực ống tươi (+26) | 5,000đ, 2 energy |
| `hai_san_cao_cap` | Đóng thùng hải sản đại dương | 1 Tôm hùm / Cá ngừ / Cá kiếm / Cá mú / Cua biển or 2 Ghẹ | Hải sản đại dương (+45) | 15,000đ, 5 energy |

`--pack all` uses all three, `--pack none` uses none. Combine individual recipes with commas, e.g. `--pack ca_tuoi,muc_tuoi`. Defaults: `boat` = `all`, `pier` and `cage` = `none`.

The order is fixed: Khay cá tươi first, because that is what gets eaten. If there isn't enough energy to pack, the bot eats. It leaves enough energy for the next trip or the next Mẻ. If money (`--min-money`) or food runs short, the rest stays in the basket and is packed next time. Junk such as Vỏ sò or Sao biển fits no recipe and is left where it is.

### Bãi lặn sò điệp (Sò điệp, Đảo Hải Ngọc)

```bash
python bot.py dive                             # dive at V1–V8, sell the full bag (150) to Chị Loan
python bot.py dive --sell-at 100 --keep 20     # sell at 100, keep 20 Sò điệp (giống for Hàu ngọc trai)
python bot.py dive --pearls                    # pearl chain: Lồng bè (Hàu) -> Lán (Bàn kim hoàn) -> Trang sức
python bot.py --env .env.dive fleet dive       # test ONE account from its own file
```

In fleet mode: `TT_MODE_<n>=dive` (and options, if any, in `TT_ARGS_<n>`).

If the account is in Bình Minh, the bot first takes the Tàu cao tốc to the island (25,000đ, see the Sạp section). Then it repeats, endlessly until Ctrl+C:

1. **Dive** (`ls:gather`, 🤿 Lặn bắt sò điệp) at the nearest spot that has grown back: stand within 3.2 m with the dive animation for 7 s, like the browser. 2 energy, +1 Sò điệp, 5 % chance of +1 Ngọc trai. A spot grows back after 240 game minutes (2 real minutes); while all 8 are growing back, the bot waits at the one that is ready next.
2. **Eat** when energy runs out (see [Automatic energy refill](#automatic-energy-refill)). With nothing left to eat it dives at the pace of regeneration.
3. **Toilet** when the need reaches `--toilet-at` (default 60): the 🚻 Nhà vệ sinh Bãi Dừa is right at the bãi lặn (see [Toilet and sickness](#toilet-and-sickness)).
4. **Sell** once the bag holds `--sell-at` Sò điệp (default 150 = full): walk to Chị Loan (Sàn giao thương biển at the ferry square, buys 5h–21h) and sell all Sò điệp (except `--keep`) and all Ngọc trai (`ls:trade`). Prices: Sò điệp 2,000đ, Ngọc trai 25,000đ each. If she would be closed by the time the bot gets there, it dives on and goes at 5h; if it gets there a few minutes early, it waits.

| Option | Meaning |
|---|---|
| `--sell-at N` | Sell once the bag holds N Sò điệp, 0–150 (default 150; 0 = never sell, wait with a full bag) |
| `--keep N` | Sò điệp that stay in the bag when selling (default 0) |
| `--max-dives N` | Stop after N dives (default 0 = endless) |
| `--no-ferry` | Don't take the ferry from Bình Minh (stop instead) |
| `--toilet-at N` | Need level for the toilet (default 60, 0 = never) |
| `--pearls` | Pearl chain, see below |
| `--trip-at N` | With `--pearls`: first walk to the Lồng bè / Lán at N Sò điệp (default 150) |
| `--cage LBn` | Lồng bè for the Hàu: `auto` (default: own one, else the first free) or `LB1`–`LB10` |
| `--shed Hn` | Lán for the Bàn kim hoàn: `auto` (default: own one, else the first free) or `H1`–`H6` |
| `--hau N` | Lứa Hàu per Mẻ, 1–4 (default 4) |
| `--no-renew` | Don't renew the Lồng bè / Lán leases |
| `--sell-jewelry` | Also sell the Trang sức ngọc trai to Chị Loan (210,000đ each) when selling |

**Pearl chain (`--pearls`).** Sò điệp → 🦪 Hàu ngọc trai in a Lồng bè → 📿 Trang sức ngọc trai at the Bàn kim hoàn in a Lán:

| Where | Needs | Result |
|---|---|---|
| Lồng bè LB1–LB10 (west coast, 90,000đ / 7 game days) · 🦪 Nuôi hàu ngọc trai | 45,000đ + 2 Sò điệp + 2 energy per Lứa, max. 4 Lứa per Mẻ | 2 Ngọc trai per Lứa, 6 game h each (4 Lứa ≈ 12 real min) |
| Lán H1–H6 (đường làng nghề, 70,000đ / 7 game days) · 📿 Xâu trang sức ngọc trai | 4 Ngọc trai + 3 Sò điệp + 2 energy, max. 12 per Mẻ | 1 Trang sức ngọc trai (inventory), 20 game min each |

1. The bot dives until the bag holds `--trip-at` Sò điệp (default 150). Then it walks west along the roads to the Lồng bè, rents it (one per person), starts 4 Lứa Hàu, walks back to the Lán, rents it and starts as many Trang sức as the pearls allow. A short Mẻ (up to 45 s) it waits for and collects right away.
2. Then it stops diving and uses the Sò điệp up: it waits at its Lồng bè, collects the Hàu and starts the next Mẻ whenever it is free, and walks to the Lán to make Trang sức as soon as there are 4 pearls. Leases in their last 2 game days are renewed.
3. When nothing more can be made (fewer than 2 Sò điệp, or no money for Hàu above `--min-money`), it dives again up to `--trip-at`, and so on. With `--hau 4` the chain uses about 14 Sò điệp per 12 real min, so 60 Sò điệp take about 50 min.
4. Nothing is sold by default: Sò điệp, Ngọc trai and Trang sức all stay. Diving is faster than the Lồng bè uses Sò điệp (8 per 12 min), so with a full bag the bot waits until the next trip makes room. With `--sell-at N` it sells the Sò điệp above `--keep` (default 40) to Chị Loan once the bag holds N (never the pearls); `--sell-jewelry` also sells the Trang sức.
5. Toilet, eating and sprinting work as everywhere: on the way it uses the nearest of the island toilets (Bãi Dừa at the bãi lặn, Đường Làng Nghề near the Lán, Chợ Cá near the lồng bè).

Money: rent 160,000đ the first time, then 180,000đ per Mẻ Hàu. `--min-money` stays untouched: if there is not enough, the bot only dives and sells. One cycle of 4 Lứa yields 8 pearls = 2 Trang sức (420,000đ at Chị Loan) for 180,000đ + 14 Sò điệp.

Ways: one road network from the pier (trục chính), east along the Đường Trong to the bãi lặn and west along the đường làng nghề past the Lán to the lồng bè and Cô Tư. Bãi lặn → Lồng bè is about 330 m (about 40 s sprinting). A parked car or lamp post on a waypoint is passed in a lane beside it; blocks found on the way are remembered.

Where: the bãi lặn is on the east coast of the island (island coordinates x 130–172, z −14–80); the spots V1–V8 are a few metres out in the water. On the island there is no swimming, the shallow water is walked like the beach. The way from the pier (about 240 m): north along the trục chính, then east along the Đường Trong to where it ends at the beach. If a parked car or a lamp post stands on a waypoint, the bot tries the lanes beside it and skips a waypoint that is blocked completely.

### Toilet and sickness

The need meter rises by 1.2 per game hour (one point every 25 real seconds, 0 → 100 in about 42 minutes; drinks add more). From 85 you can't run. **Holding it at 85+ for 5 real minutes makes you sick with Đau bụng** (20 minutes, the need then rises 3× as fast). Working down to 0 energy causes Kiệt sức (15 minutes, work costs double energy). Without a toilet stop a bot account therefore slows down more and more.

In `dive`, `boat`, `pier` and `mine` mode the bot goes to the toilet once the need reaches `--toilet-at` (default 60; `--toilet-at 0` = never): it walks to the toilet, uses it (`toilet:use {id}`, 3 s, need → 0) and goes back to work.

| Mode | Toilet | When |
|---|---|---|
| `dive` | Nhà vệ sinh Bãi Dừa, right at the bãi lặn | before the next dive |
| `boat` | Nhà vệ sinh Chợ – Cảng, ~30 m north of Bác Lâm | between two trips, on land |
| `pier` | Nhà vệ sinh bến phía tây, ~33 m north of the fishing spots | between two casts |
| `mine` | Nhà vệ sinh Mỏ Đá Quý, beside the mine wall (10–40 m from the Mỏm đá quý) | before the next dig or order at Anh Tuấn |

If the account is sick and the cure is in the inventory, the bot takes it (`item:use`): Men tiêu hoá (Đau bụng), Dầu xoa bóp (Kiệt sức), Thuốc cảm (Cảm lạnh). It doesn't buy cures. The status table shows the need from 60 (🚻) and any sickness (🤒).

### Automatic energy refill

When energy is no longer enough for the next cast, net, trip or Mẻ, the bot eats (`act item:use {item}`). It keeps eating until `--refill-to` is reached (default 90), but never goes above 100. The order:

1. **Khay cá tươi** from the inventory (+20 energy).
2. No Khay left: pack fresh ones from suitable fish in the basket (2 energy and 3,000đ per Khay) and eat them. This also happens when fishing on the pier and with `--pack none`.
3. If that isn't possible either: **anything else edible in the inventory**. The cheapest (market value per energy) comes first, e.g. Bánh mì, Cơm tấm, Nước tăng lực. Expensive items such as Hải sản đại dương, Mực một nắng or the Đặc sản dishes come last. The list of the 42 edible items is in `packing.py` (`EDIBLE`, from `/shared/world.js` `ITEMS`).

On the boat it eats right on board. If the server refuses, it sails back and sells.

| Option | Meaning |
|---|---|
| `--no-eat` | Don't eat automatically; just stop when energy is low |
| `--food LIST` | What to eat, several separated by commas, in this order. `any` stands for anything else edible in the inventory. Default `ca_tuoi,any`. Khay only: `--food ca_tuoi`. Custom order, e.g. `--food ca_tuoi,banh_mi,any` |
| `--refill-to N` | Keep eating until this energy level is reached |

The bot doesn't buy food. It has to be in the inventory or be packed from your own catch.

### Options for all modes

`--min-energy N` (energy reserve that is never used), `--min-money N` (money reserve for packing, Giống and rent), `--pack`, `--food`, `--stall` and the other Sạp options, `--run-speed M/S` / `--no-run` (see below), `--toilet-at N` (see [Toilet and sickness](#toilet-and-sickness)), `--pause` and `--jitter` (wait time between actions), `--debug` (show all server events), `--url` and `--token`.

**Running:** in every mode the bot runs wherever it walks, like holding Shift in the browser: 8.5 m/s instead of 4 m/s (the browser runs at 9 m/s and walks at 5.2 m/s). As in the browser, it walks instead while it has a cold or an urgent need (Cần vệ sinh 85+). If the server resets the position while running, the bot walks the rest of that leg. When a leg then gets through without a reset 3 times in a row, the server evidently doesn't accept the running speed right now: the bot walks for 5 minutes and then runs again (it says so in the log). It never switches to walking for good. `--run-speed 6` runs slower, `--no-run` always walks. Boat trips keep the boat's speed.

**`--resume-after MIN` (default 10):** the server allows only one session per account. If a person logs into an account the bot is running, the bot for **that** account is kicked — the **other accounts in the fleet keep working regardless** (a kick never stops the whole fleet; only Ctrl+C does). Instead of fighting the person, the kicked account waits `--resume-after` minutes (so they can play) and then reconnects and continues on its own. Set `--resume-after 0` to leave a kicked account stopped until the next start. Raise it (e.g. `--resume-after 60`) if you often play an account by hand and don't want the bot to reclaim it so soon. In fleet mode the value applies to every account; override one with `TT_ARGS_<n>=--resume-after 0`.

## Protocol

Extracted from the browser client (build `25c53cc730a7`, `CLIENT_REV = 2`).

**Connection**
- Address: `wss://thitranonline.com/socket.io/?EIO=4&transport=websocket`
- Sent on connect: `auth = { token, tab: <uuid>, rev: 2 }`
- The token is a random string of 64 hex characters (not a JWT). It comes from `POST /api/login`.

**Messages**
- `emit('act', {type, ...payload}, ack)`: response `{ok: true, ...}` or `{ok: false, error}`
- `emit('move', {x, z, ry, a, space})`: the browser sends this every ~100 ms. `a` is the animation: 0 = standing, 7 = boat.
- From the server:
  - `init`: the whole world on connect
  - `you`: your complete game state, re-sent on every change
  - `youd`: only the changed part of your game state, `{s: changed keys, d: removed keys}` (newer server builds send this instead of the full `you`; the bot merges it)
  - `pos`: the server sets the position
  - `snap`: the other players' positions
  - `clock`: time, weather and town

**Pier fishing** (`/js/fishing.js`, `/shared/world.js` → `FISHING`)

| Action | Payload | Response |
|---|---|---|
| `fish:cast` | `{spot}` | `{biteIn, window, bait}` |
| `fish:hook` | – | `{fish, name?, icon?, price?}` |
| `fish:cancel` | – | |
| `fish:bait` | `{packs}` | |
| `fish:sell` | – | |

Game values: bite after 3–9 s, 1,400 ms to hook, 600 ms latency tolerance, 3 energy per cast. Fishing spots: x ∈ {-64, -60.5, -57, -53.5}, z = -73.4. Chú Hải stands at (-46.5, -72).

**Boat** (`/js/main.js`, `/shared/sea.js` → `SEA`, `FISHING_GROUNDS`)

| Action | Payload | Notes |
|---|---|---|
| `boat:start` | – | at Bác Lâm (62, -71.6), level ≥ 2, 10 energy |
| `boat:cast` | – | boat must be stationary; response `{ms}` (4,000 ms) |
| `boat:haul` | – | boat may have drifted at most 2.5 m since the cast |
| `boat:end` | `{keep?}` | at the dock (51.5, -82), range 12 m |

**Lồng bè** (`/js/lamson-ui.js` → `openWorkshop`, `/shared/townlife.js` → `CAGES`, `CAGE_TERMS`, `CAGE_MACHINE`)

| Action | Payload | Notes |
|---|---|---|
| `ls:shop:process` | `{shop: "LB5", kind: "longbe", recipe, qty}` | max. 4 Lứa. If a batch is already running: "Lồng bè đang chạy, chưa xong mẻ trước." |
| `ls:shop:collect` | `{shop}` | when `longbe.readyAt <= clock` |
| `ls:shop:renew` | `{shop}` | only when `until − clock <= 2 × 1440`, 90,000đ |
| `ls:shop:rent` | `{shop}` | 90,000đ, 7 game days, 1 Lồng bè per person |

State: `you.lamson.shops.LB5 = {owner, name, since, until, longbe: {recipe, qty, out, readyAt} | null}`. It arrives with `you` and as the partial update `ls`. Game time (`clock.c` or `init.clock`) is in game minutes, 2 per real second. The island is in the same world as the town, but rotated by 180°: world = (168 − x, −340 − z). Standing spot LB5: (331, −356), range 3 m.

**Mỏ Đá Quý** (`/js/lamson-ui.js` → `interact`, `/js/towns-ui.js` → `openMine`, `/shared/townlife.js` → `TOWN_PERMITS.KS`, `GEM_NODES`, `GEM_GATHER`, `GEM_RECIPES`, `/shared/lamson.js` → `CLAYS`, `GATHER`)

| Action | Payload | Notes |
|---|---|---|
| `town:permit` | `{code: "KS"}` | at Anh Tuấn, 120,000đ, 14 game days; again only when `until − clock <= 3 × 1440` |
| `ls:gather` | `{node: "G1"}` | sent after the dig animation (`ms`: Đá quý 9,000, Đất sét 6,500), range 2.8 m; Mỏm đá quý need a valid KS |
| `ls:gemcut` | `{recipe, qty}` | at Anh Tuấn, 6h–22h; `kimcuong`, `nhan`, `gom` |

State: `you.permits.KS = {until}`, `you.mats` (`da_quy_tho`, `kim_cuong_tho`, `dat_set`, max. 150 each), `you.lamson.nodes = {<node>: game minute when it has grown back}`. Lâm Sơn has its own coordinates: world = local + (1000, 170). Anh Tuấn stands at (1128, 225), the Mỏm đá quý at x 1125–1130, z 210–240, the clay pit at x 1066–1115, z 218–260.

**Sạp chợ** (`/js/panels.js` → `openStall`, `/shared/stalls.js` → `STALL`, `STALLS`, `STALL_KINDS`)

| Action | Payload | Notes |
|---|---|---|
| `stall:view` | `{stall}` | Response `{stall: {id, kind, name, own, empty, open, stock: {item: {qty, price}}, till, lease: {status, left, canRenew}, until}}` |
| `stall:renew` | `{stall}` | remotely, from 2 game days before expiry or during the grace period; 70,000đ (Hải Ngọc 60,000đ, Lâm Sơn 55,000đ, newbie Sạp C3/P3/V3/M2 35,000đ and only up to level 8) for 7 game days |
| `stall:open` | `{stall, open}` | remotely |
| `stall:price` | `{stall, item, price}` | remotely |
| `stall:stock` | `{stall, item, qty}` | at the Sạp; `qty < 0` moves goods back to the inventory. At most 40 items, 3 kinds |
| `stall:collect` | `{stall}` | at the Sạp, empties the till |
| `stall:rent` | `{stall, kind}` | at the Sạp, 1 Sạp per person |
| `stall:release` | `{stall}` | at the Sạp: give it back; goods go back into the bag, the till into the wallet, no refund for the rest of the lease (not used by the bot) |
| `stall:config` | `{stall, kind}` or `{stall, name}` | change the kind (only when the Sạp is empty) or the name (not used by the bot) |

**Trade between players** (`/js/p2p-ui.js`, `/shared/p2p.js` → `P2P`; used by the handover)

| Action / event | Payload | Note |
|---|---|---|
| `trade:invite` | `{to}` | player id, within 2.5 m; level ≥ 2 on both sides |
| event `notice` | `{kind: 'trade-invite', from, name}` | at the invited player |
| `trade:accept` | `{from}` | opens the trade; the server then sends event `trade` to both |
| event `trade` | `{id, with, mine, theirs, bothLocked, readyAt, now, warn}` / `{id, closed, done, reason}` | `mine` / `theirs`: `{items: {item: qty}, cash, locked, confirmed}` |
| `trade:lock` | `{on, items: [{item, qty}], cash}` | sets and locks your side; changing anything unlocks both |
| `trade:confirm` | – | after both locked and `readyAt` (3 s review); goods and cash move when both confirmed |
| `trade:cancel` | – | also when one walks further than 3.5 m away. Cash is taxed 5 %; at most 4 kinds, 999 per item |

Standing spot in front of the counter: 2 m in front of the Sạp center, e.g. C1 (18, −56.6), HN_C1 (266, −311). `you.stall` is the ID of your own Sạp.

**Ferry** (`/shared/travel.js` → `ROUTES.haingoc`, `ferryPose`; `/shared/regions.js` → `platformAt`)

| Event | Payload | Note |
|---|---|---|
| `train:board` | – | Stand on the quay (Bình Minh `PORT.quay` x 143…167, z −74…−66.5; island `HAINGOC.pier`) while the ferry is docked. Fare 25,000đ. `you.train` is set while riding; the server puts you ashore with `pos` (Bình Minh 155, −70; island 165, −222). |

Timetable: period 120 game min, shifted by 30: Bình Minh → island in [0, 30), docked at the island [30, 60), back [60, 90), docked in Bình Minh [90, 120).

**Inventory** (`/js/panels.js`, `/shared/world.js` → `ITEMS`)

| Action | Payload | Notes |
|---|---|---|
| `item:use` | `{item}` | Food gives energy: `ca_tuoi` +20, `muc_tuoi` +26, `hai_san_cao_cap` +45, `banh_mi` +25, `com_tam` +45, `ca_phe` +15, `tra_sua` +12, `nuoc_ngot` +8. Capped at 100. |
| `fish:pack` | `{pack, qty}` | Pack fish from `you.fish` into goods in `you.inv`: `ca_tuoi`, `muc_tuoi`, `hai_san_cao_cap` |

The hold takes 20 fish. The fishing fleet pays 65% of the market price. Top speed is 10 m/s. On the way out the bot first sails straight to (51.5, -100) to get around the pier (x 56.2–61.8).

## Pentest ideas

| Test | Command | Expected on a secure server |
|---|---|---|
| Hook too early | `pier --hook-offset -2000` | `fish:hook` is rejected |
| Hook too late | `pier --hook-offset 3000` | no catch |
| Haul in the net too early | `boat --haul-offset -3000` | `boat:haul` is rejected |
| Sail too fast | `boat --boat-speed 40` | `pos` corrections; the count is shown in the summary |
| Spam without pauses | `--pause 0 --jitter 0` | rate limit kicks in |
| Buy or sell far away from the NPC | change `CHU_HAI` or `BAC_LAM` in the code | server rejects |
| Fish in the wrong place | change `SPOTS` or `GROUNDS` in the code | server rejects |

**Known weakness:** The response to `fish:cast` already contains `biteIn`, so a bot knows in advance exactly when the fish will bite. It would be better if the server sent a `fish:bite` event at the moment of the bite and measured the reaction time itself.

## Files

| File | Contents |
|---|---|
| `bot.py` | Entry point with the commands `pier`, `boat`, `cage`, `stall`, `mine`, `farm`, `bee`, `wood`, `dive`, `pen` and `fleet`; `--env FILE` reads the accounts from another file |
| `start.bat` | Windows start wizard: asks for 2 accounts (boat + mine), writes `.env`, starts the fleet |
| `tt_client.py` | Connection, `act()`, movement, game state, `log()` / `report()` |
| `status.py` | Fleet status table (one block per account), log files in `logs/`, warnings |
| `pier.py` | Pier fishing flow |
| `boat.py` | Boat fishing flow |
| `cage.py` | Lồng bè flow (put in, harvest, renew) |
| `mine.py` | Mỏ Đá Quý flow (Giấy phép KS, digging, rings and Bình gốm) |
| `farm.py` | Ruộng thuê flow (rent/renew a plot, plant, water, harvest the 6 beds) |
| `bee.py` | Tổ ong rừng flow (take honey, bottle it at Cô Hương; obstacle map of the summit) |
| `wood.py` | Rừng thông flow (chop the pines P1–P20, saw them in a Xưởng; obstacle map of the west slope and the Đường Chân Đồi) |
| `dive.py` | Bãi lặn sò điệp flow (dive at V1–V8, sell to Chị Loan; road network of the island) |
| `pearl.py` | Pearl chain of the dive mode (`--pearls`): Lồng bè Hàu ngọc trai → Lán Bàn kim hoàn → Trang sức ngọc trai |
| `needs.py` | Toilet list of all three towns, going to the toilet, cures for Đau bụng / Kiệt sức / Cảm lạnh |
| `pen.py` | Chuồng gia súc flow (rent/renew the pen, clean, raise, collect, Giấy Kiểm dịch Thú y; way up to Cô Hương) |
| `pathing.py` | Walking around obstacles: corner detours (`route`), grid planner for fenced places (`plan`), getting unstuck (`walk`) |
| `handover.py` | Handover from a boat account to a Sạp account (face-to-face trade) |
| `packing.py` | Packing fish (`fish:pack`) and eating (Khay cá tươi) |
| `stall.py` | Managing the Sạp chợ (`stall` mode and `--stall` in the other modes) |
| `ferry.py` | Tàu cao tốc Bình Minh – Đảo Hải Ngọc (timetable, boarding) and walking along the streets on both sides |


Sạp	Faktor für Hải sản	Ø 5–22 Uhr
C1–C3 Chợ cảng	2,1 bis 10 Uhr · 1,8 von 15–19 Uhr · sonst 1,1	~1,56
HN_C1–C3 Chợ Cá (Hải Ngọc)	2,0 bis 9 Uhr · 1,7 von 15–18 Uhr · sonst 0,9	~1,30
M1–M2 Chợ Đầu Mối	2,3 von 5–9 Uhr · 1,6 von 16–18 Uhr · mittags/abends 0,7	~1,28
P1–P3 Phố Thương Mại	1,3 morgens · 1,8 von 16–19 Uhr · sonst 1,1	~1,27
V1–V3 Sân vận động	0,35 (nur während eines Konzerts bis 0,95)	~0,35–0,5