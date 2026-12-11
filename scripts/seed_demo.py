"""
=====================================================================
SECTION: DEMO SEED SCRIPT
=====================================================================
Creates 2 synthetic products through the API (no LLM needed):
  * TS-2001 – complete and valid  → good for the approval demo
  * PL-3001 – deliberately broken → shows validation errors

Run (backend must be running):
    python scripts/seed_demo.py            # default http://localhost:8000
    API_URL=http://localhost:8000 python scripts/seed_demo.py
"""
import os

import requests

API = os.getenv("API_URL", "http://localhost:8000")


def post(path, **kw):
    r = requests.post(API + path, timeout=30, **kw)
    if r.status_code >= 400:
        print("  !", r.status_code, r.text[:200])
    return r.json() if r.content else {}


def put(path, payload):
    r = requests.put(API + path, json=payload, timeout=30)
    r.raise_for_status()


def seed_good():
    p = post("/products", json={
        "style_code": "TS-2001", "style_name": "Ladies V-Neck Tee", "buyer": "Demo Buyer",
        "season": "AW26", "product_type": "T-Shirt", "gender": "Women",
        "fabric_description": "95% Cotton 5% Elastane Jersey", "gsm": 180,
        "colorways": ["Black", "Rose"], "size_range": ["XS", "S", "M", "L"],
    })
    if "id" not in p:
        return
    pid = p["id"]
    put(f"/products/{pid}/bom", [
        {"category": "FABRIC", "description": "Cotton Elastane Jersey 180 GSM", "placement": "Body",
         "uom": "KG", "consumption": 0.2, "wastage_pct": 5},
        {"category": "TRIM", "description": "Sewing thread 40/2", "uom": "CONE", "consumption": 0.05},
        {"category": "TRIM", "description": "Woven main label", "uom": "PCS", "consumption": 1},
        {"category": "TRIM", "description": "Care label", "uom": "PCS", "consumption": 1},
        {"category": "PACKING", "description": "Polybag", "uom": "PCS", "consumption": 1},
    ])
    put(f"/products/{pid}/routing", [
        {"sequence": 10, "department": "CUTTING", "operation_name": "Cut panels", "machine_type": "CUT", "sam": 0.7},
        {"sequence": 20, "department": "SEWING", "operation_name": "Shoulder join", "machine_type": "OL", "sam": 0.6},
        {"sequence": 30, "department": "SEWING", "operation_name": "V-neck binding", "machine_type": "FL", "sam": 1.6},
        {"sequence": 40, "department": "SEWING", "operation_name": "Sleeve attach", "machine_type": "OL", "sam": 1.4},
        {"sequence": 50, "department": "SEWING", "operation_name": "Side seam", "machine_type": "OL", "sam": 1.5},
        {"sequence": 60, "department": "SEWING", "operation_name": "Hems", "machine_type": "FL", "sam": 1.6},
        {"sequence": 70, "department": "FINISHING", "operation_name": "Trim + iron", "machine_type": "IRON", "sam": 0.8},
        {"sequence": 80, "department": "PACKING", "operation_name": "Fold + pack", "machine_type": "MANUAL", "sam": 0.5},
    ])
    print("TS-2001 ->", post(f"/products/{pid}/validate")["passed"])


def seed_broken():
    p = post("/products", json={"style_code": "PL-3001", "style_name": "Pique Polo (broken demo)",
                                "product_type": "Polo"})
    if "id" not in p:
        return
    pid = p["id"]
    put(f"/products/{pid}/bom", [
        {"category": "FABRIC", "description": "Pique 220 GSM", "uom": "PCS", "consumption": 1},   # wrong UOM
        {"category": "TRIM", "description": "Buttons 18L", "uom": "PCS", "consumption": 3},
    ])
    put(f"/products/{pid}/routing", [
        {"sequence": 10, "department": "SEWING", "operation_name": "Placket", "machine_type": "SNLS", "sam": 2.0},
        {"sequence": 10, "department": "PACKING", "operation_name": "Pack", "machine_type": "MANUAL", "sam": 0.5},
    ])
    res = post(f"/products/{pid}/validate")
    print("PL-3001 ->", res["passed"], f"({len(res['issues'])} issues)")


if __name__ == "__main__":
    seed_good()
    seed_broken()
    print("Done. Open the Streamlit app → Products / Reports.")
