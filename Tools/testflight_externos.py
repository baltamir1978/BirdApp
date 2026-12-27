"""Da acceso al grupo externo de TestFlight a la última compilación subida."""
import os
import sys
import time

import jwt
import requests

APP = "6775743176"
GRUPO = "Externos"
NOTA = "Nueva compilación para renovar la beta."
API = "https://api.appstoreconnect.apple.com/v1"
CLAVE = open(os.environ["RUNNER_TEMP"] + "/asc.p8").read()


def api(metodo, ruta, ok=(), **kw):
    ahora = int(time.time())
    token = jwt.encode(
        {"iss": os.environ["ASC_ISSUER_ID"].strip(), "iat": ahora, "exp": ahora + 600,
         "aud": "appstoreconnect-v1"},
        CLAVE, algorithm="ES256", headers={"kid": os.environ["ASC_KEY_ID"].strip()})
    r = requests.request(metodo, API + ruta, timeout=60,
                         headers={"Authorization": f"Bearer {token}"}, **kw)
    if not r.ok and r.status_code not in ok:
        sys.exit(f"::error::{metodo} {ruta}: {r.status_code} {r.text[:1500]}")
    return r.json() if r.content else {}


grupos = api("GET", "/betaGroups", params={"filter[app]": APP, "limit": 200})["data"]
grupo = next((g for g in grupos if g["attributes"]["name"] == GRUPO
              and not g["attributes"]["isInternalGroup"]), None)
if not grupo:
    sys.exit(f"::error::No existe el grupo externo {GRUPO}")

# Apple tarda en procesar la compilación: se espera hasta una hora.
for _ in range(120):
    datos = api("GET", "/builds", params={
        "filter[app]": APP, "sort": "-uploadedDate", "limit": 1})["data"]
    build = datos[0] if datos else None
    if build:
        at = build["attributes"]
        print(f"Compilación {at['version']}: {at['processingState']}, "
              f"caducada={at['expired']}, caduca={at['expirationDate']}", flush=True)
        if at["processingState"] in ("FAILED", "INVALID"):
            sys.exit("::error::Apple ha rechazado la compilación al procesarla")
        if at["processingState"] == "VALID" and not at["expired"]:
            break
    time.sleep(30)
else:
    sys.exit("::error::No hay ninguna compilación vigente tras una hora")
bid = build["id"]

# La revisión beta exige el texto «Qué se debe probar».
for loc in api("GET", f"/builds/{bid}/betaBuildLocalizations")["data"]:
    if not loc["attributes"].get("whatsNew"):
        api("PATCH", f"/betaBuildLocalizations/{loc['id']}", json={"data": {
            "type": "betaBuildLocalizations", "id": loc["id"],
            "attributes": {"whatsNew": NOTA}}})

api("POST", f"/betaGroups/{grupo['id']}/relationships/builds", ok=(409,),
    json={"data": [{"type": "builds", "id": bid}]})


def estado():
    return api("GET", f"/builds/{bid}/buildBetaDetail")["data"]["attributes"]["externalBuildState"]


if estado() == "READY_FOR_BETA_SUBMISSION":
    api("POST", "/betaAppReviewSubmissions", json={"data": {
        "type": "betaAppReviewSubmissions",
        "relationships": {"build": {"data": {"type": "builds", "id": bid}}}}})
    time.sleep(10)

en_grupo = [b["id"] for b in api("GET", f"/betaGroups/{grupo['id']}/builds",
                                 params={"limit": 200})["data"]]
if bid not in en_grupo:
    sys.exit(f"::error::La compilación no aparece en {GRUPO}")
print(f"::notice::Compilación {at['version']} en {GRUPO}. Estado externo: {estado()}. "
      f"Caduca: {at['expirationDate']}")
