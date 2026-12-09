"""Start TRUSTCHAIN:  python run.py"""
import os

from backend.app import create_app

if __name__ == "__main__":
    app = create_app()
    https = os.getenv("HTTPS") == "1"
    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "5000"))
    print(f"\n  TRUSTCHAIN  ->  {'https' if https else 'http'}://localhost:{port}")
    print(f"  Ledger      ->  {app.extensions['ledger'].label}\n")
    app.run(host=host, port=port, debug=False, ssl_context="adhoc" if https else None)
