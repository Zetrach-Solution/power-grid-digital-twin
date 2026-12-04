-- ===========================================================================
-- 07_tables_proprietary.sql: base tables of the proprietary tier (v0 baseline)
--
-- Non-public data supplied by utilities.
-- student_ro has no USAGE on the schema, so to students the tables do not even exist.
-- Columns holding personal or customer information are encrypted per column with pgcrypto.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- Measured flows (TEPCO and Kyushu transformer and transmission-line measurements)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS proprietary.utility_flow (
  utility        TEXT NOT NULL,          -- 'TEPCO' | 'KYUSHU'
  voltage_kv     INT  NOT NULL,          -- voltage class (66 / 154 / 220 / 500, ...)
  equipment_id   TEXT NOT NULL,          -- equipment id (transformer or line)
  equipment_type TEXT NOT NULL,          -- 'TR' (transformer) | 'line' (transmission line)
  ts             TIMESTAMPTZ NOT NULL,   -- time (JST)
  flow_mw        NUMERIC,                -- power flow (MW)
  is_measured    BOOLEAN NOT NULL DEFAULT TRUE,  -- measured or filled
  PRIMARY KEY (utility, equipment_id, ts)
);
CREATE INDEX IF NOT EXISTS idx_flow_util_ts ON proprietary.utility_flow (utility, voltage_kv, ts);
COMMENT ON TABLE proprietary.utility_flow IS '電力会社提供の実測フロー(変圧器/送電線)。専有。学生不可視。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Large-customer list (customer names encrypted per column)
--   write: customer_name_enc = pgp_sym_encrypt('customer name', :key)
--   read:  pgp_sym_decrypt(customer_name_enc, :key)  -- only the PI holds the key
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS proprietary.large_customer (
  id              BIGSERIAL PRIMARY KEY,
  utility         TEXT NOT NULL,
  station_id      TEXT,                  -- the substation it hangs on (lab_data.substation_master)
  customer_name_enc BYTEA,              -- encrypted customer name (pgcrypto)
  contract_mw     NUMERIC,              -- contract capacity (MW); customers of the opcap >= 80 MW class
  apriori         BOOLEAN DEFAULT FALSE, -- excluded in advance or not
  notes           TEXT,
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_largecust_util ON proprietary.large_customer (utility, station_id);
COMMENT ON TABLE proprietary.large_customer IS '大口需要家。顧客名はpgcryptoで列暗号化。復号キーはPIのみ。専有。'; -- cjk-ok: data

-- ---------------------------------------------------------------------------
-- Data dictionary entries (sensitivity proprietary)
-- ---------------------------------------------------------------------------
-- cjk-ok-begin: data
INSERT INTO metadata.table_catalog (schema_name, table_name, description, source, sensitivity, update_freq, owner) VALUES
  ('proprietary','utility_flow','実測フロー(変圧器/送電線)','電力会社提供','proprietary','年次FY','PI'),
  ('proprietary','large_customer','大口需要家(顧客名暗号化)','電力会社提供','proprietary','随時','PI')
ON CONFLICT (schema_name, table_name) DO NOTHING;

INSERT INTO metadata.column_catalog (schema_name, table_name, column_name, description, unit, notes) VALUES
  ('proprietary','utility_flow','flow_mw','潮流','MW','実測値。is_measured=falseは補完'),
  ('proprietary','large_customer','customer_name_enc','顧客名(暗号化)',NULL,'pgp_sym_encrypt済。復号にPI保持キーが必要'),
  ('proprietary','large_customer','contract_mw','契約容量','MW','80MW級が事前除外候補')
ON CONFLICT (schema_name, table_name, column_name) DO NOTHING;
-- cjk-ok-end

\echo 'proprietary tables created'
