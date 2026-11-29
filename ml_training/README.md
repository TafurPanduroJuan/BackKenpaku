# ml_training — datos y reentrenamiento del modelo de intención (APF3)

- `datos/chat_real_etiquetado.csv`: 60 mensajes reales (anonimizados) etiquetados en el APF3.
- `datos/dataset_base_intencion_kenpaku.csv`: dataset del APF3; del que solo se usan las filas simuladas.
- Flujo: `scripts/export_chat_logs.py` → etiquetar `intencion_gold` a mano → `scripts/retrain_intent_model.py`.
- Guardar los CSV etiquetados nuevos aquí como `ml_training/<nombre>_etiquetados.csv`.
- Si el repositorio es público, considera no subir CSV con chats reales (están anonimizados, pero son conversaciones de clientes).

> ⚠️ **Advertencia sobre retención de datos**: Los mensajes de `chat_logs` y el registro de `ml_predictions` en la base de datos se purgan automáticamente tras los días de retención configurados (`CHAT_LOG_RETENTION_DAYS`, por defecto 90 días). Por ello, es necesario exportar los mensajes periódicamente con `scripts/export_chat_logs.py` o etiquetarlos desde el Panel IA antes de que venzan.
>
> ℹ️ **Permanencia de `ml_etiquetas`**: La tabla `ml_etiquetas` **NO se purga** bajo ninguna política de retención automática. Constituye el conjunto de datos de entrenamiento permanente y supervisado (gold standard), contiene exclusivamente texto anonimizado y sirve de fuente para reentrenamientos futuros sin riesgo de pérdida de datos históricos.
>
> - `datos/holdout_real_30.csv`: Conjunto reservado de 30 mensajes reales (fold 1 generado con `scripts/crear_holdout_real.py`). No debe usarse para entrenar ningún modelo ni modificarse manualmente.
