"""pre-venta a clientes y plan de producción (add-preventa-clientes-masas)

Revision ID: b5d9e2a7c4f1
Revises: a4c2e8f1b7d3
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = 'b5d9e2a7c4f1'
down_revision = 'a4c2e8f1b7d3'
branch_labels = None
depends_on = None

MODULO = 'preventa_clientes'
# Lista vigente del check constraint de tenant_modulos (d3e4f5a6b7c8) + el módulo nuevo.
MODULOS_PREVIOS = ('ventas', 'cotizaciones', 'preventa', 'tienda_online', 'inventario', 'compras',
                   'produccion', 'etiquetado', 'despacho', 'cobranza', 'comisiones', 'fidelizacion')


def _check_modulos(modulos):
    op.drop_constraint('ck_tenant_modulos_modulo', 'tenant_modulos', type_='check')
    lista = ", ".join(f"'{m}'" for m in modulos)
    op.create_check_constraint('ck_tenant_modulos_modulo', 'tenant_modulos', f"modulo IN ({lista})")

MENUS = [
    # (nombre, href, icono, orden, roles)
    ('Pre-ventas', '/admin/preventas', '🗓️', 4, ('admin', 'administrador', 'vendedor')),
    ('Plan de producción', '/admin/produccion/plan', '📊', 51, ('admin', 'administrador', 'produccion')),
]


def upgrade():
    _check_modulos(MODULOS_PREVIOS + (MODULO,))

    op.add_column('pedidos', sa.Column('fecha_compromiso', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_pedidos_fecha_compromiso', 'pedidos', ['fecha_compromiso'])

    op.add_column('tenants', sa.Column('preventa_hora_corte', sa.Time(), nullable=False, server_default='14:00'))
    op.add_column('tenants', sa.Column('preventa_local_produccion_id', sa.Integer(), nullable=True))

    op.create_table(
        'pagos_pedido',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('tenant_id', sa.Integer(), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('pedido_id', sa.Integer(), sa.ForeignKey('pedidos.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tipo', sa.String(12), nullable=False),
        sa.Column('monto', sa.Numeric(12, 2), nullable=False),
        sa.Column('medio_pago_id', sa.Integer(), sa.ForeignKey('medios_pago.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('turno_caja_id', sa.Integer(), sa.ForeignKey('turnos_caja.id', ondelete='SET NULL'), nullable=True),
        sa.Column('usuario_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('fecha', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('observaciones', sa.Text(), nullable=True),
        sa.CheckConstraint("tipo IN ('ABONO', 'SALDO', 'DEVOLUCION')", name='ck_pagos_pedido_tipo'),
    )
    op.create_index('ix_pagos_pedido_id', 'pagos_pedido', ['id'])
    op.create_index('ix_pagos_pedido_tenant_id', 'pagos_pedido', ['tenant_id'])
    op.create_index('ix_pagos_pedido_pedido_id', 'pagos_pedido', ['pedido_id'])

    op.create_table(
        'preventa_orden_produccion',
        sa.Column('pedido_id', sa.Integer(), sa.ForeignKey('pedidos.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('orden_produccion_id', sa.Integer(), sa.ForeignKey('ordenes_produccion.id', ondelete='CASCADE'), primary_key=True),
    )
    op.create_index('ix_preventa_orden_produccion_orden_produccion_id', 'preventa_orden_produccion', ['orden_produccion_id'])

    conn = op.get_bind()
    conn.execute(sa.text("""
        INSERT INTO estados_pedido (codigo, nombre, descripcion, color, orden, es_final, activo)
        SELECT 'LISTO', 'Listo para retiro', 'Pre-venta producida, lista para entregar', 'teal-500', 4, false, true
        WHERE NOT EXISTS (SELECT 1 FROM estados_pedido WHERE codigo = 'LISTO')
    """))

    for nombre, href, icono, orden, roles in MENUS:
        conn.execute(sa.text("""
            INSERT INTO menu_items (nombre, href, icon, orden, modulo)
            SELECT :nombre, :href, :icono, :orden, :modulo
            WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE href = :href)
        """), dict(nombre=nombre, href=href, icono=icono, orden=orden, modulo=MODULO))
        conn.execute(sa.text("""
            INSERT INTO role_menu_permissions (role_id, menu_item_id)
            SELECT r.id, m.id
            FROM roles r CROSS JOIN menu_items m
            WHERE lower(r.nombre) = ANY(:roles) AND m.href = :href
              AND NOT EXISTS (
                  SELECT 1 FROM role_menu_permissions p WHERE p.role_id = r.id AND p.menu_item_id = m.id
              )
        """), dict(roles=list(roles), href=href))


def downgrade():
    conn = op.get_bind()
    hrefs = tuple(m[1] for m in MENUS)
    conn.execute(sa.text("DELETE FROM role_menu_permissions WHERE menu_item_id IN (SELECT id FROM menu_items WHERE href IN :hrefs)").bindparams(sa.bindparam('hrefs', expanding=True)), dict(hrefs=list(hrefs)))
    conn.execute(sa.text("DELETE FROM menu_items WHERE href IN :hrefs").bindparams(sa.bindparam('hrefs', expanding=True)), dict(hrefs=list(hrefs)))
    conn.execute(sa.text("DELETE FROM tenant_modulos WHERE modulo = :m"), dict(m=MODULO))
    _check_modulos(MODULOS_PREVIOS)
    conn.execute(sa.text("""
        DELETE FROM estados_pedido WHERE codigo = 'LISTO'
          AND NOT EXISTS (SELECT 1 FROM pedidos p WHERE p.estado_id = estados_pedido.id)
    """))

    op.drop_index('ix_preventa_orden_produccion_orden_produccion_id', table_name='preventa_orden_produccion')
    op.drop_table('preventa_orden_produccion')
    op.drop_index('ix_pagos_pedido_pedido_id', table_name='pagos_pedido')
    op.drop_index('ix_pagos_pedido_tenant_id', table_name='pagos_pedido')
    op.drop_index('ix_pagos_pedido_id', table_name='pagos_pedido')
    op.drop_table('pagos_pedido')

    op.drop_column('tenants', 'preventa_local_produccion_id')
    op.drop_column('tenants', 'preventa_hora_corte')
    op.drop_index('ix_pedidos_fecha_compromiso', table_name='pedidos')
    op.drop_column('pedidos', 'fecha_compromiso')
