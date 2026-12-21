# btc-watch

I use this command line tool to look up public Bitcoin addresses and watch
for transactions during investigations. It saves me checking a block
explorer every hour.

It uses the public REST API of [mempool.space](https://mempool.space/docs/api/rest)
(or any other Esplora instance, such as blockstream.info). Standard library
only.

The results are public blockchain data; they do not identify the owner of
an address.

## Install

```
pip install .
```

Needs Python 3.9 or newer. If you're on the python.org build on macOS and get
certificate errors, install `certifi` (`pip install certifi`) and it will be
picked up automatically. TLS verification is never turned off.

## Usage

Validate addresses offline (base58check and bech32/bech32m):

```
$ btc-watch check bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb
OK     mainnet  p2wpkh     bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4
BAD    1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb  (bad base58 checksum)
```

Confirmed balance, received, sent and transaction count, with pending
activity shown separately. The figures below are illustrative and change
over time:

```
$ btc-watch info 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
  balance      57.89021677 BTC
  received     57.89021677 BTC
  sent         0.00000000 BTC
  txs          68001
  mempool      nothing pending
```

### Watching addresses

When I find a donation address on a channel I follow, I add it to a
watchlist with a label and leave it running. The output below is
illustrative: the transaction IDs, amounts, block height and times are
made up. The address is a BIP-173 test vector.

```
$ cat case-0412.txt
# address posted on the channel, screenshot taken 2026-12-03
bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4   # channel-donations

$ btc-watch watch -w case-0412.txt --state case-0412.json
2026-12-20 18:25:18Z  watching 1 address(es) every 10 min via https://mempool.space/api
2026-12-20 18:25:19Z  channel-donations  baseline: 25 txs recorded, alerting on new ones from now on
2026-12-20 19:05:41Z  channel-donations  IN        +0.00150000 BTC  4c0f0e8b2d1e6c7a9f35b0d1a2e4c6b8d9f0a1b2c3d4e5f60718293a4b5c6d7e  unconfirmed
2026-12-20 19:25:44Z  channel-donations  CONFIRMED +0.00150000 BTC  4c0f0e8b2d1e6c7a9f35b0d1a2e4c6b8d9f0a1b2c3d4e5f60718293a4b5c6d7e  block 927318
```

The first pass only records what's already there. After that it prints a
line for every new transaction (in or out, with the net amount for that
address) and another one when it gets confirmed.

`watch` options:

| option | what it does |
|---|---|
| `-w FILE` | watchlist: one address per line, optional label after `#` |
| `-i N` | minutes between polls. Default 10, minimum 2 |
| `--state FILE` | where seen txs are stored. Default `./btc-watch-state.json` |
| `--exec CMD` | command to run for each alert |
| `--webhook URL` | POST each alert as JSON |
| `--once` | one pass and exit (handy from cron) |

The `--exec` command runs without a shell and gets the event in environment
variables: `BTCW_KIND`, `BTCW_ADDRESS`, `BTCW_LABEL`, `BTCW_TXID`,
`BTCW_DIRECTION`, `BTCW_AMOUNT_BTC`, `BTCW_AMOUNT_SATS`, `BTCW_CONFIRMED`,
`BTCW_BLOCK_HEIGHT`, `BTCW_DETECTED_AT`. For example, I can pass a
notification script:

```
btc-watch watch -w case-0412.txt --exec "sh ./notify.sh"
```

The webhook gets the same dict as JSON, so it works with n8n or a small
bridge to Slack/Mattermost.

### Another Esplora instance

```
btc-watch --api https://blockstream.info/api info 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
```

I can point `--api` at my own Esplora or mempool instance to keep address
queries off public services.

## Limitations

- The API only returns the first page of transactions. If an address gets
  more txs between two polls than fit on that page, alerts are lost. The tool
  notices when none of the txs on the page were known before and warns on
  stderr, but it doesn't page backwards.
- Amounts are the net for that address (outputs to it minus inputs from it).
  For txs with many inputs/outputs of the same address the number is right
  but doesn't tell the whole story; use an explorer for that.
- Querying an address on a public API tells the API operator you care about
  that address (and from which IP). Keep that in mind for sensitive cases:
  use your own instance or Tor.
- No automatic retries within a poll: if the API fails, it warns and tries
  again on the next round. On a 429 it waits an extra 30 seconds.
- No xpub or descriptor support, single addresses only.
- Testnet/regtest addresses are validated, but you need to pass the matching
  `--api`.

## Tests

```
python3 -m unittest discover -s tests
```

The tests use local fixtures and mocked HTTP responses; they do not call
the network. `watch --once` exits with 1 if any address lookup fails.

## License

MIT. See [LICENSE](LICENSE).
