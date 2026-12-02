# CHANGELOG - Comercial Kenpaku

Registro de cambios del sistema E-commerce con Asesor Virtual de IA.

## PROY - Entrega final
**Fecha:** 02/12/2026  
**Responsable:** Rol B - Sistema integrado y demostración  
**Versión del modelo:** 64f6599c182f

## 1. Cambios de APF3 a PROY

### Modelo de Inteligencia Artificial

- Integración del modelo final de clasificación de intenciones mediante regresión logística.
- Actualización del archivo intent_model.joblib.
- Actualización de los metadatos del modelo.
- Incorporación del esquema intent_model_schema.json.
- Actualización del conjunto de datos holdout de 30 mensajes reales.
- Verificación de la integridad del modelo mediante SHA-256.

### Backend

- Alineación de las dependencias con el entorno de entrenamiento.
- Corrección de errores de escritura en requirements.txt.
- Eliminación de dependencias duplicadas.
- Validación del endpoint POST /api/ml/intent.
- Verificación del registro de predicciones y acciones del sistema.

### Frontend

- Validación de las métricas del modelo final en el Panel IA.
- Verificación del probador de intenciones.
- Validación de la interpretación de resultados en lenguaje de negocio.
- Verificación de la derivación del cliente a atención humana mediante WhatsApp.
- Validación del registro y detalle de las predicciones.

### Despliegue

- Integración de los cambios mediante la rama feature/cve.
- Fusión con la rama main mediante el Pull Request #23.
- Actualización de Python en Render a la versión 3.12.3.
- Despliegue exitoso del backend en producción.
- Verificación de la versión del modelo desplegado.

## 2. Métricas del modelo final

| Indicador | Resultado |
|---|---|
| Algoritmo | Regresión logística |
| F1-Macro de prueba | 90.0% |
| Exactitud global de prueba | 91.2% |
| Registros de entrenamiento | 309 |
| Registros de prueba | 57 |
| Holdout real reservado | 30 |
| Umbral de confianza | 0.50 |
| Umbral de revisión | 0.80 |
| Versión | 64f6599c182f |

## 3. Dependencias del modelo

| Librería | Versión |
|---|---|
| Python | 3.12.3 |
| scikit-learn | 1.6.1 |
| pandas | 2.2.3 |
| numpy | 2.4.6 |
| scipy | 1.18.1 |
| joblib | 1.6.0 |

## 4. Integridad del modelo

SHA-256:

64f6599c182f9618a54cf0fc1a090fbb3adc5a1ba026cf9a6cafa430f4c99719

El hash del archivo local coincide con el modelo final entregado.
La versión reportada por la API en producción coincide con los primeros 12 caracteres del SHA-256.

## 5. Pruebas y validaciones

| Prueba | Resultado |
|---|---|
| Pruebas unitarias del modelo | 4/4 aprobadas |
| Pruebas de integración | 8/8 aprobadas |
| Total de pruebas automatizadas | 12/12 aprobadas |
| Verificación del SHA-256 local | Aprobada |
| Despliegue en Render | Exitoso |
| Versión del modelo en producción | Verificada |
| Clasificación de reclamo | 99.8% de confianza |
| Clasificación de compra firme | 99.7% de confianza |
| Derivación mediante WhatsApp | Verificada |
| Recepción de alerta en Telegram | Confirmada por el equipo |
| Registro de predicciones | Verificado |
| Rechazo de mensaje vacío | HTTP 422 |
| Continuidad con modelo desactivado | Aprobada |
| Reactivación del modelo | Verificada en el probador |

Las pruebas automatizadas finalizaron en 6.50 segundos, con 12 pruebas aprobadas, 0 fallidas y 5 advertencias no bloqueantes.

## 6. Continuidad del servicio

Se comprobó el funcionamiento del chat con la variable
ML_INTENT_ENABLED=false.

El asesor virtual respondió correctamente a una consulta de productos sin utilizar el modelo de clasificación de intenciones.

El registro mostró la fuente sin_prediccion y no presentó datos de probabilidad ni versión del modelo.

Posteriormente, se restauró ML_INTENT_ENABLED=true y se verificó nuevamente el funcionamiento del clasificador.

## 7. Limitaciones y observaciones

- El modelo fue entrenado con mensajes reales y simulados.
- No se dispone de reclamos reales validados suficientes para evaluar esta categoría en condiciones reales.
- Las métricas obtenidas en prueba no garantizan el mismo rendimiento con nuevos clientes.
- Se identificó una superposición visual de texto en el detalle de predicciones.

## 8. Evidencias

- Resultado de las 12 pruebas automatizadas.
- Verificación del SHA-256.
- Pull Request #23.
- Despliegue exitoso en Render.
- Respuesta del endpoint de clasificación.
- Resumen y probador del Panel IA.
- Derivación del chat mediante WhatsApp.
- Registro y detalle de predicciones.
- Validación HTTP 422.
- Prueba de continuidad con el modelo desactivado.
- Verificación de la reactivación del modelo.

## 9. Sistema desplegado en producción

### Frontend - Tienda virtual
- URL: https://front-kenpaku.vercel.app
- Catálogo de productos.
- Asesor virtual de inteligencia artificial.
- Atención y orientación al cliente.

### Frontend - Panel de administración
- URL: https://front-kenpaku.vercel.app/colaboradoreskupanke
- Gestión administrativa del sistema.
- Supervisión del modelo de IA.
- Probador de intenciones.
- Registro y trazabilidad de predicciones.
- Gestión de umbrales de confianza.

### Backend - API REST
- URL: https://kenpaku-backend.onrender.com
- Plataforma de despliegue: Render.
- Procesamiento de solicitudes y clasificación de intenciones.

### Documentación de la API - Swagger
- URL: https://kenpaku-backend.onrender.com/docs

### Estado del sistema
- Frontend y backend integrados.
- Modelo de IA activo en producción.
- Versión del modelo: 64f6599c182f.
- Comunicación entre componentes verificada.
- Acceso administrativo protegido mediante autenticación.