---
type: project
status: active
created: 2027-01-01
updated: 2027-01-01
tags:
  - project
  - setup-guide
  - docker
  - local-ai
  - omniroute
  - cost-optimization
---

# 🚦 OmniRoute Self-Setup Guide

One-page guide for running [OmniRoute](https://github.com/pystardust/omniroute) locally with Docker, so your agents can route between an expensive primary LLM subscription and cheaper local models. Written for Linux and macOS (Windows untested — see [platform notes](#windows-note)).

Linked from: [[Issue #35]], [[01-Projects/README|Projects/README]]

---

## 1. What this gives you

| Before | After |
|--------|-------|
| Every agent call hits your pricey LLM API | Cheap local models handle routine tasks; expensive model only for hard ones |
| Manual `ollama run` or `curl` per model | Single endpoint (`http://localhost:4000`) that auto-routes |
| Bash scripts scattered everywhere | One `docker compose up` + one env file |

OmniRoute sits between your agents and your models. It receives a request, picks the cheapest model that can do the job, and forwards it. Your agents talk to OmniRoute, not to individual providers.

---

## 2. Prerequisites

- **Docker + Docker Compose** installed (Docker Desktop on macOS, Docker Engine on Linux)
- **~4 GB RAM** available for local models (adjust down for smaller models)
- An existing LLM API key (OpenAI/Anthropic/etc.) — kept as your primary/expensive model
- ~15 minutes

---

## 3. Directory layout

Create a project folder, then:

```
omniroute-setup/
├── docker-compose.yml
├── .env
├── config.yaml          # OmniRoute routing rules
└── models/
    └── (local models are pulled by Ollama automatically)
```

---

## 4. Step-by-step

### Step 1 — Create the folder and env file

```bash
mkdir -p omniroute-setup && cd omniroute-setup
```

Create `.env`:

```env
# --- Primary (expensive) model ---
PRIMARY_MODEL=gpt-4o
PRIMARY_API_KEY=sk-your-primary-key-here
PRIMARY_BASE_URL=https://api.openai.com/v1

# --- Local (cheap) model via Ollama ---
LOCAL_MODEL=llama3.1:8b
LOCAL_BASE_URL=http://host.docker.internal:11434/v1

# --- OmniRoute port ---
OMNIROUTE_PORT=4000

# --- Routing thresholds ---
CHEAP_MODEL_MAX_TOKENS=4000   # under this many tokens: use local model
EXPENSIVE_MODEL_TRIGGER=complex  # 'complex' | 'always' | 'never'
```

> **macOS:** `host.docker.internal` works out of the box with Docker Desktop.
> **Linux:** use `http://host-gateway:11434` or add `extra_hosts: ["host-gateway:172.17.0.1"]` to the Ollama service.

### Step 2 — Ollama service (local cheap model)

Add to `docker-compose.yml`:

```yaml
services:
  ollama:
    image: ollama/ollama:latest
    container_name: ollama
    ports:
      - "11434:11434"
    volumes:
      - ollama-data:/root/.ollama
    restart: unless-stopped

  open-webui:  # optional web UI for testing
    image: ghcr.io/open-webui/open-webui:main
    container_name: open-webui
    ports:
      - "3000:8080"
    environment:
      - OLLAMA_BASE_URL=http://ollama:11434
    depends_on:
      - ollama
    restart: unless-stopped

volumes:
  ollama-data:
```

Pull your cheap model:

```bash
docker compose up -d ollama
docker exec ollama ollama pull llama3.1:8b
```

### Step 3 — OmniRoute service

Add to the same `docker-compose.yml`:

```yaml
  omniroute:
    image: pystardust/omniroute:latest   # verify the current image tag
    container_name: omniroute
    ports:
      - "${OMNIROUTE_PORT}:4000"
    environment:
      - PRIMARY_MODEL=${PRIMARY_MODEL}
      - PRIMARY_API_KEY=${PRIMARY_API_KEY}
      - PRIMARY_BASE_URL=${PRIMARY_BASE_URL}
      - LOCAL_MODEL=${LOCAL_MODEL}
      - LOCAL_BASE_URL=${LOCAL_BASE_URL}
      - CHEAP_MODEL_MAX_TOKENS=${CHEAP_MODEL_MAX_TOKENS}
    depends_on:
      - ollama
    restart: unless-stopped
```

> **Honest limit:** OmniRoute's exact env var names and image tag change over time. Check the [OmniRoute repo](https://github.com/pystardust/omniroute) for the current config format before the first run. The structure below is the pattern, not a guaranteed copy-paste.

Create `config.yaml` (OmniRoute routing rules):

```yaml
models:
  - name: cheap
    provider: ollama
    model: llama3.1:8b
    base_url: http://host-gateway:11434/v1
    max_tokens: 4000
    cost_per_1k: 0.000

  - name: expensive
    provider: openai
    model: gpt-4o
    api_key: ${PRIMARY_API_KEY}
    base_url: https://api.openai.com/v1
    cost_per_1k: 0.015

routing:
  default: cheap
  fallback: expensive
  rule: "if tokens > ${CHEAP_MODEL_MAX_TOKENS} use expensive"
```

### Step 4 — Launch

```bash
docker compose up -d
```

Verify:

```bash
curl http://localhost:4000/v1/models
curl http://localhost:4000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"hello"}]}'
```

---

## 5. Point your agents at OmniRoute

Any agent that accepts an `OPENAI_BASE_URL` (or equivalent) can target OmniRoute instead of the provider directly:

```bash
export OPENAI_BASE_URL=http://localhost:4000/v1
export OPENAI_API_KEY=not-needed-for-local
export OPENAI_MODEL=auto
```

Hermes agents reading from `~/.hermes/MEMORY.md` or `~/.hermes/PREAMBLE.md` will pick up the base URL from there if you add it.

---

## 6. Cost model (keep this honest)

| Model | Est. cost per 1k tokens | Best for |
|-------|------------------------|----------|
| Local (llama3.1:8b) | ~$0 (your electricity) | Summaries, routing, classification, drafting |
| Primary (gpt-4o) | ~$0.015–$0.030 | Complex reasoning, coding, final review |

**Rule of thumb:** route ~70% of agent traffic to the local model, 30% to the expensive one. Adjust `CHEAP_MODEL_MAX_TOKENS` and the routing rule in `config.yaml` based on your actual usage.

---

## 7. Optional: SearXNG (nice-to-have)

The issue notes SearXNG as a future nice-to-have, not required now. If you add it later:

```yaml
  searxng:
    image: searxng/searxng:latest
    container_name: searxng
    ports:
      - "8080:8080"
    volumes:
      - ./searxng:/etc/searxng:ro
    restart: unless-stopped
```

Then add `SEARXNG_URL=http://searxng:8080` to agent env for web search.

---

## 8. Windows note

Not tested. Docker Desktop on Windows should run the same `docker-compose.yml`, but `host.docker.internal` behavior and Ollama GPU passthrough (WSL2 vs Hyper-V) differ. If you're on Windows, start with the Linux path in WSL2 and report back what breaks.

---

## 9. Quick reference

```bash
# Start everything
docker compose up -d

# Stop
docker compose down

# View logs
docker compose logs -f omniroute

# Pull a different cheap model
docker exec ollama ollama pull qwen2.5:7b

# Update images
docker compose pull && docker compose up -d
```

---

## Related

- [[Issue #35]] — original request
- [[02-Areas/User-Profile|User Profile]] — your Docker/ollama/hermes setup
- [[03-Resources/MOCs/Technology-Stack-MOC|Technology Stack MOC]] — Docker & containers
- [[01-Projects/SearXNG-Instance|SearXNG Instance]] — optional web search (placeholder)
