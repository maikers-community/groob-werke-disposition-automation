# VariantPilot: pre-release part lineage, master data and delta pricing

**Hackathon Challenge 1:** New material numbers, variants, master data and price.

![VariantPilot web demo](docs/screenshot.png)

## Demo
A 30-second run through the web demo: catch a near-duplicate, match a new shaft to its parent, make the three open decisions, check planning and price, and release the SAP proposal.

The drawing shows the new part over its parent, with dimensions and a list of what changed. The button at the top right always leads to the next open decision, then to the release.

![VariantPilot demo recording](docs/demo.gif)

[Sharper MP4 version](docs/demo.mp4)

## How to test it
You need a computer with a web browser. There is nothing to install.

1. On this page, click the green **Code** button, then **Download ZIP**.
2. Unzip the file.
3. Open the folder and double-click `web_demo.html`. It opens in your browser.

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

## The problem
A manufacturer releases about 1,000 new part numbers a day, and almost all of them are variants of parts that already exist. The ERP treats each one as a blank slate. Text search can't see geometry, so duplicates get created, parent lineage is lost, and master data, planning parameters and prices are re-derived by hand every time, by different people, with different results.

## Our solution
VariantPilot sits between CAD check-in and SAP release. It proposes; a person releases. There is no parallel database.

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
| What it is | The full demo in one file | A simpler version of the same idea in Python, with a Streamlit app and a command-line demo. It has its own made-up parts, so numbers and prices differ from the web demo |
| You need | A web browser | Python 3.9 or newer |
| Install | Nothing | Two packages, usually a few minutes |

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

Your browser opens at http://localhost:8501. If it doesn't, open the **Local URL** shown in the terminal. Pick an example in the sidebar or move the sliders. For a variant, the tabs show the parent match, the three-bucket master record, planning, price and the SAP payload. A duplicate or a completely new design shows a message instead. The business impact calculator is at the bottom. To stop the app, press **Ctrl+C** in the terminal.

**4b. Or run the command-line demo.**

```bash
python demo_cli.py
```

It runs three scripted parts and prints the full result for each as JSON: a duplicate that gets blocked, a larger bore with a tighter tolerance, and a material swap to stainless.

**Troubleshooting**
- `pip` or `streamlit` not found: the virtual environment isn't active. Run the `activate` line from step 3 again.
- On Windows, `Activate.ps1` is blocked: run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.
- The app isn't at port 8501: if that port is busy, Streamlit uses the next free one, such as 8502. Open the **Local URL** shown in the terminal.

## Files
| File | What it is |
|---|---|
| `web_demo.html` | Self-contained interactive demo: part drawing, parent ranking, 3-bucket record, planning, price build-up, bore cost heatmap, release step with JSON/CSV download, business impact |
| `index.html` | Opens `web_demo.html`, so the folder can be hosted as a website |
| `engine.py` | Python engine: catalogue, similarity, comparables-based planning, cost model, 3-bucket derivation, BAPI payload |
| `app.py` | Streamlit UI on top of the engine: Match, Record, Plan, Price and SAP tabs |
| `demo_cli.py` | Scripted scenarios |

## Data
All catalogue data (parts, vendors, prices, demand) is synthetic and generated from a fixed seed. In production, the catalogue and CAD descriptors come from PLM/SAP, and proposals go back through BAPI/IDoc after a person releases them.
