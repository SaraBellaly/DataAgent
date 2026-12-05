"""
Contrat versionné /api/v1 : un format d'erreur unique et des codes stables.

Sous /api/v1, toute erreur a la forme
    {"erreur": {"code": "NON_AUTHENTIFIE", "message": "…", "champs": []}}
Le client interprète le CODE (stable d'une version à l'autre), pas le texte du message.
« champs » liste les données fautives d'une entrée invalide (422).
Hors /v1 (anciennes adresses /api/…), FastAPI garde son format d'origine {"detail": …} : rien ne casse pour un
client existant. Une évolution incompatible du contrat passera par /api/v2.
"""
from typing import Any

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

PREFIXE_V1 = "/api/v1"

CODES: dict[int, str] = {
    400: "REQUETE_INVALIDE",
    401: "NON_AUTHENTIFIE",
    403: "ACCES_REFUSE",
    404: "INTROUVABLE",
    405: "METHODE_NON_AUTORISEE",
    409: "CONFLIT",
    413: "TROP_VOLUMINEUX",
    415: "FORMAT_NON_PRIS_EN_CHARGE",
    422: "ENTREE_INVALIDE",
    429: "TROP_DE_TENTATIVES",
    500: "ERREUR_INTERNE",
    502: "AGENT_EN_ECHEC",
    503: "SERVICE_INDISPONIBLE",
}


def code_pour(statut: int) -> str:
    return CODES.get(statut, "ERREUR_INTERNE" if statut >= 500 else "REQUETE_INVALIDE")


def corps(statut: int, message: str, champs: list[str] | None = None) -> dict[str, Any]:
    return {"erreur": {"code": code_pour(statut), "message": message, "champs": champs or []}}


def est_v1(request: Request) -> bool:
    return request.url.path.startswith(PREFIXE_V1 + "/") or request.url.path == PREFIXE_V1


async def erreur_http(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    if not est_v1(request):
        return await http_exception_handler(request, exc)
    message = exc.detail if isinstance(exc.detail, str) else "La requête a échoué."
    return JSONResponse(corps(exc.status_code, message), status_code=exc.status_code, headers=exc.headers)


async def erreur_validation(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    if not est_v1(request):
        return await request_validation_exception_handler(request, exc)
    # Chemin du champ sans sa position (body, query…) : « password », « question »…
    champs = sorted({".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]) for e in exc.errors()})
    return JSONResponse(corps(422, "Certaines informations saisies ne sont pas valides.", champs), status_code=422)
