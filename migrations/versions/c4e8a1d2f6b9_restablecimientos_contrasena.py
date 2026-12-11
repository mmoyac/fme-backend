"""restablecimientos_contrasena: códigos para recuperar la contraseña del backoffice

Revision ID: c4e8a1d2f6b9
Revises: b7d2e4f19a30
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = 'c4e8a1d2f6b9'
down_revision = 'b7d2e4f19a30'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'restablecimientos_contrasena',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('codigo_hash', sa.String(64), nullable=False),
        sa.Column('expira_en', sa.DateTime(timezone=True), nullable=False),
        sa.Column('intentos', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('usado_en', sa.DateTime(timezone=True), nullable=True),
        sa.Column('anulado', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('ip', sa.String(64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_restablecimientos_contrasena_id', 'restablecimientos_contrasena', ['id'])
    op.create_index('ix_restablecimientos_contrasena_user_id', 'restablecimientos_contrasena', ['user_id'])


def downgrade():
    op.drop_index('ix_restablecimientos_contrasena_user_id', table_name='restablecimientos_contrasena')
    op.drop_index('ix_restablecimientos_contrasena_id', table_name='restablecimientos_contrasena')
    op.drop_table('restablecimientos_contrasena')
