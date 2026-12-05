# Existing PR composition and verification

The five existing branches are joined in one history. PR #3 is an ancestor of #4, and #4 is an ancestor of #5. The paper harness and game assets from #2 remain beside the existing TessChain application; no renderer or application was replaced.

| PR | Reviewed head | Disposition in this candidate |
| --- | --- | --- |
| #1 | `c7a3bc39f0eea4505e92403369b48be203b23cd2` | Original project vision preserved byte-for-byte in `original-workflow-vision.txt`; invalid workflow replaced with executable verification. |
| #2 | `afc301cce20896b9cac60e86ce99b89772059f95` | Paper harness, dashboard, games, and deployment notes retained; fee accounting, quote boundaries, controls, and finality repaired. |
| #3 | `3d1e83795bfdcc87cef9be855bd81dc309434ea6` | Existing platform foundation retained through its descendants. |
| #4 | `01c24fffd68d1032caeeeb92d9e42040a7cdf9c5` | Casino and wallet additions retained through #5. |
| #5 | `2e2c8694054bca852cfc96153e1d28d3bf7cd80f` | Platform wiring retained with the corrections and checks below. |

## Runtime scope

The web application is a local simulation with a seeded demo identity. Displayed balances, market data, orders, multisig/privacy configuration, rewards, and Omniverse effects are local demonstration state. The API health response and application header identify this mode. The Kalshi harness uses public market reads and simulated fills; `KalshiClient.place_order` remains disabled. No exchange order, wallet signing request, payment, or external blockchain deployment is performed by these tests.

The existing Hardhat contracts are separate from the web simulation. The offline check compiles all contracts, deploys them only on Hardhat's in-process chain, verifies the staking mint-authority link, claims a reward, and unstakes. The deployment owner alone may set the nonzero staking authority once. The compiler is pinned in the lockfile, and the explicit Cancun target matches the installed OpenZeppelin code. This check does not establish every contract's economic or security property.

## Corrected data paths

- Slash-containing trading pairs reach both HTTP and WebSocket owners. Each simulated pair uses its own price scale; unsupported pairs are rejected.
- Finite positive amounts are validated before mutation. Market buys and sells exchange the existing custody inventory and MGANGA balance. Limit orders keep an explicit reservation receipt. Cancellation and Chrono rewind return that receipt once. An old open order without a receipt returns a review-needed response instead of guessing a refund.
- Wallet and Omni batches commit all their actions together. A failed wallet batch keeps the queue and balances intact. Simultaneous mutations acquire a transaction lock before reading the ledger: SQLite uses `BEGIN IMMEDIATE`, and the existing PostgreSQL path uses a transaction-level advisory lock. The PostgreSQL CI service runs the same API fixtures on an isolated database.
- Reward claims record the previously claimed illustrative pools. The interface reports the actual MWANJESA and MGANGA amounts, and no longer displays an undefined TRD receipt. The historical `claimed_trd` response alias is retained for compatibility.
- Uploaded PNG/JPEG/GIF/WebP bytes are stored locally under their SHA-256 identity and served back with an explicit image MIME type. Uploads are limited to 5 MiB. The API and UI say local storage; no IPFS pin or encryption is claimed. The legacy vault endpoint truthfully returns a nonpersistent hash-only receipt.
- Phone navigation exposes the existing secondary pages through More. Wallet, trading, relic, and reward layouts wrap their controls. Disposed trading owners cannot reconnect old sockets or repaint a removed chart. The existing tesseract canvas pauses while hidden and freezes for reduced motion.

## Paper finality

Paper entry fees are included in realized P&L, NO buys cross the complementary ask, current dollar-denominated quotes are accepted, and switching tickers resets the velocity baseline. Dashboard changes validate their complete payload before changing either the single-agent or swarm configuration.

Held positions settle only after a matching ticker reports a final binary result. The provider's [Market schema](https://docs.kalshi.com/openapi.yaml), retrieved on 2026-12-05, uses `finalized` as its terminal REST status; the separate [lifecycle event](https://docs.kalshi.com/websockets/market-and-event-lifecycle) is named `settled`. Closed, determined, provisional, scalar, mismatched, or unavailable results leave positions pending. A quote or elapsed closing time does not establish settlement.

## Reproduce the checks

```sh
python -m pip install -r requirements.txt -r backend/requirements.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python -m unittest discover -s backend/tests -p 'test_*.py' -v
npm ci --prefix apps/web --ignore-scripts
npm --prefix apps/web test
npm --prefix apps/web run build
npm ci --prefix contracts --ignore-scripts
npm --prefix contracts test
```

The backend fixtures create and reset their own temporary SQLite database. Only the explicit `TESSCHAIN_TEST_DATABASE_URL` option selects a disposable alternate test database; the ordinary `DATABASE_URL` is never used for destructive fixture resets.

The `Production browser path` workflow builds the real Next application, launches a separate temporary API ledger for each viewport, and exercises navigation, a wallet batch, order placement/cancellation, exact uploaded image retrieval, reward receipts, socket cleanup, and reduced motion. Screenshots, HTML on failure, server logs, and JSON receipts are uploaded while the browser is still available. Ubuntu 24.04 is pinned for the browser install. Actual browser and PostgreSQL results are CI gates; a successful build alone is not their proof.
