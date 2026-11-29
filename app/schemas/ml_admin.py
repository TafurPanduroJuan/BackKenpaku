from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AccionInfo(BaseModel):
    intencion_id: int
    intencion: str
    accion: str
    significado: str
    que_hacer: str


class LibreriasInfo(BaseModel):
    sklearn: str = ""
    pandas: str = ""
    numpy: str = ""


class ModeloInfoResponse(BaseModel):
    estado: str  # "activo" | "desactivado" | "error_carga"
    modelo: str
    version: Optional[str] = None
    fecha_entrenamiento: Optional[str] = None
    f1_macro_prueba: Optional[float] = None
    accuracy_prueba: Optional[float] = None
    filas_entrenamiento: Optional[int] = None
    filas_prueba: Optional[int] = None
    umbral_confianza: float
    umbral_por_defecto: float
    umbral_revision: float
    librerias: LibreriasInfo
    advertencia: Optional[str] = None
    acciones: List[AccionInfo]


class ConfiguracionUpdateRequest(BaseModel):
    umbral_confianza: Optional[float] = None
    umbral_revision: float

    @field_validator("umbral_confianza")
    @classmethod
    def validar_umbral_confianza(cls, v: Optional[float]) -> Optional[float]:
        if v is not None:
            if v < 0.30 or v > 0.95:
                raise ValueError("El umbral de confianza debe estar entre 0.30 y 0.95, o ser null para usar el del meta.")
        return v

    @field_validator("umbral_revision")
    @classmethod
    def validar_umbral_revision(cls, v: float) -> float:
        if v < 0.50 or v > 0.99:
            raise ValueError("El umbral de revisión debe estar entre 0.50 y 0.99.")
        return v


class ProbarRequest(BaseModel):
    mensaje_texto: str = Field(...)

    @field_validator("mensaje_texto")
    @classmethod
    def validar_mensaje_texto(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("El mensaje de texto no puede estar vacío ni contener solo espacios en blanco.")
        if len(v) > 500:
            raise ValueError("El mensaje de texto no puede exceder los 500 caracteres.")
        return v


class ProbabilidadItem(BaseModel):
    intencion_id: int
    intencion: str
    probabilidad: float


class ProbarResponse(BaseModel):
    intencion_id: int
    intencion: str
    probabilidad: float
    baja_confianza: bool
    accion: str
    modelo_version: Optional[str] = None
    umbral_usado: float
    fuente: str  # "modelo" | "regla_respaldo"
    latencia_ms: float
    probabilidades: List[ProbabilidadItem]
    terminos_influyentes: List[str]
    significado: str
    que_hacer: str


class DistribucionDiaItem(BaseModel):
    fecha: str  # "YYYY-MM-DD"
    consulta: int = 0
    cotizacion: int = 0
    reclamo: int = 0
    compra: int = 0
    baja_confianza: int = 0
    sin_prediccion: int = 0


class DistribucionResponse(BaseModel):
    zona: str = "America/Lima"
    items: List[DistribucionDiaItem]


class ReservadoEvaluacionItem(BaseModel):
    id: str
    mensaje_texto: str
    intencion_real: int
    intencion_predicha: int
    probabilidad: float
    baja_confianza: bool
    acierto: bool
    etiquetado_por: str


class ReservadosResponse(BaseModel):
    estado: str  # "valido" | "no_creado" | "no_valido" | "modelo_no_disponible"
    motivo: Optional[str] = None
    modelo_version: Optional[str] = None
    umbral_usado: Optional[float] = None
    total: Optional[int] = None
    aciertos: Optional[int] = None
    matriz: Optional[List[List[int]]] = None
    etiquetas_pendientes_validacion: Optional[int] = None
    items: Optional[List[ReservadoEvaluacionItem]] = None


class ColaItem(BaseModel):
    chat_log_id: str
    id_conversacion: str
    timestamp: str
    mensaje_texto: str
    intencion_modelo: Optional[int] = None
    probabilidad_modelo: Optional[float] = None
    intencion_regla: Optional[int] = None
    modelo_version: Optional[str] = None


class ColaResponse(BaseModel):
    items: List[ColaItem]
    total: int
    page: int
    page_size: int


class EtiquetaCreateRequest(BaseModel):
    chat_log_id: UUID
    intencion_gold: int
    mensaje_texto_revisado: Optional[str] = None
    nota: Optional[str] = None

    @field_validator("intencion_gold")
    @classmethod
    def validar_intencion_gold(cls, v: int) -> int:
        if v not in (0, 1, 2, 3):
            raise ValueError("intencion_gold debe ser 0 (consulta), 1 (cotización), 2 (reclamo) o 3 (compra).")
        return v


class EtiquetasResumenResponse(BaseModel):
    total: int
    por_clase: Dict[str, int]


class PrediccionItem(BaseModel):
    id: str
    created_at: str
    origen: str
    mensaje_texto: str
    timestamp_entrada: str
    intencion_id: Optional[int] = None
    probabilidad: Optional[float] = None
    baja_confianza: Optional[bool] = None
    accion: Optional[str] = None
    modelo_version: Optional[str] = None
    umbral_usado: Optional[float] = None
    fuente: str
    latencia_ms: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)


class PrediccionesResponse(BaseModel):
    items: List[PrediccionItem]
    total: int
    page: int
    page_size: int
