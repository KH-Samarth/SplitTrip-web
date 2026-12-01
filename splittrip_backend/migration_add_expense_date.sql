-- Add the expense date to an existing trip_planner database.
-- Existing rows inherit the date of their creation timestamp.
USE trip_planner;

SET @expense_date_column_exists = (
    SELECT COUNT(*)
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'expenses'
      AND COLUMN_NAME = 'expense_date'
);

SET @expense_date_ddl = IF(
    @expense_date_column_exists = 0,
    'ALTER TABLE expenses ADD COLUMN expense_date DATE NULL AFTER description',
    'SELECT 1'
);

PREPARE expense_date_stmt FROM @expense_date_ddl;
EXECUTE expense_date_stmt;
DEALLOCATE PREPARE expense_date_stmt;

UPDATE expenses
SET expense_date = DATE(created_at)
WHERE expense_date IS NULL;

ALTER TABLE expenses
MODIFY COLUMN expense_date DATE NOT NULL;
