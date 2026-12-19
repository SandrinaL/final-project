"""Начальная схема: пользователи, переговорки, брони, ключи идемпотентности + сид

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

from app.security import hash_password

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Расширение нужно, чтобы в EXCLUDE-ограничении сравнивать resource_id оператором «=» в GiST-индексе.
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    users = op.create_table(
        "users",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("username", sa.String(64), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.CheckConstraint("role IN ('user','admin')", name="ck_users_role"),
    )

    op.create_table(
        "resources",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("capacity", sa.Integer, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("capacity BETWEEN 1 AND 500", name="ck_resources_capacity"),
    )

    op.create_table(
        "bookings",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("resource_id", sa.BigInteger, sa.ForeignKey("resources.id"), nullable=False),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("calendar_data_stale", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("ends_at > starts_at", name="ck_bookings_interval"),
        sa.CheckConstraint("status IN ('pending','confirmed','cancelled')", name="ck_bookings_status"),
    )

    # ГЛАВНОЕ: непересечение броней гарантирует сама база данных.
    #  * resource_id WITH =            — сравниваем только брони ОДНОЙ переговорки;
    #  * tstzrange(..., '[)') WITH &&  — полуоткрытые интервалы: 10-11 и 11-12 не пересекаются;
    #  * WHERE status <> 'cancelled'   — отменённая бронь освобождает слот.
    # autogenerate такое ограничение не создаёт, поэтому оно написано вручную.
    op.execute(
        """
        ALTER TABLE bookings
        ADD CONSTRAINT bookings_no_overlap
        EXCLUDE USING gist (
            resource_id WITH =,
            tstzrange(starts_at, ends_at, '[)') WITH &&
        ) WHERE (status <> 'cancelled')
        """
    )

    # Индексы под реальные запросы:
    # список «мои брони» с сортировкой по starts_at / created_at
    op.create_index("ix_bookings_user_starts", "bookings", ["user_id", "starts_at"])
    op.create_index("ix_bookings_user_created", "bookings", ["user_id", "created_at"])
    # подсчёт активных броней пользователя (лимит 5)
    op.create_index(
        "ix_bookings_user_active", "bookings", ["user_id", "ends_at"], postgresql_where=sa.text("status <> 'cancelled'")
    )
    # фоновая автоотмена: ищем только pending, по времени создания
    op.create_index(
        "ix_bookings_pending_created", "bookings", ["created_at"], postgresql_where=sa.text("status = 'pending'")
    )
    # Доступность по переговорке использует GiST-индекс самого EXCLUDE-ограничения.

    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.BigInteger, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("booking_id", sa.BigInteger, sa.ForeignKey("bookings.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "key", name="uq_idempotency_user_key"),
    )

    # Первоначальные данные
    op.bulk_insert(
        users,
        [
            {"username": "alice", "password_hash": hash_password("alice-secret"), "role": "user"},
            {"username": "bob", "password_hash": hash_password("bob-secret"), "role": "user"},
            {"username": "admin", "password_hash": hash_password("admin-secret"), "role": "admin"},
        ],
    )


def downgrade() -> None:
    op.drop_table("idempotency_keys")
    op.drop_table("bookings")
    op.drop_table("resources")
    op.drop_table("users")
