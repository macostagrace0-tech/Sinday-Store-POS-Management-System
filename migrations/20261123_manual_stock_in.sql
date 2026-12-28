-- Run once against sinday_store_pos after confirming inventory_logs has
-- InnoDB storage, log_id (or another primary key), and created_at columns.
-- This extends the existing movement log; it creates no supplier/purchase tables.
ALTER TABLE inventory_logs
    MODIFY COLUMN remarks TEXT NULL,
    ADD COLUMN unit_cost DECIMAL(12,2) NULL,
    ADD COLUMN total_cost DECIMAL(14,2) NULL,
    ADD COLUMN supplier_name VARCHAR(120) NULL,
    ADD COLUMN contact_person VARCHAR(120) NULL,
    ADD COLUMN contact_number VARCHAR(40) NULL,
    ADD COLUMN reference_number VARCHAR(100) NULL,
    ADD COLUMN purchase_date DATE NULL,
    ADD COLUMN request_token CHAR(32) NULL,
    ADD UNIQUE KEY uq_inventory_logs_request_token (request_token);
