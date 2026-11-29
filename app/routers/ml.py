import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rate_limit import check_ml_rate_limit
from app.db.models import MLPrediction, MLSettings
from app.db.session import get_db
from app.schemas.ml import IntentRequest, IntentResponse
from app.services.intent_model import predecir_intencion
from app.services.rag_service import anonymize_text, contains_product_keyword

router = APIRouter(prefix="/api/ml", tags=["Machine Learning"])


@router.post(
    "/intent",
    response_model=IntentResponse,
    dependencies=[Depends(check_ml_rate_limit)],
)
def clasificar_intencion(payload: IntentRequest, db: Session = Depends(get_db)):
    """Clasifica la intención de un mensaje (0 consulta, 1 cotización, 2 reclamo, 3 compra)."""
    umbral = None
    try:
        settings_row = db.query(MLSettings).filter(MLSettings.id == 1).first()
        if settings_row and settings_row.umbral_confianza is not None:
            umbral = float(settings_row.umbral_confianza)
    except Exception:
        db.rollback()

    safe_text = anonymize_text(payload.mensaje_texto)
    ts_entrada = payload.timestamp or datetime.now(timezone.utc).isoformat()
    longitud = len(safe_text)
    contiene_kw = payload.contiene_palabra_clave_producto
    if contiene_kw is None:
        contiene_kw = contains_product_keyword(payload.mensaje_texto)

    registro = {
        "mensaje_texto": safe_text,
        "timestamp": ts_entrada,
        "longitud_mensaje": longitud,
        "contiene_palabra_clave_producto": contiene_kw,
    }

    t0 = time.perf_counter()
    res = predecir_intencion(registro, umbral=umbral)
    latencia_ms = round((time.perf_counter() - t0) * 1000, 2)

    fuente = "modelo" if res.get("modelo_version") is not None else "regla_respaldo"

    try:
        pred_record = MLPrediction(
            id=uuid.uuid4(),
            created_at=datetime.now(timezone.utc),
            origen="api",
            chat_log_id=None,
            mensaje_texto=safe_text,
            timestamp_entrada=ts_entrada,
            longitud_mensaje=longitud,
            contiene_palabra_clave_producto=bool(contiene_kw),
            intencion_id=res.get("intencion_id"),
            probabilidad=res.get("probabilidad"),
            baja_confianza=res.get("baja_confianza"),
            accion=res.get("accion"),
            modelo_version=res.get("modelo_version"),
            umbral_usado=res.get("umbral_usado"),
            fuente=fuente,
            latencia_ms=latencia_ms,
        )
        db.add(pred_record)
        db.commit()
    except Exception:
        db.rollback()

    return res
