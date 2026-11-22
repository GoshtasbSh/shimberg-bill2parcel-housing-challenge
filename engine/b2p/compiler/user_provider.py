"""This module builds the model ask for b2p compile when the user picks a provider.

It covers anthropic, openai-compatible and local (Amendment A1-2): the key comes only
from the B2P_USER_LLM_KEY variable or a hidden prompt, never from .env or any file,
and it is never printed or logged. Session V05d.
"""

import argparse
import getpass
import os
from collections import Counter
from pathlib import Path

from pydantic import SecretStr

from b2p.compiler.provider import (
    KEY_TOO_SHORT,
    MIN_KEY_CHARS,
    Ask,
    ProviderConfig,
    ProviderError,
    Target,
    chat_provider,
    check_base_url,
    default_sampling,
    llm_hosts,
    recording_provider,
)

KEY_ENV = "B2P_USER_LLM_KEY"
# Exit code of provider none: no model chosen, so the person writes the rules by hand.
NO_MODEL_EXIT = 3
USER_PROVIDERS = ("anthropic", "openai-compatible", "local")
ANTHROPIC_URL = "https://api.anthropic.com/v1"
OPENAI_URL = "https://api.openai.com/v1"
NONE_MESSAGE = (
    "no model chosen (--provider none): write the rules by hand, see "
    "docs/hand-written-rules.md"
)


def flag_problem(args: argparse.Namespace) -> str | None:
    """Return a message when a flag does not fit the chosen provider, else None."""
    provider = args.provider
    user = provider in USER_PROVIDERS
    if args.record is not None and provider in ("fake", "none"):
        return f"--record needs a model provider, not --provider {provider}"
    if args.recordings is not None and provider != "fake":
        return "--recordings needs --provider fake"
    if args.model is not None and not user:
        return f"--model is not used with --provider {provider}"
    if args.base_url is not None and provider not in ("openai-compatible", "local"):
        return f"--base-url is not used with --provider {provider}"
    if args.key_prompt and not user:
        return f"--key-prompt is not used with --provider {provider}"
    if user and not args.model:
        return f"--model is needed with --provider {provider}"
    if provider == "local" and not args.base_url:
        return "--base-url (a loopback address) is needed with --provider local"
    return None


def read_key(prompt: bool) -> str:
    """The user's key from B2P_USER_LLM_KEY, or from a hidden prompt with prompt=True;
    nothing else is read. Returns "" when none was given; a key shorter than
    MIN_KEY_CHARS is refused without being echoed (V05d gate note)."""
    if prompt:
        key = getpass.getpass(f"{KEY_ENV} (input hidden): ")
    else:
        key = os.environ.get(KEY_ENV, "")
    if 0 < len(key) < MIN_KEY_CHARS:
        raise ProviderError(f"{KEY_ENV} is too short: {KEY_TOO_SHORT}")
    return key


def base_url_for(args: argparse.Namespace) -> str:
    if args.provider == "anthropic":
        return ANTHROPIC_URL
    return str(args.base_url or OPENAI_URL)


def label_for(host: str, model: str, local: bool) -> str:
    """Name the model that made a recording: the host's own label, or local model."""
    entry = next((h for h in llm_hosts().values() if h.host == host), None)
    name = "local model" if local or entry is None else entry.label
    return f"{name} {model} ({host})"


def build_user_ask(
    args: argparse.Namespace, modes: Counter[str], record_label_suffix: str
) -> tuple[Ask, str, Target]:
    """Build the ask, the model name and the target for a user-chosen provider."""
    url = base_url_for(args)
    endpoint = check_base_url(url)
    if args.provider == "local" and not endpoint.local:
        raise ProviderError(
            f"--provider local needs a loopback --base-url, not {endpoint.host}"
        )
    if args.provider != "local" and endpoint.local:
        raise ProviderError(
            f"a loopback model needs --provider local, not {args.provider}"
        )
    key = read_key(args.key_prompt)
    if not endpoint.local and not key:
        raise ProviderError(
            f"no key for {endpoint.host}: set {KEY_ENV} or use --key-prompt"
        )
    if not all(" " <= char <= "~" for char in key):
        raise ProviderError("the key holds characters a header cannot carry")
    if key and (key in str(args.model) or key in url):
        raise ProviderError("the model name or base url holds the key")
    config = ProviderConfig(base_url=url, model=args.model, api_key=SecretStr(key))
    del key
    ask = chat_provider(config, modes=modes)
    target = Target(
        host=endpoint.host, model=args.model, sampling=default_sampling(endpoint.host)
    )
    if args.record is not None:
        label = label_for(endpoint.host, args.model, endpoint.local)
        produced = f"{label}, {record_label_suffix}"
        ask = recording_provider(
            ask, Path(args.record), produced_by=produced, modes=modes
        )
    return ask, args.model, target
