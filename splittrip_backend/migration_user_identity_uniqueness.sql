-- Verify case-insensitive collisions before adding uniqueness. This migration
-- aborts without altering user records if any existing collisions are found.
USE trip_planner;

SELECT CONVERT(TRIM(username) USING utf8mb4) COLLATE utf8mb4_0900_ai_ci
           AS normalized_username,
       COUNT(*) AS account_count
FROM users
GROUP BY CONVERT(TRIM(username) USING utf8mb4) COLLATE utf8mb4_0900_ai_ci
HAVING COUNT(*) > 1;

SELECT CONVERT(TRIM(email) USING utf8mb4) COLLATE utf8mb4_0900_ai_ci
           AS normalized_email,
       COUNT(*) AS account_count
FROM users
GROUP BY CONVERT(TRIM(email) USING utf8mb4) COLLATE utf8mb4_0900_ai_ci
HAVING COUNT(*) > 1;

DROP PROCEDURE IF EXISTS migrate_user_identity_uniqueness;
DELIMITER //
CREATE PROCEDURE migrate_user_identity_uniqueness()
BEGIN
    IF EXISTS (
        SELECT 1
        FROM users
        GROUP BY CONVERT(TRIM(username) USING utf8mb4) COLLATE utf8mb4_0900_ai_ci
        HAVING COUNT(*) > 1
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Username collisions exist; resolve them explicitly before migration';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM users
        GROUP BY CONVERT(TRIM(email) USING utf8mb4) COLLATE utf8mb4_0900_ai_ci
        HAVING COUNT(*) > 1
    ) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Email collisions exist; resolve them explicitly before migration';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'users'
          AND COLUMN_NAME = 'username'
          AND (
              CHARACTER_SET_NAME <> 'utf8mb4'
              OR COLLATION_NAME <> 'utf8mb4_0900_ai_ci'
          )
    ) THEN
        ALTER TABLE users
            MODIFY COLUMN username VARCHAR(100)
                CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci NOT NULL;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'users'
          AND COLUMN_NAME = 'email'
          AND (
              CHARACTER_SET_NAME <> 'utf8mb4'
              OR COLLATION_NAME <> 'utf8mb4_0900_ai_ci'
          )
    ) THEN
        ALTER TABLE users
            MODIFY COLUMN email VARCHAR(255)
                CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci NOT NULL;
    END IF;

    IF NOT EXISTS (
        SELECT INDEX_NAME
        FROM INFORMATION_SCHEMA.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'users'
        GROUP BY INDEX_NAME
        HAVING COUNT(*) = 1
           AND MAX(NON_UNIQUE) = 0
           AND MAX(COLUMN_NAME = 'username') = 1
    ) THEN
        ALTER TABLE users ADD UNIQUE KEY uq_users_username (username);
    END IF;

    IF NOT EXISTS (
        SELECT INDEX_NAME
        FROM INFORMATION_SCHEMA.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'users'
        GROUP BY INDEX_NAME
        HAVING COUNT(*) = 1
           AND MAX(NON_UNIQUE) = 0
           AND MAX(COLUMN_NAME = 'email') = 1
    ) THEN
        ALTER TABLE users ADD UNIQUE KEY uq_users_email (email);
    END IF;
END//
DELIMITER ;

CALL migrate_user_identity_uniqueness();
DROP PROCEDURE migrate_user_identity_uniqueness;
