# LLM Availability Checker

A tool that discovers and tests the availability of LLM models across multiple providers simultaneously.

Unlike tools that check one model at a time, this scans all providers in parallel to find every model, then tests each one with a real API request.

## How It Works

```
Step 1: SCAN   → Hit /models endpoint on each provider → discover all model IDs
Step 2: TEST   → Send minimal chat request to each model → check availability
Step 3: RESULTS → Show status, latency, and copyable model names
```

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure providers

Edit `config.yaml` to add your providers:

```yaml
providers:
  - name: OpenAI
    base_url: https://api.openai.com/v1
    api_key_env: OPENAI_API_KEY

  - name: Anthropic
    base_url: https://api.anthropic.com/v1
    api_key_env: ANTHROPIC_API_KEY
    type: anthropic

  - name: DeepSeek
    base_url: https://api.deepseek.com/v1
    api_key_env: DEEPSEEK_API_KEY
```

- `base_url` — the provider's API base URL
- `api_key_env` — name of the environment variable that holds the API key
- `type` — `openai` (default) or `anthropic`

### 3. Add API keys

Copy the example and fill in your keys:

```bash
cp .env.example .env
```

Edit `.env`:

```
OPENAI_API_KEY=sk-xxx-your-key
ANTHROPIC_API_KEY=sk-ant-xxx-your-key
DEEPSEEK_API_KEY=sk-xxx-your-key
```

Only fill in the providers you want to test. The tool skips providers with empty keys.

## Usage

### CLI

```bash
# Full scan + availability test
python cli.py

# Scan only (discover models, skip testing)
python cli.py --skip-test

# Copy-friendly output (one model per line)
python cli.py --copy

# JSON output
python cli.py --json

# Limit concurrent requests (default: 10)
python cli.py --concurrency 5
```

CLI output:

```
═══ STEP 1: Scanning Providers ═══
  OpenAI .............. 47 models found
  Anthropic ........... 6 models found
  Cerebras ............ 12 models found

═══ STEP 2: Testing Availability (65 models) ═══
  [████████████████████████████] 65/65  100%

  Provider    │ Model                    │ Status     │ Latency
  ────────────┼──────────────────────────┼────────────┼─────────
  Cerebras    │ llama3.1-8b              │ Available  │ 95ms
  OpenAI      │ gpt-4o                   │ Available  │ 320ms
  OpenAI      │ gpt-3.5-turbo            │ Unavailable│ -
```

### Web UI

```bash
python web.py
```

Open `http://localhost:8501` in your browser. Click **Scan Providers** to discover models, then **Test Availability** to check them. Results stream live with color-coded status.

## Project Structure

```
llm-availability-checker/
├── checker/
│   ├── config.py      # Config + .env loader
│   ├── provider.py    # HTTP adapter (OpenAI-compatible + Anthropic)
│   ├── scanner.py     # Phase 1: discover models via /models endpoint
│   ├── tester.py      # Phase 2: test each model with minimal request
│   └── models.py      # Data classes
├── cli.py             # CLI interface (Rich tables)
├── web.py             # Web UI (FastAPI + SSE streaming)
├── config.yaml        # Provider configuration
├── .env.example       # API key template
└── requirements.txt
```

## Security

- API keys are read from `.env` file only — never stored in config or code
- Keys are sent only to each provider's own API endpoint
- Error messages are sanitized to prevent accidental key leakage
- Web UI binds to `127.0.0.1` (localhost only)
- `.env` is in `.gitignore` and will not be committed

## Adding Providers

Most providers that support the OpenAI API format work out of the box. Just add an entry to `config.yaml` and the corresponding key to `.env`.

For providers using Anthropic's API format, add `type: anthropic`.

## License

MIT
