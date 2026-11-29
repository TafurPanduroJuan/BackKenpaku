import csv
import io
import json
import logging
import time
import uuid
import zoneinfo
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import UUID

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import (
    ChatLog,
    ChatRolEnum,
    MLEtiqueta,
    MLPrediction,
    MLSettings,
    User,
)
from app.db.session import get_db
from app.routers.auth import get_current_admin_user
from app.schemas.ml_admin import (
    AccionInfo,
    ColaItem,
    ColaResponse,
    ConfiguracionUpdateRequest,
    DistribucionDiaItem,
    DistribucionResponse,
    EtiquetaCreateRequest,
    EtiquetasResumenResponse,
    LibreriasInfo,
    ModeloInfoResponse,
    PrediccionItem,
    PrediccionesResponse,
    ProbarRequest,
    ProbarResponse,
    ProbabilidadItem,
    ReservadoEvaluacionItem,
    ReservadosResponse,
)
from app.services import intent_model
from app.services.intent_model import (
    CLASES,
    INFO_ACCIONES,
    INFO_BAJA_CONFIANZA,
    MODEL_DIR,
    RAW,
    _cargar,
    _predecir_con_modelo,
    predecir_intencion,
)
from app.services.rag_service import anonymize_text, contains_product_keyword

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/ml", tags=["Admin ML"])

ROOT = Path(__file__).resolve().parent.parent.parent
HOLDOUT_PATH = ROOT / "ml_training" / "datos" / "holdout_real_30.csv"


def _obtener_settings(db: Session) -> MLSettings:
    row = db.query(MLSettings).filter(MLSettings.id == 1).first()
    if not row:
        row = MLSettings(id=1, umbral_confianza=None, umbral_revision=0.80, updated_by="sistema")
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _obtener_meta_seguro() -> Optional[Dict[str, Any]]:
    try:
        _, meta = _cargar()
        return meta
    except Exception:
        meta_file = MODEL_DIR / "intent_model_meta.json"
        if meta_file.exists():
            try:
                return json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None


def _construir_modelo_info(db: Session) -> ModeloInfoResponse:
    ml_conf = _obtener_settings(db)
    meta = _obtener_meta_seguro()

    if not settings.ML_INTENT_ENABLED:
        estado = "desactivado"
    elif intent_model._estado.get("fallo_carga"):
        estado = "error_carga"
    else:
        try:
            intent_model._modelo()
            estado = "activo"
        except Exception:
            estado = "error_carga"

    umbral_defecto = float(meta.get("umbral_confianza", 0.5)) if meta else 0.5
    umbral_efectivo = (
        float(ml_conf.umbral_confianza) if ml_conf.umbral_confianza is not None else umbral_defecto
    )

    acciones: List[AccionInfo] = []
    meta_acciones = meta.get("acciones", {}) if meta else {}
    for k in sorted(CLASES.keys()):
        acciones.append(
            AccionInfo(
                intencion_id=k,
                intencion=CLASES[k],
                accion=str(meta_acciones.get(str(k), meta_acciones.get(k, "responder_con_asesor_ia"))),
                significado=INFO_ACCIONES[k]["significado"],
                que_hacer=INFO_ACCIONES[k]["que_hacer"],
            )
        )

    librerias = LibreriasInfo(
        sklearn=str(meta.get("sklearn", "")) if meta else "",
        pandas=str(meta.get("pandas", "")) if meta else "",
        numpy=str(meta.get("numpy", "")) if meta else "",
    )

    return ModeloInfoResponse(
        estado=estado,
        modelo=str(meta.get("modelo", "No disponible")) if meta else "No disponible",
        version=meta.get("version") if meta else None,
        fecha_entrenamiento=meta.get("fecha_entrenamiento") if meta else None,
        f1_macro_prueba=float(meta.get("F1_macro_prueba")) if meta and meta.get("F1_macro_prueba") is not None else None,
        accuracy_prueba=float(meta.get("accuracy_prueba")) if meta and meta.get("accuracy_prueba") is not None else None,
        filas_entrenamiento=int(meta.get("filas_entrenamiento")) if meta and meta.get("filas_entrenamiento") is not None else None,
        filas_prueba=int(meta.get("filas_prueba")) if meta and meta.get("filas_prueba") is not None else None,
        umbral_confianza=round(umbral_efectivo, 3),
        umbral_por_defecto=round(umbral_defecto, 3),
        umbral_revision=round(float(ml_conf.umbral_revision), 3),
        librerias=librerias,
        advertencia=meta.get("advertencia") if meta else None,
        acciones=acciones,
    )


@router.get("/modelo", response_model=ModeloInfoResponse)
def get_modelo_info(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Información del modelo vigente, estado, métricas y umbrales."""
    return _construir_modelo_info(db)


@router.put("/configuracion", response_model=ModeloInfoResponse)
def update_configuracion(
    payload: ConfiguracionUpdateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Actualiza los umbrales de confianza y de revisión."""
    meta = _obtener_meta_seguro()
    umbral_defecto = float(meta.get("umbral_confianza", 0.5)) if meta else 0.5
    umbral_efectivo = (
        payload.umbral_confianza if payload.umbral_confianza is not None else umbral_defecto
    )

    if payload.umbral_revision < umbral_efectivo:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "detail": "El umbral de revisión no puede ser menor que el umbral de confianza efectivo.",
                "code": "VALIDATION_ERROR",
            },
        )

    ml_conf = _obtener_settings(db)
    ml_conf.umbral_confianza = payload.umbral_confianza
    ml_conf.umbral_revision = payload.umbral_revision
    ml_conf.updated_at = datetime.now(timezone.utc)
    ml_conf.updated_by = admin.email
    db.commit()

    return _construir_modelo_info(db)


@router.post("/probar", response_model=ProbarResponse)
def probar_mensaje(
    payload: ProbarRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Prueba un mensaje contra el modelo o regla de respaldo sin generar chat logs ni alertas."""
    ml_conf = _obtener_settings(db)
    meta = _obtener_meta_seguro()
    umbral_defecto = float(meta.get("umbral_confianza", 0.5)) if meta else 0.5
    umbral_efectivo = (
        float(ml_conf.umbral_confianza) if ml_conf.umbral_confianza is not None else umbral_defecto
    )

    safe_text = anonymize_text(payload.mensaje_texto)
    ts_entrada = datetime.now(timezone.utc).isoformat()
    longitud = len(safe_text)
    contiene_kw = contains_product_keyword(payload.mensaje_texto)

    registro = {
        "mensaje_texto": safe_text,
        "timestamp": ts_entrada,
        "longitud_mensaje": longitud,
        "contiene_palabra_clave_producto": contiene_kw,
    }

    t0 = time.perf_counter()
    pred = predecir_intencion(registro, umbral=umbral_efectivo)
    latencia_ms = round((time.perf_counter() - t0) * 1000, 2)

    fuente = "modelo" if pred.get("modelo_version") is not None else "regla_respaldo"
    k = pred["intencion_id"]
    baja = pred["baja_confianza"]

    # Explicabilidad y probabilidades
    probabilidades: List[ProbabilidadItem] = []
    terminos_influyentes: List[str] = []

    if fuente == "modelo":
        try:
            modelo, _ = _cargar()
            entrada = pd.DataFrame([{r: registro.get(r) for r in RAW}])
            proba = modelo.predict_proba(entrada)[0]
            probabilidades = [
                ProbabilidadItem(
                    intencion_id=i,
                    intencion=CLASES[i],
                    probabilidad=round(float(proba[i]), 3),
                )
                for i in range(len(proba))
            ]

            prep = modelo.named_steps.get("prep")
            clf = modelo.named_steps.get("clf")
            feat = modelo.named_steps.get("feat")
            if prep is not None and clf is not None and feat is not None and hasattr(clf, "coef_"):
                X_prep = prep.transform(feat.transform(entrada))
                names = prep.get_feature_names_out()
                row = X_prep.tocsr()[0]
                coefs = clf.coef_[k]
                contribs = []
                for col_idx, val in zip(row.indices, row.data):
                    fname = names[col_idx]
                    if fname.startswith("tfidf_palabras__"):
                        c = coefs[col_idx] * val
                        if c > 0:
                            contribs.append((c, fname[len("tfidf_palabras__") :]))
                contribs.sort(reverse=True)
                terminos_influyentes = [t for _, t in contribs[:5]]
        except Exception:
            logger.exception("Error al calcular probabilidades o términos influyentes")

    if baja:
        significado = INFO_BAJA_CONFIANZA["significado"]
        que_hacer = INFO_BAJA_CONFIANZA["que_hacer"]
    else:
        significado = INFO_ACCIONES[k]["significado"]
        que_hacer = INFO_ACCIONES[k]["que_hacer"]

    # Registrar en ml_predictions
    try:
        pred_record = MLPrediction(
            id=uuid.uuid4(),
            created_at=datetime.now(timezone.utc),
            origen="probador",
            chat_log_id=None,
            mensaje_texto=safe_text,
            timestamp_entrada=ts_entrada,
            longitud_mensaje=longitud,
            contiene_palabra_clave_producto=bool(contiene_kw),
            intencion_id=k,
            probabilidad=pred.get("probabilidad"),
            baja_confianza=baja,
            accion=pred.get("accion"),
            modelo_version=pred.get("modelo_version"),
            umbral_usado=pred.get("umbral_usado"),
            fuente=fuente,
            latencia_ms=latencia_ms,
        )
        db.add(pred_record)
        db.commit()
    except Exception:
        db.rollback()

    return ProbarResponse(
        intencion_id=k,
        intencion=CLASES[k],
        probabilidad=pred["probabilidad"],
        baja_confianza=baja,
        accion=pred["accion"],
        modelo_version=pred.get("modelo_version"),
        umbral_usado=pred.get("umbral_usado", umbral_efectivo),
        fuente=fuente,
        latencia_ms=latencia_ms,
        probabilidades=probabilidades,
        terminos_influyentes=terminos_influyentes,
        significado=significado,
        que_hacer=que_hacer,
    )


@router.get("/distribucion", response_model=DistribucionResponse)
def get_distribucion(
    dias: int = Query(14, ge=1, le=90),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Distribución de intenciones de los últimos N días agrupados por día en America/Lima."""
    tz_lima = zoneinfo.ZoneInfo("America/Lima")
    ahora_lima = datetime.now(tz_lima)
    fecha_fin = ahora_lima.date()
    fecha_inicio = fecha_fin - timedelta(days=dias - 1)

    items_map: Dict[str, Dict[str, Any]] = {}
    cursor = fecha_inicio
    while cursor <= fecha_fin:
        f_str = cursor.isoformat()
        items_map[f_str] = {
            "fecha": f_str,
            "consulta": 0,
            "cotizacion": 0,
            "reclamo": 0,
            "compra": 0,
            "baja_confianza": 0,
            "sin_prediccion": 0,
        }
        cursor += timedelta(days=1)

    # Inicio en UTC con margen para cubrir la zona horaria
    inicio_utc = datetime.combine(fecha_inicio, datetime.min.time(), tzinfo=tz_lima).astimezone(timezone.utc)

    logs = (
        db.query(ChatLog)
        .filter(ChatLog.rol == ChatRolEnum.user, ChatLog.timestamp >= inicio_utc)
        .all()
    )

    for log in logs:
        ts = log.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        ts_lima = ts.astimezone(tz_lima)
        f_key = ts_lima.date().isoformat()
        if f_key not in items_map:
            continue

        item = items_map[f_key]
        if log.intencion_modelo is None or log.probabilidad_modelo is None:
            item["sin_prediccion"] += 1
            continue

        umbral = log.umbral_usado if log.umbral_usado is not None else 0.5
        if log.probabilidad_modelo < umbral:
            item["baja_confianza"] += 1
        elif log.intencion_modelo == 0:
            item["consulta"] += 1
        elif log.intencion_modelo == 1:
            item["cotizacion"] += 1
        elif log.intencion_modelo == 2:
            item["reclamo"] += 1
        elif log.intencion_modelo == 3:
            item["compra"] += 1
        else:
            item["sin_prediccion"] += 1

    return DistribucionResponse(
        zona="America/Lima",
        items=[DistribucionDiaItem(**d) for d in sorted(items_map.values(), key=lambda x: x["fecha"])],
    )


@router.get("/reservados", response_model=ReservadosResponse)
def get_reservados(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Evaluación del modelo vigente sobre el conjunto reservado (holdout)."""
    if not HOLDOUT_PATH.exists():
        return ReservadosResponse(
            estado="no_creado",
            motivo="El archivo holdout_real_30.csv no existe.",
        )

    try:
        df_holdout = pd.read_csv(HOLDOUT_PATH)
    except Exception as exc:
        return ReservadosResponse(
            estado="no_creado",
            motivo=f"Error al leer el archivo holdout: {exc}",
        )

    if len(df_holdout) < 30:
        return ReservadosResponse(
            estado="no_creado",
            motivo=f"El archivo holdout contiene {len(df_holdout)} filas (se requieren mínimo 30).",
        )

    if not settings.ML_INTENT_ENABLED or intent_model._estado.get("fallo_carga"):
        return ReservadosResponse(
            estado="modelo_no_disponible",
            motivo="El modelo de intención no está disponible o está apagado.",
        )

    try:
        _, meta = intent_model._modelo()
    except Exception as exc:
        return ReservadosResponse(
            estado="modelo_no_disponible",
            motivo=f"No se pudo cargar el modelo de intención: {exc}",
        )

    holdout_ids = meta.get("holdout_ids")
    if not holdout_ids:
        return ReservadosResponse(
            estado="no_valido",
            motivo="Los metadatos del modelo vigente no contienen la clave 'holdout_ids'. El modelo pudo haber sido entrenado con estos datos.",
        )

    set_ids_meta = {str(x) for x in holdout_ids}
    set_ids_archivo = {str(x) for x in df_holdout["id"]}
    if not set_ids_archivo.issubset(set_ids_meta):
        return ReservadosResponse(
            estado="no_valido",
            motivo="El modelo vigente no fue entrenado excluyendo todos los IDs del conjunto reservado.",
        )

    ml_conf = _obtener_settings(db)
    umbral_defecto = float(meta.get("umbral_confianza", 0.5))
    umbral_efectivo = (
        float(ml_conf.umbral_confianza) if ml_conf.umbral_confianza is not None else umbral_defecto
    )
    modelo_version = meta.get("version")

    total = len(df_holdout)
    aciertos = 0
    matriz = [[0 for _ in range(4)] for _ in range(4)]
    pendientes = 0
    items: List[ReservadoEvaluacionItem] = []
    registros_a_insertar: List[Dict[str, Any]] = []

    for _, row in df_holdout.iterrows():
        real = int(row["intencion_gold"])
        etiquetado_por = str(row.get("etiquetado_por", "") or "")
        if "pendiente" in etiquetado_por.lower():
            pendientes += 1

        reg = {
            "mensaje_texto": str(row["mensaje_texto"]),
            "timestamp": str(row.get("timestamp", "")),
            "longitud_mensaje": int(row.get("longitud_mensaje", len(str(row["mensaje_texto"])))),
            "contiene_palabra_clave_producto": bool(row.get("contiene_palabra_clave_producto", False)),
        }
        pred = _predecir_con_modelo(reg, umbral=umbral_efectivo)
        pred_k = pred["intencion_id"]
        es_acierto = bool(real == pred_k)
        if es_acierto:
            aciertos += 1

        if 0 <= real <= 3 and 0 <= pred_k <= 3:
            matriz[real][pred_k] += 1

        item_id_str = str(row["id"])
        items.append(
            ReservadoEvaluacionItem(
                id=item_id_str,
                mensaje_texto=str(row["mensaje_texto"]),
                intencion_real=real,
                intencion_predicha=pred_k,
                probabilidad=pred["probabilidad"],
                baja_confianza=pred["baja_confianza"],
                acierto=es_acierto,
                etiquetado_por=etiquetado_por,
            )
        )
        registros_a_insertar.append(
            {
                "chat_log_id": item_id_str,
                "mensaje_texto": str(row["mensaje_texto"]),
                "timestamp_entrada": str(row.get("timestamp", "")),
                "longitud_mensaje": int(row.get("longitud_mensaje", len(str(row["mensaje_texto"])))),
                "contiene_palabra_clave_producto": bool(row.get("contiene_palabra_clave_producto", False)),
                "intencion_id": pred_k,
                "probabilidad": pred["probabilidad"],
                "baja_confianza": pred["baja_confianza"],
                "accion": pred["accion"],
                "modelo_version": modelo_version,
                "umbral_usado": umbral_efectivo,
            }
        )

    # Registrar en ml_predictions sin duplicar id + versión + umbral
    try:
        cand_ids = [UUID(r["chat_log_id"]) for r in registros_a_insertar]
        existentes_query = (
            db.query(MLPrediction.chat_log_id)
            .filter(
                MLPrediction.origen == "reservados",
                MLPrediction.modelo_version == modelo_version,
                MLPrediction.umbral_usado == umbral_efectivo,
                MLPrediction.chat_log_id.in_(cand_ids),
            )
            .all()
        )
        existentes_set = {str(r[0]) for r in existentes_query if r[0]}

        now_utc = datetime.now(timezone.utc)
        for r in registros_a_insertar:
            if r["chat_log_id"] not in existentes_set:
                db.add(
                    MLPrediction(
                        id=uuid.uuid4(),
                        created_at=now_utc,
                        origen="reservados",
                        chat_log_id=UUID(r["chat_log_id"]),
                        mensaje_texto=r["mensaje_texto"],
                        timestamp_entrada=r["timestamp_entrada"],
                        longitud_mensaje=r["longitud_mensaje"],
                        contiene_palabra_clave_producto=r["contiene_palabra_clave_producto"],
                        intencion_id=r["intencion_id"],
                        probabilidad=r["probabilidad"],
                        baja_confianza=r["baja_confianza"],
                        accion=r["accion"],
                        modelo_version=r["modelo_version"],
                        umbral_usado=r["umbral_usado"],
                        fuente="modelo",
                        latencia_ms=None,
                    )
                )
        db.commit()
    except Exception:
        logger.exception("Error al registrar predicciones de reservados")
        try:
            db.rollback()
        except Exception:
            pass

    return ReservadosResponse(
        estado="valido",
        motivo=None,
        modelo_version=modelo_version,
        umbral_usado=umbral_efectivo,
        total=total,
        aciertos=aciertos,
        matriz=matriz,
        etiquetas_pendientes_validacion=pendientes,
        items=items,
    )


def _ids_holdout() -> set:
    if HOLDOUT_PATH.exists():
        try:
            df = pd.read_csv(HOLDOUT_PATH)
            return {str(x) for x in df["id"].dropna()}
        except Exception:
            pass
    return set()


@router.get("/cola", response_model=ColaResponse)
def get_cola_revision(
    filtro: str = Query("baja_confianza", pattern="^(baja_confianza|desacuerdo|todos)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Cola de mensajes de usuario sin etiquetar y fuera del conjunto reservado."""
    ml_conf = _obtener_settings(db)
    umbral_revision = float(ml_conf.umbral_revision)

    # Subquery de ya etiquetados
    sub_etiquetados = select(MLEtiqueta.chat_log_id)
    query = (
        db.query(ChatLog)
        .filter(ChatLog.rol == ChatRolEnum.user)
        .filter(~ChatLog.id.in_(sub_etiquetados))
    )

    holdout_set = _ids_holdout()
    if holdout_set:
        holdout_uuids = []
        for hid in holdout_set:
            try:
                holdout_uuids.append(UUID(hid))
            except Exception:
                pass
        if holdout_uuids:
            query = query.filter(~ChatLog.id.in_(holdout_uuids))

    if filtro == "baja_confianza":
        query = query.filter(
            ChatLog.probabilidad_modelo.isnot(None),
            ChatLog.probabilidad_modelo < umbral_revision,
        )
    elif filtro == "desacuerdo":
        query = query.filter(
            ChatLog.intencion_modelo.isnot(None),
            ChatLog.intencion_etiquetada.isnot(None),
            ChatLog.intencion_modelo != ChatLog.intencion_etiquetada,
        )

    total = query.count()
    rows = (
        query.order_by(ChatLog.timestamp.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [
        ColaItem(
            chat_log_id=str(r.id),
            id_conversacion=str(r.id_conversacion),
            timestamp=r.timestamp.isoformat() if r.timestamp else "",
            mensaje_texto=r.mensaje_texto,
            intencion_modelo=r.intencion_modelo,
            probabilidad_modelo=r.probabilidad_modelo,
            intencion_regla=r.intencion_etiquetada,
            modelo_version=r.modelo_version,
        )
        for r in rows
    ]

    return ColaResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/etiquetas")
def create_o_update_etiqueta(
    payload: EtiquetaCreateRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Crea o actualiza una etiqueta revisada (intencion_gold)."""
    holdout_set = _ids_holdout()
    if str(payload.chat_log_id) in holdout_set:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "detail": "El mensaje pertenece al conjunto reservado (holdout) y no puede ser etiquetado para entrenamiento.",
                "code": "CONFLICT",
            },
        )

    log = db.query(ChatLog).filter(ChatLog.id == payload.chat_log_id).first()
    if not log or log.rol != ChatRolEnum.user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "detail": "El mensaje no existe o no corresponde a un mensaje de usuario.",
                "code": "NOT_FOUND",
            },
        )

    if payload.mensaje_texto_revisado and payload.mensaje_texto_revisado.strip():
        texto_final = anonymize_text(payload.mensaje_texto_revisado.strip())
    else:
        texto_final = log.mensaje_texto

    longitud = len(texto_final)
    contiene_kw = contains_product_keyword(texto_final)

    existente = db.query(MLEtiqueta).filter(MLEtiqueta.chat_log_id == payload.chat_log_id).first()
    now_utc = datetime.now(timezone.utc)

    if existente:
        existente.mensaje_texto = texto_final
        existente.longitud_mensaje = longitud
        existente.contiene_palabra_clave_producto = bool(contiene_kw)
        existente.intencion_gold = payload.intencion_gold
        existente.nota = payload.nota
        existente.etiquetado_por = admin.email
        existente.updated_at = now_utc
    else:
        from app.services.rag_service import classify_intention

        regla_val = (
            log.intencion_etiquetada
            if log.intencion_etiquetada is not None
            else classify_intention(texto_final)
        )
        nueva = MLEtiqueta(
            id=uuid.uuid4(),
            chat_log_id=log.id,
            id_conversacion=log.id_conversacion,
            timestamp_mensaje=log.timestamp,
            mensaje_texto=texto_final,
            longitud_mensaje=longitud,
            contiene_palabra_clave_producto=bool(contiene_kw),
            intencion_regla_actual=regla_val,
            intencion_modelo=log.intencion_modelo,
            probabilidad_modelo=log.probabilidad_modelo,
            modelo_version=log.modelo_version,
            intencion_gold=payload.intencion_gold,
            nota=payload.nota,
            etiquetado_por=admin.email,
            updated_at=now_utc,
        )
        db.add(nueva)

    db.commit()
    return {"status": "ok", "chat_log_id": str(payload.chat_log_id)}


@router.get("/etiquetas/resumen", response_model=EtiquetasResumenResponse)
def get_etiquetas_resumen(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Resumen de etiquetas almacenadas por clase."""
    counts = (
        db.query(MLEtiqueta.intencion_gold, func.count(MLEtiqueta.id))
        .group_by(MLEtiqueta.intencion_gold)
        .all()
    )
    por_clase = {"0": 0, "1": 0, "2": 0, "3": 0}
    total = 0
    for k, cnt in counts:
        sk = str(k)
        if sk in por_clase:
            por_clase[sk] = cnt
        total += cnt

    return EtiquetasResumenResponse(total=total, por_clase=por_clase)


def _neutralizar_formula(val: Any) -> str:
    s = str(val) if val is not None else ""
    if s and s[0] in ("=", "+", "-", "@"):
        return f"'{s}"
    return s


@router.get("/etiquetas/exportar")
def exportar_etiquetas(
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Exporta todas las etiquetas a un archivo CSV UTF-8 compatible con el reentrenamiento."""
    rows = db.query(MLEtiqueta).order_by(MLEtiqueta.updated_at.asc()).all()

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")

    columnas = [
        "id",
        "id_conversacion",
        "timestamp",
        "mensaje_texto",
        "longitud_mensaje",
        "contiene_palabra_clave_producto",
        "intencion_regla_actual",
        "intencion_gold",
        "nota_etiquetado",
        "etiquetado_por",
    ]
    writer.writerow(columnas)

    for r in rows:
        ts_str = r.timestamp_mensaje.isoformat() if r.timestamp_mensaje else ""
        writer.writerow(
            [
                str(r.chat_log_id),
                str(r.id_conversacion),
                ts_str,
                _neutralizar_formula(r.mensaje_texto),
                r.longitud_mensaje,
                r.contiene_palabra_clave_producto,
                r.intencion_regla_actual,
                r.intencion_gold,
                _neutralizar_formula(r.nota),
                _neutralizar_formula(r.etiquetado_por),
            ]
        )

    csv_data = output.getvalue().encode("utf-8")
    return Response(
        content=csv_data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="chats_etiquetados.csv"'},
    )


@router.get("/predicciones", response_model=PrediccionesResponse)
def get_predicciones(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    origen: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    """Registro consultable de predicciones de ML."""
    query = db.query(MLPrediction)
    if origen:
        query = query.filter(MLPrediction.origen == origen)

    total = query.count()
    rows = (
        query.order_by(MLPrediction.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    items = [
        PrediccionItem(
            id=str(r.id),
            created_at=r.created_at.isoformat() if r.created_at else "",
            origen=r.origen,
            mensaje_texto=r.mensaje_texto,
            timestamp_entrada=r.timestamp_entrada,
            intencion_id=r.intencion_id,
            probabilidad=r.probabilidad,
            baja_confianza=r.baja_confianza,
            accion=r.accion,
            modelo_version=r.modelo_version,
            umbral_usado=r.umbral_usado,
            fuente=r.fuente,
            latencia_ms=r.latencia_ms,
        )
        for r in rows
    ]

    return PrediccionesResponse(items=items, total=total, page=page, page_size=page_size)
