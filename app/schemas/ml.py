from typing import Optional

from pydantic import BaseModel, Field, field_validator


class IntentRequest(BaseModel):
    """Esquema de entrada: campos que el MVP ya captura en chat_logs."""

    mensaje_texto: str = Field(...)
    timestamp: Optional[str] = Field(None, description="ISO 8601 en UTC; si falta se asume sin dato de horario")
    longitud_mensaje: Optional[int] = None
    contiene_palabra_clave_producto: Optional[bool] = None

    @field_validator("mensaje_texto")
    @classmethod
    def validar_mensaje_texto(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("El mensaje de texto no puede estar vacío ni contener solo espacios en blanco.")
        if len(v) > 500:
            raise ValueError("El mensaje de texto no puede exceder los 500 caracteres.")
        return v


class IntentResponse(BaseModel):
    """Esquema de salida: intención, confianza y acción sugerida para la interfaz."""

    intencion_id: int
    intencion: str
    probabilidad: float
    baja_confianza: bool
    accion: str
    modelo_version: Optional[str] = None
    umbral_usado: Optional[float] = None
