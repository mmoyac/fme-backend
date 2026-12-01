"""cuentas por pagar compras (add-cuentas-por-pagar-compras)

- proveedores.plazo_pago_dias (default 30)
- compras.total_documento, compras.fecha_vencimiento, compras.pago_historico
- tabla pagos_compra
- Backfill: total_documento = monto_total; facturas/ND existentes quedan como
  pago_historico = true con vencimiento = fecha de la compra.

Revision ID: 3c8791b667c8
Revises: a4d9e2b7c1f6
Create Date: 2026-12-01 15:03:00.731876

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3c8791b667c8'
down_revision: Union[str, None] = 'a4d9e2b7c1f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('proveedores', sa.Column('plazo_pago_dias', sa.Integer(), nullable=False, server_default='30'))

    op.add_column('compras', sa.Column('total_documento', sa.Numeric(12, 2), nullable=True))
    op.add_column('compras', sa.Column('fecha_vencimiento', sa.Date(), nullable=True))
    op.add_column('compras', sa.Column('pago_historico', sa.Boolean(), nullable=False, server_default=sa.false()))

    op.create_table(
        'pagos_compra',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('compra_id', sa.Integer(), sa.ForeignKey('compras.id', ondelete='CASCADE'), nullable=False),
        sa.Column('fecha', sa.Date(), nullable=False),
        sa.Column('monto', sa.Numeric(12, 2), nullable=False),
        sa.Column('medio_pago_id', sa.Integer(), sa.ForeignKey('medios_pago.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('referencia', sa.String(), nullable=True),
        sa.Column('notas', sa.Text(), nullable=True),
        sa.Column('creado_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('anulado', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('anulado_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('anulado_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.CheckConstraint('monto > 0', name='ck_pagos_compra_monto_positivo'),
    )
    op.create_index('ix_pagos_compra_id', 'pagos_compra', ['id'])
    op.create_index('ix_pagos_compra_compra_id', 'pagos_compra', ['compra_id'])

    # Backfill
    op.execute("UPDATE compras SET total_documento = monto_total")
    op.execute("""
        UPDATE compras c
           SET pago_historico = true,
               fecha_vencimiento = COALESCE(c.fecha_compra::date, CURRENT_DATE)
          FROM tipos_documento_tributario t
         WHERE t.id = c.tipo_documento_id
           AND t.codigo IN ('FAC', 'ND')
    """)


def downgrade() -> None:
    op.drop_index('ix_pagos_compra_compra_id', table_name='pagos_compra')
    op.drop_index('ix_pagos_compra_id', table_name='pagos_compra')
    op.drop_table('pagos_compra')
    op.drop_column('compras', 'pago_historico')
    op.drop_column('compras', 'fecha_vencimiento')
    op.drop_column('compras', 'total_documento')
    op.drop_column('proveedores', 'plazo_pago_dias')
