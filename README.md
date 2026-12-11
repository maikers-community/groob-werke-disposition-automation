# VariantPilot, a disposition agent

**Hackathon Challenge 1:** New material numbers, variants, master data and price.

Give VariantPilot a new part. The agent looks for duplicates, finds the part it descends from, derives the master data, plans it, prices it and builds the SAP proposal. What the data can't answer goes to a person. The agent proposes, a person releases.

![VariantPilot web demo](docs/screenshot.png)

## Demo
A 30-second run through the decisions and the release in the web demo, recorded before the **Run the agent** button and the agent inbox were added: catch a near-duplicate, match a new shaft to its parent, make the three open decisions, check planning and price, and release the SAP proposal.

The drawing shows the new part over its parent, with dimensions and a list of what changed. The button at the top right always leads to the next open decision, then to the release.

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
2. Click **Release proposal**. You get a proposal ID and can download the result as JSON or CSV.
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
- Proposal values come only from the tools. If the agent's text contains a number that no tool returned, the text is rejected.
- Tool inputs are checked, and the part can't be changed along the way.
- A run has at most 12 steps. If the model fails, stops early or runs out of steps, the offline agent finishes the part and the trace says so.

## The problem
A manufacturer releases about 1,000 new part numbers a day, and almost all of them are variants of parts that already exist. The ERP treats each one as a blank slate. Text search can't see geometry, so duplicates get created, parent lineage is lost, and master data, planning parameters and prices are re-derived by hand every time, by different people, with different results.

## Our solution
VariantPilot sits between CAD check-in and SAP release. There is no parallel database. These are the methods behind the agent's tools.

1. **Geometric parent and duplicate detection.** Parts are matched on shape (envelope, bore-to-size ratio, bore depth, hole pattern), not on description. If geometry is ≥98.5% identical and material and tolerance are the same, creation is blocked and the existing number is reused. Below about 70% the part is routed as a new design.
2. **Three buckets for every attribute.**
   - *Auto-inherit*: copied silently from the parent (unit, procurement type, plant, MRP controller, classification, and material group and vendor when the material is unchanged).
   - *Delta-derive*, with the reasoning shown: number, description, weight (density × volume), routing times, lead time, MRP type, lot size, safety stock, reorder point and price.
   - *Human-decide*, only when the data can't answer: a new vendor after a material swap, a tolerance/material combination never produced before, comparable parts that disagree on demand, a price move of more than 35%, or a likely duplicate.
3. **Planning parameters from comparable parts.** Demand is the similarity-weighted median of the 5 closest parts. Lot size is EOQ using the part's own setup cost. Safety stock is 1.65 × σ × √(lead time). The MRP type (reorder point vs MRP) comes from demand level and variability. Lead time is the parent's real goods-receipt median plus the modelled change in raw-material and run time.
4. **Context-aware delta pricing.** Price = parent price + cost deltas, valued at the parent's realised markup. Bore cost depends on material machinability × tolerance × depth ratio *together*: peck and gun drilling, reaming and honing, and tight tolerances costing more in hard, deep bores. Setup is amortised over the lot, and inspection and the raw blank are costed. The web demo shows a heatmap of how far flat per-feature rates are wrong.
5. **SAP fit.** The output is a `BAPI_MATERIAL_SAVEDATA`-shaped payload (HEADDATA, CLIENTDATA, PLANTDATA, VALUATIONDATA) plus a derivation log. Release is blocked while decisions are open. If an answer hands the work on, for example to costing or sourcing, the proposal goes on hold and those fields stay empty.
6. **Business impact calculator.** Enter duplicate rate, minutes saved, hourly rate and cost per duplicate to see annual impact in the company's own terms.

## Walkthrough
Deep, tight bore in 42CrMo4: parent ranking, 3-bucket master record and the three decisions that reach a person.

![VariantPilot full walkthrough](docs/screenshot-full.png)

It works on a phone too:

<img src="docs/screenshot-phone.png" alt="VariantPilot on a phone" width="320">

## Run it

There are two ways to run VariantPilot. Use the web demo to try it; use the Python version to see or change the code.

| | Web demo | Python version |
|---|---|---|
| What it is | The full demo in one file | The agent in Python, offline or with a language model, with a Streamlit app and a command line. Its engine is simpler than the web demo's. It has its own made-up parts, so numbers and prices differ |
| You need | A web browser | Python 3.9 or newer |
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

You need 3.9 or newer. If the command isn't found, install Python from [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH** in the installer.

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
pip install -r requirements.txt
```

Windows (PowerShell):
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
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

To stop the app, press **Ctrl+C** in the terminal.

**4b. Or run the agent in the terminal.**

```bash
python agent_cli.py --example variant
python agent_cli.py --inbox 25
```

The first command prints each step for one part. The examples are `duplicate`, `variant`, `swap` and `new`. The second works through 25 requests and prints them sorted by result, with the open questions.

`python demo_cli.py` still prints the engine's raw results for three parts as JSON, without the agent.

### Connect a language model
This is optional. The agent works with any server that offers the OpenAI chat completions API with tool calls, such as OpenAI, Azure or a local model.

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

   For example, for a local model in [Ollama](https://ollama.com) that supports tool calls:

   ```bash
   VP_LLM_MODEL=qwen3
   VP_LLM_BASE_URL=http://localhost:11434/v1
   ```

3. Run the agent as in step 4. It now says **Live** and the model's name instead of **Offline agent**.

With a hosted model, the part data goes to that provider, and they may charge for it. The inbox stays offline because a queue takes many calls. In the terminal, add `--live` to use the model there too, or `--offline` to ignore it. Keep `.env` to yourself; git ignores it.

**Run the tests**

```bash
python -m unittest discover tests
```

They cover the guardrails and the live agent, using a small mock server instead of a real model.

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

## Data
All catalogue data (parts, vendors, prices, demand) is synthetic and generated from a fixed seed. In production, the catalogue and CAD descriptors come from PLM/SAP, and proposals go back through BAPI/IDoc after a person releases them.
