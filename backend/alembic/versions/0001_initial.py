"""Initial MySQL schema.

Revision ID: 0001_initial
"""
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE users (id INT AUTO_INCREMENT PRIMARY KEY, clerk_id VARCHAR(191) NOT NULL UNIQUE, email VARCHAR(254), full_name VARCHAR(150), is_admin BOOL NOT NULL DEFAULT 0, is_active BOOL NOT NULL DEFAULT 1, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE partners (id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL UNIQUE, legal_name VARCHAR(200) NOT NULL, business_type VARCHAR(80) NOT NULL, contact_name VARCHAR(150) NOT NULL, contact_email VARCHAR(254) NOT NULL, contact_phone VARCHAR(32) NOT NULL, designation VARCHAR(80) NOT NULL, registered_address TEXT NOT NULL, city VARCHAR(100) NOT NULL, state VARCHAR(100) NOT NULL, postal_code VARCHAR(24) NOT NULL, country VARCHAR(100) NOT NULL, website VARCHAR(500), status VARCHAR(20) NOT NULL DEFAULT 'pending', created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, CONSTRAINT ck_partner_status CHECK (status IN ('pending','approved','rejected','suspended')), INDEX ix_partners_status (status), FOREIGN KEY (user_id) REFERENCES users(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE hotels (id INT AUTO_INCREMENT PRIMARY KEY, partner_id INT NOT NULL, name VARCHAR(200) NOT NULL, property_type VARCHAR(80) NOT NULL, city VARCHAR(100) NOT NULL, address TEXT NOT NULL, description TEXT NOT NULL, cancellation_policy TEXT NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending', created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY (partner_id) REFERENCES partners(id), INDEX ix_hotels_partner_id (partner_id), INDEX ix_hotels_city(city), INDEX ix_hotels_status(status), CONSTRAINT ck_hotel_status CHECK (status IN ('pending','approved','rejected','suspended'))) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE hotel_amenities (hotel_id INT NOT NULL, name VARCHAR(100) NOT NULL, PRIMARY KEY(hotel_id,name), FOREIGN KEY(hotel_id) REFERENCES hotels(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE hotel_photos (id INT AUTO_INCREMENT PRIMARY KEY, hotel_id INT NOT NULL, url VARCHAR(2048) NOT NULL, INDEX ix_hotel_photos_hotel_id(hotel_id), FOREIGN KEY(hotel_id) REFERENCES hotels(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE room_types (id INT AUTO_INCREMENT PRIMARY KEY, hotel_id INT NOT NULL, name VARCHAR(100) NOT NULL, capacity INT NOT NULL, total_rooms INT NOT NULL, base_rate DECIMAL(12,2) NOT NULL, currency VARCHAR(3) NOT NULL DEFAULT 'INR', created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, INDEX ix_room_types_hotel_id(hotel_id), FOREIGN KEY(hotel_id) REFERENCES hotels(id), CONSTRAINT uq_hotel_room_name UNIQUE(hotel_id,name), CONSTRAINT ck_room_positive CHECK(capacity > 0 AND total_rooms > 0 AND base_rate > 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE inventory (room_type_id INT NOT NULL, stay_date DATE NOT NULL, total INT NOT NULL, reserved INT NOT NULL DEFAULT 0, nightly_rate DECIMAL(12,2) NOT NULL, PRIMARY KEY(room_type_id,stay_date), FOREIGN KEY(room_type_id) REFERENCES room_types(id), CONSTRAINT ck_inventory_bounds CHECK(total >= 0 AND reserved >= 0 AND reserved <= total AND nightly_rate > 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE bookings (id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, room_type_id INT NOT NULL, check_in DATE NOT NULL, check_out DATE NOT NULL, rooms INT NOT NULL, guests INT NOT NULL, total_amount DECIMAL(12,2) NOT NULL, currency VARCHAR(3) NOT NULL DEFAULT 'INR', status VARCHAR(20) NOT NULL DEFAULT 'pending', expires_at DATETIME, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(user_id) REFERENCES users(id), FOREIGN KEY(room_type_id) REFERENCES room_types(id), INDEX ix_bookings_user_id(user_id), INDEX ix_bookings_room_type_id(room_type_id), INDEX ix_bookings_status(status), CONSTRAINT ck_booking_valid CHECK(check_out > check_in AND rooms > 0 AND guests > 0 AND total_amount >= 0), CONSTRAINT ck_booking_status CHECK(status IN ('pending','confirmed','cancelled','expired'))) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE payments (id INT AUTO_INCREMENT PRIMARY KEY, booking_id INT NOT NULL, provider_order_id VARCHAR(191) UNIQUE, provider_payment_id VARCHAR(191) UNIQUE, amount DECIMAL(12,2) NOT NULL, currency VARCHAR(3) NOT NULL DEFAULT 'INR', status VARCHAR(20) NOT NULL DEFAULT 'pending', created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(booking_id) REFERENCES bookings(id), INDEX ix_payments_booking_id(booking_id), CONSTRAINT ck_payment_amount CHECK(amount >= 0)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE reviews (id INT AUTO_INCREMENT PRIMARY KEY, booking_id INT NOT NULL UNIQUE, rating INT NOT NULL, comment TEXT, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(booking_id) REFERENCES bookings(id), CONSTRAINT ck_review_rating CHECK(rating BETWEEN 1 AND 5)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    op.execute("""CREATE TABLE audit_logs (id INT AUTO_INCREMENT PRIMARY KEY, actor_id INT NOT NULL, target_type VARCHAR(50) NOT NULL, target_id INT NOT NULL, action VARCHAR(80) NOT NULL, reason TEXT NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, FOREIGN KEY(actor_id) REFERENCES users(id), INDEX ix_audit_logs_actor_id(actor_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")


def downgrade():
    op.drop_table("audit_logs")
    op.drop_table("reviews")
    op.drop_table("payments")
    op.drop_table("bookings")
    op.drop_table("inventory")
    op.drop_table("room_types")
    op.drop_table("hotel_photos")
    op.drop_table("hotel_amenities")
    op.drop_table("hotels")
    op.drop_table("partners")
    op.drop_table("users")
