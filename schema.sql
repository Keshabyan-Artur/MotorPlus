PRAGMA foreign_keys = ON;

BEGIN;

CREATE TABLE IF NOT EXISTS clients (
    id          INTEGER PRIMARY KEY,
    last_name   TEXT NOT NULL CHECK (trim(last_name) <> ''),
    first_name  TEXT NOT NULL CHECK (trim(first_name) <> ''),
    middle_name TEXT,
    phone       TEXT NOT NULL CHECK (trim(phone) <> '')
) STRICT;

CREATE TABLE IF NOT EXISTS vehicles (
    id                  INTEGER PRIMARY KEY,
    client_id           INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
    make                TEXT NOT NULL CHECK (trim(make) <> ''),
    model               TEXT NOT NULL CHECK (trim(model) <> ''),
    registration_number TEXT NOT NULL UNIQUE CHECK (trim(registration_number) <> '')
) STRICT;

CREATE TABLE IF NOT EXISTS employees (
    id            INTEGER PRIMARY KEY,
    full_name     TEXT NOT NULL CHECK (trim(full_name) <> ''),
    login         TEXT NOT NULL UNIQUE CHECK (trim(login) <> ''),
    password_hash TEXT NOT NULL CHECK (trim(password_hash) <> ''),
    role          TEXT NOT NULL CHECK (role IN ('receptionist', 'mechanic', 'manager'))
) STRICT;

CREATE TABLE IF NOT EXISTS services (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE CHECK (trim(name) <> ''),
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0)
) STRICT;

-- The order ID is also the number displayed in the application and on the work order.
CREATE TABLE IF NOT EXISTS work_orders (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id   INTEGER NOT NULL REFERENCES vehicles(id) ON DELETE RESTRICT,
    mechanic_id  INTEGER REFERENCES employees(id) ON DELETE RESTRICT,
    received_on  TEXT NOT NULL CHECK (date(received_on, '+0 days') IS received_on),
    mileage_km   INTEGER NOT NULL CHECK (mileage_km >= 0),
    request_text TEXT NOT NULL CHECK (trim(request_text) <> ''),
    status       TEXT NOT NULL DEFAULT 'Принят'
                 CHECK (status IN ('Принят', 'В работе', 'Выполнен', 'Закрыт', 'Отменён')),
    closed_on    TEXT CHECK (closed_on IS NULL OR (
        date(closed_on, '+0 days') IS closed_on AND closed_on >= received_on
    )),
    CHECK ((status = 'Закрыт') = (closed_on IS NOT NULL))
) STRICT;

-- Keep the agreed price even when the price in the service catalog changes.
CREATE TABLE IF NOT EXISTS work_order_items (
    id               INTEGER PRIMARY KEY,
    work_order_id    INTEGER NOT NULL REFERENCES work_orders(id) ON DELETE RESTRICT,
    service_id       INTEGER NOT NULL REFERENCES services(id) ON DELETE RESTRICT,
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_vehicles_client ON vehicles(client_id);
CREATE INDEX IF NOT EXISTS idx_work_orders_vehicle ON work_orders(vehicle_id);
CREATE INDEX IF NOT EXISTS idx_work_orders_mechanic ON work_orders(mechanic_id);
CREATE INDEX IF NOT EXISTS idx_work_orders_closed
    ON work_orders(closed_on) WHERE status = 'Закрыт';
CREATE INDEX IF NOT EXISTS idx_work_order_items_order ON work_order_items(work_order_id);
CREATE INDEX IF NOT EXISTS idx_work_order_items_service ON work_order_items(service_id);

CREATE TRIGGER IF NOT EXISTS require_mechanic_on_order_insert
BEFORE INSERT ON work_orders
WHEN EXISTS (SELECT 1 FROM employees WHERE id = NEW.mechanic_id AND role <> 'mechanic')
BEGIN
    SELECT RAISE(ABORT, 'К заказу можно назначить только механика');
END;

CREATE TRIGGER IF NOT EXISTS require_mechanic_on_order_update
BEFORE UPDATE OF mechanic_id ON work_orders
WHEN EXISTS (SELECT 1 FROM employees WHERE id = NEW.mechanic_id AND role <> 'mechanic')
BEGIN
    SELECT RAISE(ABORT, 'К заказу можно назначить только механика');
END;

CREATE TRIGGER IF NOT EXISTS keep_role_for_assigned_mechanic
BEFORE UPDATE OF role ON employees
WHEN NEW.role <> 'mechanic'
     AND EXISTS (SELECT 1 FROM work_orders WHERE mechanic_id = OLD.id)
BEGIN
    SELECT RAISE(ABORT, 'Нельзя сменить роль механика, связанного с заказом');
END;

-- История обслуживания не переносится к другому клиенту при правке карточки.
CREATE TRIGGER IF NOT EXISTS keep_vehicle_owner_for_order_history
BEFORE UPDATE OF client_id ON vehicles
WHEN NEW.client_id <> OLD.client_id
     AND EXISTS (SELECT 1 FROM work_orders WHERE vehicle_id = OLD.id)
BEGIN
    SELECT RAISE(ABORT, 'Этот автомобиль связан с историей заказов');
END;

COMMIT;
