"""notas de crédito y devoluciones a proveedor

Tablas nuevas, sin cambios en tablas existentes (add-devolucion-nota-credito-proveedor).

Revision ID: d7a3c9e5f2b8
Revises: c8e4f2a6b1d9
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa

revision = "d7a3c9e5f2b8"
down_revision = "c8e4f2a6b1d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "devoluciones_proveedor",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("compra_id", sa.Integer(), sa.ForeignKey("compras.id", ondelete="CASCADE"), nullable=False),
        sa.Column("local_id", sa.Integer(), sa.ForeignKey("locales.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="REGISTRADA"),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=True),
        sa.Column("creado_por_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("anulada_por_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("anulada_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_devoluciones_proveedor_id", "devoluciones_proveedor", ["id"])
    op.create_index("ix_devoluciones_proveedor_tenant_id", "devoluciones_proveedor", ["tenant_id"])
    op.create_index("ix_devoluciones_proveedor_compra_id", "devoluciones_proveedor", ["compra_id"])

    op.create_table(
        "detalles_devolucion_proveedor",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("devolucion_id", sa.Integer(), sa.ForeignKey("devoluciones_proveedor.id", ondelete="CASCADE"), nullable=False),
        sa.Column("producto_id", sa.Integer(), sa.ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("detalle_compra_id", sa.Integer(), sa.ForeignKey("detalles_compra.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cantidad", sa.Numeric(12, 3), nullable=False),
        sa.Column("precio_unitario", sa.Numeric(12, 2), nullable=False),
        sa.Column("cantidad_inventario", sa.Numeric(12, 3), nullable=False),
    )
    op.create_index("ix_detalles_devolucion_proveedor_id", "detalles_devolucion_proveedor", ["id"])
    op.create_index("ix_detalles_devolucion_proveedor_devolucion_id", "detalles_devolucion_proveedor", ["devolucion_id"])

    op.create_table(
        "notas_credito_proveedor",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("compra_id", sa.Integer(), sa.ForeignKey("compras.id", ondelete="CASCADE"), nullable=False),
        sa.Column("proveedor_id", sa.Integer(), sa.ForeignKey("proveedores.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("devolucion_id", sa.Integer(), sa.ForeignKey("devoluciones_proveedor.id", ondelete="SET NULL"), nullable=True),
        sa.Column("recepcion_oc_id", sa.Integer(), sa.ForeignKey("recepciones_oc.id", ondelete="SET NULL"), nullable=True),
        sa.Column("origen", sa.String(length=20), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="PENDIENTE"),
        sa.Column("monto_esperado", sa.Numeric(12, 2), nullable=True),
        sa.Column("monto_total", sa.Numeric(12, 2), nullable=True),
        sa.Column("numero_documento", sa.String(), nullable=True),
        sa.Column("fecha_emision", sa.Date(), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.Column("motivo_descarte", sa.Text(), nullable=True),
        sa.Column("creado_por_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("registrada_por_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("registrada_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("descartada_por_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("descartada_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_notas_credito_proveedor_id", "notas_credito_proveedor", ["id"])
    op.create_index("ix_notas_credito_proveedor_tenant_id", "notas_credito_proveedor", ["tenant_id"])
    op.create_index("ix_notas_credito_proveedor_compra_id", "notas_credito_proveedor", ["compra_id"])
    op.create_index("ix_notas_credito_proveedor_proveedor_id", "notas_credito_proveedor", ["proveedor_id"])
    op.create_index("ix_notas_credito_proveedor_estado", "notas_credito_proveedor", ["estado"])
    op.create_index(
        "uq_nc_proveedor_numero_registrada", "notas_credito_proveedor",
        ["tenant_id", "proveedor_id", "numero_documento"], unique=True,
        postgresql_where=sa.text("estado = 'REGISTRADA'"),
    )


def downgrade() -> None:
    op.drop_table("notas_credito_proveedor")
    op.drop_table("detalles_devolucion_proveedor")
    op.drop_table("devoluciones_proveedor")
