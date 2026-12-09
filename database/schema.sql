PRAGMA foreign_keys = ON;

CREATE TABLE users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin','manufacturer','customer')),
  is_active INTEGER NOT NULL DEFAULT 1,
  is_demo INTEGER NOT NULL DEFAULT 0,
  token_version INTEGER NOT NULL DEFAULT 0,
  failed_logins INTEGER NOT NULL DEFAULT 0,
  locked_until TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE manufacturers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
  company_name TEXT NOT NULL UNIQUE,
  license_no TEXT NOT NULL UNIQUE,
  city TEXT NOT NULL,
  ref_code TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  reviewed_at TEXT
);

CREATE TABLE products (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_uid TEXT NOT NULL UNIQUE,
  manufacturer_id INTEGER NOT NULL REFERENCES manufacturers(id),
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE product_batches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id INTEGER NOT NULL REFERENCES products(id),
  batch_no TEXT NOT NULL,
  mfg_date TEXT NOT NULL,
  expiry_date TEXT,
  created_at TEXT NOT NULL,
  UNIQUE (product_id, batch_no)
);

CREATE TABLE product_units (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id INTEGER NOT NULL REFERENCES product_batches(id),
  serial_no TEXT NOT NULL UNIQUE,
  nonce TEXT NOT NULL UNIQUE,
  sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE qr_tokens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  unit_id INTEGER NOT NULL UNIQUE REFERENCES product_units(id),
  token TEXT NOT NULL UNIQUE,
  manual_code TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

-- Index of ledger receipts for dashboards. Verification reads the LEDGER, never this table.
CREATE TABLE blockchain_records (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  unit_id INTEGER NOT NULL UNIQUE REFERENCES product_units(id),
  tx_ref TEXT NOT NULL,
  block_number INTEGER NOT NULL,
  ledger_mode TEXT NOT NULL,
  anchored_at TEXT NOT NULL
);

CREATE TABLE verification_scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  unit_id INTEGER REFERENCES product_units(id),
  user_id INTEGER REFERENCES users(id),
  result TEXT NOT NULL CHECK (result IN ('VERIFIED','DUPLICATE','TAMPERED')),
  reason TEXT NOT NULL,
  method TEXT NOT NULL,
  city TEXT,
  latitude REAL,
  longitude REAL,
  ip TEXT,
  scanned_at TEXT NOT NULL
);

CREATE TABLE audit_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER REFERENCES users(id),
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  details TEXT NOT NULL,
  ip TEXT,
  created_at TEXT NOT NULL,
  prev_hash TEXT NOT NULL,
  entry_hash TEXT NOT NULL
);

CREATE TABLE alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  unit_id INTEGER REFERENCES product_units(id),
  type TEXT NOT NULL CHECK (type IN ('DUPLICATE','TAMPERED','LOGIN_LOCK')),
  message TEXT NOT NULL,
  occurrences INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX idx_scans_unit ON verification_scans(unit_id);

-- Write protection for registered data and logs.
CREATE TRIGGER protect_products BEFORE UPDATE ON products
BEGIN SELECT RAISE(ABORT, 'registered products are read-only'); END;
CREATE TRIGGER protect_batches BEFORE UPDATE ON product_batches
BEGIN SELECT RAISE(ABORT, 'registered batches are read-only'); END;
CREATE TRIGGER protect_units BEFORE UPDATE ON product_units
BEGIN SELECT RAISE(ABORT, 'registered units are read-only'); END;
CREATE TRIGGER protect_tokens BEFORE UPDATE ON qr_tokens
BEGIN SELECT RAISE(ABORT, 'QR tokens are read-only'); END;
CREATE TRIGGER protect_audit_u BEFORE UPDATE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER protect_audit_d BEFORE DELETE ON audit_logs
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
