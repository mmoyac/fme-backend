"""menú: Órdenes de compra (admin) y Recibir mercadería (admin y vendedor) (add-ordenes-de-compra)

Revision ID: e7c1a9b4d2f6
Revises: d9a3f7c2e15b
Create Date: 2026-12-11
"""
from alembic import op
import sqlalchemy as sa

revision = 'e7c1a9b4d2f6'
down_revision = 'd9a3f7c2e15b'
branch_labels = None
depends_on = None

MENUS = [
    # (nombre, href, icono, orden, roles)
    ('Órdenes de compra', '/admin/compras/ordenes', '📝', 5, ('admin', 'administrador')),
    ('Recibir mercadería', '/admin/compras/recepcion', '📥', 5, ('admin', 'administrador', 'vendedor')),
]


def upgrade():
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
    # role_menu_permissions tiene ON DELETE CASCADE
    op.execute("DELETE FROM menu_items WHERE href IN ('/admin/compras/ordenes', '/admin/compras/recepcion')")
