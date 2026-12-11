"""
=====================================================================
SECTION: STREAMLIT FRONTEND
=====================================================================
Run:   streamlit run streamlit_app.py      (backend must be running)
Opens: http://localhost:8501

The UI NEVER talks to the database or the LLM directly. It only calls the
FastAPI backend over HTTP (see `api()` helper). That keeps one source of
truth for business logic and makes the backend testable on its own.

Pages (sidebar):
  1. Dashboard      – KPIs from /reports/dashboard
  2. AI Assistant   – chat + tech-pack upload → LangGraph workflow
  3. Products       – manual create/edit; BOM & routing editors
  4. Approvals      – human-in-the-loop queue (approve / reject)
  5. Reports        – BOM/routing report, AI summary, Google Sheets export
  6. Activity Log   – audit trail
"""
import os

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(page_title="StyleForge AI", page_icon="🧵", layout="wide")


# ------------------------------------------------------------------ HTTP helper
def api(method: str, path: str, **kwargs):
    """Call the backend; show a friendly error instead of a stack trace."""
    try:
        r = requests.request(method, f"{API_URL}{path}", timeout=180, **kwargs)
    except requests.ConnectionError:
        st.error(f"Cannot reach the backend at {API_URL}. Is FastAPI running?")
        st.stop()
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text
        st.error(f"API error {r.status_code}: {detail}")
        return None
    return r.json() if r.content else {}


def product_picker(key: str, allow_none: bool = False):
    """Dropdown of products; returns product id or None."""
    products = api("GET", "/products") or []
    options = {f"#{p['id']}  {p['style_code']} – {p['style_name']}  [{p['status']}]": p["id"] for p in products}
    if allow_none:
        options = {"— New product —": None, **options}
    if not options:
        st.info("No products yet. Create one in the AI Assistant or Products page.")
        return None
    label = st.selectbox("Product", list(options), key=key)
    return options[label]


def show_run_result(res: dict):
    """Render the response of /agent/run or /approvals/{id}/decide."""
    st.session_state["last_thread"] = res["thread_id"]
    for m in res["messages"]:
        st.write("• " + m)
    if res["status"] == "waiting_for_approval":
        st.warning("⏸ Waiting for human approval – open the **Approvals** page.")
        st.code(res["approval_request"]["summary"])
    elif res["status"] == "error":
        st.error("Workflow stopped with an error (see messages above).")
    if res.get("report"):
        st.success("Report generated")
        st.write(res["report"].get("ai_summary", ""))


# ------------------------------------------------------------------ sidebar
st.sidebar.title("🧵 StyleForge AI")
page = st.sidebar.radio("Navigate",
                        ["Dashboard", "AI Assistant", "Products", "Approvals", "Reports", "Activity Log"])
health = api("GET", "/health")
if health:
    st.sidebar.caption(f"Backend OK · LLM: {health['llm_provider']}")


# ================================================================== 1. DASHBOARD
if page == "Dashboard":
    st.header("Dashboard")
    d = api("GET", "/reports/dashboard") or {}
    c1, c2, c3 = st.columns(3)
    c1.metric("Products", d.get("products_total", 0))
    c2.metric("Pending approvals", d.get("pending_approvals", 0))
    c3.metric("Open validation errors", d.get("open_validation_errors", 0))
    if d.get("products_by_status"):
        st.subheader("Products by status")
        st.bar_chart(pd.Series(d["products_by_status"], name="count"))
    st.subheader("Recent products")
    st.dataframe(pd.DataFrame(api("GET", "/products") or []), use_container_width=True, hide_index=True)


# ================================================================== 2. AI ASSISTANT
elif page == "AI Assistant":
    st.header("AI Assistant")
    st.caption("Describe what you need, optionally attach a tech pack. The supervisor agent plans the steps.")

    product_id = product_picker("assistant_product", allow_none=True)
    examples = {
        "Create everything from tech pack": "Create a new product with BOM and routing from the attached tech pack, "
                                            "validate it and send it for approval.",
        "Validate only": "Validate the BOM and routing of the selected product and give me a report.",
        "Report + Sheets": "Generate a report and export it to Google Sheets.",
    }
    ex = st.selectbox("Example requests", ["(type your own)"] + list(examples))
    message = st.text_area("Your request", value=examples.get(ex, ""), height=110)
    file = st.file_uploader("Tech pack (PDF, image, TXT)", type=["pdf", "png", "jpg", "jpeg", "txt", "csv"])

    if st.button("▶ Run agents", type="primary", disabled=not message.strip()):
        with st.spinner("Agents working…"):
            if file:
                res = api("POST", "/agent/run-with-file",
                          data={"message": message, **({"product_id": product_id} if product_id else {})},
                          files={"file": (file.name, file.getvalue())})
            else:
                res = api("POST", "/agent/run", json={"message": message, "product_id": product_id})
        if res:
            show_run_result(res)

    with st.expander("Show agent graph (Mermaid)"):
        g = api("GET", "/agent/graph")
        if g:
            st.code(g["mermaid"], language="mermaid")


# ================================================================== 3. PRODUCTS
elif page == "Products":
    st.header("Products")
    tab_new, tab_edit = st.tabs(["➕ New product", "✏️ BOM & Routing"])

    with tab_new:
        with st.form("new_product"):
            c1, c2 = st.columns(2)
            style_code = c1.text_input("Style code *")
            style_name = c2.text_input("Style name *")
            buyer = c1.text_input("Buyer")
            season = c2.text_input("Season (e.g. SS27)")
            product_type = c1.selectbox("Product type", ["T-Shirt", "Polo", "Hoodie", "Trouser", "Jeans", "Shirt"])
            gender = c2.selectbox("Gender", ["Men", "Women", "Boys", "Girls", "Unisex"])
            fabric = c1.text_input("Main fabric")
            gsm = c2.number_input("GSM", min_value=0.0, step=10.0)
            colors = c1.text_input("Colorways (comma separated)")
            sizes = c2.text_input("Sizes (comma separated)", "S,M,L,XL")
            if st.form_submit_button("Create", type="primary"):
                res = api("POST", "/products", json={
                    "style_code": style_code, "style_name": style_name, "buyer": buyer or None,
                    "season": season or None, "product_type": product_type, "gender": gender,
                    "fabric_description": fabric or None, "gsm": gsm or None,
                    "colorways": [c.strip() for c in colors.split(",") if c.strip()],
                    "size_range": [s.strip() for s in sizes.split(",") if s.strip()],
                })
                if res:
                    st.success(f"Created product #{res['id']}")

    with tab_edit:
        pid = product_picker("edit_product")
        if pid:
            # --- BOM editor: st.data_editor gives an Excel-like grid
            st.subheader("Bill of Material")
            bom_cols = ["category", "item_code", "description", "placement", "supplier",
                        "uom", "consumption", "wastage_pct", "color"]
            bom = pd.DataFrame(api("GET", f"/products/{pid}/bom") or [], columns=bom_cols)
            bom_edit = st.data_editor(
                bom[bom_cols], num_rows="dynamic", use_container_width=True, key=f"bom_{pid}",
                column_config={"category": st.column_config.SelectboxColumn(
                    options=["FABRIC", "TRIM", "ACCESSORY", "PACKING"], required=True)},
            )
            if st.button("💾 Save BOM"):
                rows = bom_edit.dropna(subset=["description"]).fillna({"wastage_pct": 0}).to_dict("records")
                rows = [{k: (None if pd.isna(v) else v) for k, v in r.items()} for r in rows]
                if api("PUT", f"/products/{pid}/bom", json=rows) is not None:
                    st.success("BOM saved")

            # --- Routing editor
            st.subheader("Routing")
            r_cols = ["sequence", "department", "operation_name", "machine_type", "sam"]
            ops = pd.DataFrame(api("GET", f"/products/{pid}/routing") or [], columns=r_cols)
            ops_edit = st.data_editor(
                ops[r_cols], num_rows="dynamic", use_container_width=True, key=f"ops_{pid}",
                column_config={"department": st.column_config.SelectboxColumn(
                    options=["CUTTING", "PRINTING", "EMBROIDERY", "SEWING", "WASHING", "FINISHING", "PACKING"],
                    required=True)},
            )
            st.caption(f"Total SAM: {pd.to_numeric(ops_edit['sam'], errors='coerce').sum():.2f}")
            if st.button("💾 Save routing"):
                rows = ops_edit.dropna(subset=["operation_name"]).to_dict("records")
                rows = [{k: (None if pd.isna(v) else v) for k, v in r.items()} for r in rows]
                for r in rows:
                    r["sequence"] = int(r["sequence"])
                if api("PUT", f"/products/{pid}/routing", json=rows) is not None:
                    st.success("Routing saved")

            # --- Validation
            st.subheader("Validation")
            if st.button("✅ Validate BOM + routing"):
                res = api("POST", f"/products/{pid}/validate", params={"which": "ALL"})
                if res:
                    (st.success if res["passed"] else st.error)(
                        "PASSED" if res["passed"] else "FAILED – fix the errors below")
                    if res["issues"]:
                        st.dataframe(pd.DataFrame(res["issues"]), use_container_width=True, hide_index=True)


# ================================================================== 4. APPROVALS
elif page == "Approvals":
    st.header("Approvals (human-in-the-loop)")
    pending = api("GET", "/approvals", params={"pending_only": True}) or []
    if not pending:
        st.info("Nothing waiting for approval 🎉")
    reviewer = st.text_input("Your name", value="reviewer")
    for a in pending:
        with st.container(border=True):
            st.markdown(f"**Approval #{a['id']}** · product #{a['product_id']}")
            st.code(a["summary"])
            comment = st.text_input("Comment", key=f"c_{a['id']}")
            c1, c2 = st.columns(2)
            for col, label, approved in ((c1, "✅ Approve", True), (c2, "❌ Reject", False)):
                if col.button(label, key=f"{label}_{a['id']}"):
                    with st.spinner("Resuming workflow…"):
                        res = api("POST", f"/approvals/{a['id']}/decide",
                                  json={"approved": approved, "reviewer": reviewer, "comment": comment or None})
                    if res:
                        show_run_result(res)


# ================================================================== 5. REPORTS
elif page == "Reports":
    st.header("Reports")
    pid = product_picker("report_product")
    if pid:
        rep = api("GET", f"/reports/products/{pid}")
        if rep:
            p, t = rep["product"], rep["totals"]
            st.subheader(f"{p['style_code']} – {p['style_name']}  ({p['status']})")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("BOM lines", t["bom_lines"])
            c2.metric("Fabric lines", t["fabric_lines"])
            c3.metric("Operations", t["operations"])
            c4.metric("Total SAM", t["total_sam"])
            if t["sam_by_department"]:
                st.bar_chart(pd.Series(t["sam_by_department"], name="SAM"))
            st.markdown("**BOM**")
            st.dataframe(pd.DataFrame(rep["bom"]), use_container_width=True, hide_index=True)
            st.markdown("**Routing**")
            st.dataframe(pd.DataFrame(rep["routing"]), use_container_width=True, hide_index=True)
            st.markdown("**Validation issues**")
            st.dataframe(pd.DataFrame(rep["issues"]), use_container_width=True, hide_index=True)
            if st.button("📤 Export to Google Sheets"):
                res = api("POST", f"/reports/products/{pid}/export-sheets")
                if res:
                    st.success(f"Exported: {res['sheet_url']}")


# ================================================================== 6. ACTIVITY LOG
elif page == "Activity Log":
    st.header("Activity log")
    st.dataframe(pd.DataFrame(api("GET", "/reports/audit", params={"limit": 300}) or []),
                 use_container_width=True, hide_index=True)
