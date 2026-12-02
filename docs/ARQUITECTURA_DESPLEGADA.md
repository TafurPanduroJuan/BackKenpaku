# Arquitectura desplegada 

```mermaid
flowchart LR
  U[Cliente / Admin<br/>navegador] -->|HTTPS| F[Frontend React + Vite<br/>Vercel]
  F -->|REST /api, JWT| B[Backend FastAPI<br/>Render plan free, Oregon]
  B --> DB[(PostgreSQL + pgvector<br/>Supabase)]
  B --> ST[Supabase Storage<br/>imágenes de productos]
  B --> M[[Modelo de intención<br/>intent_model.joblib en el servidor<br/>scikit-learn 1.9.1]]
  B -->|RAG + embeddings| G[Gemini API]
  B -->|alertas reclamo / compra| T[Telegram Bot]
  B -->|correos| E[Brevo]
  B -.->|enlace wa.me prellenado| W[WhatsApp del dueño]
  GH[GitHub Actions cron cada hora] -->|/api/cron + keep-alive| B
  B --> L[(ml_predictions: registro<br/>entrada, salida, prob., versión, fecha)]
  L --> P[Panel IA > Registro]
  P --- F
```

Flujo de una predicción: chat → anonimización → `predecir_intencion` (modelo) → acción (asesor / alerta Telegram / handoff WhatsApp) → registro en `ml_predictions` y `chat_logs`.
Contingencia: `ML_INTENT_ENABLED=false` o fallo de carga → regla de palabras clave (`classify_intention`), probabilidad 0 y `modelo_version = null`; el chat no se detiene.

## Cambios respecto de APF1 (propuesta) → lo desplegado
| APF1 proponía | Desplegado | Nota |
|---|---|---|
| React, FastAPI, PostgreSQL + pgvector | Igual (Vercel / Render / Supabase) | |
| LLM con RAG | Gemini + embeddings en pgvector | |
| scikit-learn (clasificador) | Modelo de intención servido desde el backend, versionado por SHA-256 | Nuevo en APF3/PROY |
| WhatsApp Business API | Enlace `wa.me` prellenado (handoff y pedidos) | Sin API de pago |
| Pasarela Culqi/Izipay | No desplegada (fuera de alcance declarado) | Pedido se coordina por WhatsApp |
| — | Alertas por Telegram, correos Brevo, cron en GitHub Actions, retención de chat logs (90 días), Panel IA | Añadidos |
