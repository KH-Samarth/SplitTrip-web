-- Add optional account details and an INR-default preference without rewriting users.
USE trip_planner;

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS full_name VARCHAR(150) NULL AFTER username,
    ADD COLUMN IF NOT EXISTS preferred_currency CHAR(3) NOT NULL DEFAULT 'INR'
        AFTER password_hash;
