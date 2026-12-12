"""add document content hash

Revision ID: cadcbfa9c782
Revises: e13b542ba0ca
Create Date: 2026-12-07 15:55:15.074899

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cadcbfa9c782'
down_revision: Union[str, Sequence[str], None] = 'e13b542ba0ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None



def upgrade() -> None:
    # 1. Add the column temporarily as nullable.
    op.add_column(
        "documents",
        sa.Column("sha256", sa.String(length=64), nullable=True),
    )

    # 2. Backfill the existing document's hash.
    op.execute(
        """
        UPDATE documents
        SET sha256 = 'CF4046422EF523D96B857AB10DB868DCC5407F0B8B76EF755B589ABA88ED48E2'
        WHERE id = 'b9591219-42b3-430d-b9cb-00a4f60b0a73'
        """
    )

    # 3. Make the column mandatory.
    op.alter_column(
        "documents",
        "sha256",
        existing_type=sa.String(length=64),
        nullable=False,
    )

    # 4. Prevent duplicate document content.
    op.create_unique_constraint(
        "uq_documents_sha256",
        "documents",
        ["sha256"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_documents_sha256",
        "documents",
        type_="unique",
    )

    op.drop_column("documents", "sha256")


