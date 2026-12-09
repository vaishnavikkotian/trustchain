"""Create the database and ledger and load demo data.

    python init_db.py            first run
    python init_db.py --reset    wipe database, ledger and keys, then reload
"""
import shutil
import sys

from backend.app import create_app
from backend.config import BASE_DIR, Config
from database.seed import ADMIN, CUSTOMER, MANUFACTURERS, MFR_PASSWORD, seed

if __name__ == "__main__":
    instance = Config().INSTANCE_DIR
    if "--reset" in sys.argv:
        for name in ("trustchain.db", "ledger.db", "contract_address.json", "signing_key.pem", "jwt_secret"):
            (instance / name).unlink(missing_ok=True)
        shutil.rmtree(BASE_DIR / "demo_qr", ignore_errors=True)
    app = create_app()
    seed(app, BASE_DIR / "demo_qr")
    print("\nDemo data loaded. DEMONSTRATION ACCOUNTS (change or delete for real use):")
    print(f"  Admin         {ADMIN[1]:28s} {ADMIN[2]}")
    for m in MANUFACTURERS:
        print(f"  Manufacturer  {m[1]:28s} {MFR_PASSWORD}   [{m[5]}]")
    print(f"  Customer      {CUSTOMER[1]:28s} {CUSTOMER[2]}")
    print("\nSample QR images and codes are in demo_qr/")
