"""medios pago por local (add-medios-pago-por-local)

Tabla de unión locales_medios_pago. Sin filas para un local = acepta todos los medios activos,
por lo que la migración no siembra datos y nada cambia hasta configurar un local.

Revision ID: 4f4ca1cbb104
Revises: 3c8791b667c8
Create Date: 2026-12-01 16:15:33.137018

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4f4ca1cbb104'
down_revision: Union[str, None] = '3c8791b667c8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'locales_medios_pago',
        sa.Column('local_id', sa.Integer(), sa.ForeignKey('locales.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('medio_pago_id', sa.Integer(), sa.ForeignKey('medios_pago.id', ondelete='CASCADE'), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table('locales_medios_pago')
