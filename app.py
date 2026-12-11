import json
import pandas as pd
import streamlit as st
from engine import CATALOGUE, MATERIAL_PROPS, TOLERANCE_MULTIPLIER, derive_variant_record

st.set_page_config(page_title="VariantPilot | Pre-Release ERP Co-Pilot", layout="wide")

st.title("VariantPilot — Pre-Release Part Lineage & Delta-Pricing Co-Pilot")
st.caption("Eliminating blank-slate ERP creation by deriving master data, MRP parameters, and context-aware pricing from geometric parent parts.")

# Sidebar: Incoming CAD / Engineering Parameters
st.sidebar.header("1. Incoming CAD Variant Parameters")

preset = st.sidebar.selectbox(
    "Load Demo Preset",
    [
        "Scenario A: Variant (Enlarged Bore + Tight IT7 Tolerance)",
        "Scenario B: Duplicate Trap (99% Match to MAT-44812)",
        "Scenario C: Material Swap (AL6061 -> Stainless 1.4301)",
        "Scenario D: Completely New Geometry",
    ],
)

if "Scenario B" in preset:
    defaults = (120.0, 80.0, 15.0, 10.0, 15.0, "AL6061", "ISO2768-m")
elif "Scenario C" in preset:
    defaults = (120.0, 80.0, 15.0, 12.0, 15.0, "STEEL-1.4301", "ISO2768-m")
elif "Scenario D" in preset:
    defaults = (450.0, 320.0, 110.0, 65.0, 90.0, "STEEL-C45", "IT6")
else:
    defaults = (120.0, 80.0, 15.0, 14.0, 15.0, "AL6061", "IT7")

length_mm = st.sidebar.slider("Length (mm)", 50.0, 500.0, defaults[0], 5.0)
width_mm = st.sidebar.slider("Width (mm)", 30.0, 400.0, defaults[1], 5.0)
height_mm = st.sidebar.slider("Height (mm)", 5.0, 150.0, defaults[2], 1.0)
bore_diameter_mm = st.sidebar.slider("Bore Diameter (mm)", 2.0, 100.0, defaults[3], 1.0)
bore_depth_mm = st.sidebar.slider("Bore Depth (mm)", 5.0, 150.0, defaults[4], 1.0)

mat_keys = list(MATERIAL_PROPS.keys())
material_grade = st.sidebar.selectbox("Material Grade", mat_keys, index=mat_keys.index(defaults[5]))

tol_keys = list(TOLERANCE_MULTIPLIER.keys())
tolerance_class = st.sidebar.selectbox("Tolerance Class", tol_keys, index=tol_keys.index(defaults[6]))

incoming_part = {
    "length_mm": length_mm,
    "width_mm": width_mm,
    "height_mm": height_mm,
    "bore_diameter_mm": bore_diameter_mm,
    "bore_depth_mm": bore_depth_mm,
    "material_grade": material_grade,
    "tolerance_class": tolerance_class,
}

result = derive_variant_record(incoming_part)

# Main Dashboard
decision = result["decision"]

if decision == "DUPLICATE_BLOCKED":
    st.error(f"**DUPLICATE DETECTED ({result['similarity_score']*100:.1f}% Match)** — {result['message']}")
    st.info("Action: Engineering workflow halted. Existing material number linked without creating duplicate ERP master data.")
elif decision == "NEW_DESIGN_REQUIRED":
    st.warning(f"**NEW DESIGN DETECTED ({result['similarity_score']*100:.1f}% Max Similarity)** — {result['message']}")
else:
    st.success(
        f"**PARENT MATCHED: {result['parent_material_id']}** ({result['parent_description']}) "
        f"— Similarity: **{result['similarity_score']*100:.1f}%**"
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Derived Price", f"{result['bucket_2_delta_derived']['estimated_standard_price_eur']:.2f} EUR")
    m2.metric("Derived Net Weight", f"{result['bucket_2_delta_derived']['net_weight_kg']:.3f} kg")
    m3.metric("GR-Backed Lead Time", f"{result['bucket_2_delta_derived']['planned_delivery_time_days']} days")
    m4.metric("Human Fields Needed", f"{len(result['bucket_3_human_signoff_required'])} fields")

    st.subheader("Explainable Derivation Math")
    for line in result["explainability_log"]:
        st.write(f"- {line}")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown("### Bucket 1: Auto-Inherit")
        st.caption("Copied silently from parent")
        st.json(result["bucket_1_auto_inherited"])

    with col2:
        st.markdown("### Bucket 2: Delta-Derive")
        st.caption("Calculated from geometry & history")
        st.json(result["bucket_2_delta_derived"])

    with col3:
        st.markdown("### Bucket 3: Human-Decide")
        st.caption("Requires specialist sign-off")
        st.json(result["bucket_3_human_signoff_required"])

    c4, c5 = st.columns(2)
    with c4:
        st.markdown("### Comparable parts (planning basis)")
        st.dataframe(pd.DataFrame(result["comparables"]), use_container_width=True, hide_index=True)
    with c5:
        st.markdown("### Price = parent + delta")
        pb = result["price_breakdown"]
        st.dataframe(pd.DataFrame([{"component": k, "EUR": v} for k, v in pb.items()]), use_container_width=True, hide_index=True)

    with st.expander("View SAP BAPI / IDoc Release Payload (`BAPI_MATERIAL_SAVEDATA`)"):
        st.code(json.dumps(result["sap_bapi_payload"], indent=2), language="json")

st.divider()
st.subheader("Live Business Impact Calculator (Company Baseline)")
c1, c2, c3 = st.columns(3)
dup_rate = c1.slider("Current Duplicate Rate (%)", 5, 50, 20)
mins_saved = c2.slider("Minutes Saved per Valid Variant", 5, 45, 18)
hourly_rate = c3.number_input("Loaded Engineering/MDM Hourly Rate (EUR)", 40, 150, 75)

daily_parts = 1000
working_days = 250
annual_parts = daily_parts * working_days
avoided_duplicates = int(annual_parts * (dup_rate / 100.0))
valid_variants = annual_parts - avoided_duplicates
hours_saved = int((valid_variants * mins_saved) / 60.0)
direct_labor_savings = hours_saved * hourly_rate

b1, b2, b3 = st.columns(3)
b1.metric("Duplicate Material Numbers Prevented / Yr", f"{avoided_duplicates:,}")
b2.metric("Master Data & Quoting Hours Saved / Yr", f"{hours_saved:,} hrs")
b3.metric("Direct Process Cost Savings / Yr", f"{direct_labor_savings:,.0f} EUR")

with st.expander("Reference ERP Catalogue Snapshot"):
    st.caption(f"{len(CATALOGUE)} synthetic parts")
    st.dataframe(pd.DataFrame(CATALOGUE), use_container_width=True)
