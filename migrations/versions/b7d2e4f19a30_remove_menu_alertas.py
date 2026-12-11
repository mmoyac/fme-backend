"""remove menu alertas (KPIs se ven en el dashboard)

Revision ID: b7d2e4f19a30
Revises: 4f4ca1cbb104
Create Date: 2026-12-07

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'b7d2e4f19a30'
down_revision: Union[str, None] = '4f4ca1cbb104'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # role_menu_permissions tiene ON DELETE CASCADE
    op.execute("DELETE FROM menu_items WHERE href = '/admin/alertas'")


def downgrade() -> None:
    pass
