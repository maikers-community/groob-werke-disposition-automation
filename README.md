# VariantPilot, a disposition agent

**Hackathon Challenge 1:** New material numbers, variants, master data and price.

Give VariantPilot a new part. The agent looks for duplicates, finds the part it descends from, derives the master data, plans it, prices it and builds the SAP proposal. What the data can't answer goes to a person. The agent proposes, a person releases.

The Python app now includes validated CSV/JSON imports, durable workflows, revision-checked approvals, optional OIDC roles, and an evaluation runner. See [pilot setup and limits](docs/pilot-readiness.md) and the [three-minute judging walkthrough](docs/judging-demo.md). The standalone HTML remains an illustrative offline demo with its own synthetic engine.

![The agent's steps for one part, ending at two decisions for a person](docs/screenshot.png)

## Demo
A 33-second run through the web demo: the agent works through a material swap step by step and stops at two decisions. A person answers them and releases the proposal. Then the agent sorts an inbox of 25 requests.

![VariantPilot demo recording](docs/demo.gif)

[Sharper MP4 version](docs/demo.mp4)

## How to test it
You need a computer with a web browser. There is nothing to install.

1. On this page, click the green **Code** button, then **Download ZIP**.
2. Unzip the file.
3. Open the folder and double-click `web_demo.html`. It opens in your browser.

### Watch the agent
1. Pick an example at the top and click **Run the agent**. The steps appear one by one: the tool it used, why, and what came back.
2. At the end, the agent says what needs you. Click **Go to the decisions**, answer them, then release the proposal yourself.
3. Further down, under **Agent inbox**, click **Run the agent on all 25**. It sorts 25 requests into duplicates, ready to release, waiting on you and new designs. Click **Open** on any of them to load it.

The web demo replays a fixed sequence of tools on your device. To let a language model choose the steps, use the Python version, see [Connect a language model](#connect-a-language-model).

### What to try
Click each example at the top of the demo and compare it with this table.

| Example | What you should see |
|---|---|
| Larger bore | A variant of part 400110, with one decision about annual demand |
| Material swap to stainless | The same shape as part 400174, with two decisions: the supplier and a price 108% above the parent |
| Near-duplicate | A warning that part 400202 already exists. Choose to reuse it and no new number is created |
| Deep, tight bore in 42CrMo4 | A variant of part 400146, with three decisions: supplier, routing and heat treatment |
| Longer shaft, more holes | A variant of part 400138 that is ready to release, with nothing to decide |
| Unfamiliar geometry | No reliable parent, with four decisions |

Then go through one example from start to finish:

1. Click **Next decision** and choose an answer. Repeat until no decisions are open.
2. Enter your name in the SAP proposal section, then click **Release proposal**. You get a unique proposal ID and can download JSON or CSV. The name is a demo label, not authentication; official material numbers remain pending SAP allocation.
3. Change an answer to one that hands the work on, such as "Send to costing for review". The button becomes **Put on hold**, and the proposal waits instead of being released.

Also try your own part: change the material, the bore or any other value, and watch the drawing, price and decisions update. A size that can't be made, such as a bore wider than the part, shows a message instead of a price.

All parts, prices and suppliers are made up, and nothing is sent to a real SAP system.

### Found a problem?
[Open an issue](https://github.com/maikers-community/groob-werke-disposition-automation/issues/new) and say which example or values you used, what you expected and what happened. A screenshot helps. You need a GitHub account for this.

Want to run the Python version? Follow the step-by-step guide in [Run it](#run-it).

## How the agent works
The agent works in a loop: choose a tool, read the result, choose the next one. Each step is recorded with the reason, the tool, its input, the result and the time it took.

| Tool | What it does |
|---|---|
| `search_similar_parts` | Ranks existing parts by shape |
| `check_duplicate` | Checks whether the same part already exists |
| `derive_master_record` | Carries over and derives the master data, and lists what the data can't answer |
| `propose_planning` | Proposes MRP type, lot size, lead time and stock from comparable parts |
| `price_variant` | Prices the differences from the parent |
| `request_human_decision` | Puts a question in the human inbox |
| `build_sap_proposal` | Builds the proposal as `DRAFT`, or as `ON_HOLD` while questions are open |

A duplicate stops the run, and the agent recommends the existing number. Without a reliable parent, the part goes to engineering as a new design.

**Two ways to choose the steps**
- **Offline agent** (the default): a fixed planner that goes through the tools in order and reacts to the results. It needs no API key, and nothing leaves your computer.
- **Live agent**: a language model chooses the steps. See [Connect a language model](#connect-a-language-model).

**Guardrails.** These are enforced in code, so they hold whatever a language model says:
- The agent can't release anything. No tool does that, and a release needs a person's name.
- The agent can't answer its own questions. A proposal can't be built until every open question is in the human inbox, and open fields stay empty.
- Proposal values and decision-critical explanations come from structured tool results. Model-authored prices, release claims and known-question wording are not trusted as facts, even if their numbers occur elsewhere in the input.
- Tool inputs are checked, and the part can't be changed along the way.
- Each planner gets at most 12 steps. Model calls default to a 30-second timeout, with a 90-second budget checked between calls. If the model fails, stops early or runs out of budget, the offline agent takes over and the trace says so.
- Backend validation rejects impossible geometry regardless of which interface supplied it. Released Python proposals have immutable saved revisions; stale concurrent decisions are refused.

## The problem
A manufacturer releases about 1,000 new part numbers a day, and almost all of them are variants of parts that already exist. The ERP treats each one as a blank slate. Text search can't see geometry, so duplicates get created, parent lineage is lost, and master data, planning parameters and prices are re-derived by hand every time, by different people, with different results.

## Our solution
VariantPilot models the workflow between CAD check-in and SAP release. Python stores proposal history locally; an eventual integration keeps SAP as the material master. These are the methods behind the agent's tools.

1. **Geometric parent and duplicate detection.** Parts are ranked using geometric descriptors rather than descriptions. In Python, only exact supported dimensions, material and tolerance block creation; near matches at ≥98.5% raise a human identity review. The parent threshold is 72% in Python and 70% in the illustrative web demo. Full drawing/revision identity is not established by these descriptors.
2. **Three buckets for every attribute.**
   - *Auto-inherit*: copied silently from the parent (unit, procurement type, plant, MRP controller, classification, and material group and vendor when the material is unchanged).
   - *Delta-derive*, with the reasoning shown: number, description, weight (density × volume), routing times, lead time, MRP type, lot size, safety stock, reorder point and price.
   - *Human-decide*, only when the data can't answer: a new vendor after a material swap, a tolerance/material combination never produced before, comparable parts that disagree on demand, a price move of more than 35%, or a likely duplicate.
3. **Planning parameters from comparable parts.** Demand is the similarity-weighted median of the 5 closest parts. Lot size is EOQ using the part's own setup cost. Safety stock is 1.65 × σ × √(lead time). The MRP type (reorder point vs MRP) comes from demand level and variability. Lead time is the parent's real goods-receipt median plus the modelled change in raw-material and run time.
4. **Context-aware delta pricing.** Price = parent price + cost deltas, valued at the parent's realised markup. Bore cost depends on material machinability × tolerance × depth ratio *together*: peck and gun drilling, reaming and honing, and tight tolerances costing more in hard, deep bores. Setup is amortised over the lot, and inspection and the raw blank are costed. The web demo shows a heatmap of how far flat per-feature rates are wrong.
5. **SAP-oriented proposals.** The output contains `BAPI_MATERIAL_SAVEDATA`-shaped sections plus a derivation log. It is not a ready-to-execute SAP transaction. Official material numbers remain pending allocation and exports state `NOT_SENT`. Open or deferred decisions prevent release and leave affected fields empty.
6. **Business impact calculator.** Enter duplicate rate, minutes saved, hourly rate and cost per duplicate to see annual impact in the company's own terms.

## Walkthrough
Deep, tight bore in 42CrMo4: the agent's steps, parent ranking, 3-bucket master record, the three decisions that reach a person, and the agent inbox.

![VariantPilot full walkthrough](docs/screenshot-full.png)

It works on a phone too:

<img src="docs/screenshot-phone.png" alt="VariantPilot on a phone" width="320">

## Run it

There are two ways to run VariantPilot. Use the web demo to try it; use the Python version to see or change the code.

| | Web demo | Python version |
|---|---|---|
| What it is | The full demo in one file | The agent in Python, offline or with a language model, with a Streamlit app and a command line. Its engine is simpler than the web demo's. It has its own made-up parts, so numbers and prices differ |
| You need | A web browser | Python 3.13 for the tested dependency snapshot |
| Install | Nothing | Three packages, usually a few minutes |

### Option 1: Web demo (no install)
1. Click the green **Code** button at the top of this page, then **Download ZIP**, and unzip it.
2. Double-click `web_demo.html`. It opens in your default browser and works offline.

Steps for testing it are in [How to test it](#how-to-test-it).

### Option 2: Python version

**1. Check that Python is installed.** Open a terminal (Mac: the Terminal app; Windows: PowerShell) and run:

```bash
python3 --version     # Mac and Linux
python --version      # Windows
```

Use Python 3.13 for the tested dependency snapshot. If the command isn't found, install Python from [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH** in the installer.

**2. Get the code.** Either download the ZIP as in Option 1, or clone it:

```bash
git clone https://github.com/maikers-community/groob-werke-disposition-automation.git
```

Then move into the folder (use the unzipped folder's name if you downloaded the ZIP):

```bash
cd groob-werke-disposition-automation
```

**3. Create a virtual environment and install the packages.** This keeps them separate from the rest of your computer.

Mac and Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
```

Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.lock
```

Your prompt now starts with `(.venv)`. When you open a new terminal later, move into the folder and run only the `activate` line again before step 4.

**4a. Start the interactive app.**

```bash
streamlit run app.py
```

The first time, Streamlit may ask for your email address. Leave it empty and press **Enter**; the app doesn't start until you do.

Your browser opens at http://localhost:8501. If it doesn't, open the **Local URL** shown in the terminal. Pick an example in the sidebar or move the sliders, then:
- **Agent**: click **Run agent** and watch the steps. Enter your name, answer the questions, then click **Release**. You can download the SAP JSON at any time.
- **Agent inbox**: click **Work through the queue** to sort 25 requests, then open any of them.
- **All derived values**: the full record, planning, price and SAP payload without the agent.
- **Import requests**: upload CSV/JSON descriptors and optionally a historical catalogue; processing uses the shared Python engine offline.
- **Saved workflows**: resume persisted decisions, release a reviewed proposal, and export revision history after a restart.

The default local store is `.variantpilot/workflows.sqlite3`. Typed names are demo attribution. For authenticated access, configure the OIDC provider and server-side reviewer/approver lists described in [pilot setup](docs/pilot-readiness.md).

To stop the app, press **Ctrl+C** in the terminal.

**4b. Or run the agent in the terminal.**

```bash
python agent_cli.py --example variant
python agent_cli.py --inbox 25
python agent_cli.py --file examples/requests.csv --json --offline --db .variantpilot/workflows.sqlite3
python evaluate.py examples/evaluation.synthetic.json
```

The first command prints each step for one part. The examples are `duplicate`, `variant`, `swap` and `new`. The second works through 25 requests and prints them sorted by result, with the open questions.

`python demo_cli.py` still prints the engine's raw results for three parts as JSON, without the agent.

### Connect a language model
This is optional. The agent works with OpenAI, and with any other server that offers the OpenAI chat completions API with tool calls, such as Azure or a local model.

1. Copy the example settings. On Windows, use `copy` instead of `cp`.

   ```bash
   cp .env.example .env
   ```

2. Open `.env` and fill it in:

   | Setting | What to enter |
   |---|---|
   | `VP_LLM_MODEL` | The model's name. Required |
   | `VP_LLM_API_KEY` | Your API key. A local server usually needs none |
   | `VP_LLM_BASE_URL` | The server address. Leave it empty for OpenAI itself |

   For example, for OpenAI:

   ```bash
   VP_LLM_MODEL=your-enabled-model
   VP_LLM_API_KEY=your-key
   ```

   For a local model in [Ollama](https://ollama.com) that supports tool calls:

   ```bash
   VP_LLM_MODEL=qwen3
   VP_LLM_BASE_URL=http://localhost:11434/v1
   ```

3. Run the agent as in step 4. It now says **Live** and the model's name instead of **Offline agent**.

With a hosted model, the part data goes to that provider, and they may charge for it. The inbox stays offline because a queue takes many calls. In the terminal, add `--live` to use the model there too, or `--offline` to ignore it. Keep `.env` to yourself; git ignores it.

**Run the tests**

```bash
python -m unittest discover -s tests -v
python evaluate.py examples/evaluation.synthetic.json
```

These cover the engine, agent guardrails, approval roles, persistence, concurrent revisions, backup/reload, imports, evaluation, and Streamlit workflows. Provider behavior is tested with a mock server; it does not certify real-model compatibility or output quality. The included evaluation cases are public synthetic regressions, not a customer benchmark.

Run the browser regressions separately:

```bash
pip install -r requirements-browser.txt
python -m playwright install chromium --only-shell
python -m unittest discover -s browser_tests -v
```

GitHub Actions is configured to run Python checks on Linux/macOS and the offline Chromium workflow checks on pushes and pull requests. `requirements.lock` records exact runtime versions; `requirements.txt` is the compatible update input. Review dependency changes and rerun the suites when updating the snapshot.

**Troubleshooting**
- `pip` or `streamlit` not found: the virtual environment isn't active. Run the `activate` line from step 3 again.
- On Windows, `Activate.ps1` is blocked: run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.
- The trace says the offline agent took over: the model couldn't be used or stopped early. The note gives the reason. Check the three settings in `.env`, and that the model supports tool calls.
- The app isn't at port 8501: if that port is busy, Streamlit uses the next free one, such as 8502. Open the **Local URL** shown in the terminal.

## Files
| File | What it is |
|---|---|
| `web_demo.html` | Self-contained interactive demo: part drawing, parent ranking, 3-bucket record, planning, price build-up, bore cost heatmap, agent run, agent inbox, release step with JSON/CSV download, business impact |
| `index.html` | Opens `web_demo.html`, so the folder can be hosted as a website |
| `engine.py` | Python engine: catalogue, similarity, comparables-based planning, cost model, 3-bucket derivation, BAPI payload |
| `agent.py` | The agent: tools, offline and live planners, guardrails, trace and inbox |
| `agent_cli.py` | Runs the agent in the terminal |
| `app.py` | Streamlit app: agent, agent inbox and all derived values |
| `demo_cli.py` | Raw engine results for three parts |
| `.env.example` | Settings for a language model |
| `tests/` | Tests for the agent |
| `storage.py`, `workflow_cli.py` | SQLite workflows, immutable revision history, optimistic concurrency and backups |
| `access.py` | Demo attribution and server-verified OIDC approval roles |
| `data_io.py`, `evaluate.py` | Validated imports and labelled evaluation tooling |
| `examples/` | Synthetic import and evaluation fixtures |
| `browser_tests/` | Offline Chromium workflow, export, validation and mobile-layout tests |

## Data
The bundled catalogue (parts, vendors, prices, demand) is synthetic and generated from a fixed seed. Imported data is supplied by the operator. There is no implemented PLM/CAD ingestion or SAP write-back connector. A real pilot still needs permitted manufacturer data, held-out evaluation, configured identity, deployment checks, and a sandbox-tested SAP adapter; see [the readiness boundary](docs/pilot-readiness.md#external-work-still-needed-before-operational-deployment).
