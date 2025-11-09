#!/usr/bin/env python3
"""Simple CLI for chatting with OpenRouter.

Usage examples:
  python openrouter_chat.py            # uses OPENROUTER_API_KEY from env
  python openrouter_chat.py --api-key sk-... --model gpt-4o-mini

The script keeps a short conversation history and sends it to OpenRouter's
chat completions endpoint. By default it assumes an OpenAI-compatible
endpoint at https://api.openrouter.ai/v1/chat/completions but you can override
with --endpoint.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import List, Dict, Any, Optional

import requests
from dotenv import load_dotenv


def load_env_file(path: Optional[str]):
    if path:
        # load_dotenv returns True if any file was loaded
        ok = load_dotenv(dotenv_path=path)
        if not ok:
            print(f"Warning: .env file not found or could not be loaded: {path}")
    else:
        # default behavior: load .env from cwd if present
        load_dotenv()


def load_api_key(provided: Optional[str]) -> str:
    if provided:
        return provided
    key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_APIKEY")
    if not key:
        print("Error: API key not provided. Set OPENROUTER_API_KEY or pass --api-key.")
        sys.exit(2)
    return key


def make_request(
    endpoint: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    timeout: int = 30,
    referer: Optional[str] = None,
    x_title: Optional[str] = None,
) -> Dict[str, Any]:
    headers: Dict[str, str] = {"Authorization": f"Bearer {api_key}"}
    # Prefer explicit parameters, fall back to environment variables
    referer_val = referer or os.environ.get("OPENROUTER_REFERER")
    x_title_val = x_title or os.environ.get("OPENROUTER_X_TITLE")
    if referer_val:
        headers["HTTP-Referer"] = referer_val
    if x_title_val:
        headers["X-Title"] = x_title_val
    payload = {"model": model, "messages": messages}
    resp = requests.post(endpoint, headers=headers, json=payload, timeout=timeout)
    try:
        data = resp.json()
    except Exception:
        resp.raise_for_status()
        raise
    if not resp.ok:
        # Try to show a helpful error
        msg = data.get("error") or data
        raise RuntimeError(f"API error: {msg}")
    return data


def derive_models_endpoint(chat_endpoint: str) -> str:
    """Derive a models-listing endpoint from a chat completions endpoint.

    Example: https://openrouter.ai/api/v1/chat/completions -> https://openrouter.ai/api/v1/models
    Falls back to the canonical OpenRouter models endpoint if derivation fails.
    """
    try:
        if "/api/v1/" in chat_endpoint:
            base = chat_endpoint.split("/api/v1/")[0]
            return base + "/api/v1/models"
    except Exception:
        pass
    return "https://openrouter.ai/api/v1/models"


def list_free_models(api_key: str, chat_endpoint: str) -> List[Dict[str, Any]]:
    """Query the provider for available models and return those that look free.

    This uses heuristics to find 'free' models in the returned metadata because
    OpenRouter's exact schema can evolve. It returns a list of model dicts.
    """
    models_url = derive_models_endpoint(chat_endpoint)
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        resp = requests.get(models_url, headers=headers, timeout=15)
    except Exception as e:
        raise RuntimeError(f"Failed to fetch models: {e}")
    try:
        data = resp.json()
    except Exception:
        resp.raise_for_status()
        raise
    if not resp.ok:
        msg = data.get("error") if isinstance(data, dict) else data
        raise RuntimeError(f"Models API error: {msg}")

    raw_models = []
    if isinstance(data, dict):
        # common shapes: {"models": [...] } or {"data": [...]}
        if "models" in data and isinstance(data["models"], list):
            raw_models = data["models"]
        elif "data" in data and isinstance(data["data"], list):
            raw_models = data["data"]
        else:
            # fallback: try to find a list inside the dict
            for v in data.values():
                if isinstance(v, list):
                    raw_models = v
                    break
    elif isinstance(data, list):
        raw_models = data

    free_models: List[Dict[str, Any]] = []
    for m in raw_models:
        # m may be a string id or dict
        if isinstance(m, str):
            # If only an id is provided, include it (can't tell pricing)
            free_models.append({"id": m})
            continue
        # Look for explicit free flags
        is_free = False
        if isinstance(m, dict):
            if m.get("is_free") is True or m.get("free") is True:
                is_free = True
            access = str(m.get("access", "")).lower()
            if "free" in access:
                is_free = True
            # examine textual metadata
            text = json.dumps(m).lower()
            if "free" in text and not ("not free" in text or "paid" in text):
                is_free = True
        if is_free:
            free_models.append(m)

    # Try to sort by popularity/rank if available in metadata
    def score_model(m: Dict[str, Any]) -> float:
        # look for numeric fields that indicate popularity
        if not isinstance(m, dict):
            return 0.0
        for key in ("popularity", "rank", "score", "downloads", "users"):
            v = m.get(key)
            try:
                return float(v)
            except Exception:
                continue
        # fallback: check nested metrics
        metrics = m.get("metrics") or {}
        if isinstance(metrics, dict):
            for key in ("popularity", "rank", "score"):
                v = metrics.get(key)
                try:
                    return float(v)
                except Exception:
                    continue
        return 0.0

    free_models.sort(key=score_model, reverse=True)

    return free_models


def choose_from_models(models: List[Dict[str, Any]], top_n: int = 5) -> Optional[str]:
    """Display the top N models and prompt the user to choose one by index or id."""
    if not models:
        return None
    top = models[:top_n]
    print(f"Top {len(top)} free models:")
    for idx, m in enumerate(top, start=1):
        if isinstance(m, dict):
            mid = m.get("id") or m.get("name") or str(m)
            score = None
            for key in ("popularity", "rank", "score", "downloads", "users"):
                if key in m:
                    score = m.get(key)
                    break
            metrics = m.get("metrics") or {}
            if score is None and isinstance(metrics, dict):
                for key in ("popularity", "rank", "score"):
                    if key in metrics:
                        score = metrics.get(key)
                        break
            score_display = f" (score={score})" if score is not None else ""
        else:
            mid = str(m)
            score_display = ""
        print(f"  {idx}. {mid}{score_display}")

    choice = input(f"Choose a model [1-{len(top)}] or enter model id: ").strip()
    if not choice:
        print("No choice made; using the top model.")
        chosen = top[0]
        return chosen.get("id") if isinstance(chosen, dict) else str(chosen)
    # numeric selection
    if choice.isdigit():
        i = int(choice)
        if 1 <= i <= len(top):
            chosen = top[i - 1]
            return chosen.get("id") if isinstance(chosen, dict) else str(chosen)
        else:
            print("Invalid number; using top model.")
            chosen = top[0]
            return chosen.get("id") if isinstance(chosen, dict) else str(chosen)
    # treat as model id
    return choice


def extract_reply(response_json: Dict[str, Any]) -> str:
    # OpenAI-compatible responses put the assistant message at choices[0].message.content
    choices = response_json.get("choices") or []
    if not choices:
        return ""
    first = choices[0]
    # support both assistant message structure and older text usage
    msg = first.get("message") or {}
    content = msg.get("content") if isinstance(msg, dict) else None
    if content:
        return content
    # fallback to 'text' (some APIs use choices[0].text)
    return first.get("text", "")


def chat_loop(
    endpoint: str,
    api_key: str,
    model: str,
    system_prompt: Optional[str],
    referer: Optional[str] = None,
    x_title: Optional[str] = None,
):
    messages: List[Dict[str, str]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})

    print("Connected to OpenRouter. Type a message, or Ctrl-C/Ctrl-D to quit.")
    try:
        while True:
            try:
                user = input("You: ")
            except EOFError:
                print()
                break
            if not user.strip():
                continue
            messages.append({"role": "user", "content": user})
            # keep last N messages to avoid huge payloads
            max_messages = 20
            short_messages = messages[-max_messages:]
            try:
                data = make_request(
                    endpoint, api_key, model, short_messages, referer=referer, x_title=x_title
                )
            except Exception as e:
                print(f"Request failed: {e}")
                # remove the last user message so we don't resend it automatically
                messages.pop()
                time.sleep(1)
                continue
            reply = extract_reply(data)
            if reply:
                print(f"Assistant: {reply}")
                messages.append({"role": "assistant", "content": reply})
            else:
                print("(no reply content)")

    except KeyboardInterrupt:
        print("\nExiting.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Simple OpenRouter chat CLI")
    parser.add_argument("--api-key", help="OpenRouter API key (or set OPENROUTER_API_KEY env var)")
    parser.add_argument("--env-file", help="Path to a .env file to load before reading environment variables")
    parser.add_argument(
        "--endpoint",
        default="https://openrouter.ai/api/v1/chat/completions",
        help="Chat completions endpoint (default OpenRouter)",
    )
    parser.add_argument("--model", default=None, help="Model name to use (if omitted, list free models)")
    parser.add_argument("--system", help="Optional system prompt to set assistant behavior")
    parser.add_argument("--referer", help="Optional HTTP Referer header (site URL for rankings)")
    parser.add_argument("--x-title", help="Optional X-Title header (site title for rankings)")
    args = parser.parse_args(argv)

    # Load .env if requested (or default .env)
    load_env_file(args.env_file)
    api_key = load_api_key(args.api_key)
    # If model not provided, list free models and exit
    if not args.model:
        try:
            free = list_free_models(api_key, args.endpoint)
        except Exception as e:
            print(f"Could not list models: {e}")
            sys.exit(1)
        if not free:
            print("No free models found.")
            sys.exit(0)
        # Let the user choose from the top 5
        chosen = choose_from_models(free, top_n=5)
        if not chosen:
            print("No model chosen; exiting.")
            sys.exit(0)
        args.model = chosen
        print(f"Using model: {args.model}")

    try:
        chat_loop(args.endpoint, api_key, args.model, args.system, referer=args.referer, x_title=args.x_title)
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
