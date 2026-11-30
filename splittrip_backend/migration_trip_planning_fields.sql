-- Safe, additive migration for existing SplitTrip MySQL databases.
USE trip_planner;
ALTER TABLE trips
    ADD COLUMN IF NOT EXISTS start_date DATE NULL,
    ADD COLUMN IF NOT EXISTS duration_days INT NULL,
    ADD COLUMN IF NOT EXISTS traveller_count INT NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS budget_per_person DECIMAL(10,2) NULL,
    ADD COLUMN IF NOT EXISTS accommodation_type VARCHAR(40) NULL,
    ADD COLUMN IF NOT EXISTS schedule_type VARCHAR(30) NOT NULL DEFAULT 'balanced',
    ADD COLUMN IF NOT EXISTS grouping_preference VARCHAR(30) NOT NULL DEFAULT 'proximity',
    ADD COLUMN IF NOT EXISTS transport_preference VARCHAR(40) NULL,
    ADD COLUMN IF NOT EXISTS dietary_preferences VARCHAR(255) NULL;
