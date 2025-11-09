# OpenRouter Chat CLI

Small, minimal CLI that connects to OpenRouter's OpenAI-compatible chat completions endpoint.

Requirements
- Python 3.8+
- Install dependencies:

```powershell
pip install -r requirements.txt
```

Usage

Use a .env file (recommended):

1. Copy `.env.example` to `.env` and set your key.

```powershell
Copy-Item .env.example .env
# then edit .env to set OPENROUTER_API_KEY
```

Run the CLI (it loads `.env` automatically):

```powershell
python openrouter_chat.py
```

Or pass the key directly (less secure):

```powershell
python openrouter_chat.py --api-key sk-... --model gpt-4o-mini
```

If your `.env` is in a different path, use `--env-file`:

```powershell
python openrouter_chat.py --env-file C:\path\to\.env
```

The script defaults to OpenRouter's endpoint at `https://openrouter.ai/api/v1/chat/completions`.

Optional ranking headers: OpenRouter supports optional headers to indicate your site for rankings.
You can set them via environment variables `OPENROUTER_REFERER` and `OPENROUTER_X_TITLE`, or pass them on the CLI:

```powershell
python openrouter_chat.py --referer https://example.com --x-title "My Site"
```

You can also override the endpoint with `--endpoint` if you're using a proxy or custom server.

Notes
- This is intentionally small and synchronous. For production use, handle retries, streaming, and
  rate limits as needed.
