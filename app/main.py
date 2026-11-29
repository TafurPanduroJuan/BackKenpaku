# Comercial Kenpaku S.A.C. API - Notificaciones Brevo y Telegram Activas
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.routers import (
    admin,
    auth,
    categories,
    chat,
    claims,
    cron,
    health,
    ml,
    ml_admin,
    orders,
    products,
    quotes,
)
from app.services.intent_model import precargar_modelo

@asynccontextmanager
async def lifespan(_: FastAPI):
    # Carga el modelo de intención (APF3) al iniciar: el primer chat no paga el import de sklearn.
    # precargar_modelo() nunca lanza excepción: si falla, el chat usa la regla de palabras clave.
    precargar_modelo()
    yield


app = FastAPI(
    lifespan=lifespan,
    title=settings.PROJECT_NAME,
    openapi_url="/api/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Configuración de CORS
origins = (
    settings.CORS_ORIGINS
    if isinstance(settings.CORS_ORIGINS, list)
    else ["*"]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Manejo global uniforme de errores: {detail, code}
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "UNPROCESSABLE_ENTITY",
        429: "TOO_MANY_REQUESTS",
        500: "INTERNAL_SERVER_ERROR",
    }
    detail = exc.detail
    code = code_map.get(exc.status_code, "HTTP_ERROR")

    if isinstance(detail, dict) and "detail" in detail and "code" in detail:
        return JSONResponse(status_code=exc.status_code, content=detail)

    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": str(detail), "code": code},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
):
    errors = exc.errors()
    # Extraer todos los mensajes de error, no solo el primero
    messages = []
    for err in errors:
        loc = " → ".join(str(l) for l in err.get("loc", []) if l != "body")
        msg = err.get("msg", "Error de validación")
        messages.append(f"{loc}: {msg}" if loc else msg)
    detail = "; ".join(messages) if messages else "Error de validación en los datos enviados"
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": detail, "code": "VALIDATION_ERROR"},
    )



@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    import traceback
    print(f"❌ Unhandled exception on {request.method} {request.url}: {traceback.format_exc()}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "Ha ocurrido un error interno del servidor.",
            "code": "INTERNAL_SERVER_ERROR",
        },
    )


# Registrar routers
app.include_router(health.router)
app.include_router(products.router)
app.include_router(quotes.router)
app.include_router(categories.router)
app.include_router(orders.router)
app.include_router(chat.router)
app.include_router(claims.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(cron.router)
app.include_router(ml.router)
app.include_router(ml_admin.router)

@app.get("/", include_in_schema=False)
def root():
    return {"service": "Kenpaku API", "status": "ok", "docs": "/docs"}