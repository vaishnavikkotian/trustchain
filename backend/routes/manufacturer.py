"""Manufacturer APIs. Every query is scoped to the logged-in manufacturer."""
import io
import secrets
import zipfile
from datetime import date

from flask import Blueprint, Response, current_app, g, jsonify, request

from .. import analytics, qr
from ..auth import require_role
from ..db import audit, now, transaction
from ..products import UNIT_QUERY, canonical_payload, create_units
from ..util import ApiError, body, client_ip, get_db, integer, iso_date, text

bp = Blueprint("manufacturer", __name__, url_prefix="/api/manufacturer")
CATEGORIES = ["Medicines", "Electronics", "Cosmetics", "Food", "Other"]


def _own_product(product_id):
    row = get_db().execute("SELECT * FROM products WHERE id=? AND manufacturer_id=?",
                           (product_id, g.manufacturer["id"])).fetchone()
    if not row:  # same answer for "missing" and "someone else's"
        raise ApiError("Product not found.", 404)
    return row


def _own_batch(batch_id):
    row = get_db().execute(
        "SELECT b.* FROM product_batches b JOIN products p ON p.id=b.product_id"
        " WHERE b.id=? AND p.manufacturer_id=?", (batch_id, g.manufacturer["id"])).fetchone()
    if not row:
        raise ApiError("Batch not found.", 404)
    return row


def _own_unit(unit_id):
    row = get_db().execute(UNIT_QUERY + " WHERE u.id=? AND m.id=?", (unit_id, g.manufacturer["id"])).fetchone()
    if not row:
        raise ApiError("Unit not found.", 404)
    return row


@bp.get("/overview")
@require_role("manufacturer")
def overview():
    data = analytics.summary(get_db(), g.manufacturer["id"])
    data["company"] = {k: g.manufacturer[k] for k in ("company_name", "ref_code", "license_no", "city")}
    data["categories"] = CATEGORIES
    return jsonify(data)


@bp.get("/products")
@require_role("manufacturer")
def products():
    rows = get_db().execute(
        "SELECT p.id, p.product_uid, p.name, p.category, p.description, p.created_at,"
        " COUNT(DISTINCT b.id) batches, COUNT(u.id) units FROM products p"
        " LEFT JOIN product_batches b ON b.product_id=p.id LEFT JOIN product_units u ON u.batch_id=b.id"
        " WHERE p.manufacturer_id=? GROUP BY p.id ORDER BY p.id DESC", (g.manufacturer["id"],))
    return jsonify([dict(r) for r in rows])


@bp.post("/products")
@require_role("manufacturer")
def add_product():
    data = body()
    name = text(data, "name", "Product name", 2, 100)
    category = data.get("category")
    if category not in CATEGORIES:
        raise ApiError("Choose a category from the list.")
    description = text(data, "description", "Description", 0, 400, required=False)
    conn = get_db()
    with transaction(conn):
        uid = f"PRD-{secrets.token_hex(4).upper()}"
        pid = conn.execute(
            "INSERT INTO products (product_uid,manufacturer_id,name,category,description,created_at) VALUES (?,?,?,?,?,?)",
            (uid, g.manufacturer["id"], name, category, description, now())).lastrowid
        audit(conn, "PRODUCT_REGISTERED", f"{uid} {name}", user=g.user, ip=client_ip())
    return jsonify(id=pid, product_uid=uid, message=f"Product {uid} registered."), 201


@bp.get("/batches")
@require_role("manufacturer")
def batches():
    rows = get_db().execute(
        "SELECT b.id, b.batch_no, b.mfg_date, b.expiry_date, p.id product_id, p.name product, p.product_uid,"
        " COUNT(u.id) units FROM product_batches b JOIN products p ON p.id=b.product_id"
        " LEFT JOIN product_units u ON u.batch_id=b.id WHERE p.manufacturer_id=? GROUP BY b.id ORDER BY b.id DESC",
        (g.manufacturer["id"],))
    return jsonify([dict(r) for r in rows])


@bp.post("/batches")
@require_role("manufacturer")
def add_batch():
    data = body()
    product = _own_product(integer(data, "product_id", "Product", 1, 10**9))
    batch_no = text(data, "batch_no", "Batch number", 2, 40).upper()
    mfg = iso_date(data, "mfg_date", "Manufacturing date")
    expiry = iso_date(data, "expiry_date", "Expiry date", required=False)
    if mfg > date.today().isoformat():
        raise ApiError("Manufacturing date cannot be in the future.")
    if expiry and expiry <= mfg:
        raise ApiError("Expiry date must be after the manufacturing date.")
    conn = get_db()
    with transaction(conn):
        if conn.execute("SELECT 1 FROM product_batches WHERE product_id=? AND batch_no=?",
                        (product["id"], batch_no)).fetchone():
            raise ApiError("This batch number already exists for the product.", 409)
        bid = conn.execute(
            "INSERT INTO product_batches (product_id,batch_no,mfg_date,expiry_date,created_at) VALUES (?,?,?,?,?)",
            (product["id"], batch_no, mfg, expiry, now())).lastrowid
        audit(conn, "BATCH_CREATED", f"{batch_no} for {product['product_uid']}", user=g.user, ip=client_ip())
    return jsonify(id=bid, message=f"Batch {batch_no} created."), 201


@bp.post("/batches/<int:batch_id>/units")
@require_role("manufacturer")
def add_units(batch_id):
    _own_batch(batch_id)
    quantity = integer(body(), "quantity", "Quantity", 1, 100)
    ids = create_units(get_db(), current_app.extensions["ledger"], current_app.extensions["signer"],
                       batch_id, quantity, g.user, ip=client_ip())
    return jsonify(unit_ids=ids, message=f"{len(ids)} unit(s) hashed, anchored and signed."), 201


@bp.get("/units")
@require_role("manufacturer")
def units():
    args = [g.manufacturer["id"]]
    sql = UNIT_QUERY + " WHERE m.id=?"
    batch_id = request.args.get("batch_id", type=int)
    if batch_id:
        _own_batch(batch_id)
        sql += " AND b.id=?"
        args.append(batch_id)
    conn = get_db()
    counts = dict(conn.execute("SELECT unit_id, COUNT(*) FROM verification_scans WHERE unit_id IS NOT NULL GROUP BY unit_id").fetchall())
    receipts = {r["unit_id"]: r for r in conn.execute("SELECT * FROM blockchain_records")}
    return jsonify([{
        "id": r["unit_id"], "serial_no": r["serial_no"], "product": r["name"], "batch_no": r["batch_no"],
        "sha256": r["stored_sha256"], "manual_code": r["manual_code"], "scans": counts.get(r["unit_id"], 0),
        "tx_ref": receipts[r["unit_id"]]["tx_ref"], "block_number": receipts[r["unit_id"]]["block_number"],
    } for r in conn.execute(sql + " ORDER BY u.id DESC LIMIT 500", args)])


@bp.get("/units/<int:unit_id>")
@require_role("manufacturer")
def unit(unit_id):
    row = _own_unit(unit_id)
    record = current_app.extensions["ledger"].get(row["serial_no"])
    return jsonify(serial_no=row["serial_no"], token=row["token"], manual_code=row["manual_code"],
                   sha256=row["stored_sha256"], canonical_payload=canonical_payload(row), ledger_record=record)


@bp.get("/units/<int:unit_id>/qr.png")
@require_role("manufacturer")
def unit_qr(unit_id):
    row = _own_unit(unit_id)
    return Response(qr.png_bytes(row["token"]), mimetype="image/png",
                    headers={"Content-Disposition": f'attachment; filename="{row["serial_no"]}.png"'})


@bp.get("/batches/<int:batch_id>/qr.zip")
@require_role("manufacturer")
def batch_zip(batch_id):
    _own_batch(batch_id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        codes = ["serial_no,verification_code"]
        for r in get_db().execute(UNIT_QUERY + " WHERE b.id=?", (batch_id,)):
            archive.writestr(f"{r['serial_no']}.png", qr.png_bytes(r["token"]))
            codes.append(f"{r['serial_no']},{r['manual_code']}")
        archive.writestr("verification_codes.csv", "\n".join(codes))
    return Response(buffer.getvalue(), mimetype="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="batch-{batch_id}-qr.zip"'})


@bp.get("/scans")
@require_role("manufacturer")
def scans():
    return jsonify(analytics.scan_history(get_db(), manufacturer_id=g.manufacturer["id"]))
