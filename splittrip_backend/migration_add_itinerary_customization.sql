-- Add structured duration and ordering to an existing trip_planner database.
-- Existing rows remain NULL in these columns and retain their legacy time/id ordering.
USE trip_planner;

SET @itinerary_duration_column_exists = (
    SELECT COUNT(*)
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'itinerary'
      AND COLUMN_NAME = 'duration_minutes'
);

SET @itinerary_duration_ddl = IF(
    @itinerary_duration_column_exists = 0,
    'ALTER TABLE itinerary ADD COLUMN duration_minutes INT NULL',
    'SELECT 1'
);

PREPARE itinerary_duration_stmt FROM @itinerary_duration_ddl;
EXECUTE itinerary_duration_stmt;
DEALLOCATE PREPARE itinerary_duration_stmt;

SET @itinerary_sort_order_column_exists = (
    SELECT COUNT(*)
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'itinerary'
      AND COLUMN_NAME = 'sort_order'
);

SET @itinerary_sort_order_ddl = IF(
    @itinerary_sort_order_column_exists = 0,
    'ALTER TABLE itinerary ADD COLUMN sort_order INT NULL',
    'SELECT 1'
);

PREPARE itinerary_sort_order_stmt FROM @itinerary_sort_order_ddl;
EXECUTE itinerary_sort_order_stmt;
DEALLOCATE PREPARE itinerary_sort_order_stmt;
