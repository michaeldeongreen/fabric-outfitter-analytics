SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID('dbo.reservations', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.reservations (
        booking_id nvarchar(32) NOT NULL PRIMARY KEY,
        equipment nvarchar(100) NOT NULL,
        status nvarchar(32) NOT NULL
    );
    INSERT INTO dbo.reservations (booking_id, equipment, status) VALUES
        ('R-01', 'Solo kayak', 'confirmed'),
        ('R-02', 'Trail bike', 'cancelled'),
        ('R-03', 'Two-person tent', 'confirmed');
END;

IF OBJECT_ID('dbo.gear_sales', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.gear_sales (
        line_id nvarchar(32) NOT NULL PRIMARY KEY,
        gear nvarchar(100) NOT NULL,
        units bigint NOT NULL,
        unit_price_cents bigint NOT NULL
    );
    INSERT INTO dbo.gear_sales (line_id, gear, units, unit_price_cents) VALUES
        ('S-01', 'Dry bag', 2, 2750),
        ('S-02', 'Headlamp', 1, 4300),
        ('S-03', 'Repair patch', 2, 775);
END;

IF OBJECT_ID('dbo.equipment_maintenance', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.equipment_maintenance (
        work_order nvarchar(32) NOT NULL PRIMARY KEY,
        status nvarchar(32) NOT NULL,
        cost_cents bigint NOT NULL
    );
    INSERT INTO dbo.equipment_maintenance (work_order, status, cost_cents) VALUES
        ('M-01', 'completed', 6400),
        ('M-02', 'scheduled', 12000),
        ('M-03', 'completed', 3100);
END;

COMMIT TRANSACTION;
