import csv
import io
import uuid
import zoneinfo
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.core.security import create_access_token, get_password_hash
from app.db.models import (
    ChatLog,
    ChatRolEnum,
    MLEtiqueta,
    MLPrediction,
    MLSettings,
    User,
    UserRolEnum,
)
from app.services import chat_retention_service, intent_model, rag_service

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def admin_user(db_session):
    user = User(
        email="admin_ml@kenpaku.pe",
        password_hash=get_password_hash("AdminPass2026!"),
        rol=UserRolEnum.admin,
        activo=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def admin_headers(admin_user):
    token = create_access_token(subject=admin_user.email)
    return {"Authorization": f"Bearer {token}"}


# 1. 401 sin token en cada endpoint
def test_endpoints_requieren_autenticacion(client):
    endpoints = [
        ("GET", "/api/admin/ml/modelo", None),
        ("PUT", "/api/admin/ml/configuracion", {"umbral_confianza": 0.5, "umbral_revision": 0.8}),
        ("POST", "/api/admin/ml/probar", {"mensaje_texto": "hola"}),
        ("GET", "/api/admin/ml/distribucion", None),
        ("GET", "/api/admin/ml/reservados", None),
        ("GET", "/api/admin/ml/cola", None),
        ("POST", "/api/admin/ml/etiquetas", {"chat_log_id": str(uuid.uuid4()), "intencion_gold": 0}),
        ("GET", "/api/admin/ml/etiquetas/resumen", None),
        ("GET", "/api/admin/ml/etiquetas/exportar", None),
        ("GET", "/api/admin/ml/predicciones", None),
    ]
    for metodo, url, body in endpoints:
        if metodo == "GET":
            r = client.get(url)
        elif metodo == "PUT":
            r = client.put(url, json=body)
        else:
            r = client.post(url, json=body)
        assert r.status_code == 401, f"{metodo} {url} devolvió {r.status_code} en vez de 401"


# 2. Ficha con modelo activo, desactivado y error de carga
def test_ficha_modelo(client, admin_headers, monkeypatch):
    # Activo
    r = client.get("/api/admin/ml/modelo", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["estado"] == "activo"
    assert data["version"] == "cacb9db5c01f"
    assert len(data["acciones"]) == 4
    for a in data["acciones"]:
        assert a["significado"] and a["que_hacer"]

    # Desactivado
    monkeypatch.setattr(intent_model.settings, "ML_INTENT_ENABLED", False)
    r2 = client.get("/api/admin/ml/modelo", headers=admin_headers)
    assert r2.status_code == 200
    assert r2.json()["estado"] == "desactivado"

    # Error de carga
    monkeypatch.setattr(intent_model.settings, "ML_INTENT_ENABLED", True)
    monkeypatch.setattr(intent_model, "_estado", {"fallo_carga": True})
    r3 = client.get("/api/admin/ml/modelo", headers=admin_headers)
    assert r3.status_code == 200
    assert r3.json()["estado"] == "error_carga"


# 3. Rangos de umbral y que el nuevo umbral cambie baja_confianza en el chat
def test_configuracion_rangos_y_efecto_en_chat(client, admin_headers, db_session, monkeypatch):
    # Fallos de rango
    assert client.put("/api/admin/ml/configuracion", headers=admin_headers,
                      json={"umbral_confianza": 0.25, "umbral_revision": 0.80}).status_code == 422
    assert client.put("/api/admin/ml/configuracion", headers=admin_headers,
                      json={"umbral_confianza": 0.98, "umbral_revision": 0.80}).status_code == 422
    assert client.put("/api/admin/ml/configuracion", headers=admin_headers,
                      json={"umbral_confianza": 0.50, "umbral_revision": 0.45}).status_code == 422
    # umbral_revision menor que umbral_confianza efectivo
    assert client.put("/api/admin/ml/configuracion", headers=admin_headers,
                      json={"umbral_confianza": 0.85, "umbral_revision": 0.70}).status_code == 422

    # Configuración válida: elevamos el umbral a 0.85
    r = client.put("/api/admin/ml/configuracion", headers=admin_headers,
                   json={"umbral_confianza": 0.85, "umbral_revision": 0.90})
    assert r.status_code == 200
    assert r.json()["umbral_confianza"] == 0.85

    # 'me llego algo raro' tiene prob ~0.67 para Reclamo. Con umbral 0.85 es baja_confianza -> NO deriva
    monkeypatch.setattr(rag_service, "generate_llm_reply", lambda *a, **k: ("Ok", False, None))
    chat_res = client.post("/api/chat", json={"message": "me llego algo raro"}).json()
    conv_id = uuid.UUID(chat_res["conversation_id"])
    log = db_session.query(ChatLog).filter(ChatLog.id_conversacion == conv_id, ChatLog.rol == ChatRolEnum.user).one()
    assert log.umbral_usado == 0.85
    # Al ser baja_confianza (por umbral 0.85), NO fuerza handoff
    assert chat_res["handoff"] is False


# 4. Registro de predicciones en chat, api y probador, con versión y umbral
def test_registro_predicciones_fuentes(client, admin_headers, db_session, monkeypatch):
    monkeypatch.setattr(rag_service, "generate_llm_reply", lambda *a, **k: ("Ok", False, None))
    # 1. Chat
    c_res = client.post("/api/chat", json={"message": "quiero comprar 10 tubos redondos"}).json()
    conv_id = uuid.UUID(c_res["conversation_id"])
    u_log = db_session.query(ChatLog).filter(ChatLog.id_conversacion == conv_id, ChatLog.rol == ChatRolEnum.user).one()
    pred_chat = db_session.query(MLPrediction).filter(MLPrediction.chat_log_id == u_log.id).first()
    assert pred_chat is not None
    assert pred_chat.origen == "chat"
    assert pred_chat.modelo_version == "cacb9db5c01f"
    assert pred_chat.umbral_usado is not None
    assert pred_chat.fuente == "modelo"

    # 2. API
    api_res = client.post("/api/ml/intent", json={"mensaje_texto": "cuanto cuesta la plancha"}).json()
    pred_api = db_session.query(MLPrediction).filter(MLPrediction.origen == "api").order_by(MLPrediction.created_at.desc()).first()
    assert pred_api is not None
    assert pred_api.chat_log_id is None
    assert pred_api.intencion_id == api_res["intencion_id"]
    assert pred_api.modelo_version == "cacb9db5c01f"

    # 3. Probador
    prob_res = client.post("/api/admin/ml/probar", headers=admin_headers,
                           json={"mensaje_texto": "necesito cotizar tubos LAC"}).json()
    assert prob_res["fuente"] == "modelo"
    assert len(prob_res["probabilidades"]) == 4
    assert isinstance(prob_res["terminos_influyentes"], list)
    pred_prob = db_session.query(MLPrediction).filter(MLPrediction.origen == "probador").order_by(MLPrediction.created_at.desc()).first()
    assert pred_prob is not None
    assert pred_prob.intencion_id == prob_res["intencion_id"]


# 5. Probador sin Telegram ni chat_logs
def test_probador_aislado(client, admin_headers, db_session, monkeypatch):
    telegram_calls = []
    monkeypatch.setattr("app.routers.chat.notify_chat_handoff", lambda *a, **k: telegram_calls.append(a))
    monkeypatch.setattr("app.routers.chat.notify_chat_purchase_intent", lambda *a, **k: telegram_calls.append(a))

    count_logs_before = db_session.query(ChatLog).count()
    res = client.post("/api/admin/ml/probar", headers=admin_headers,
                      json={"mensaje_texto": "quiero comprar urgente 100 tubos"}).json()
    assert res["intencion_id"] == 3
    assert len(telegram_calls) == 0
    assert db_session.query(ChatLog).count() == count_logs_before


# 6. Entradas vacías, solo espacios o > 500 caracteres -> 422
def test_validaciones_mensaje_texto(client, admin_headers):
    for endpoint in ["/api/ml/intent", "/api/admin/ml/probar"]:
        headers = admin_headers if "admin" in endpoint else {}
        r_vacio = client.post(endpoint, headers=headers, json={"mensaje_texto": ""})
        assert r_vacio.status_code == 422
        assert "no puede estar vacío" in r_vacio.json()["detail"]

        r_espacios = client.post(endpoint, headers=headers, json={"mensaje_texto": "     "})
        assert r_espacios.status_code == 422
        assert "espacios en blanco" in r_espacios.json()["detail"]

        r_largo = client.post(endpoint, headers=headers, json={"mensaje_texto": "a" * 501})
        assert r_largo.status_code == 422
        assert "500 caracteres" in r_largo.json()["detail"]


# 7. Distribución con corte de día en Lima
def test_distribucion_lima(client, admin_headers, db_session):
    # Crear un log ayer y otro hoy en horario Lima
    tz_lima = zoneinfo.ZoneInfo("America/Lima")
    hoy_lima = datetime.now(tz_lima)
    ayer_lima = hoy_lima - timedelta(days=1)

    db_session.add_all([
        ChatLog(
            id=uuid.uuid4(),
            id_conversacion=uuid.uuid4(),
            timestamp=ayer_lima.astimezone(timezone.utc),
            rol=ChatRolEnum.user,
            mensaje_texto="cotizar tubo",
            longitud_mensaje=12,
            contiene_palabra_clave_producto=True,
            intencion_modelo=1,
            probabilidad_modelo=0.90,
            umbral_usado=0.50,
        ),
        ChatLog(
            id=uuid.uuid4(),
            id_conversacion=uuid.uuid4(),
            timestamp=hoy_lima.astimezone(timezone.utc),
            rol=ChatRolEnum.user,
            mensaje_texto="hola",
            longitud_mensaje=4,
            contiene_palabra_clave_producto=False,
            intencion_modelo=0,
            probabilidad_modelo=0.30,
            umbral_usado=0.50,  # baja confianza
        ),
    ])
    db_session.commit()

    r = client.get("/api/admin/ml/distribucion?dias=7", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["zona"] == "America/Lima"
    assert len(data["items"]) == 7

    hoy_item = next(i for i in data["items"] if i["fecha"] == hoy_lima.date().isoformat())
    ayer_item = next(i for i in data["items"] if i["fecha"] == ayer_lima.date().isoformat())
    assert hoy_item["baja_confianza"] >= 1
    assert ayer_item["cotizacion"] >= 1


# 8. Reservados en no_creado, no_valido y valido
def test_reservados_estados(client, admin_headers, monkeypatch, tmp_path):
    from app.routers import ml_admin

    # Caso 1: no_creado
    fake_no_exist = tmp_path / "inexistente.csv"
    monkeypatch.setattr(ml_admin, "HOLDOUT_PATH", fake_no_exist)
    r1 = client.get("/api/admin/ml/reservados", headers=admin_headers)
    assert r1.status_code == 200
    assert r1.json()["estado"] == "no_creado"

    # Caso 2: no_valido (el meta vigente no tiene holdout_ids)
    real_holdout = ROOT / "ml_training/datos/holdout_real_30.csv"
    if real_holdout.exists():
        monkeypatch.setattr(ml_admin, "HOLDOUT_PATH", real_holdout)
        r2 = client.get("/api/admin/ml/reservados", headers=admin_headers)
        assert r2.status_code == 200
        # El meta actual en producción NO tiene holdout_ids
        assert r2.json()["estado"] == "no_valido"
        assert r2.json()["items"] is None
        assert r2.json()["matriz"] is None
        assert r2.json()["motivo"] is not None

        # Caso 3: valido (simulando meta con los holdout_ids)
        import pandas as pd
        df = pd.read_csv(real_holdout)
        h_ids = [str(x) for x in df["id"].tolist()]
        modelo_real, meta_real = intent_model._cargar()
        meta_valido = dict(meta_real)
        meta_valido["holdout_ids"] = h_ids
        monkeypatch.setattr(intent_model, "_modelo", lambda: (modelo_real, meta_valido))
        monkeypatch.setattr(intent_model, "_cargar", lambda: (modelo_real, meta_valido))

        r3 = client.get("/api/admin/ml/reservados", headers=admin_headers)
        assert r3.status_code == 200
        data3 = r3.json()
        assert data3["estado"] == "valido"
        assert data3["total"] == 30
        assert len(data3["items"]) == 30
        assert len(data3["matriz"]) == 4


# 9. Cola de revisión con sus 3 filtros, etiquetar, 404, 409 y exportar
def test_cola_etiquetado_y_exportacion(client, admin_headers, db_session):
    conv_id = uuid.UUID("11111111-1111-1111-1111-111111111111")
    log_id1 = uuid.UUID("22222222-2222-2222-2222-222222222222")
    log_id2 = uuid.UUID("33333333-3333-3333-3333-333333333333")

    db_session.add_all([
        ChatLog(
            id=log_id1,
            id_conversacion=conv_id,
            timestamp=datetime.now(timezone.utc),
            rol=ChatRolEnum.user,
            mensaje_texto="quiero cotizar",
            longitud_mensaje=13,
            contiene_palabra_clave_producto=False,
            intencion_etiquetada=1,
            intencion_modelo=0,  # desacuerdo con regla
            probabilidad_modelo=0.75,
            modelo_version="cacb9db5c01f",
        ),
        ChatLog(
            id=log_id2,
            id_conversacion=conv_id,
            timestamp=datetime.now(timezone.utc),
            rol=ChatRolEnum.user,
            mensaje_texto="mensaje confuso",
            longitud_mensaje=15,
            contiene_palabra_clave_producto=False,
            intencion_etiquetada=0,
            intencion_modelo=0,
            probabilidad_modelo=0.40,  # baja confianza (< 0.80)
            modelo_version="cacb9db5c01f",
        ),
    ])
    db_session.commit()

    # Filtros de la cola
    r_baja = client.get("/api/admin/ml/cola?filtro=baja_confianza", headers=admin_headers).json()
    assert any(i["chat_log_id"] == str(log_id2) for i in r_baja["items"])

    r_desac = client.get("/api/admin/ml/cola?filtro=desacuerdo", headers=admin_headers).json()
    assert any(i["chat_log_id"] == str(log_id1) for i in r_desac["items"])

    r_todos = client.get("/api/admin/ml/cola?filtro=todos", headers=admin_headers).json()
    assert any(i["chat_log_id"] == str(log_id1) for i in r_todos["items"])
    assert any(i["chat_log_id"] == str(log_id2) for i in r_todos["items"])

    # Etiquetar 404 si mensaje no existe
    r_404 = client.post("/api/admin/ml/etiquetas", headers=admin_headers,
                        json={"chat_log_id": str(uuid.uuid4()), "intencion_gold": 1})
    assert r_404.status_code == 404

    # Etiquetar 409 si pertenece al conjunto reservado
    holdout_file = ROOT / "ml_training/datos/holdout_real_30.csv"
    if holdout_file.exists():
        import pandas as pd
        df_h = pd.read_csv(holdout_file)
        first_h_id = str(df_h["id"].iloc[0])
        r_409 = client.post("/api/admin/ml/etiquetas", headers=admin_headers,
                            json={"chat_log_id": first_h_id, "intencion_gold": 0})
        assert r_409.status_code == 409

    # Etiquetar válido con texto revisado
    r_eti = client.post("/api/admin/ml/etiquetas", headers=admin_headers,
                        json={"chat_log_id": str(log_id1), "intencion_gold": 1,
                              "mensaje_texto_revisado": "=formula maliciosa y mi DNI es 87654321",
                              "nota": "+nota con formula"})
    assert r_eti.status_code == 200

    # Resumen
    resumen = client.get("/api/admin/ml/etiquetas/resumen", headers=admin_headers).json()
    assert resumen["total"] >= 1
    assert resumen["por_clase"]["1"] >= 1

    # Exportar CSV neutralizando fórmulas
    exp = client.get("/api/admin/ml/etiquetas/exportar", headers=admin_headers)
    assert exp.status_code == 200
    csv_text = exp.content.decode("utf-8")
    assert "'=formula" in csv_text or "'+nota" in csv_text
    # El DNI fue anonimizado a [DNI]
    assert "87654321" not in csv_text and "[DNI]" in csv_text


# 10. Purga de predicciones
def test_purga_predicciones(db_session):
    now = datetime.now(timezone.utc)
    antiguo = now - timedelta(days=100)

    # 1. Predicción API antigua -> debe eliminarse
    p_api = MLPrediction(
        id=uuid.uuid4(),
        created_at=antiguo,
        origen="api",
        chat_log_id=None,
        mensaje_texto="test api",
        timestamp_entrada=antiguo.isoformat(),
        longitud_mensaje=8,
        fuente="modelo",
    )
    # 2. Conversación activa (reciente) con predicción antigua -> debe conservarse
    conv_activa_id = uuid.uuid4()
    log_activa = ChatLog(
        id=uuid.uuid4(),
        id_conversacion=conv_activa_id,
        timestamp=now,
        rol=ChatRolEnum.user,
        mensaje_texto="activa",
        longitud_mensaje=6,
    )
    p_chat_activa = MLPrediction(
        id=uuid.uuid4(),
        created_at=antiguo,
        origen="chat",
        chat_log_id=log_activa.id,
        mensaje_texto="activa",
        timestamp_entrada=antiguo.isoformat(),
        longitud_mensaje=6,
        fuente="modelo",
    )
    # 3. Conversación antigua -> tanto el log como la predicción deben eliminarse
    conv_antigua_id = uuid.uuid4()
    log_antiguo = ChatLog(
        id=uuid.uuid4(),
        id_conversacion=conv_antigua_id,
        timestamp=antiguo,
        rol=ChatRolEnum.user,
        mensaje_texto="antiguo",
        longitud_mensaje=7,
    )
    p_chat_antigua = MLPrediction(
        id=uuid.uuid4(),
        created_at=antiguo,
        origen="chat",
        chat_log_id=log_antiguo.id,
        mensaje_texto="antiguo",
        timestamp_entrada=antiguo.isoformat(),
        longitud_mensaje=7,
        fuente="modelo",
    )
    db_session.add_all([p_api, log_activa, p_chat_activa, log_antiguo, p_chat_antigua])
    db_session.commit()

    p_api_id = p_api.id
    p_chat_antigua_id = p_chat_antigua.id
    p_chat_activa_id = p_chat_activa.id

    # Dry run
    res_dry = chat_retention_service.purge_old_chat_logs(db_session, retention_days=90, dry_run=True, now=now)
    assert res_dry["predicciones_eliminadas"] >= 2  # p_api y p_chat_antigua

    # Purga real
    res_real = chat_retention_service.purge_old_chat_logs(db_session, retention_days=90, dry_run=False, now=now)
    assert res_real["predicciones_eliminadas"] >= 2
    assert "predicciones_eliminadas" in res_real

    # Verificar que p_chat_activa sobrevivió
    sobreviviente = db_session.query(MLPrediction).filter(MLPrediction.id == p_chat_activa_id).first()
    assert sobreviviente is not None
    # Verificar que p_api y p_chat_antigua fueron borradas
    assert db_session.query(MLPrediction).filter(MLPrediction.id.in_([p_api_id, p_chat_antigua_id])).count() == 0


# 11. Fallo del registro de predicciones sin romper el chat
def test_fallo_registro_no_rompe_chat(client, db_session, monkeypatch):
    monkeypatch.setattr(rag_service, "generate_llm_reply", lambda *a, **k: ("Respuesta segura", False, None))

    # Simulamos fallo en la base de datos al guardar MLPrediction
    from sqlalchemy.orm import Session
    original_add = Session.add

    def add_que_falla(self, instance, *args, **kwargs):
        if isinstance(instance, MLPrediction):
            raise RuntimeError("Fallo simulado en disco/BD para MLPrediction")
        return original_add(self, instance, *args, **kwargs)

    monkeypatch.setattr(Session, "add", add_que_falla)

    r = client.post("/api/chat", json={"message": "a que hora atienden"})
    assert r.status_code == 200
    assert r.json()["reply"] == "Respuesta segura"
