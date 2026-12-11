import json

import pandas as pd
import streamlit as st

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
        "Pick an example or set the values from the CAD model. VariantPilot finds the closest "
        "existing part, derives what changed and lists what a person has to decide."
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

st.title("VariantPilot: new part to SAP proposal")


def show_result():
    if bore_diameter_mm >= min(length_mm, width_mm):
        st.error("The bore must be smaller than the part's length and width. Reduce the bore diameter.")
        return
    if bore_depth_mm > height_mm:
        st.error(f"The bore can't be deeper than the part ({height_mm:g} mm). Reduce the bore depth.")
        return

    result = derive_variant_record(
        {
            "length_mm": length_mm,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "bore_diameter_mm": bore_diameter_mm,
            "bore_depth_mm": bore_depth_mm,
            "material_grade": material_grade,
            "tolerance_class": tolerance_class,
        }
    )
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
