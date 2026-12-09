"""Dashboard numbers, all computed from live tables. manufacturer_id=None means everything."""
from datetime import datetime, timedelta, timezone

JOIN = (" FROM verification_scans s LEFT JOIN product_units u ON u.id=s.unit_id"
        " LEFT JOIN product_batches b ON b.id=u.batch_id LEFT JOIN products p ON p.id=b.product_id")


def summary(conn, manufacturer_id=None):
    where, args = (" WHERE p.manufacturer_id=?", [manufacturer_id]) if manufacturer_id else (" WHERE 1=1", [])

    def one(sql):
        return conn.execute(sql + where, args).fetchone()[0]

    counts = {r["result"]: r["n"] for r in conn.execute(
        "SELECT s.result, COUNT(*) n" + JOIN + where + " GROUP BY s.result", args)}
    totals = {
        "products": one("SELECT COUNT(*) FROM products p"),
        "batches": one("SELECT COUNT(*) FROM product_batches b JOIN products p ON p.id=b.product_id"),
        "units": one("SELECT COUNT(*) FROM product_units u JOIN product_batches b ON b.id=u.batch_id"
                     " JOIN products p ON p.id=b.product_id"),
        "scans": sum(counts.values()),
        "verified": counts.get("VERIFIED", 0),
        "duplicates": counts.get("DUPLICATE", 0),
        "tampered": counts.get("TAMPERED", 0),
        "tampered_units": one("SELECT COUNT(DISTINCT CASE WHEN s.result='TAMPERED' THEN s.unit_id END)" + JOIN),
    }
    start = datetime.now(timezone.utc).date() - timedelta(days=13)
    days = {(start + timedelta(d)).isoformat(): {"VERIFIED": 0, "DUPLICATE": 0, "TAMPERED": 0} for d in range(14)}
    for r in conn.execute("SELECT substr(s.scanned_at,1,10) d, s.result, COUNT(*) n" + JOIN + where +
                          " GROUP BY d, s.result", args):
        if r["d"] in days:
            days[r["d"]][r["result"]] = r["n"]
    top = [dict(r) for r in conn.execute(
        "SELECT p.name label, COUNT(*) value" + JOIN + where +
        " AND p.id IS NOT NULL GROUP BY p.id ORDER BY value DESC, label LIMIT 6", args)]
    activity = [dict(r) for r in conn.execute(
        "SELECT m.company_name label, COUNT(u.id) value FROM manufacturers m"
        " LEFT JOIN products p ON p.manufacturer_id=m.id LEFT JOIN product_batches b ON b.product_id=p.id"
        " LEFT JOIN product_units u ON u.batch_id=b.id WHERE m.status='approved'"
        + (" AND m.id=?" if manufacturer_id else "") + " GROUP BY m.id ORDER BY value DESC", args)]
    hotspots = [dict(r) for r in conn.execute(
        "SELECT s.city, AVG(s.latitude) latitude, AVG(s.longitude) longitude, COUNT(*) incidents" + JOIN + where +
        " AND s.result!='VERIFIED' AND (s.city IS NOT NULL OR s.latitude IS NOT NULL)"
        " GROUP BY COALESCE(s.city, round(s.latitude,1)||','||round(s.longitude,1)) ORDER BY incidents DESC", args)]
    return {"totals": totals, "daily": [{"date": d, **v} for d, v in days.items()], "top_products": top,
            "manufacturer_activity": activity, "hotspots": hotspots}


def scan_history(conn, manufacturer_id=None, user_id=None, limit=200):
    where, args = [], []
    if manufacturer_id:
        where.append("p.manufacturer_id=?"); args.append(manufacturer_id)
    if user_id:
        where.append("s.user_id=?"); args.append(user_id)
    sql = ("SELECT s.id, s.scanned_at, s.result, s.method, s.city, s.reason, u.serial_no, p.name product" + JOIN
           + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY s.scanned_at DESC, s.id DESC LIMIT ?")
    rows = [dict(r) for r in conn.execute(sql, args + [limit])]
    if user_id:  # customers do not see database product data for failed checks
        for r in rows:
            if r["result"] == "TAMPERED":
                r["product"] = r["serial_no"] = None
    return rows
