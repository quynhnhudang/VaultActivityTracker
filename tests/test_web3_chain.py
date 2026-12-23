import json
import logging
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests
from pydantic import SecretStr

from vault_tracker.chain.interface import ChainError
from vault_tracker.chain.retry import RetryPolicy
from vault_tracker.chain.web3_chain import REDACTED, Web3Chain, is_retryable, redact

KEY = "SECRETKEY1234567890"


def test_redact_full_url_path_and_query() -> None:
    url = f"https://mainnet.example.io/v3/{KEY}?token=abc123"
    text = f"401 for url: {url} | path: /v3/{KEY} | query token=abc123"
    cleaned = redact(text, url)
    assert KEY not in cleaned
    assert "abc123" not in cleaned
    assert REDACTED in cleaned


def test_redact_userinfo_password() -> None:
    url = f"https://user:{KEY}@node.example.io/"
    assert KEY not in redact(f"auth failed for {KEY}", url)


def test_connection_error_does_not_leak_url_and_is_not_retried() -> None:
    # Port 9 on localhost: nothing listens, so the request fails immediately.
    # This exercises the real requests/web3 error path without internet access.
    sleeps: list[float] = []
    chain = Web3Chain(
        SecretStr(f"http://127.0.0.1:9/v3/{KEY}"), timeout_seconds=2, sleep=sleeps.append
    )
    with pytest.raises(ChainError) as excinfo:
        chain.chain_id()
    assert KEY not in str(excinfo.value)
    full_traceback = "".join(traceback.format_exception(excinfo.value))
    assert KEY not in full_traceback
    assert sleeps == []  # connection refused is not a rate limit or timeout


def _http_error(status: int) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status} error", response=response)


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (_http_error(429), True),
        (requests.exceptions.ReadTimeout(), True),
        (requests.exceptions.ConnectTimeout(), True),
        (_http_error(500), False),
        (_http_error(401), False),
        (requests.exceptions.ConnectionError(), False),
        (ValueError("query returned more than 10000 results"), False),
    ],
)
def test_is_retryable(exc: Exception, expected: bool) -> None:
    assert is_retryable(exc) is expected


# --- Local fake JSON-RPC server: real web3 + requests stack, no internet ---------


class FakeRpcServer:
    """Answers HTTP 429 for the first `rate_limited` requests, then eth_chainId = 1."""

    def __init__(self, rate_limited: int) -> None:
        self.rate_limited = rate_limited
        self.requests = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests += 1
                if outer.requests <= outer.rate_limited:
                    self.send_response(429)
                    payload = b'{"error":"rate limited"}'
                else:
                    self.send_response(200)
                    reply = {"jsonrpc": "2.0", "id": body["id"], "result": "0x1"}
                    payload = json.dumps(reply).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args: object) -> None:  # keep test output quiet
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v3/{KEY}"

    def __enter__(self) -> "FakeRpcServer":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *args: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def test_retries_http_429_then_succeeds(caplog: pytest.LogCaptureFixture) -> None:
    no_sleep: list[float] = []  # records delays instead of sleeping
    with FakeRpcServer(rate_limited=2) as rpc, caplog.at_level(logging.WARNING):
        chain = Web3Chain(SecretStr(rpc.url), sleep=no_sleep.append, jitter=lambda: 1.0)
        assert chain.chain_id() == 1
    assert rpc.requests == 3  # only the failed request was repeated
    assert no_sleep == [1.0, 2.0]
    assert len(caplog.records) == 2
    assert all(KEY not in r.getMessage() for r in caplog.records)
    assert all("eth_chainId" in r.getMessage() for r in caplog.records)


def test_persistent_429_gives_up_with_redacted_error() -> None:
    no_sleep: list[float] = []
    with FakeRpcServer(rate_limited=100) as rpc:
        chain = Web3Chain(
            SecretStr(rpc.url),
            retry_policy=RetryPolicy(max_attempts=3),
            sleep=no_sleep.append,
            jitter=lambda: 1.0,
        )
        with pytest.raises(ChainError) as excinfo:
            chain.chain_id()
    assert rpc.requests == 3
    message = str(excinfo.value)
    assert "gave up after 3 attempts" in message
    assert "429" in message
    assert KEY not in message
    assert KEY not in "".join(traceback.format_exception(excinfo.value))
