-- OSP Logbook — full schema for PostgreSQL 17 (Neon.tech)
-- Generated from migrations 0001–000X
-- Import: psql $DATABASE_URL -f schema.sql

CREATE EXTENSION IF NOT EXISTS pg_trgm;  -- for fast ILIKE search on driver/purpose

CREATE TABLE IF NOT EXISTS users (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    display_name TEXT NOT NULL,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE,
    totp_secret TEXT,
    totp_enabled BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    plate TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS trips (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    driver TEXT NOT NULL,
    odo_start INTEGER,
    odo_end INTEGER,
    purpose TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '',
    time_start TEXT,
    time_end TEXT,
    -- Legacy entries are historical, not inferred active trips.
    status TEXT NOT NULL DEFAULT 'COMPLETED',
    client_mutation_id UUID,
    finish_mutation_digest TEXT,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_trips_status CHECK (status IN ('ACTIVE', 'COMPLETED')),
    CONSTRAINT chk_trips_odo_start_non_negative CHECK (odo_start IS NULL OR odo_start >= 0),
    CONSTRAINT chk_trips_odo_end_non_negative CHECK (odo_end IS NULL OR odo_end >= 0),
    CONSTRAINT chk_trips_odo_range CHECK (
        odo_start IS NULL
        OR odo_end IS NULL
        OR odo_end >= odo_start
    )
);

CREATE TABLE IF NOT EXISTS fuel (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    driver TEXT NOT NULL,
    odometer INTEGER,
    liters REAL NOT NULL,
    cost REAL,
    notes TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '',
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_fuel_odometer_non_negative CHECK (odometer IS NULL OR odometer >= 0),
    CONSTRAINT chk_fuel_liters_positive CHECK (liters > 0),
    CONSTRAINT chk_fuel_cost_non_negative CHECK (cost IS NULL OR cost >= 0)
);

CREATE TABLE IF NOT EXISTS maintenance (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    odometer INTEGER,
    description TEXT NOT NULL,
    cost REAL,
    notes TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '',
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL DEFAULT 'pending',
    priority TEXT NOT NULL DEFAULT 'medium',
    due_date DATE,
    CONSTRAINT chk_maintenance_odometer_non_negative CHECK (odometer IS NULL OR odometer >= 0),
    CONSTRAINT chk_maintenance_cost_non_negative CHECK (cost IS NULL OR cost >= 0)
);

CREATE TABLE IF NOT EXISTS equipment (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    unit TEXT NOT NULL DEFAULT 'szt',
    category TEXT NOT NULL DEFAULT 'Pozostałe',
    notes TEXT NOT NULL DEFAULT '',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    track_runtime BOOLEAN NOT NULL DEFAULT FALSE,
    retired_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS trip_equipment (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    equipment_id INTEGER NOT NULL REFERENCES equipment(id) ON DELETE RESTRICT,
    quantity_used INTEGER NOT NULL DEFAULT 1,
    minutes_used INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    equipment_name TEXT,
    equipment_category TEXT,
    equipment_unit TEXT,
    equipment_track_runtime BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (trip_id, equipment_id),
    CONSTRAINT chk_trip_equipment_quantity_positive CHECK (quantity_used > 0),
    CONSTRAINT chk_trip_equipment_minutes_non_negative CHECK (minutes_used IS NULL OR minutes_used >= 0)
);

CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    target_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT NOT NULL,
    old_values JSONB NOT NULL,
    new_values JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_corrections_target ON corrections (target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_corrections_created_at ON corrections (created_at DESC);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username TEXT,
    action TEXT NOT NULL,
    object TEXT NOT NULL,
    details TEXT
);

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_trips_vehicle_odometer ON trips (vehicle_id, odo_end) WHERE odo_end IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_fuel_vehicle_odometer ON fuel (vehicle_id, odometer) WHERE odometer IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_trips_vehicle_date ON trips (vehicle_id, date);
CREATE INDEX IF NOT EXISTS idx_trips_vehicle_id ON trips (vehicle_id);
CREATE INDEX IF NOT EXISTS idx_trips_date ON trips (date);
CREATE INDEX IF NOT EXISTS idx_fuel_vehicle_id ON fuel (vehicle_id);
CREATE INDEX IF NOT EXISTS idx_fuel_date ON fuel (date);
CREATE INDEX IF NOT EXISTS idx_maint_vehicle_id ON maintenance (vehicle_id);
CREATE INDEX IF NOT EXISTS idx_maint_date ON maintenance (date);
CREATE INDEX IF NOT EXISTS idx_maint_status ON maintenance (status);
CREATE INDEX IF NOT EXISTS idx_equipment_vehicle_id ON equipment (vehicle_id);
CREATE INDEX IF NOT EXISTS idx_trip_equipment_trip_id ON trip_equipment (trip_id);
CREATE INDEX IF NOT EXISTS idx_trip_equipment_equipment_id ON trip_equipment (equipment_id);
CREATE INDEX IF NOT EXISTS idx_trip_equip_active
    ON trip_equipment (trip_id, equipment_id)
    WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_audit_log_created_at_desc ON audit_log (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fuel_vehicle_date ON fuel (vehicle_id, date);
CREATE INDEX IF NOT EXISTS idx_maintenance_vehicle_date ON maintenance (vehicle_id, date);
CREATE INDEX IF NOT EXISTS idx_trips_date_created_desc ON trips (date DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fuel_date_created_desc ON fuel (date DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_maintenance_due_date_pending ON maintenance (due_date) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_trips_purpose_trgm ON trips USING gin(purpose gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_trips_driver_trgm ON trips USING gin(driver gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_trips_notes_trgm ON trips USING gin(notes gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_fuel_driver_trgm ON fuel USING gin(driver gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_fuel_notes_trgm ON fuel USING gin(notes gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_maintenance_description_trgm
    ON maintenance USING gin(description gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_maintenance_notes_trgm
    ON maintenance USING gin(notes gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_trips_active_date_created_desc ON trips (date DESC, created_at DESC) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_trips_active_vehicle ON trips (vehicle_id) WHERE status = 'ACTIVE' AND deleted_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_trips_client_mutation_id ON trips (client_mutation_id) WHERE client_mutation_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_fuel_active_date_created_desc ON fuel (date DESC, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_maintenance_active_date_created_desc ON maintenance (date DESC, created_at DESC) WHERE deleted_at IS NULL;

INSERT INTO schema_version (version) VALUES (17), (18), (19), (20) ON CONFLICT (version) DO NOTHING;
-- version 12 = soft delete columns for trips/fuel/maintenance (migracja 0003)
-- version 13 = soft delete for trip_equipment + idx_trip_equip_active (migracja 0004)
-- version 14 = jeden aktywny wyjazd na pojazd (migracja 0007)
-- version 19 = usunięcie legacy kolumny users.role (migracja 0012)
-- version 20 = indeksy trigramowe dla wspólnego wyszukiwania (migracja 0013)

INSERT INTO users (username, password, display_name, is_admin)
VALUES ('admin', 'CHANGE_ME_RUN_FLASK_INIT', 'Administrator', TRUE)
ON CONFLICT (username) DO NOTHING;
-- Run: flask shell → from backend.db import init_db; init_db()
-- to replace CHANGE_ME with a real password hash (Werkzeug 3 defaults to scrypt)
