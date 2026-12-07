"""Equipment lifecycle, vehicle validation and historical snapshot (P2).

Equipment becomes retired instead of physically deleted, and usage rows snapshot
the equipment name/category/unit/track_runtime so historical reports stay stable.
"""

from alembic import op

revision = "20261009_0009"
down_revision = "20261008_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE equipment
            ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE,
            ADD COLUMN IF NOT EXISTS track_runtime BOOLEAN NOT NULL DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS retired_at TIMESTAMPTZ;

        ALTER TABLE trip_equipment
            ADD COLUMN IF NOT EXISTS equipment_name TEXT,
            ADD COLUMN IF NOT EXISTS equipment_category TEXT,
            ADD COLUMN IF NOT EXISTS equipment_unit TEXT,
            ADD COLUMN IF NOT EXISTS equipment_track_runtime BOOLEAN NOT NULL DEFAULT FALSE;

        -- Prevent physical deletion of equipment that has usage history.
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'trip_equipment_equipment_id_fkey'
                  AND conrelid = 'trip_equipment'::regclass
            ) THEN
                ALTER TABLE trip_equipment DROP CONSTRAINT trip_equipment_equipment_id_fkey;
            END IF;
            ALTER TABLE trip_equipment
                ADD CONSTRAINT trip_equipment_equipment_id_fkey
                FOREIGN KEY (equipment_id) REFERENCES equipment(id) ON DELETE RESTRICT;
        END;
        $$;

        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'chk_trip_equipment_quantity_positive'
                  AND conrelid = 'trip_equipment'::regclass
            ) THEN
                ALTER TABLE trip_equipment
                    ADD CONSTRAINT chk_trip_equipment_quantity_positive
                    CHECK (quantity_used > 0);
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'chk_trip_equipment_minutes_non_negative'
                  AND conrelid = 'trip_equipment'::regclass
            ) THEN
                ALTER TABLE trip_equipment
                    ADD CONSTRAINT chk_trip_equipment_minutes_non_negative
                    CHECK (minutes_used IS NULL OR minutes_used >= 0);
            END IF;
        END;
        $$;

        INSERT INTO schema_version (version) VALUES (16) ON CONFLICT (version) DO NOTHING;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE trip_equipment
            DROP CONSTRAINT IF EXISTS chk_trip_equipment_minutes_non_negative;
        ALTER TABLE trip_equipment DROP CONSTRAINT IF EXISTS chk_trip_equipment_quantity_positive;
        ALTER TABLE trip_equipment DROP CONSTRAINT IF EXISTS trip_equipment_equipment_id_fkey;
        ALTER TABLE trip_equipment
            ADD CONSTRAINT trip_equipment_equipment_id_fkey
            FOREIGN KEY (equipment_id) REFERENCES equipment(id) ON DELETE CASCADE;
        ALTER TABLE trip_equipment
            DROP COLUMN IF EXISTS equipment_track_runtime,
            DROP COLUMN IF EXISTS equipment_unit,
            DROP COLUMN IF EXISTS equipment_category,
            DROP COLUMN IF EXISTS equipment_name;
        ALTER TABLE equipment
            DROP COLUMN IF EXISTS retired_at,
            DROP COLUMN IF EXISTS track_runtime,
            DROP COLUMN IF EXISTS active;
    """)
