# stocks-race-24h-bot

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/Auspiciouspeony/stocks-race-24h-bot/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/Auspiciouspeony/stocks-race-24h-bot/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A trend rider for make.fun's "Race a tokenized stock trading bot live for 24 hours" bounty: it trades four tokenized US stocks and ETFs (NVDAX, QQQX, SPYX, TSLAX) against USDC on 1-minute on-chain bars with $1,000 of paper money. It enters on a 60-bar return of +30 bps or more — but only when the 120-bar return is at least +50 bps, so it sits out falling regimes — builds in $100 slices up to the 50% equity weight cap per asset, and exits on a -150 bps stop, a 100 bps trailing retrace, a downtrend eject (60-bar return -40 bps or worse), or a 480-bar cap. A 2% equity drawdown from peak flattens everything and pauses entries for 180 bars. Paper money only — nothing is traded for real.

Local dev-window grade (kit data, exact replay through the vendored protocol shim): net PnL **+18.59 USDC** on the $1,000 start, 57 fills, max drawdown 1.14% — the dev window is nearly flat overall, so the bot cleared the dev gate by riding the bursts (NVDAX +374 bps in hours 04-08) while sitting out the chop and the falling second half. At doubled fees it still makes +$13.11.

## Run it

```sh
python3 main.py
```

The bot speaks agent-fun/bars-replay/v1 on stdin/stdout: the harness sends hello, then one batch per minute, and the bot answers each batch with one reply carrying its buy/sell orders. Local grading with the kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot /path/to/this/repo --driver process
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=wa0stw5e&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
