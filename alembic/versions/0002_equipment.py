"""Расширение: оборудование переговорок

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "equipment",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # Название уникально без учёта регистра: «Проектор» и «проектор» — одно и то же.
    op.execute("CREATE UNIQUE INDEX uq_equipment_name_lower ON equipment (lower(name))")

    op.create_table(
        "resource_equipment",
        sa.Column("resource_id", sa.BigInteger, sa.ForeignKey("resources.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("equipment_id", sa.BigInteger, sa.ForeignKey("equipment.id", ondelete="CASCADE"), primary_key=True),
    )
    # Обратный поиск «в каких переговорках есть X» идёт по equipment_id.
    op.create_index("ix_resource_equipment_equipment", "resource_equipment", ["equipment_id"])


def downgrade() -> None:
    op.drop_table("resource_equipment")
    op.drop_table("equipment")
