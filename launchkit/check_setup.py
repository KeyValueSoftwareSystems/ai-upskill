"""Check that a trainee's environment is ready before the session starts.

    uv run python -m launchkit.check_setup             # full check
    uv run python -m launchkit.check_setup --no-image  # skip the paid picture call (LAUNCHKIT_IMAGE_PROVIDER=litellm)
    uv run python -m launchkit.check_setup --netra     # Session 6: the Netra key, endpoint and MCP server instead of Docker

Pictures are checked on the one provider LAUNCHKIT_IMAGE_PROVIDER picks: gpu (the default), litellm or placeholder.
Prints one line per check, a one-line fix under anything that fails, and exits
0 when everything passed (or was skipped on request), 1 otherwise.
"""
from __future__ import annotations

import argparse
import base64
import importlib
import io
import os
import re
import sys
import tempfile
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # the repo folder
DATA = ROOT / "data"                           # where LaunchKit writes pictures, sessions and indexes

WIDTH = 38          # label + dots, so every status lines up in one column
CHAT_TIMEOUT = 20   # seconds; a bad network should not hang the room
IMAGE_TIMEOUT = 90  # image generation is slower than chat
GPU_TIMEOUT = 30    # our GPU answers in a few seconds


class Check:
    """Collects results so the summary and exit code can be decided at the end."""

    def __init__(self) -> None:
        self.failed = False

    def start(self, label: str) -> None:
        # Print the label before the work, so a slow API call doesn't look like a hang.
        print(f"{label} ".ljust(WIDTH, ".") + " ", end="", flush=True)

    def ok(self, detail: str = "") -> None:
        print("ok" + (f" ({detail})" if detail else ""), flush=True)

    def skip(self, reason: str) -> None:
        print(f"skipped ({reason})", flush=True)

    def fail(self, fix: str) -> None:
        self.failed = True
        print("FAIL", flush=True)
        print(f"    {fix}", flush=True)


def _scrub(text: str) -> str:
    """Never echo the key, even inside an error message."""
    key = os.getenv("LITELLM_API_KEY", "").strip()
    if key:
        text = text.replace(key, "<your key>")
    return " ".join(text.split())[:160]


def _said(err: Exception) -> str:
    """The provider's own words: the message inside the error body when there is one."""
    body = getattr(err, "body", None)
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        body = body["error"]
    text = body.get("message") if isinstance(body, dict) and body.get("message") else getattr(err, "message", err)
    return _scrub(str(text))


def _api_fix(err: Exception, model: str, env_var: str) -> str:
    """Turn an API error into one line telling the trainee what to do."""
    import openai

    if isinstance(err, openai.AuthenticationError):
        return "The LiteLLM proxy rejected the key. Check LITELLM_API_KEY in .env (no quotes or spaces) or ask the trainer for a new one"
    if isinstance(err, (openai.PermissionDeniedError, openai.NotFoundError)):
        return f"Your key has no access to model '{model}'. Ask the trainer, or set {env_var} in .env to a model your key can use"
    if isinstance(err, openai.RateLimitError):
        if getattr(err, "code", None) == "insufficient_quota":
            return "The key's account has no credit left (insufficient_quota). Ask the trainer to top it up or for another key"
        return "Rate limited by the LiteLLM proxy. Wait a minute and run this again"
    if isinstance(err, openai.APITimeoutError):
        return "The LiteLLM proxy did not answer in time. Check your network (VPN, proxy, wifi) and run this again"
    if isinstance(err, openai.APIConnectionError):
        return "Could not reach the LiteLLM proxy. Check LITELLM_BASE_URL in .env and your network (VPN, wifi)"
    if isinstance(err, openai.APIStatusError) and "budget" in _said(err).lower():
        return f"The key's budget is spent (the proxy says: {_said(err)}). Ask the trainer to raise it or for another key"
    if isinstance(err, openai.BadRequestError):
        return f"The LiteLLM proxy refused the request for '{model}': {_said(err)} Check {env_var} in .env"
    if isinstance(err, openai.APIStatusError):
        return f"The LiteLLM proxy returned an error (HTTP {err.status_code}: {_said(err)}). Run this again; if it repeats, show the trainer"
    return f"Unexpected error ({type(err).__name__}): {_scrub(str(err))}"


def _image_options(model: str) -> dict:
    """Cheapest settings each image model family accepts, always returning base64."""
    if model == "dall-e-2":
        return {"response_format": "b64_json"}
    if model.startswith("dall-e"):
        return {"quality": "standard", "response_format": "b64_json"}
    return {"quality": "low"}  # gpt-image-* models always return base64


def check_python(c: Check) -> None:
    c.start("Python 3.12+")
    version = ".".join(str(n) for n in sys.version_info[:3])
    if sys.version_info >= (3, 12):
        c.ok(version)
    else:
        c.fail(f"You are on Python {version}. Install Python 3.12+ and run through uv: uv run python -m launchkit.check_setup")


def required_packages() -> list[str]:
    """The packages this branch's pyproject.toml asks for on this machine, so the check always matches the branch."""
    names = []
    for dep in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]:
        spec, _, marker = dep.partition(";")
        if marker.strip():
            try:
                from packaging.markers import Marker
            except ImportError:
                continue
            if not Marker(marker).evaluate():
                continue
        names.append(re.match(r"[A-Za-z0-9_.-]+", spec.strip()).group(0))
    return list(dict.fromkeys(names))


def check_dependencies(c: Check) -> bool:
    c.start("Dependencies")
    missing = []
    for name in ("openai", "PIL", "dotenv"):
        try:
            importlib.import_module(name)
        except Exception:
            missing.append(name)
    for name in required_packages():
        try:
            version(name)
        except PackageNotFoundError:
            missing.append(name)
    if missing:
        c.fail(f"Missing: {', '.join(missing)}. Run `uv sync` in the repo root, then use `uv run`")
        return False
    c.ok()
    return True


def check_env_file(c: Check) -> None:
    c.start(".env found")
    if (ROOT / ".env").is_file():
        c.ok()
    else:
        c.fail(f"No .env in {ROOT}. Run `cp .env.example .env` there and add LITELLM_API_KEY and LITELLM_BASE_URL")


def check_key(c: Check, deps_ok: bool) -> bool:
    c.start("LiteLLM key and URL set")
    if deps_ok:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    missing = [v for v in ("LITELLM_API_KEY", "LITELLM_BASE_URL") if not os.getenv(v, "").strip()]
    if not missing:
        c.ok()
        return True
    c.fail(f"Add {' and '.join(missing)} to .env in the repo root (copy .env.example first)")
    return False


def check_chat(c: Check, blocked: str | None) -> None:
    model = os.getenv("LAUNCHKIT_MODEL", "gpt-4.1-mini")
    c.start(f"Chat model ({model})")
    if blocked:
        c.skip(blocked)
        return
    try:
        from .adapters.llm import client

        reply = client().with_options(timeout=CHAT_TIMEOUT, max_retries=0).chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": 'Reply with exactly one word: "Ready."'}],
        )
        text = " ".join((reply.choices[0].message.content or "").split())
    except Exception as err:
        c.fail(_api_fix(err, model, "LAUNCHKIT_MODEL"))
        return
    if text:
        c.ok(f'"{text[:40]}"')
    else:
        c.fail(f"'{model}' answered with an empty reply. Set LAUNCHKIT_MODEL in .env to a chat model such as gpt-4.1-mini")


def check_gpu(c: Check, blocked: str | None) -> None:
    """Pictures from our GPU, when LAUNCHKIT_IMAGE_PROVIDER=gpu (the default)."""
    model = os.getenv("IMAGESVC_MODEL", "flux-2-klein-9b")
    c.start(f"Pictures: our GPU ({model})")
    if blocked:
        c.skip(blocked)
        return
    url, key = os.getenv("IMAGESVC_URL", "").strip(), os.getenv("IMAGESVC_KEY", "").strip()
    if not url:
        c.fail("Add IMAGESVC_URL and IMAGESVC_KEY to .env (copy the lines from .env.example; ask the trainer for the key)")
        return
    try:
        import openai
        from PIL import Image

        client = openai.OpenAI(base_url=url, api_key=key or "none", timeout=GPU_TIMEOUT, max_retries=0)
        reply = client.images.generate(model=model, prompt="A plain blue circle on a white background",
                                       size="1024x1024", n=1, response_format="b64_json")
        img = Image.open(io.BytesIO(base64.b64decode(reply.data[0].b64_json)))
    except openai.AuthenticationError:
        c.fail("The GPU refused the key. Check IMAGESVC_KEY in .env (ask the trainer for it)")
        return
    except (openai.APIConnectionError, openai.APITimeoutError):
        c.fail("Could not reach our GPU. Turn the VPN on, and check IMAGESVC_URL in .env. "
               "If the GPU is down for everyone, the trainer will say to set LAUNCHKIT_IMAGE_PROVIDER=litellm")
        return
    except Exception as err:
        c.fail(f"The GPU did not make a picture ({type(err).__name__}: {_said(err)}). Show the trainer")
        return
    c.ok(f"{img.width}x{img.height}")


def check_image(c: Check, blocked: str | None) -> None:
    """Pictures from the image model through LiteLLM, when LAUNCHKIT_IMAGE_PROVIDER=litellm."""
    model = os.getenv("LAUNCHKIT_IMAGE_MODEL", "gpt-image-2")
    c.start(f"Pictures: LiteLLM ({model})")
    if blocked:
        c.skip(blocked)
        return
    try:
        from .adapters.llm import client

        reply = client().with_options(timeout=IMAGE_TIMEOUT, max_retries=0).images.generate(
            model=model, prompt="A plain blue circle on a white background", size="1024x1024",
            **_image_options(model),
        )
    except Exception as err:
        c.fail(_api_fix(err, model, "LAUNCHKIT_IMAGE_MODEL"))
        return
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(base64.b64decode(reply.data[0].b64_json)))
        c.ok(f"{img.width}x{img.height}")
    except Exception:
        c.fail(f"'{model}' answered but the image could not be decoded. Set LAUNCHKIT_IMAGE_MODEL in .env to an image model such as gpt-image-2")


def check_data_dir(c: Check) -> None:
    c.start("Can write to data/")
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=DATA, prefix=".setup_check_")
        os.close(fd)
        os.remove(name)
        c.ok()
    except OSError as err:
        c.fail(f"Cannot write to {DATA} ({err.strerror}). Check the folder's permissions or clone the repo somewhere you own")


def check_docker(c: Check) -> None:
    """Session 5 runs the agent's code in an OpenSandbox sandbox, and OpenSandbox starts each one with Docker."""
    from .sandbox.engine import EGRESS_IMAGE, EXECD_IMAGE, HOST, IMAGE, docker_problem, image_ready, server_reachable

    c.start("Docker (Session 5's sandbox)")
    problem = docker_problem()
    if problem:
        c.fail(f"{problem}. Without Docker the code runs only as a local process, and the hands-on becomes a discussion")
        return
    missing = [image for image in (IMAGE, EXECD_IMAGE, EGRESS_IMAGE) if not image_ready(image)]
    if missing:
        c.ok(f"running; `uv run launchkit setup` builds or fetches {', '.join(missing)}")
    else:
        c.ok("running, the sandbox images ready")
    c.start("Sandbox server (Session 5)")
    if server_reachable():
        c.ok(f"running at {HOST}")
    else:
        c.skip("not running. Start it in a second terminal with `uv run launchkit sandbox` when the session needs it")


def netra_mcp_url(endpoint: str) -> str:
    """The MCP server on the same host as the telemetry endpoint: api.getnetra.ai, api.eu.getnetra.ai, or another."""
    from urllib.parse import urlsplit

    return f"https://{urlsplit(endpoint).netloc}/mcp"


def check_netra(c: Check) -> None:
    """Session 6 sends every turn to the group's Netra project, and members see their traces through Netra's MCP server."""
    import json
    import shutil
    import subprocess

    import httpx

    key, endpoint = os.environ.get("NETRA_API_KEY", ""), os.environ.get("NETRA_OTLP_ENDPOINT", "")
    c.start("Netra key and endpoint (Session 6)")
    if not key or not endpoint:
        c.fail("Add NETRA_API_KEY and NETRA_OTLP_ENDPOINT to .env: your topic lead shares your group's key and the endpoint")
        return
    c.ok(endpoint)

    c.start("A span reaches Netra")
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SpanExportResult

    provider = TracerProvider()
    with provider.get_tracer("launchkit.check_setup").start_as_current_span("setup check") as span:
        span.set_attribute("netra.user_id", os.environ.get("LAUNCHKIT_PARTICIPANT", "") or "setup-check")
    exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + ("" if endpoint.endswith("/v1/traces") else "/v1/traces"), headers={"x-api-key": key}, timeout=CHAT_TIMEOUT)
    if exporter.export([span]) == SpanExportResult.SUCCESS:
        c.ok("look for the trace named 'setup check' in the session project")
    else:
        c.fail("Netra refused the span: check NETRA_API_KEY, and that the endpoint's region (US or EU) matches the project")
    exporter.shutdown()

    url = netra_mcp_url(endpoint)
    c.start("Netra MCP server answers")
    try:
        reply = httpx.post(url, timeout=CHAT_TIMEOUT, headers={"x-api-key": key, "Accept": "application/json, text/event-stream"},
                           json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "launchkit-check", "version": "1"}}})
        reply.raise_for_status()
        c.ok(url)
    except httpx.HTTPError as err:
        c.fail(f"{url} did not answer ({_said(err)}): check the key and the region")
        return

    c.start("Netra MCP in Claude Code or Cursor")
    found = []
    # Matched by the server's address, not its name: any name works.
    if shutil.which("claude") and url in subprocess.run(["claude", "mcp", "list"], capture_output=True, text=True, timeout=60).stdout:
        found.append("Claude Code")
    for path in (Path.home() / ".cursor" / "mcp.json", ROOT / ".cursor" / "mcp.json"):
        try:
            if any(server.get("url") == url for server in json.loads(path.read_text()).get("mcpServers", {}).values()):
                found.append("Cursor")
                break
        except (OSError, ValueError, AttributeError):
            pass
    if found:
        c.ok(" and ".join(found))
    else:
        c.fail(f"Not added yet, and it is how you see your traces. Claude Code: claude mcp add netra --transport http {url} --header \"x-api-key: <your key>\". Cursor: the mcp.json entry in the README")


def check_oncall(c: Check) -> None:
    """Session 8: the Temporal CLI (the dev server) and Temporal's test server, which the checks download on first use."""
    import asyncio
    import shutil

    c.start("Temporal CLI (Session 8)")
    if shutil.which("temporal"):
        c.ok()
    else:
        c.fail("Install it. macOS: brew install temporal. Linux: curl -sSf https://temporal.download/cli.sh | sh, then add ~/.temporalio/bin to your PATH (https://docs.temporal.io/cli)")
    c.start("Temporal test server for the checks")
    try:
        from temporalio.testing import WorkflowEnvironment

        async def start_and_stop():
            await (await WorkflowEnvironment.start_time_skipping()).shutdown()

        asyncio.run(start_and_stop())
        c.ok("downloaded and started")
    except Exception as err:
        c.fail(f"It downloads on first use and needs the network ({_said(err)})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that your LaunchKit setup is ready.")
    parser.add_argument("--no-image", action="store_true", help="skip the paid picture call (LAUNCHKIT_IMAGE_PROVIDER=litellm only)")
    parser.add_argument("--netra", action="store_true", help="Session 6 only: check the Netra key, endpoint and MCP server")
    parser.add_argument("--oncall", action="store_true", help="Session 8 only: the Temporal CLI and test server")
    args = parser.parse_args(argv)

    c = Check()
    check_python(c)
    deps_ok = check_dependencies(c)
    check_env_file(c)
    key_ok = check_key(c, deps_ok)

    api_blocked = None if deps_ok and key_ok else ("no key" if deps_ok else "dependencies missing")
    check_chat(c, api_blocked)

    from .adapters.gpu_images import image_provider

    try:
        provider = image_provider()
    except ValueError as err:
        c.start("Pictures")
        c.fail(str(err))
        provider = None
    if provider == "placeholder":
        c.start("Pictures: placeholder")
        c.skip("code draws a stand-in picture; set LAUNCHKIT_IMAGE_PROVIDER=gpu for real ones")
    elif provider == "gpu":
        check_gpu(c, None if deps_ok else "dependencies missing")
    elif provider == "litellm":
        check_image(c, api_blocked or ("--no-image" if args.no_image else None))

    check_data_dir(c)
    if args.netra:
        check_netra(c)
    else:
        check_docker(c)
    if args.oncall:
        check_oncall(c)

    print()
    if c.failed:
        print("Setup incomplete: fix the items marked FAIL and run this again.")
        return 1
    if args.netra:  # Session 6 needs no sandbox images
        print("Setup complete. Next: `uv run launchkit ui` and open the chat page as Maya at Harbor.")
    else:
        print("Setup complete. Next: run `uv run launchkit setup`, then `uv run launchkit ui` and open the chat page as Maya at Harbor.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
