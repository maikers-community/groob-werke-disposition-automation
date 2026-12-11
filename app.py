import json
import time

import pandas as pd
import streamlit as st

from agent import (NOTE, OUTCOME_LABELS, READY, DispositionAgent, backend_from_settings, field_label, run_inbox,
                   sample_inbox)
from engine import CATALOGUE, MATERIAL_PROPS, TOLERANCE_MULTIPLIER, derive_variant_record

st.set_page_config(page_title="VariantPilot", layout="wide")

PRESETS = {
    "Larger bore, tight IT7 tolerance": (120.0, 80.0, 15.0, 14.0, 15.0, "AL6061", "IT7"),
    "Duplicate of MAT-44812": (120.0, 80.0, 15.0, 10.0, 15.0, "AL6061", "ISO2768-m"),
    "Material swap to stainless 1.4301": (120.0, 80.0, 15.0, 12.0, 15.0, "STEEL-1.4301", "ISO2768-m"),
    "Completely new geometry": (450.0, 320.0, 110.0, 65.0, 90.0, "STEEL-C45", "IT6"),
}

LABELS = {
    "base_unit": "Base unit",
    "procurement_type": "Procurement type",
    "material_group": "Material group",
    "preferred_vendor": "Preferred vendor",
    "vendor": "Vendor",
    "material_number": "Material number",
    "description": "Description",
    "net_weight_kg": "Net weight (kg)",
    "planned_delivery_time_days": "Planned delivery time (days)",
    "mrp_type": "MRP type",
    "lot_size": "Lot sizing",
    "lot_qty": "Lot quantity",
    "estimated_standard_price_eur": "Standard price (EUR)",
    "safety_stock": "Safety stock",
    "reorder_point": "Reorder point",
    "quality_inspection_plan": "Quality inspection plan",
    "price_review": "Price review",
    "parent_price_eur": "Parent price",
    "realised_markup": "Realised markup",
    "setup_per_piece": "Setup per piece",
}
PLANNING = ("planned_delivery_time_days", "mrp_type", "lot_size", "lot_qty", "safety_stock", "reorder_point")


def label(key: str) -> str:
    return LABELS.get(key, key.replace("_", " ").capitalize())


def table(rows, **kwargs):
    # Text columns keep mixed values (numbers and codes) readable in one column.
    st.dataframe(pd.DataFrame(rows).astype(str), hide_index=True, **kwargs)


# Sidebar: the incoming part
with st.sidebar:
    st.header("New part")
    st.write(
        "Pick an example or set the values from the CAD model. Then run the agent on it."
    )
    preset = st.selectbox("Example", list(PRESETS))
    d = PRESETS[preset]
    # Keys include the example, so switching examples always loads its own values.
    length_mm = st.slider("Length (mm)", 50.0, 500.0, d[0], 5.0, key=f"{preset} length")
    width_mm = st.slider("Width (mm)", 30.0, 400.0, d[1], 5.0, key=f"{preset} width")
    height_mm = st.slider("Height (mm)", 5.0, 150.0, d[2], 1.0, key=f"{preset} height")
    bore_diameter_mm = st.slider("Bore diameter (mm)", 2.0, 100.0, d[3], 1.0, key=f"{preset} bore diameter")
    bore_depth_mm = st.slider("Bore depth (mm)", 5.0, 150.0, d[4], 1.0, key=f"{preset} bore depth")
    mat_keys = list(MATERIAL_PROPS)
    material_grade = st.selectbox("Material", mat_keys, index=mat_keys.index(d[5]), key=f"{preset} material")
    tol_keys = list(TOLERANCE_MULTIPLIER)
    tolerance_class = st.selectbox("Tolerance", tol_keys, index=tol_keys.index(d[6]), key=f"{preset} tolerance")

part = {
    "length_mm": length_mm,
    "width_mm": width_mm,
    "height_mm": height_mm,
    "bore_diameter_mm": bore_diameter_mm,
    "bore_depth_mm": bore_depth_mm,
    "material_grade": material_grade,
    "tolerance_class": tolerance_class,
}

st.title("VariantPilot, a disposition agent")
st.write("The agent works through a new part, proposes the SAP record and asks a person what the data can't answer. "
         "It never releases anything itself.")


def part_error():
    if bore_diameter_mm >= min(length_mm, width_mm):
        return "The bore must be smaller than the part's length and width. Reduce the bore diameter."
    if bore_depth_mm > height_mm:
        return f"The bore can't be deeper than the part ({height_mm:g} mm). Reduce the bore depth."
    return None


def show_step(step):
    if step.tool == NOTE:
        st.warning(step.summary)
        return
    with st.container(border=True):
        st.markdown(f"**{step.number}. `{step.tool}`**")
        if step.thought:
            st.write(step.thought)
        (st.write if step.ok else st.warning)(step.summary)
        with st.expander(f"Details, {step.duration_ms:g} ms"):
            st.json(step.args)


def show_result_of(run, key):
    """The agent's conclusion, the questions for a person, and the release. Used for one part and for the inbox."""
    st.subheader(OUTCOME_LABELS[run.outcome])
    st.write(run.explanation)
    if run.proposal is None:
        return
    released = run.proposal["status"] == "RELEASED"
    person = st.text_input("Your name", key=f"{key} person", disabled=released,
                           help="Answers and the release are recorded with the name of the person who made them.")
    if not person.strip() and not released:
        st.caption("Enter your name to answer questions or release the proposal.")
    if run.inbox:
        st.subheader("Questions for a person")
    for d in run.inbox:
        with st.container(border=True):
            st.markdown(f"**{d.question}**")
            st.caption(d.reason)
            for i, option in enumerate(d.options):
                chosen = d.answer == option["label"]
                if st.button(("✓ " if chosen else "") + option["label"], key=f"{key} {d.field} {i}", type="primary" if chosen else "secondary",
                             disabled=released or not person.strip()):
                    run.answer(d.field, option["label"], person)
                    st.rerun()
            if d.answer:
                st.caption(f"Answered by {d.answered_by}.")
    st.subheader("Proposal")
    if released:
        st.success(f"{run.proposal['proposal_id']} was released by {run.proposal['released_by']}.")
    elif run.proposal["open_questions"]:
        n = len(run.proposal["open_questions"])
        st.info(f"On hold: {n} question{'s' if n != 1 else ''} still open. Open fields stay empty in the SAP file.")
    elif run.proposal["on_hold_with"]:
        st.info(f"On hold with {', '.join(run.proposal['on_hold_with'])}. It can be released once they have answered.")
    else:
        st.info("Nothing is open. A person can release it.")
    c1, c2 = st.columns(2)
    if not released and c1.button("Release", type="primary", key=f"{key} release",
                                  disabled=run.outcome != READY or not person.strip()):
        run.release(person)
        st.rerun()
    c2.download_button("Download SAP JSON", json.dumps(run.proposal, indent=2, ensure_ascii=False),
                       f"{run.proposal['proposal_id']}.json", "application/json", key=f"{key} json")


def show_agent():
    backend = backend_from_settings()
    st.caption(f"**{backend.label}**. " + (
        "A language model chooses the steps. Part data goes to the server you set up." if backend.name == "live" else
        "A fixed planner chooses the steps. It needs no API key and nothing leaves this computer."))
    problem = part_error()
    if problem:
        st.error(problem)
        return
    st.write(f"Part from the sidebar: {length_mm:g} × {width_mm:g} × {height_mm:g} mm, bore {bore_diameter_mm:g} mm, "
             f"{bore_depth_mm:g} mm deep, {material_grade}, {tolerance_class}.")
    start = st.button("Run agent", type="primary")
    if start:
        st.session_state.pop("run", None)
        agent = DispositionAgent(backend)
        run = agent.start(part)
        with st.spinner("The agent is working"):
            for step in agent.stream(run):
                show_step(step)
                if backend.name == "offline":
                    time.sleep(0.5)  # the offline planner is too fast to follow otherwise
        st.session_state.update(run=run, run_part=part, run_id=st.session_state.get("run_id", 0) + 1)
        st.rerun()
    run = st.session_state.get("run")
    if run and st.session_state.run_part == part:
        st.caption(f"Run by: {run.mode}")
        for step in run.steps:
            show_step(step)
        show_result_of(run, f"run {st.session_state.run_id}")
    elif run:
        st.info("The part has changed since the last run. Run the agent again.")


def show_inbox():
    st.write("The agent works through a queue of new part requests and sorts them, so people only see the ones that "
             "need them. The requests are made up.")
    n = st.slider("Requests", 5, 200, 25, 5)
    if st.button("Work through the queue", type="primary"):
        st.session_state.triage = run_inbox(sample_inbox(n))
        st.session_state.triage_id = st.session_state.get("triage_id", 0) + 1
    result = st.session_state.get("triage")
    if not result:
        return
    items = result["items"]
    st.caption(f"{result['total']} requests worked through in {result['seconds']:.2f} s by the offline agent. "
               "The queue always runs offline here, because a language model would need many calls.")
    shown = [k for k in OUTCOME_LABELS if result["counts"][k]]
    now = {k: sum((i["run"].outcome if i["run"] else i["outcome"]) == k for i in items) for k in OUTCOME_LABELS}
    for col, k in zip(st.columns(len(shown)), shown):
        col.metric(OUTCOME_LABELS[k], now[k])

    def state(i):
        if i["run"] and i["run"].proposal and i["run"].proposal["status"] == "RELEASED":
            return "Released"
        return OUTCOME_LABELS[i["run"].outcome if i["run"] else i["outcome"]]

    table([{"Request": i["request_id"], "What came in": i["title"], "Result": state(i),
            "Waiting for": ", ".join(field_label(d.field) for d in i["run"].inbox if d.answer is None) if i["run"] else ""}
           for i in items])
    by_id = {i["request_id"]: i for i in items}
    chosen = st.selectbox("Open a request", list(by_id), format_func=lambda k: f"{k}, {by_id[k]['title']}, {state(by_id[k])}",
                          key=f"triage {st.session_state.triage_id}")
    item = by_id[chosen]
    if item["run"] is None:
        st.warning(item["explanation"])
        return
    with st.expander("What the agent did"):
        for s in item["run"].steps:
            st.markdown(f"{s.number}. `{s.tool}`: {s.summary}")
    show_result_of(item["run"], f"inbox {st.session_state.triage_id} {chosen}")


def show_result():
    problem = part_error()
    if problem:
        st.error(problem)
        return

    result = derive_variant_record(part)
    match = f"{result['similarity_score'] * 100:.1f}%"

    if result["decision"] == "DUPLICATE_BLOCKED":
        st.error(f"**This part already exists ({match} match).** {result['message']}")
        return
    if result["decision"] == "NEW_DESIGN_REQUIRED":
        st.warning(f"**New design: the closest part matches only {match}.** {result['message']}")
        return

    carried = result["bucket_1_auto_inherited"]
    derived = result["bucket_2_delta_derived"]
    human = result["bucket_3_human_signoff_required"]
    price = derived["estimated_standard_price_eur"]
    parent_price = result["price_breakdown"]["parent_price_eur"]

    st.success(f"**Variant of {result['parent_material_id']}**, {result['parent_description']}")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Match", match)
    m2.metric("Price", f"€{price:,.2f}", f"{price - parent_price:+,.2f} from parent", delta_color="off")
    m3.metric("Lead time", f"{derived['planned_delivery_time_days']} days")
    m4.metric("Decisions for a person", len(human))

    t_match, t_record, t_plan, t_price, t_sap = st.tabs(["Match", "Record", "Plan", "Price", "SAP"])

    with t_match:
        st.subheader("Closest existing parts")
        st.dataframe(
            pd.DataFrame(result["comparables"]).assign(similarity=lambda x: x["similarity"] * 100),
            hide_index=True,
            column_config={
                "material_id": "Part",
                "similarity": st.column_config.ProgressColumn("Match", format="%.1f%%", min_value=0, max_value=100),
                "annual_demand": "Demand a year",
                "lead_time_days": "Lead time (days)",
                "safety_stock": "Safety stock",
            },
        )

    with t_record:
        st.subheader("What a person decides")
        if not human:
            st.success("Nothing. Every field is carried over or derived.")
        for key, item in human.items():
            lines = [f"**{label(key)}.** {item['reason']}"]
            if "options" in item:
                lines.append("Options: " + ", ".join(map(str, item["options"])))
            if "suggested" in item:
                lines.append(f"Suggested: {item['suggested']}")
            st.warning("\n\n".join(lines))
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Derived from the parent")
            table([{"Field": label(k), "Proposed": v} for k, v in derived.items()])
        with c2:
            st.subheader("Carried over unchanged")
            table([{"Field": label(k), "Value": v} for k, v in carried.items()])
        with st.expander("How each value was derived", expanded=True):
            for line in result["explainability_log"]:
                st.markdown(f"- {line}")

    with t_plan:
        st.subheader("Planning parameters")
        table([{"Parameter": label(k), "Proposed": derived[k]} for k in PLANNING if k in derived])
        st.caption("Based on the demand and lead times of the five closest parts.")

    with t_price:
        st.subheader(f"€{parent_price:,.2f} parent price becomes €{price:,.2f}")
        pb = result["price_breakdown"]
        markup = pb["realised_markup"]
        parts = {k: v for k, v in pb.items() if k not in ("parent_price_eur", "realised_markup")}
        st.bar_chart(
            pd.DataFrame({"Change": [label(k) for k in parts], "EUR": list(parts.values())}),
            x="Change", y="EUR", horizontal=True, color="#1240e0",
        )
        st.caption(f"Cost differences are valued at the parent's realised markup of {markup:.2f}.")

    with t_sap:
        st.subheader("SAP payload")
        if human:
            st.info(f"{len(human)} open decision{'s' if len(human) != 1 else ''} to settle before this is released.")
        payload = json.dumps(result["sap_bapi_payload"], indent=2)
        st.download_button("Download JSON", payload, "BAPI_MATERIAL_SAVEDATA.json", "application/json", type="primary")
        st.code(payload, language="json")


agent_tab, inbox_tab, engine_tab = st.tabs(["Agent", "Agent inbox", "All derived values"])
with agent_tab:
    show_agent()
with inbox_tab:
    show_inbox()
with engine_tab:
    show_result()

st.divider()
st.subheader("Business impact")
st.caption("1,000 new part numbers a day, 250 working days a year.")
c1, c2, c3 = st.columns(3)
dup_rate = c1.slider("Duplicate rate today (%)", 5, 50, 20)
mins_saved = c2.slider("Minutes saved per variant", 5, 45, 18)
hourly_rate = c3.number_input("Loaded hourly rate (EUR)", 40, 150, 75)
annual_parts = 1000 * 250
avoided_duplicates = int(annual_parts * (dup_rate / 100.0))
hours_saved = int((annual_parts - avoided_duplicates) * mins_saved / 60.0)
b1, b2, b3 = st.columns(3)
b1.metric("Duplicate numbers avoided a year", f"{avoided_duplicates:,}")
b2.metric("Hours saved a year", f"{hours_saved:,}")
b3.metric("Labour cost saved a year", f"€{hours_saved * hourly_rate:,.0f}")

with st.expander(f"Catalogue used for matching ({len(CATALOGUE)} made-up parts)"):
    st.dataframe(pd.DataFrame(CATALOGUE), hide_index=True)
