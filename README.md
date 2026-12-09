# TRUSTCHAIN
**Verify Authenticity. Build Digital Trust.**
Blockchain-Based Product Authentication Using QR Code & SHA-256 · BE Mini-Project 2026–27

## Run it (Python 3.10 or newer)

Windows (PowerShell or Command Prompt, inside the `trustchain` folder):
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python init_db.py
.venv\Scripts\python run.py
```
macOS / Linux:
```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python init_db.py
.venv/bin/python run.py
```
Open **http://localhost:5000**. If port 5000 is busy (macOS AirPlay uses it), copy `.env.example` to `.env` and set `PORT=5001`. Internet is needed only to install packages and for map tiles.

Start again from clean demo data: stop the server, then `init_db.py --reset`.

## Demonstration accounts (DEMO ONLY)
| Role | Email | Password |
|---|---|---|
| Admin | admin@trustchain.demo | Admin@Demo123 |
| Manufacturer | medico@trustchain.demo | Maker@Demo123 |
| Manufacturer | voltedge@trustchain.demo | Maker@Demo123 |
| Manufacturer | glowleaf@trustchain.demo | Maker@Demo123 |
| Manufacturer (pending approval) | freshfarm@trustchain.demo | Maker@Demo123 |
| Customer | customer@trustchain.demo | Customer@Demo123 |

Passwords are stored as salted scrypt hashes. The login pages show these demo credentials:
remove those hints before using this anywhere but a demo.

The sample scan history is synthetic (backdated for the charts). Ledger times are real.

## Live demonstration (follows the project slides)
Run `init_db.py --reset` just before presenting. Sample QRs are in `demo_qr/`, codes in `demo_qr/codes.txt`.

1. **RBAC login** — log in as `medico`. In a terminal run `curl.exe http://localhost:5000/api/admin/audit`
   (`curl` on macOS/Linux): the API answers 401. Try a wrong password, then show it under Admin → Failed logins.
2. **Batch and QR** — Manufacturer → Products → Register product. Download the generated QR.
3. **Genuine, then duplicate** — Verify → upload `1_genuine_scan_once.png` (green). Upload it again (amber).
4. **Tamper test** — copy the code for `7_for_live_tamper_test.png` from `codes.txt` and run
   `.venv\Scripts\python tamper_demo.py TC-XXXX-XXXX-XXXX-XXXX`, then verify that code (red).
   Show Admin → Alerts and Audit log. Undo with the same command plus `--restore`.

Other samples: `3_` duplicate, `4_` tampered record, `5_` forged signature, `6_` phishing link.
A tampered product *name* affects every unit of that product.

## Architecture
```
Browser (HTML, CSS, JS, Bootstrap)
   | REST + JWT
Flask:  auth/RBAC -> registration -> verification -> analytics
   |                     |                 |
SQLite (instance/trustchain.db)     Ledger (instance/ledger.db or Ganache contract)
```
**Registration:** serial + random nonce → canonical JSON (sorted keys) → SHA-256 → ledger →
Ed25519-signed token → QR.

**Verification:** check signature → find ledger record → recompute SHA-256 from current database
data → compare with ledger and token → check earlier scans.

| Condition | Result |
|---|---|
| Valid signature, hash matches, no earlier valid scan | GENUINE / VERIFIED |
| Valid signature, hash matches, scanned before | DUPLICATE ALERT |
| Bad signature, hash mismatch, no record, unknown code | TAMPERED / INVALID |

A product ID or serial typed alone is rejected: it proves nothing. Manual entry uses the random
verification code printed under each QR (or the full token). `DUPLICATE_THRESHOLD` in `.env`
sets how many valid scans are allowed before the alert.

## Folders
| Path | Contents |
|---|---|
| `backend/` | `app.py`, `config.py`, `auth.py`, `crypto_utils.py`, `verification.py`, `products.py`, `qr.py`, `ledger.py`, `analytics.py`, `db.py`, `routes/` |
| `frontend/templates`, `frontend/static` | Pages, styles, scripts, bundled libraries |
| `database/` | `schema.sql`, `seed.py` |
| `blockchain/` | Solidity contract, compiled artifact, compile script |
| `tests/` | Automated tests |
| `init_db.py`, `run.py`, `tamper_demo.py` | Setup, server, tamper demonstration |
| `instance/` (created locally) | Database, ledger, signing key, JWT secret. Keep private. |

**Tables:** users, manufacturers (→users), products (→manufacturers), product_batches (→products),
product_units (→batches), qr_tokens (→units), blockchain_records (→units), verification_scans
(→units, users), audit_logs (→users), alerts (→units).

## REST API
| Method and path (under `/api`) | Access |
|---|---|
| POST `/auth/login`, `/auth/register`, `/verify`; GET `/status` | public |
| POST `/auth/logout` | any logged-in user |
| GET `/my/scans` | customer |
| GET `/manufacturer/overview`, `products`, `batches`, `units`, `units/<id>`, `units/<id>/qr.png`, `batches/<id>/qr.zip`, `scans` | manufacturer (own data) |
| POST `/manufacturer/products`, `batches`, `batches/<id>/units` | manufacturer |
| GET `/admin/overview`, `manufacturers`, `users`, `products`, `ledger`, `audit`, `failed-logins`, `alerts`, `scans` | admin |
| POST `/admin/manufacturers/<id>/review`, `users/<id>/enable`, `users/<id>/disable`, `users/<id>/unlock`, `alerts/<id>/resolve` | admin |

## Blockchain modes
**Default (`local`) is a SIMULATION**: single-node, hash-linked, signed blocks in a separate file.
It is tamper-evident. It is not distributed, has no consensus, and someone holding both the files
and the signing key could rebuild it.

**Ganache mode** (real Ethereum transactions, Solidity contract; needs Node.js):
```
npx ganache --server.port 8545 --database.dbPath ./instance/ganache     (separate terminal)
.venv\Scripts\python -m pip install -r requirements-ganache.txt
copy .env.example .env      then set LEDGER_MODE=ganache
.venv\Scripts\python init_db.py --reset
.venv\Scripts\python run.py
```
The contract is deployed automatically. Ganache is no longer maintained upstream but works for a
local demo. With `--reset`, a new contract is deployed.

## Camera and phones
The laptop webcam works at `http://localhost:5000`. Phone browsers allow live camera only over
HTTPS: set `HOST=0.0.0.0` and `HTTPS=1` in `.env`, open `https://<laptop-ip>:5000`, accept the
self-signed certificate warning. Use a trusted network only (demo passwords are public).

## Known limitations (say these in the viva)
- A QR can be copied. If the copy is scanned **before** the original, it shows as genuine; only later scans are flagged.
- An honest customer who checks twice also gets Duplicate Alert.
- The nonce makes each unit's hash and token unique. It is not a per-scan challenge, so replay is caught by scan history.
- Duplicate detection is a repeat-count rule, not statistical spike or ML detection.
- No web page can stop a counterfeiter printing a link to a fake site. Users must open the official portal themselves.
- One server-held key signs all tokens. Production would need protected keys, per-manufacturer signing, HTTPS and a real WSGI server.
- Database triggers stop ordinary updates, not an attacker with file access. The ledger comparison is what detects that.
- Hotspot locations are self-reported.
- Disabling or rejecting a manufacturer blocks their login; units already anchored still verify.
- This is a development server for local demonstration, not a production deployment.

## Tests
```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```
