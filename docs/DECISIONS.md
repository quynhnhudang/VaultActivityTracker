# Decisions

Each entry: the decision, why, and what it costs.

## Stage 1

### RPC provider: Infura free tier
- **Decision:** Use Infura's free tier for Ethereum mainnet. Default `LOG_BATCH_SIZE=5000` blocks.
- **Log limits (UNCONFIRMED; source: a Chainstack comparison page, not Infura's own documentation; not yet checked against Infura's docs or measured here):** no block-range cap on `eth_getLogs`, but at most **10,000 results** and **10 seconds** per query.
- **Rate limits (source: Infura's documentation, as read by the project owner; not independently verified by the assistant):** free tier allows **500 credits/second** and **3,000,000 credits/day**. Credit costs per method: `eth_chainId` 5, `eth_call` 80, `eth_getBlockByNumber` 80, `eth_getLogs` 255.
- **What this means for us:** one `find-deposit` run starts with `eth_chainId` + `eth_getBlockByNumber(finalized)` + 8 `eth_call`s = 5 + 80 + 640 = **725 credits**, sent back to back. If they land within one second, that exceeds 500 credits/second before the first `eth_getLogs` (255). This is the likely cause of the HTTP 429s we saw on 2026-12-23 (daily usage was far below quota), but it is not proven.
- **Reason:** Free, supports the `finalized` block tag and `eth_getLogs`, no archive node needed for reads at recent blocks.
- **Trade-off:** The results limit is on results, not blocks, so a fixed block batch can still fail in a busy range (many `Transfer` logs). Stage 3 handles this by halving the range on "too large" errors rather than assuming 5,000 blocks is always safe. The per-second credit limit means bursts get rate-limited; see the retry entry below.

### Tooling: uv with a committed lockfile; Python pinned to 3.12
- **Decision:** Manage the environment with uv; commit `uv.lock`; `requires-python = ">=3.12,<3.13"`, `.python-version` = 3.12.
- **Reason:** CI installs exactly the versions tested locally. The machine's default `python3` is 3.15, so pinning avoids accidentally running on it.
- **Trade-off:** One extra tool to install (`brew install uv`).

### `ChainReader` is a `typing.Protocol`
- **Decision:** All chain access goes through a 5-method Protocol (`chain_id`, `finalized_block_number`, `get_block_timestamp`, `get_logs`, `call_function`). `Web3Chain` implements it for real; `tests/fakes.py:FakeChain` implements it in memory.
- **Reason:** Structural typing: the fake needs no base class or mocking library, and mypy still checks it matches.
- **Trade-off:** `call_function` is generic (function name -> `Any`) rather than one typed method per read. That keeps the interface small but moves type conversion into `vault.py` (`str(...)`, `int(...)`).

### Own `RawLog` type instead of web3's log dict
- **Decision:** `get_logs` returns frozen `RawLog` dataclasses (bytes topics/data, int block/log index).
- **Reason:** Code above the chain layer, and the fake, don't depend on web3's `AttributeDict`/`HexBytes` shapes.
- **Trade-off:** A small conversion step in `Web3Chain.get_logs`, and back again in `decode_deposit`.

### Keeping the RPC URL out of output
- **Decision:** Four layers: `SecretStr` for the setting; `hide_input_in_errors=True` on settings validation; every `Web3Chain` call wraps exceptions in `ChainError` with the URL, its path, query and userinfo replaced by `[RPC_URL]`, raised `from None`; `web3` and `urllib3` loggers capped at WARNING.
- **Reason:** `requests` errors include the URL (or its path, where Infura puts the key); pydantic errors echo inputs by default; web3 logs the endpoint at DEBUG. `from None` matters because a chained traceback would print the original, unredacted message.
- **Trade-off:** Error messages lose the hostname-plus-path context, which makes some debugging slightly harder. The redaction is string-based, so a URL-encoded variant of the key would not be caught.
- **Test:** `tests/test_web3_chain.py` triggers a real connection error against `127.0.0.1:9` and checks the key is absent from the message and the full traceback.

### web3.py's built-in HTTP retries are turned off
- **Decision:** `exception_retry_configuration=None` on `HTTPProvider`.
- **Reason:** Retry policy lives in one place in our code (`chain/retry.py`), where it is tested without sleeping. Two retry layers stacked would multiply delays and hide errors.
- **Trade-off:** We own the retry logic and its bugs. web3's own retry list (connection errors and others) is not used; we retry a narrower set on purpose.

### Decoding with web3's event ABI decoder; independence from a real fixture
- **Decision:** `decode_deposit` uses `contract.events.Deposit().process_log(...)` on a provider-less contract object. Topics are computed from the ABI with `event_abi_to_log_topic`.
- **Reason:** Less hand-written byte slicing to get wrong.
- **Trade-off:** A synthetic log built with `eth_abi` is not an independent test (web3 uses `eth_abi` internally). It is kept only for the max-uint256 case; the independent test uses a real mainnet log fixture whose expected values are read by hand from Etherscan.

### All metadata reads pinned to one finalized block
- **Decision:** `inspect` and `find-deposit` read the finalized block number once and pass it to every `eth_call`.
- **Reason:** Practises correctness rule 6 (consistent snapshot) and rule 3 (finalized only) from the start.
- **Trade-off:** One extra RPC call per command.

### Finding a deposit: backward scan with a request cap
- **Decision:** Scan back from the finalized block in `LOG_BATCH_SIZE` windows, stop at the first window with a Deposit, stop after `--max-requests` (default 20) windows. Print the request estimate first.
- **Reason:** The vault's deployment block isn't needed, and a misconfigured batch size can't silently become thousands of requests.
- **Trade-off:** No range halving yet (stage 3). If the provider rejects a window as too large, the command fails with a redacted error instead of adapting. Rate limits and timeouts are retried (see below).

### Retry with backoff moved forward from stage 3 (minimal version only)
- **Decision:** Added in stage 1, after `find-deposit` failed twice with HTTP 429 on Infura's free tier. Each failed RPC request (not the whole command) is retried when the error is **HTTP 429** or a **`requests` timeout**. Delay before retry *n* = `min(max_delay, 1 s × 2^(n-1) × jitter)`, jitter uniform in [0.75, 1.25]: about 1, 2, 4, 8 s. Configurable: `RPC_MAX_ATTEMPTS` (default 5 total tries) and `RPC_BACKOFF_MAX_SECONDS` (default 30). When attempts run out: `ChainError("<method>: gave up after N attempts: <redacted error>")`, and the command stops. Each retry is logged at WARNING with method, attempt number, delay and redacted error.
- **Reason:** Without it, stage 1 could not complete against the free tier. The project owner approved moving only this piece forward; range splitting and everything else stay in stage 3.
- **What is deliberately not retried:** connection refused, other HTTP errors (401, 500…), and JSON-RPC errors such as "more than 10,000 results". Retrying the same too-large range cannot succeed; that needs range splitting (stage 3).
- **Why ±25% jitter, not "full" jitter (0 to delay):** full jitter can pick a delay near 0, which would just hit the same per-second window again. ±25% still spreads out concurrent retries while keeping the first wait at roughly 1 second.
- **Trade-off:** Retries make a run slower and less predictable, and with 5 attempts a single request can wait about 15 s in total (up to ~19 s with jitter) before failing. No client-side rate limiting (pacing requests to stay under 500 credits/second): we react to 429s instead of preventing them. That is simpler, but wastes some requests.
- **Tests (offline, no real sleeping):** `sleep` and `jitter` are injected. `tests/test_retry.py` checks delays, the cap, giving up after exactly `max_attempts`, no retry on other errors, and redacted logs. `tests/test_web3_chain.py` runs a local HTTP server on 127.0.0.1 that returns real 429 responses through the real web3 → requests stack.

### `requests` declared as a direct dependency
- **Decision:** Added `requests>=2,<3` to `pyproject.toml`.
- **Reason:** `web3_chain.py` now imports `requests` exception types to classify errors. It was already installed as a web3 dependency, so nothing new is downloaded, but code that imports a package should declare it.
- **Trade-off:** None in practice; the version range must stay compatible with web3's.

### Amount formatting with integer maths
- **Decision:** `format_units` uses `divmod` by `10**decimals`; output is exact, trailing fractional zeros trimmed.
- **Reason:** No float or `Decimal` context precision to reason about; works for the full uint256 range.
- **Trade-off:** Output width varies ("1.5" vs "1.000001"); fine for display, and the raw integer is always shown alongside.

### CLI with `argparse`; live tests deselected by default
- **Decision:** Standard-library `argparse`. Tests marked `live` are excluded via `addopts = -m 'not live'`; run them with `uv run pytest -m live`.
- **Reason:** No extra dependency; CI never needs network or secrets.
- **Trade-off:** argparse is more verbose than Typer/Click.
