"""
Contrat versionné /api/v1 : mêmes routes, format d'erreur unique {"erreur": {code, message, champs}} et codes
stables ; hors /v1, le format d'origine de FastAPI est conservé.
"""
import pytest

from app.api import erreurs
from tests.conftest import TEST_PASSWORD, unique_email

pytestmark = pytest.mark.integration


def _erreur(r, statut, code):
    assert r.status_code == statut, r.text
    corps = r.json()
    assert set(corps) == {"erreur"} and set(corps["erreur"]) == {"code", "message", "champs"}
    assert corps["erreur"]["code"] == code
    assert corps["erreur"]["message"]
    return corps["erreur"]


def test_non_authentifie(client):
    e = _erreur(client.get("/api/v1/history"), 401, "NON_AUTHENTIFIE")
    assert e["champs"] == []


def test_format_d_origine_conserve_hors_v1(client):
    r = client.get("/api/history")
    assert r.status_code == 401 and "detail" in r.json() and "erreur" not in r.json()


def test_entree_invalide_indique_les_champs(client):
    e = _erreur(client.post("/api/v1/auth/register", json={"email": "pas-un-email", "password": "x"}),
                422, "ENTREE_INVALIDE")
    assert "email" in e["champs"] and "password" in e["champs"]


def test_conflit_et_parcours_complet_sous_v1(client):
    email = unique_email()
    assert client.post("/api/v1/auth/register", json={"email": email, "password": TEST_PASSWORD}).status_code == 201
    _erreur(client.post("/api/v1/auth/register", json={"email": email, "password": TEST_PASSWORD}), 409, "CONFLIT")
    assert client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD}).status_code == 204
    assert client.get("/api/v1/history").status_code == 200
    _erreur(client.get("/api/v1/history/999999999"), 404, "INTROUVABLE")


def test_route_inconnue(client):
    _erreur(client.get("/api/v1/n-existe-pas"), 404, "INTROUVABLE")


def test_documentation_ne_montre_que_v1(client):
    chemins = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/agent/questions" in chemins
    assert not any(c.startswith("/api/") and not c.startswith("/api/v1/") for c in chemins if c != "/api")


def test_chaque_statut_utilise_a_un_code_stable():
    for statut in (400, 401, 404, 409, 413, 415, 422, 429, 500, 502, 503):
        assert erreurs.code_pour(statut) == erreurs.CODES[statut]
    assert erreurs.code_pour(418) == "REQUETE_INVALIDE" and erreurs.code_pour(504) == "ERREUR_INTERNE"
