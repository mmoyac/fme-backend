"""ordenes_de_compra: órdenes de compra, recepción a ciegas y conciliación (add-ordenes-de-compra)

Revision ID: d9a3f7c2e15b
Revises: c4e8a1d2f6b9
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = 'd9a3f7c2e15b'
down_revision = 'c4e8a1d2f6b9'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'ordenes_compra',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('tenant_id', sa.Integer(), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('numero', sa.Integer(), nullable=False),
        sa.Column('proveedor_id', sa.Integer(), sa.ForeignKey('proveedores.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('local_id', sa.Integer(), sa.ForeignKey('locales.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('estado', sa.String(20), nullable=False, server_default='BORRADOR'),
        sa.Column('fecha_entrega_esperada', sa.Date(), nullable=True),
        sa.Column('notas', sa.Text(), nullable=True),
        sa.Column('monto_total', sa.Numeric(14, 2), nullable=False, server_default='0'),
        sa.Column('creado_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('emitida_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cerrada_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('cerrada_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('motivo_cierre', sa.Text(), nullable=True),
        sa.UniqueConstraint('tenant_id', 'numero', name='uix_orden_compra_tenant_numero'),
    )
    for col in ('id', 'tenant_id', 'proveedor_id', 'local_id', 'estado'):
        op.create_index(f'ix_ordenes_compra_{col}', 'ordenes_compra', [col])

    op.create_table(
        'detalles_orden_compra',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('orden_compra_id', sa.Integer(), sa.ForeignKey('ordenes_compra.id', ondelete='CASCADE'), nullable=False),
        sa.Column('producto_id', sa.Integer(), sa.ForeignKey('productos.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('cantidad', sa.Numeric(12, 3), nullable=False),
        sa.Column('precio_unitario', sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint('orden_compra_id', 'producto_id', name='uix_detalle_oc_producto'),
    )
    op.create_index('ix_detalles_orden_compra_id', 'detalles_orden_compra', ['id'])
    op.create_index('ix_detalles_orden_compra_orden_compra_id', 'detalles_orden_compra', ['orden_compra_id'])

    op.add_column('compras', sa.Column('orden_compra_id', sa.Integer(),
                                       sa.ForeignKey('ordenes_compra.id', ondelete='SET NULL'), nullable=True))
    op.add_column('compras', sa.Column('factura_registrada_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('compras', sa.Column('conciliada', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    op.add_column('compras', sa.Column('conciliacion_nota', sa.Text(), nullable=True))
    op.add_column('compras', sa.Column('conciliada_por_id', sa.Integer(),
                                       sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True))
    op.add_column('compras', sa.Column('conciliada_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_compras_orden_compra_id', 'compras', ['orden_compra_id'])

    op.create_table(
        'recepciones_oc',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('orden_compra_id', sa.Integer(), sa.ForeignKey('ordenes_compra.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('local_id', sa.Integer(), sa.ForeignKey('locales.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('estado', sa.String(20), nullable=False, server_default='EN_REVISION'),
        sa.Column('reconteo_usado', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('tipo_documento_id', sa.Integer(),
                  sa.ForeignKey('tipos_documento_tributario.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('numero_documento', sa.String(), nullable=True),
        sa.Column('notas', sa.Text(), nullable=True),
        sa.Column('recibido_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('confirmada_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('compra_id', sa.Integer(), sa.ForeignKey('compras.id', ondelete='SET NULL'), nullable=True),
    )
    op.create_index('ix_recepciones_oc_id', 'recepciones_oc', ['id'])
    op.create_index('ix_recepciones_oc_orden_compra_id', 'recepciones_oc', ['orden_compra_id'])

    op.create_table(
        'detalles_recepcion_oc',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('recepcion_id', sa.Integer(), sa.ForeignKey('recepciones_oc.id', ondelete='CASCADE'), nullable=False),
        sa.Column('producto_id', sa.Integer(), sa.ForeignKey('productos.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('detalle_oc_id', sa.Integer(),
                  sa.ForeignKey('detalles_orden_compra.id', ondelete='SET NULL'), nullable=True),
        sa.Column('cantidad_recibida', sa.Numeric(12, 3), nullable=False),
        sa.Column('cantidad_rechazada', sa.Numeric(12, 3), nullable=False, server_default='0'),
        sa.Column('motivo_rechazo', sa.Text(), nullable=True),
        sa.Column('motivo_fuera_oc', sa.Text(), nullable=True),
        sa.Column('marcado_reconteo', sa.Boolean(), nullable=False, server_default=sa.text('false')),
    )
    op.create_index('ix_detalles_recepcion_oc_id', 'detalles_recepcion_oc', ['id'])
    op.create_index('ix_detalles_recepcion_oc_recepcion_id', 'detalles_recepcion_oc', ['recepcion_id'])


def downgrade():
    op.drop_index('ix_detalles_recepcion_oc_recepcion_id', table_name='detalles_recepcion_oc')
    op.drop_index('ix_detalles_recepcion_oc_id', table_name='detalles_recepcion_oc')
    op.drop_table('detalles_recepcion_oc')
    op.drop_index('ix_recepciones_oc_orden_compra_id', table_name='recepciones_oc')
    op.drop_index('ix_recepciones_oc_id', table_name='recepciones_oc')
    op.drop_table('recepciones_oc')
    op.drop_index('ix_compras_orden_compra_id', table_name='compras')
    for col in ('conciliada_at', 'conciliada_por_id', 'conciliacion_nota', 'conciliada', 'factura_registrada_at', 'orden_compra_id'):
        op.drop_column('compras', col)
    op.drop_index('ix_detalles_orden_compra_orden_compra_id', table_name='detalles_orden_compra')
    op.drop_index('ix_detalles_orden_compra_id', table_name='detalles_orden_compra')
    op.drop_table('detalles_orden_compra')
    for col in ('estado', 'local_id', 'proveedor_id', 'tenant_id', 'id'):
        op.drop_index(f'ix_ordenes_compra_{col}', table_name='ordenes_compra')
    op.drop_table('ordenes_compra')
