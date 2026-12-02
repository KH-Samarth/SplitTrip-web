-- Add invitation records without changing active memberships or trip data.
USE trip_planner;

CREATE TABLE IF NOT EXISTS trip_invitations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    trip_id INT NOT NULL,
    invited_user_id INT NOT NULL,
    invited_by INT NOT NULL,
    status ENUM('pending','accepted','rejected') NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    responded_at TIMESTAMP NULL DEFAULT NULL,
    pending_invited_user_id INT
        GENERATED ALWAYS AS (
            CASE WHEN status = 'pending' THEN invited_user_id ELSE NULL END
        ) STORED,
    UNIQUE KEY uq_pending_trip_invitee (trip_id,pending_invited_user_id),
    KEY idx_trip_invitations_recipient (invited_user_id,status,created_at),
    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE,
    FOREIGN KEY (invited_user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (invited_by) REFERENCES users(id) ON DELETE RESTRICT
);
