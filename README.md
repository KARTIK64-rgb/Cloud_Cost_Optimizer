# AI-Powered Cloud Cost Optimizer (LLM-Driven)

A menu-driven Python CLI that turns a plain-English project description into a
**multi-cloud cost optimization report**. It uses an LLM for every judgment step, on
either the **Hugging Face Inference API** or the **OpenAI API**, and plain Python for
every calculation.

```
project_description.txt ──LLM──▶ project_profile.json ──LLM──▶ mock_billing.json
                                                                      │
              cost_optimization_report.json ◀──Python analysis + LLM recommendations
                          │
                          └──▶ exports/*.json, exports/*.html
```

---

## Table of contents

1. [Features](#features)
2. [Architecture](#architecture)
3. [Project structure](#project-structure)
4. [Setup](#setup)
5. [Usage](#usage)
6. [Output files](#output-files)
7. [How it works](#how-it-works)
8. [Configuration](#configuration)
9. [Testing](#testing)
10. [Sample artifacts](#sample-artifacts)
11. [Troubleshooting](#troubleshooting)
12. [Limitations](#limitations)
13. [Tools Used](#tools-used)

---

## Features

### Mandatory features

| Requirement | Implementation |
|---|---|
| **Project profile extraction**: description → `project_profile.json` produced only by the LLM | [`profile_extractor.py`](cloud_optimizer/profile_extractor.py). No rule-based parsing: the model extracts name, INR budget (including "50k" and "1.5 lakh" forms), tech stack and NFRs |
| **Synthetic billing**: 12–20 realistic, budget-aware, cloud-agnostic records | [`billing_generator.py`](cloud_optimizer/billing_generator.py). Requires coverage of compute, database, storage, networking and monitoring, and checks that the total is realistic for the budget |
| **Cost analysis and recommendations**: total, per-service costs, budget variance, 6–10 multi-cloud recommendations | [`cost_analyzer.py`](cloud_optimizer/cost_analyzer.py). Python computes the figures; the LLM proposes AWS, Azure, GCP and open-source/free-tier options |
| **CLI orchestrator**: enter a description, run the pipeline, view, export | [`cli.py`](cloud_optimizer/cli.py). Interactive menu plus a non-interactive `--run` mode |
| **Fail clearly on invalid LLM output** | Every response is parsed and validated. After the final failed attempt the CLI shows the exact errors, and the raw response goes to `data/optimizer.log` |

### Bonus features (all implemented)

- ✅ **Prompt retry with stricter instructions**: a rejected answer is sent back with the exact validation errors and strict JSON-only rules.
- ✅ **JSON Schema validation**: Draft 2020-12 schemas for all three LLM outputs ([`schemas.py`](cloud_optimizer/schemas.py)).
- ✅ **Azure/GCP-specific billing**: the hosting provider is detected from the profile, and billing uses that provider's real service names and Indian region (`ap-south-1`, `centralindia`, `asia-south1`).
- ✅ **HTML report export**: a self-contained page with KPI cards, cost bars, recommendation cards and billing line items.

---

## Architecture

### Component overview

The application has five layers. Each layer depends only on the layers below it,
and business logic talks to the LLM through an interface rather than through the
LLM provider's SDK directly.

```mermaid
flowchart TB
    User(["User"])

    subgraph Presentation["Presentation layer"]
        CLI["cli.py<br/>menu, rendering, --run mode"]
    end

    subgraph Orchestration["Orchestration layer"]
        Pipeline["pipeline.py<br/>CostOptimizerPipeline"]
    end

    subgraph Domain["Domain layer: pipeline steps"]
        Profile["profile_extractor.py<br/>Step 1: profile"]
        Billing["billing_generator.py<br/>Step 2: synthetic billing"]
        Analyzer["cost_analyzer.py<br/>Step 3: analysis + recommendations"]
    end

    subgraph LLMInfra["LLM infrastructure"]
        Structured["structured_output.py<br/>extract, validate, retry"]
        Prompts["prompts.py"]
        Schemas["schemas.py"]
        Client["llm_client.py<br/>LLMClient protocol<br/>HuggingFaceClient / OpenAIClient"]
    end

    subgraph Output["Persistence and output"]
        Storage["storage.py<br/>artifact paths, JSON / text I/O"]
        Exporter["report_exporter.py<br/>JSON + HTML export"]
    end

    HF[("Hugging Face Inference API<br/>or OpenAI API")]
    Files[("data/<br/>JSON artifacts")]

    User --> CLI
    CLI --> Pipeline
    CLI --> Exporter
    Pipeline --> Profile & Billing & Analyzer
    Pipeline --> Storage
    Profile & Billing & Analyzer --> Structured
    Profile & Billing & Analyzer --> Prompts
    Structured --> Schemas
    Structured --> Client
    Client --> HF
    Storage --> Files
    Exporter --> Files
```

Cross-cutting modules used by every layer: `config.py` (settings from `.env`),
`exceptions.py` (error hierarchy) and `values.py` (number cleanup and rounding).

### Layer responsibilities

| Layer | Modules | Responsibility | Knows nothing about |
|---|---|---|---|
| Presentation | `cli.py` | Menu, user input, tables and panels, error display | How costs are computed or how the LLM is called |
| Orchestration | `pipeline.py` | Runs the steps in order, saves each artifact, re-uses a fresh profile, creates the LLM client lazily | Prompt wording, validation rules |
| Domain | `profile_extractor.py`, `billing_generator.py`, `cost_analyzer.py` | Prompts the LLM for each step, applies business rules, does the cost arithmetic | Files, terminal, the HTTP provider |
| LLM infrastructure | `structured_output.py`, `llm_client.py`, `prompts.py`, `schemas.py` | Turns a prompt into validated JSON: extraction, normalisation, schema checks, retries | Which step is running or why |
| Persistence and output | `storage.py`, `report_exporter.py` | File paths, UTF-8 JSON/text I/O, HTML rendering | LLMs and business rules |

### Data flow: "Run complete cost analysis"

```mermaid
sequenceDiagram
    actor U as User
    participant CLI as cli.py
    participant P as pipeline.py
    participant S as Domain steps
    participant G as structured_output.py
    participant LLM as LLM (Hugging Face or OpenAI)
    participant FS as data/ folder

    U->>CLI: Option 2
    CLI->>P: run_all()
    P->>FS: Is project_profile.json newer than the description?
    alt Profile is stale or missing
        P->>S: extract_profile(description)
        S->>G: generate_json(profile prompt, schema)
        G->>LLM: chat completion
        LLM-->>G: JSON text
        G-->>S: validated profile
        P->>FS: write project_profile.json
    end
    P->>S: generate_billing(profile)
    S->>G: generate_json(billing prompt, schema, rules)
    G->>LLM: chat completion
    LLM-->>G: JSON text
    G-->>S: 12 to 20 validated records
    P->>FS: write mock_billing.json
    P->>S: analyze_costs(profile, billing)
    Note over S: Pure Python: totals, per-service costs, variance
    P->>S: generate_recommendations(analysis)
    S->>G: generate_json(recommendation prompt, schema, rules)
    G->>LLM: chat completion
    LLM-->>G: JSON text
    G-->>S: 6 to 10 validated recommendations
    Note over S: Reconcile costs with billing, build summary
    P->>FS: write cost_optimization_report.json
    P-->>CLI: report
    CLI-->>U: Cost summary tables
```

### LLM call lifecycle

Every LLM step goes through the same `generate_json` loop, so validation and retries
behave the same way everywhere:

```mermaid
flowchart LR
    A["Build prompt<br/>(prompts.py)"] --> B["Call LLM<br/>(llm_client.py)"]
    B --> C{"Contains<br/>valid JSON?"}
    C -- no --> R
    C -- yes --> D["Normalise<br/>casing, numbers, aliases"]
    D --> E{"Matches<br/>JSON Schema?"}
    E -- no --> R
    E -- yes --> F{"Passes<br/>business rules?"}
    F -- no --> R
    F -- yes --> OK(["Return data"])
    R{"Attempts<br/>left?"} -- yes --> S["Send previous answer +<br/>exact errors + stricter rules"]
    S --> B
    R -- no --> X(["Raise LLMResponseError<br/>nothing written to disk"])
```

### Key design decisions

| Decision | Why |
|---|---|
| **LLM for judgment, Python for arithmetic** | Small models often get sums wrong. Totals, variance and savings summaries are computed in Python, so the report always adds up. |
| **`LLMClient` protocol (dependency inversion)** | Domain code never imports a provider SDK. Tests inject a scripted fake client, and the OpenAI backend was added as one new class without touching any business logic. |
| **One validation and retry loop for every step** | Extraction, schema checks, business rules and retries live in `structured_output.py` instead of being repeated in each step. |
| **Validate before writing** | An artifact is saved only after it passes every check, so later steps never read bad data. |
| **Lazy client creation** | Viewing and exporting reports needs neither a token nor network access. |
| **Prompts and schemas in their own modules** | They can be reviewed and tuned without reading pipeline code. |
| **Single exception hierarchy** | Every expected failure is a `CostOptimizerError`, so the menu shows a clear message and keeps running. |

---

## Project structure

```
cloud-cost-optimizer/
├── cost_optimizer.py            # Entry point: python cost_optimizer.py
├── cloud_optimizer/
│   ├── cli.py                   # Menu, rendering (rich), --run headless mode
│   ├── pipeline.py              # Orchestrates the steps and persists artifacts
│   ├── profile_extractor.py     # Step 1: description -> profile (LLM)
│   ├── billing_generator.py     # Step 2: profile -> synthetic billing (LLM)
│   ├── cost_analyzer.py         # Step 3: analysis (Python) + recommendations (LLM)
│   ├── report_exporter.py       # JSON / HTML export
│   ├── structured_output.py     # JSON extraction, schema validation, retry loop
│   ├── schemas.py               # JSON Schemas + enums/limits
│   ├── prompts.py               # All LLM prompts in one place
│   ├── llm_client.py            # LLMClient protocol + Hugging Face and OpenAI backends
│   ├── storage.py               # Artifact paths and file I/O
│   ├── config.py                # Settings from environment / .env
│   ├── values.py                # Number coercion and money rounding
│   └── exceptions.py            # Error hierarchy
├── samples/                     # Example inputs (and generated outputs)
├── tests/                       # pytest suite (runs offline with a fake LLM)
├── .env.example
├── requirements.txt
└── requirements-dev.txt
```

---

## Setup

**Prerequisites:** Python 3.10+ and **either** a free [Hugging Face](https://huggingface.co)
account **or** an [OpenAI API key](https://platform.openai.com/api-keys).

### 1. Clone and create a virtual environment

```bash
git clone <your-repo-url>
cd cloud-cost-optimizer
python -m venv .venv
```

Activate it:

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (cmd)
.venv\Scripts\activate.bat
# macOS / Linux
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt          # runtime
pip install -r requirements-dev.txt      # + pytest, for running the tests
```

### 3. Configure an LLM backend

Copy the example environment file:

```bash
copy .env.example .env      # Windows
cp .env.example .env        # macOS / Linux
```

Then configure **one** of the two backends in `.env`:

**Option A: Hugging Face (default, as recommended by the assignment).** Create a
fine-grained token at <https://huggingface.co/settings/tokens> with the **"Make calls to
Inference Providers"** permission:

```dotenv
HF_TOKEN=hf_your_token_here
HF_MODEL=meta-llama/Meta-Llama-3-8B-Instruct
```

**Option B: OpenAI.** Create a key at <https://platform.openai.com/api-keys>:

```dotenv
OPENAI_API_KEY=sk-your_key_here
OPENAI_MODEL=gpt-4.1
```

If only `OPENAI_API_KEY` is set, OpenAI is selected automatically. If both are set,
choose with `LLM_PROVIDER=openai` or `LLM_PROVIDER=huggingface`.

> `.env` is in `.gitignore`. Never commit your token or key.

---

## Usage

### Interactive menu

```bash
python cost_optimizer.py
```

```
╭──────────────────────────────────────────────╮
│ AI-Powered Cloud Cost Optimizer              │
│ Model: meta-llama/Meta-Llama-3-8B-Instruct   │
╰──────────────────────────────────────────────╯

  1. Enter a new project description
  2. Run complete cost analysis
  3. View recommendations
  4. Export report
  5. View cost summary
  0. Exit
```

| Option | What it does |
|---|---|
| **1. Enter a new project description** | Type or paste a multi-line description and finish with an empty line, or type `@path\to\file.txt` to load one from a file. Saves `project_description.txt`, extracts `project_profile.json` with the LLM and displays it. |
| **2. Run complete cost analysis** | Generates `mock_billing.json`, analyses it and writes `cost_optimization_report.json`. Re-uses the profile if it is newer than the description; otherwise extracts it again. |
| **3. View recommendations** | Table of recommendations sorted by savings. Enter a number to see the description, risk and steps. |
| **4. Export report** | Exports a timestamped JSON and/or HTML report to `data/exports/`. |
| **5. View cost summary** | Total cost, budget status, achievable savings and cost by service. |

Steps 3–5 only read saved files, so they work without network access or a token.

### Example session

```
Select an option: 1
Type or paste the project description. Press Enter on an empty line to finish.
> We are building a food delivery app for 10,000 users per month.
  Budget: ₹50,000 per month.
  Tech stack: Node.js backend, PostgreSQL database, object storage for images,
  monitoring, and basic analytics.
  Non-functional requirements: scalability, cost efficiency, uptime monitoring.

> Extracting project profile with the LLM...
Saved data\project_profile.json

Select an option: 2
> Re-using the existing project profile.
> Generating synthetic billing data with the LLM...
> Analysing costs against the budget...
> Generating optimisation recommendations with the LLM...
Saved data\mock_billing.json
Saved data\cost_optimization_report.json
```

### Non-interactive mode

Runs the whole pipeline for a description file, then exports JSON and HTML:

```bash
python cost_optimizer.py --run samples/food_delivery/project_description.txt
python cost_optimizer.py --run my_project.txt --output-dir results/my_project -v
```

| Flag | Meaning |
|---|---|
| `--run FILE` | Run all steps for `FILE` without the menu |
| `--output-dir DIR` | Where artifacts are written (default `./data`) |
| `-v, --verbose` | Show progress logs, including retries |

---

## Output files

All files are written to `data/` (or `--output-dir`).

| File | Produced by | Content |
|---|---|---|
| `project_description.txt` | user | Free-form description |
| `project_profile.json` | LLM | `name`, `budget_inr_per_month`, `description`, `tech_stack`, `non_functional_requirements`, `expected_monthly_users` |
| `mock_billing.json` | LLM | 12–20 records: `month`, `service`, `resource_id`, `region`, `usage_type`, `usage_quantity`, `unit`, `cost_inr`, `desc`, `category` |
| `cost_optimization_report.json` | Python + LLM | `analysis`, `recommendations`, `summary` |
| `exports/<project>_<timestamp>.json/.html` | exporter | Shareable copies of the report |
| `optimizer.log` | logger | Debug log including every raw LLM response |

### `project_profile.json`

```json
{
  "name": "Ecommerce Market Analysis Tool",
  "budget_inr_per_month": 3000,
  "description": "A market analysis tool for e-commerce that tracks the highest-selling products each month.",
  "tech_stack": {
    "frontend": "react",
    "backend": "nodejs",
    "database": "mongodb",
    "proxy": "nginx",
    "hosting": "aws"
  },
  "non_functional_requirements": [],
  "expected_monthly_users": null
}
```

### `mock_billing.json` (one record)

```json
{
  "month": "2026-11",
  "service": "EC2",
  "resource_id": "web-server-01",
  "region": "ap-south-1",
  "usage_type": "t3.small Linux on-demand",
  "usage_quantity": 720,
  "unit": "hours",
  "cost_inr": 900,
  "desc": "React frontend served by Nginx",
  "category": "compute"
}
```

`category` is an addition to the format in the assignment. It lets the tool check that
the billing covers compute, database, storage, networking and monitoring, and it drives
the "cost by category" breakdown.

### `cost_optimization_report.json` (abridged)

```json
{
  "project_name": "Ecommerce Market Analysis Tool",
  "generated_at": "2026-12-17T10:42:04+00:00",
  "llm_model": "meta-llama/Meta-Llama-3-8B-Instruct",
  "analysis": {
    "billing_months": ["2026-11"],
    "total_monthly_cost": 3300,
    "budget": 3000,
    "budget_variance": 300,
    "budget_utilization_pct": 110,
    "service_costs": { "EC2": 1500, "DocumentDB": 800, "CloudFront": 250 },
    "category_costs": { "compute": 1500, "database": 800, "networking": 530 },
    "high_cost_services": { "EC2": 1500 },
    "is_over_budget": true
  },
  "recommendations": [
    {
      "title": "Right-size EC2 instances",
      "service": "EC2",
      "current_cost": 1500,
      "potential_savings": 500,
      "recommendation_type": "right_sizing",
      "description": "Move from t3.medium to t4g.small (ARM) ...",
      "implementation_effort": "low",
      "risk_level": "low",
      "steps": ["...", "...", "..."],
      "cloud_providers": ["AWS", "Azure", "GCP"]
    }
  ],
  "summary": {
    "total_potential_savings": 1700,
    "savings_percentage": 51.52,
    "recommendations_count": 6,
    "high_impact_recommendations": 3,
    "estimated_achievable_savings": 1300,
    "projected_monthly_cost": 2000,
    "projected_within_budget": true
  }
}
```

---

## How it works

### 1. Reliable JSON from a small model

[`structured_output.generate_json`](cloud_optimizer/structured_output.py) wraps every
LLM call:

1. The system prompt carries strict output rules: JSON only, no markdown, plain numbers.
2. **Extraction** tolerates code fences and prose before or after the JSON.
3. **Normalisation** fixes harmless variations: `"₹3,000"` becomes `3000`,
   `"Google Cloud"` becomes `"GCP"`, `"Cost-Effective Storage"` becomes
   `cost_effective_storage`, and unknown keys are dropped.
4. **JSON Schema validation** checks the structure.
5. **Business-rule validation** checks cross-field rules (listed below).
6. On failure, the model gets its previous answer back together with the **exact list of
   errors** and stricter instructions (up to `LLM_MAX_RETRIES` times).
7. If it still fails, an `LLMResponseError` stops the step with a clear message. Invalid
   data is never written to disk.

Business rules enforced per step:

| Step | Rules |
|---|---|
| Profile | Required fields present, budget is a non-negative number, tech stack not empty |
| Billing | 12–20 records; every required category present; single billing month; total between 50% and 160% of budget (the prompt targets 70–130%) |
| Recommendations | 6–10 items; `service` must exist in the billing; at least 2 of AWS/Azure/GCP covered; at least one `open_source` or `free_tier` option |

### 2. Python does the arithmetic, the LLM does the judgment

Small LLMs often get sums wrong, and a cost report has to add up. So:

- **Python** computes total monthly cost, per-service and per-category costs, budget
  variance and utilisation, high-cost services (≥ 25% of spend) and the savings summary.
- **The LLM** decides what to recommend, which cloud or open-source alternative to use,
  the effort, the risk and the steps.
- Recommendations are **reconciled** with the billing: `current_cost` is replaced by the
  service's real cost, and `potential_savings` is capped at that cost.

### 3. Honest savings figures

Several recommendations often target the same service and are alternatives to one
another (for example, right-size EC2 *or* move to reserved instances). Adding them all
up overstates the savings. The summary therefore reports both figures:

- `total_potential_savings`: the sum of every recommendation (the field the assignment
  asks for).
- `estimated_achievable_savings`: only the best recommendation per service. This drives
  `projected_monthly_cost` and `projected_within_budget`.

### 4. Cloud-agnostic billing

`detect_provider()` reads the profile's `hosting` entry, or failing that the rest of the
profile, and picks a provider:

| Provider | Region | Example services in the prompt |
|---|---|---|
| AWS (default) | `ap-south-1` | EC2, RDS, S3, CloudFront, CloudWatch… |
| Azure | `centralindia` | Virtual Machines, Azure Database for PostgreSQL, Blob Storage, Azure Monitor… |
| GCP | `asia-south1` | Compute Engine, Cloud SQL, Cloud Storage, Cloud CDN, Cloud Monitoring… |

The design decisions behind this structure are listed under
[Architecture → Key design decisions](#key-design-decisions).

---

## Configuration

Set these in `.env` (see [`.env.example`](.env.example)):

| Variable | Default | Description |
|---|---|---|
| `LLM_PROVIDER` | auto-detected | `huggingface` or `openai`. If unset, OpenAI is used when only `OPENAI_API_KEY` is set |
| `HF_TOKEN` | *(required for Hugging Face)* | Hugging Face access token |
| `HF_MODEL` | `meta-llama/Meta-Llama-3-8B-Instruct` | Any chat model available through HF Inference Providers |
| `HF_PROVIDER` | `auto` | Inference provider routing (`auto`, `novita`, `together`, …) |
| `OPENAI_API_KEY` | *(required for OpenAI)* | OpenAI API key |
| `OPENAI_MODEL` | `gpt-4o-mini` | Any OpenAI chat model, for example `gpt-4.1` |
| `OPENAI_BASE_URL` | *(OpenAI)* | Optional OpenAI-compatible endpoint, for example a local Ollama server at `http://localhost:11434/v1` |
| `LLM_TEMPERATURE` | `0.2` | Low values give more consistent JSON |
| `LLM_MAX_TOKENS` | `4096` | Maximum tokens generated per call |
| `LLM_MAX_RETRIES` | `2` | Retries after an invalid response (3 attempts in total) |
| `LLM_TIMEOUT_SECONDS` | `120` | HTTP timeout per request |
| `OUTPUT_DIR` | `data` | Artifact folder |

Hugging Face models that handle this task well, if the default is unavailable on your
account: `meta-llama/Llama-3.1-8B-Instruct`, `meta-llama/Llama-3.3-70B-Instruct`,
`Qwen/Qwen2.5-72B-Instruct`.

With OpenAI, requests use **JSON mode** (`response_format: json_object`), so the API itself
guarantees syntactically valid JSON. Schema and business-rule validation still run on top.
If a model rejects a custom `temperature` (some reasoning models do), the client retries
once with the default and remembers that for later calls.

---

## Testing

The test suite runs **fully offline**: a scripted `FakeLLMClient` stands in for the
model, and a fake SDK stands in for OpenAI, so no token or key is needed.

```bash
pip install -r requirements-dev.txt
python -m pytest
```

```
..................................................                       [100%]
50 passed
```

Coverage includes:

- JSON extraction from fenced or chatty responses
- The retry loop, including the errors being sent back to the model
- The clear failure after the last attempt
- Profile normalisation
- Provider detection
- Billing category, month and budget rules
- Cost arithmetic, including multi-month averaging and the no-budget case
- Recommendation reconciliation and the multi-cloud and known-service rules
- The savings summary
- The end-to-end pipeline, including profile re-use
- HTML export, including escaping
- Backend selection from `.env`, OpenAI JSON mode, the temperature fallback, and
  truncated or empty replies

---

## Sample artifacts

[`samples/`](samples) contains three complete example runs. Each folder holds the input
`project_description.txt`, the generated `project_profile.json`, `mock_billing.json`
and `cost_optimization_report.json`, and an `exports/` folder with the JSON and HTML
reports. They were generated with OpenAI `gpt-4.1`; every step passed validation on
the first attempt.

| Folder | Scenario | Result |
|---|---|---|
|---|---|
| `ecommerce_analysis/` | E-commerce analytics on AWS, ₹3,000/month (from the assignment) | ₹3,226/month, over budget by ₹226 |
| `food_delivery/` | Food delivery app, ₹50,000/month, no provider stated, so AWS (from the assignment appendix) | ₹33,380/month, within budget |
| `edtech_gcp/` | Learning platform on Google Cloud, ₹1.2 lakh/month (shows GCP billing) | ₹97,450/month, within budget |

To regenerate a sample:

```bash
python cost_optimizer.py --run samples/food_delivery/project_description.txt --output-dir samples/food_delivery
```

This writes `project_profile.json`, `mock_billing.json`, `cost_optimization_report.json`
and `exports/` (JSON + HTML) next to the description.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `HF_TOKEN is not set` / `OPENAI_API_KEY is not set` | Create `.env` from `.env.example` and add a token or key |
| `401` / `403` from Hugging Face | Token needs the "Make calls to Inference Providers" permission; for Llama models, accept the model licence on its Hugging Face page |
| `Model ... is not supported by provider` | Set `HF_PROVIDER` to a provider that serves the model, or change `HF_MODEL` (see [Configuration](#configuration)) |
| `The LLM returned an invalid ... after 3 attempts` | Run again (output varies between runs), raise `LLM_MAX_RETRIES`, or try a larger model. The raw responses are in `data/optimizer.log` |
| `401` / `429` from OpenAI | Check the key is valid and the account has credit; `429` also means rate limiting, so wait and retry |
| `hit the token limit` | Raise `LLM_MAX_TOKENS` in `.env` |
| Garbled box characters in an old `cmd.exe` | Use Windows Terminal, or run `chcp 65001` first |

---

## Limitations

- Billing data is **synthetic**. It is realistic in shape and scale but is not a real
  pricing quote.
- Savings estimates come from the LLM. They are capped by real billing figures but are
  not verified against provider price lists.
- Currency conversions in the profile prompt use fixed approximate rates.

---

## Tools Used

In line with the assignment's AI usage policy:

- **Claude Code (Anthropic, Claude Opus 5.5)**: AI coding assistant used to help design
  the architecture, write the code, tests and documentation, and review the
  implementation. All code has been read and understood by the author.
- **LLMs used at runtime** for profile extraction, billing generation and recommendations:
  - **OpenAI API** with `gpt-4.1`, used to generate the sample artifacts in `samples/`.
  - **Hugging Face Inference API** with `meta-llama/Meta-Llama-3-8B-Instruct`: the
    default backend recommended by the assignment.
- **Libraries:** `huggingface_hub` and `openai` (LLM clients), `jsonschema` (validation),
  `python-dotenv` (configuration), `rich` (terminal UI), `pytest` (tests).
