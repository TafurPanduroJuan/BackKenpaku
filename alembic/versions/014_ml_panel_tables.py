"""Panel IA: ml_settings, ml_predictions, ml_etiquetas y campos en chat_logs.

Revision ID: 014
Revises: 013
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "014"
down_revision: Union[str, None] = "013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector():
    return sa.inspect(op.get_bind())


def _tablas() -> set:
    return set(_inspector().get_table_names())


def _columnas(tabla: str) -> set:
    if tabla not in _tablas():
        return set()
    return {c["name"] for c in _inspector().get_columns(tabla)}


def upgrade() -> None:
    tablas = _tablas()
    cols_chat = _columnas("chat_logs")

    # 1. Columnas en chat_logs
    if "chat_logs" in tablas:
        if "modelo_version" not in cols_chat:
            op.add_column("chat_logs", sa.Column("modelo_version", sa.String(length=64), nullable=True))
        if "umbral_usado" not in cols_chat:
            op.add_column("chat_logs", sa.Column("umbral_usado", sa.Float(), nullable=True))

    # 2. ml_settings (una sola fila id=1)
    if "ml_settings" not in tablas:
        op.create_table(
            "ml_settings",
            sa.Column("id", sa.Integer(), primary_key=True, default=1),
            sa.Column("umbral_confianza", sa.Float(), nullable=True),
            sa.Column("umbral_revision", sa.Float(), nullable=False, server_default="0.80"),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_by", sa.String(length=150), nullable=True),
        )
        # Fila por defecto id=1
        op.execute(
            "INSERT INTO ml_settings (id, umbral_confianza, umbral_revision, updated_at, updated_by) "
            "VALUES (1, NULL, 0.80, CURRENT_TIMESTAMP, 'sistema')"
        )

    # 3. ml_predictions
    if "ml_predictions" not in tablas:
        op.create_table(
            "ml_predictions",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("origen", sa.String(length=20), nullable=False),
            sa.Column("chat_log_id", sa.Uuid(as_uuid=True), nullable=True),
            sa.Column("mensaje_texto", sa.Text(), nullable=False),
            sa.Column("timestamp_entrada", sa.String(length=50), nullable=False),
            sa.Column("longitud_mensaje", sa.Integer(), nullable=False),
            sa.Column("contiene_palabra_clave_producto", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("intencion_id", sa.Integer(), nullable=True),
            sa.Column("probabilidad", sa.Float(), nullable=True),
            sa.Column("baja_confianza", sa.Boolean(), nullable=True),
            sa.Column("accion", sa.String(length=100), nullable=True),
            sa.Column("modelo_version", sa.String(length=64), nullable=True),
            sa.Column("umbral_usado", sa.Float(), nullable=True),
            sa.Column("fuente", sa.String(length=30), nullable=False),
            sa.Column("latencia_ms", sa.Float(), nullable=True),
        )
        op.create_index("ix_ml_predictions_created_at", "ml_predictions", ["created_at"], unique=False)
        op.create_index("ix_ml_predictions_chat_log_id", "ml_predictions", ["chat_log_id"], unique=False)

    # 4. ml_etiquetas
    if "ml_etiquetas" not in tablas:
        op.create_table(
            "ml_etiquetas",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("chat_log_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
            sa.Column("id_conversacion", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("timestamp_mensaje", sa.DateTime(timezone=True), nullable=True),
            sa.Column("mensaje_texto", sa.Text(), nullable=False),
            sa.Column("longitud_mensaje", sa.Integer(), nullable=False),
            sa.Column("contiene_palabra_clave_producto", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("intencion_regla_actual", sa.Integer(), nullable=False),
            sa.Column("intencion_modelo", sa.Integer(), nullable=True),
            sa.Column("probabilidad_modelo", sa.Float(), nullable=True),
            sa.Column("modelo_version", sa.String(length=64), nullable=True),
            sa.Column("intencion_gold", sa.Integer(), nullable=False),
            sa.Column("nota", sa.Text(), nullable=True),
            sa.Column("etiquetado_por", sa.String(length=150), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_ml_etiquetas_chat_log_id", "ml_etiquetas", ["chat_log_id"], unique=True)
        op.create_index("ix_ml_etiquetas_id_conversacion", "ml_etiquetas", ["id_conversacion"], unique=False)


def downgrade() -> None:
    tablas = _tablas()

    if "ml_etiquetas" in tablas:
        op.drop_index("ix_ml_etiquetas_id_conversacion", table_name="ml_etiquetas")
        op.drop_index("ix_ml_etiquetas_chat_log_id", table_name="ml_etiquetas")
        op.drop_table("ml_etiquetas")

    if "ml_predictions" in tablas:
        op.drop_index("ix_ml_predictions_chat_log_id", table_name="ml_predictions")
        op.drop_index("ix_ml_predictions_created_at", table_name="ml_predictions")
        op.drop_table("ml_predictions")

    if "ml_settings" in tablas:
        op.drop_table("ml_settings")

    if "chat_logs" in tablas:
        cols_chat = _columnas("chat_logs")
        if "umbral_usado" in cols_chat:
            op.drop_column("chat_logs", "umbral_usado")
        if "modelo_version" in cols_chat:
            op.drop_column("chat_logs", "modelo_version")
