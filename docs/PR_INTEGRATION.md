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

## Browser acceptance follow-up

The actual browser run reached the wallet, trading, image upload and rewards
pages at desktop, 390-pixel and 320-pixel sizes. Its saved DOM revealed a
remaining `0.01 MWANJESA` Trade Pool entitlement after a claim. Collecting the
already-earned MGANGA increased the liquid balance used by that illustrative
pool and crossed a cent-rounding boundary after the preceding wallet bridge.
The pool now includes both liquid and accrued earned MGANGA in its balance
basis. Collecting accrued rewards therefore preserves that basis. The claim
journal and payout amounts remain the source of the receipt.

Two additional real API regressions reproduce the combined claim and separate
CeFi earn claim after the same 100-MGANGA bridge. They failed before the repair;
the full API suite now passes 18 tests. The chart-owner regression also
reproduced the browser's invalid `en-US@posix` locale at the actual Intl date
formatting boundary. The existing chart now supplies a validated, canonical
locale, keeping valid preferences and using `en-US` for unsupported tags. All
eight frontend tests and the production build pass.

The reward and locale assertions were retained. The subsequent real browser
run passed all four cases, but inspection of its 320-pixel screenshot exposed
left-clipped content that the width-only geometry assertions had missed.

### Phone geometry follow-up

The mode selector was an unshrinkable header flex item, wider than the phone's
inner header. The surrounding `overflow-hidden` owner can still scroll during
focus changes. Its children can therefore retain a 320-pixel width while their
left edges move outside the screen. The existing selector now uses bounded
phone columns, with its labels sized for those columns. Its switch is a native
keyboard-operable button. The page's existing scroll owner is focusable for
keyboard scrolling; no scroll position is forcibly reset and no content is
hidden to make an assertion pass.

The browser gate now checks each owner and the visible controls against both
screen edges, checks ancestor horizontal scroll offsets, and repeats these
checks after real End/Home key scrolling on every exercised route. Intentional
horizontal tab/timeline owners retain their own scrolling. The 4D check also
requires the native API receipt, selected control, page state, and painted
pixels from the single existing canvas before testing reduced motion.

Four geometry tests reproduce the previous gate's false acceptance of shifted
content, hidden ancestor scrolling, and right-edge overflow. The old function
fails four assertions in these fixtures; the corrected gate passes all four
tests, including fitting phone and desktop layouts. All eight frontend tests
and the production build pass. These local tests do not establish browser
layout: fresh real-browser results and screenshot inspection remain required
before accepting this phone correction.

The next real-browser run confirmed the repaired phone bounds. Desktop also
passed the actual 4D response/state/paint check. Phone cases stopped earlier,
during keyboard scrolling on the Relics route, so their still-selected 3D
state was not evidence of a 4D failure. The saved owner geometry changed
during that wait (the 320-pixel main grew from 344.5 to 367.5 pixels tall),
while the old error omitted its vertical scroll position and active key.

The scroll proof now observes content/viewport extent changes and permits at
most four real key presses under the same 30-second edge deadline. It keeps
the exact one-pixel endpoint requirement and every horizontal assertion; it
never assigns a scroll position. Phase, position, extent and attempted keys
are recorded. A delayed-layout fixture reproduces the old stalled wait, and
a separate stuck-owner fixture remains a failure with useful diagnostics.
All six geometry/lifecycle tests pass. Application, hydration, API and canvas
code are unchanged by this follow-up. A fresh browser run is required to
confirm the actual Relics path and its downstream 4D proof.

The following run completed Relics in every case and completed actual 4D
activation at 320 pixels. It then isolated a different failure: Home left the
focused native main at its unchanged bottom position after End. The 390-pixel
cases stopped on Rewards; the 320-pixel case stopped after 4D activation.
There were no page errors, no shifted horizontal bounds, and no application
Home/End interception. These observations do not establish the browser's
internal cause.

The keyboard proof now observes the browser's native `scrollend` event before
reversing a scroll that required movement. A rounded position at the endpoint
is no longer treated as animation completion. Chromium documents this
[completion boundary](https://developer.chrome.com/blog/scrollend-a-new-javascript-event)
and distinguishes it from a key that causes no movement. Passive observers
record trusted keydown/keyup delivery, the focused owner, late cancellation,
scroll events and completion; they never prevent an event or set a position,
and are removed after every attempt. The original endpoint, extent-retry and
30-second requirements remain. Actual 4D receipt/state/paint and every geometry
assertion remain in the browser path.

Four new protocol regressions fail against the prior helpers and pass after
the change: an unfinished scroll cannot authorize reversal, a missing native
completion still fails, intercepted keys cannot pass a no-range case, and
fractional movement near either endpoint still requires native completion.
The one-pixel final tolerance is kept separate from the no-movement decision.
All ten geometry/lifecycle tests and all 21 root tests pass locally. A Node
EventTarget probe also executes the actual extracted observer and predicate,
including cancellation and cleanup. These are fixture results, not Chromium
proof; the real four-case browser gate must still verify this correction.
