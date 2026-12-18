"""caja chica por local y compras con boleta pagadas con caja chica (add-compras-boleta-caja-chica)

Revision ID: a4c2e8f1b7d3
Revises: e7c1a9b4d2f6
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = 'a4c2e8f1b7d3'
down_revision = 'e7c1a9b4d2f6'
branch_labels = None
depends_on = None

MENUS = [
    # (nombre, href, icono, orden, roles)
    # Orden 5: junto a Compras, Órdenes de compra y Recibir mercadería
    ('Compra con boleta', '/admin/compras/boleta', '🧾', 5, ('admin', 'administrador', 'vendedor')),
    ('Caja chica', '/admin/compras/caja-chica', '💵', 5, ('admin', 'administrador')),
]


def upgrade():
    op.create_table(
        'cajas_chicas',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('tenant_id', sa.Integer(), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('local_id', sa.Integer(), sa.ForeignKey('locales.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('nombre', sa.String(100), nullable=False),
        sa.Column('fondo_asignado', sa.Numeric(12, 2), nullable=False, server_default='0'),
        sa.Column('activa', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint('local_id', name='uix_caja_chica_local'),
    )
    op.create_index('ix_cajas_chicas_id', 'cajas_chicas', ['id'])
    op.create_index('ix_cajas_chicas_tenant_id', 'cajas_chicas', ['tenant_id'])

    op.create_table(
        'movimientos_caja_chica',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('caja_chica_id', sa.Integer(), sa.ForeignKey('cajas_chicas.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tipo', sa.String(10), nullable=False),
        sa.Column('fecha', sa.Date(), nullable=False),
        sa.Column('monto', sa.Numeric(12, 2), nullable=False),
        sa.Column('descripcion', sa.Text(), nullable=False),
        sa.Column('creado_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('anulado', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('anulado_motivo', sa.Text(), nullable=True),
        sa.Column('anulado_por_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('anulado_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("tipo IN ('CARGA', 'AJUSTE')", name='ck_mov_caja_chica_tipo'),
    )
    op.create_index('ix_movimientos_caja_chica_id', 'movimientos_caja_chica', ['id'])
    op.create_index('ix_movimientos_caja_chica_caja_chica_id', 'movimientos_caja_chica', ['caja_chica_id'])

    op.add_column('compras', sa.Column('caja_chica_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_compras_caja_chica', 'compras', 'cajas_chicas', ['caja_chica_id'], ['id'], ondelete='SET NULL')
    op.create_index('ix_compras_caja_chica_id', 'compras', ['caja_chica_id'])
    op.add_column('compras', sa.Column('precios_con_iva', sa.Boolean(), nullable=False, server_default='false'))

    conn = op.get_bind()
    for nombre, href, icono, orden, roles in MENUS:
        conn.execute(sa.text("""
            INSERT INTO menu_items (nombre, href, icon, orden, modulo)
            SELECT :nombre, :href, :icono, :orden, 'compras'
            WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE href = :href)
        """), dict(nombre=nombre, href=href, icono=icono, orden=orden))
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
    op.execute("DELETE FROM menu_items WHERE href IN ('/admin/compras/boleta', '/admin/compras/caja-chica')")
    op.drop_column('compras', 'precios_con_iva')
    op.drop_index('ix_compras_caja_chica_id', table_name='compras')
    op.drop_constraint('fk_compras_caja_chica', 'compras', type_='foreignkey')
    op.drop_column('compras', 'caja_chica_id')
    op.drop_table('movimientos_caja_chica')
    op.drop_table('cajas_chicas')
