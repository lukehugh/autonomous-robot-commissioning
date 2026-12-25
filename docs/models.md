# Model services

Select [participants](agents.md) with `--engineer` and `--proxy`. Select a model service separately. The host holds the credentials and routes requests from both roles. The offline delivery has no access to the service.

## Chat completions endpoint

Use a service that supports streaming chat completions and function calls. For example, with a local server already running on port 8080, replace the model IDs below with the ones it serves.

```bash
uv run arc run spell-it --word ARC --engineer pi --proxy pi \
  --base-url http://127.0.0.1:8080/v1 \
  --model my-model --proxy-model my-other-model --watch
```

Omit `--proxy-model` to share the engineer's model. ARC appends `/chat/completions` to the base URL. Use HTTPS for remote hosts. To authenticate, add `--key-file ~/.config/arc/api_keys/my-service`. The file must contain one token, be owned by your user and have no group or other access.

In a participant project, use `$ARC_BASE_URL` and `$ARC_MODEL` with a streaming chat client. If it requires a key, give it a placeholder. With a custom entrypoint, send the same requests over the [role socket](protocol.md#desk). Each role can have one active request. The host checks the model ID and accepts inline images and local function tools. `--calls` sets a shared request limit, 160 by default. Set any spending limit at the provider.

## Custom adapter

Use `--gateway /trusted/path/adapter.py` to route the two roles to different services or translate another protocol. The file runs on the **host** and must be trusted. Supply `--model` and optionally `--proxy-model` to set the client model IDs. The default ID is `arc`.

Implement `stream(role, payload)` as an iterator of server-sent event bytes for a chat completion. The role is `engineer` or `proxy`. An optional `status()` returns a JSON-compatible dictionary of accounting fields. The adapter controls authentication, allowed models, data handling and budgets.

## Metered DeepSeek adapter

Use `--deepseek` to opt into paid calls to the official endpoint with `deepseek-flash`. Store a private token at `~/.config/arc/api_keys/deepseek` or set `ARC_DEEPSEEK_KEY_FILE` to a protected file path.

```bash
uv run arc run spell-it --word ARC --engineer pi --proxy pi --deepseek --watch
```

The adapter sends prompts, tool responses and attached images. It saves provider exchanges in the private run directory. Keep that directory private.

The default `--api-usd 2.25` budget applies to this adapter only. Each pending request needs a reservation of USD 0.4086432. A smaller initial budget stops the run before any containers start. The [ledger](../src/arc/runtime/budget.py) prices reported tokens at peak rates and releases the unused reservation. Unconfirmed calls keep their reservation. The model budget is separate from the simulated assistance allowance.

ARC uses USD 0.006 per million cached input tokens, USD 0.30 per million uncached input tokens and USD 1.20 per million output tokens. Check [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) before running. The reported ceiling ignores off-peak discounts and can differ from the invoice.
