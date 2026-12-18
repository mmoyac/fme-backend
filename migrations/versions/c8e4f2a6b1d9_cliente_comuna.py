"""comuna en la ficha del cliente

Se usa para completar el despacho de las pre-ventas. La columna existió y se eliminó en
3b8f877b1bbf (tabla locales_cliente); se vuelve a agregar vacía.

Revision ID: c8e4f2a6b1d9
Revises: b5d9e2a7c4f1
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa

revision = "c8e4f2a6b1d9"
down_revision = "b5d9e2a7c4f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("clientes", sa.Column("comuna", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("clientes", "comuna")
