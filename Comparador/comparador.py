"""Comparador de precios de carburantes: obtiene, filtra y compara los datos.

El servidor llama a consultar(). Esta función lee las cuatro fuentes,
limpia los datos, guarda el histórico y devuelve el ranking.

  - API del Ministerio ........ requests + JSON
  - dieselogasolina.com ....... requests + BeautifulSoup
  - geoportalgasolineras.es ... Selenium
  - elpreciodelagasolina.com .. Selenium
"""
import csv
import json
import math
import os
import re
import time
import unicodedata
from datetime import date

import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

# ---------- Constantes ----------
CARPETA_DATOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Datos")
FICHERO_MUNICIPIOS = os.path.join(CARPETA_DATOS, "municipios.csv")
FICHERO_HISTORICO = os.path.join(CARPETA_DATOS, "historico_precios.csv")

URL_API = "https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/"
URL_DIESELOGASOLINA = "https://www.dieselogasolina.com/gasolineras-en-valencia.html"
URL_GEOPORTAL = "https://geoportalgasolineras.es/geoportal-instalaciones/Inicio"
URL_ELPRECIO = "https://elpreciodelagasolina.com/gasolineras/"
CABECERAS = {"User-Agent": "ComparadorCarburantesATD/1.0 (proyecto docente UPV)"}

FUENTES = {"API": "API del Ministerio", "DG": "dieselogasolina.com",
           "GP": "geoportalgasolineras.es", "EP": "elpreciodelagasolina.com"}
COMBUSTIBLES = {1: "Gasolina 95 E5", 3: "Gasolina 98 E5", 4: "Gasóleo A", 5: "Gasóleo Premium"}

# Cada fuente llama a los combustibles de una forma (en mayúsculas y sin tildes)
EQUIVALENCIAS = {
    "PRECIO GASOLINA 95 E5": 1, "SP95": 1, "GASOLINA 95 E5": 1,
    "PRECIO GASOLINA 98 E5": 3, "SP98": 3, "GASOLINA 98 E5": 3,
    "PRECIO GASOLEO A": 4, "GA": 4, "GASOLEO A": 4, "GASOLEO A HABITUAL": 4,
    "PRECIO GASOLEO PREMIUM": 5, "GA+": 5, "GASOLEO PREMIUM": 5,
}
PRECIO_MINIMO, PRECIO_MAXIMO = 0.50, 3.50   # fuera de este rango es un error de la fuente
LITROS = 50                                 # para calcular el ahorro al llenar el depósito


# ---------- Limpieza de textos y precios ----------

def normalizar(texto):
    """'Alcàsser ' -> 'ALCASSER' (mayúsculas, sin tildes ni espacios de más)."""
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(texto.upper().split())


def normalizar_localidad(texto):
    """'Pobla Llarga (la)' y 'LA POBLA LLARGA' -> 'POBLA LLARGA'."""
    texto = normalizar(texto.split("/")[0])
    texto = re.sub(r"\s*\(.*\)$", "", texto)                  # artículo detrás, entre paréntesis
    return re.sub(r"^(LA |EL |LOS |LAS |ELS |LES |L')", "", texto)  # artículo delante


def convertir_precio(texto):
    """'1,499 €', '1.499' o 1.499 -> 1.499. Devuelve None si no es un precio válido."""
    try:
        precio = float(str(texto).replace("€", "").replace(",", ".").strip())
    except ValueError:
        return None
    if PRECIO_MINIMO <= precio <= PRECIO_MAXIMO:
        return precio
    return None


def palabras_direccion(texto):
    """Palabras que identifican una dirección, sin las que cada web escribe distinto."""
    sobran = {"C", "CL", "CALLE", "AV", "AVDA", "AVENIDA", "CTRA", "CARRETERA", "CR", "PZA",
              "PLAZA", "KM", "N", "S", "SN", "DE", "DEL", "LA", "EL", "LES", "ELS", "D", "L"}
    return set(re.findall(r"[A-Z0-9]+", normalizar(texto))) - sobran


def distancia(lat1, lon1, lat2, lon2):
    """Distancia aproximada en metros entre dos coordenadas."""
    x = (lon2 - lon1) * 111320 * math.cos(math.radians(lat1))
    y = (lat2 - lat1) * 110540
    return math.sqrt(x * x + y * y)


# ---------- Fuente 1: API del Ministerio (requests + JSON) ----------

def leer_municipios():
    """Lista de municipios de Valencia: [{'id': '7208', 'nombre': 'Torrent'}, ...].
    Si la API no responde, se usa la copia guardada en Datos/municipios.csv."""
    try:
        r = requests.get(URL_API + "Listados/MunicipiosPorProvincia/46", headers=CABECERAS, timeout=30)
        municipios = [{"id": m["IDMunicipio"], "nombre": m["Municipio"]} for m in r.json()]
        with open(FICHERO_MUNICIPIOS, "w", newline="", encoding="utf-8") as f:
            escritor = csv.DictWriter(f, fieldnames=["id", "nombre"])
            escritor.writeheader()
            escritor.writerows(municipios)
    except Exception:
        with open(FICHERO_MUNICIPIOS, encoding="utf-8") as f:
            municipios = list(csv.DictReader(f))
    return municipios


def leer_api(municipios):
    gasolineras = []
    for m in municipios:
        r = requests.get(URL_API + "EstacionesTerrestres/FiltroMunicipio/" + m["id"],
                         headers=CABECERAS, timeout=30)
        for e in r.json()["ListaEESSPrecio"]:
            precios = {}
            for campo, valor in e.items():
                if normalizar(campo) in EQUIVALENCIAS:
                    precios[EQUIVALENCIAS[normalizar(campo)]] = valor
            gasolineras.append({"rotulo": e["Rótulo"], "direccion": e["Dirección"],
                                "localidad": e["Localidad"], "precios": precios,
                                "lat": float(e["Latitud"].replace(",", ".")),
                                "lon": float(e["Longitud (WGS84)"].replace(",", "."))})
    return gasolineras


# ---------- Fuente 2: dieselogasolina.com (requests + BeautifulSoup) ----------

def leer_dieselogasolina(localidades):
    """Las gasolineras están dentro de un <script>, una por cada línea
    gasolineras.push({id:'..', empresa:'..', direccion:'..', precios:'{json}', ...});"""
    r = requests.get(URL_DIESELOGASOLINA, headers=CABECERAS, timeout=30)
    soup = BeautifulSoup(r.content.decode("iso-8859-15"), "html.parser")   # la web usa ISO-8859-15
    gasolineras = []
    for script in soup.find_all("script"):
        for bloque in re.findall(r"gasolineras\.push\(\{(.*?)\}\);", script.string or "", re.S):
            campos = {}
            for nombre, valor in re.findall(r"(\w+)\s*:\s*'((?:[^'\\]|\\.)*)'", bloque):
                campos[nombre] = valor.replace("\\'", "'")          # L\'ALBERCA -> L'ALBERCA
            if normalizar_localidad(campos.get("localidad")) not in localidades:
                continue
            precios = {}
            for p in json.loads(campos.get("precios") or "{}").values():
                if normalizar(p["combustible_corto"]) in EQUIVALENCIAS:
                    precios[EQUIVALENCIAS[normalizar(p["combustible_corto"])]] = p["precio"]
            lat, lon = re.search(r"lat\s*:\s*'?([\d.-]+)", bloque), re.search(r"lon\s*:\s*'?([\d.-]+)", bloque)
            gasolineras.append({"rotulo": campos.get("empresa"), "direccion": campos.get("direccion"),
                                "localidad": campos.get("localidad"), "precios": precios,
                                "lat": float(lat.group(1)) if lat else None,
                                "lon": float(lon.group(1)) if lon else None})
    return gasolineras


# ---------- Fuentes 3 y 4: páginas hechas con JavaScript (Selenium) ----------

def abrir_navegador():
    opciones = webdriver.ChromeOptions()
    opciones.add_argument("--headless=new")         # Chrome sin ventana
    opciones.add_argument("--window-size=1400,1000")
    return webdriver.Chrome(options=opciones)


def pulsar(driver, elemento):
    """Pone el elemento en el centro de la pantalla y lo pulsa."""
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", elemento)
    driver.execute_script("arguments[0].click();", elemento)


def leer_geoportal(driver, municipios, combustibles):
    """Rellena el formulario (provincia, municipio, combustible), pulsa Buscar
    y lee la tabla de resultados página a página."""
    espera = WebDriverWait(driver, 30)
    gasolineras = []
    for m in municipios:
        for c in combustibles:
            driver.get(URL_GEOPORTAL)
            espera.until(lambda d: len(Select(d.find_element(By.ID, "provincias_select_id")).options) > 1)
            Select(driver.find_element(By.ID, "provincias_select_id")).select_by_value("46")
            espera.until(lambda d: len(Select(d.find_element(By.ID, "municipios_select_id")).options) > 1)
            Select(driver.find_element(By.ID, "municipios_select_id")).select_by_value(m["id"])
            Select(driver.find_element(By.ID, "tiposcombustible_select_id")).select_by_value(str(c))
            pulsar(driver, driver.find_element(By.ID, "botonBuscar"))
            espera.until(lambda d: d.find_elements(By.CSS_SELECTOR, "#datatableResultadoBusqueda tbody tr"))
            time.sleep(1)
            # Las columnas se buscan por el texto de la cabecera
            cabecera = [normalizar(th.text) for th in
                        driver.find_elements(By.CSS_SELECTOR, "#datatableResultadoBusqueda thead th")]
            columna = {}
            for i, texto in enumerate(cabecera):
                for clave in ("ROTULO", "DIRECCION", "LOCALIDAD", "PRECIO"):
                    if clave in texto:
                        columna[clave] = i
            while True:
                for fila in driver.find_elements(By.CSS_SELECTOR, "#datatableResultadoBusqueda tbody tr"):
                    celdas = [td.text for td in fila.find_elements(By.TAG_NAME, "td")]
                    if len(celdas) > max(columna.values()):
                        gasolineras.append({"rotulo": celdas[columna["ROTULO"]],
                                            "direccion": celdas[columna["DIRECCION"]],
                                            "localidad": celdas[columna["LOCALIDAD"]],
                                            "precios": {c: celdas[columna["PRECIO"]]}})
                siguiente = driver.find_elements(By.CSS_SELECTOR, "li.pagination-next")
                if not siguiente or "disabled" in siguiente[0].get_attribute("class"):
                    break
                pulsar(driver, siguiente[0].find_element(By.TAG_NAME, "a"))
                time.sleep(1)
    return gasolineras


def leer_elpreciodelagasolina(driver, municipios, localidades):
    """Cada municipio tiene su página: /gasolineras/torrent. Cada gasolinera
    es un <div data-station-id> que JavaScript rellena al cargar."""
    gasolineras = []
    for m in municipios:
        nombre = normalizar(m["nombre"].split("/")[0]).lower()
        articulo = re.search(r"\((\w+)'?\)$", nombre)                 # 'pobla llarga (la)'
        if articulo:
            nombre = articulo.group(1) + " " + nombre[:articulo.start()]
        driver.get(URL_ELPRECIO + re.sub(r"[^a-z0-9]+", "-", nombre).strip("-"))
        WebDriverWait(driver, 30).until(lambda d: d.find_elements(By.CSS_SELECTOR, "div[data-station-id]"))
        for ficha in driver.find_elements(By.CSS_SELECTOR, "div[data-station-id]"):
            localidad = ficha.find_element(By.CSS_SELECTOR, "span[x-text='station._location']").text
            if normalizar_localidad(localidad) not in localidades:
                continue                                              # es de otro pueblo
            precios = {}
            for casilla in ficha.find_elements(By.CSS_SELECTOR, "section div"):
                textos = [p.text for p in casilla.find_elements(By.TAG_NAME, "p")]
                if len(textos) == 2 and normalizar(textos[0]) in EQUIVALENCIAS:
                    precios[EQUIVALENCIAS[normalizar(textos[0])]] = textos[1]
            gasolineras.append({
                "rotulo": ficha.find_element(By.CSS_SELECTOR, "[x-text='station.name']").text,
                "direccion": ficha.find_element(By.CSS_SELECTOR, "span[x-text='station.address']").text,
                "localidad": localidad, "precios": precios})
    return gasolineras


# ---------- Filtrado ----------

def filtrar(gasolineras, combustibles):
    """Deja solo los combustibles pedidos con un precio válido y quita repetidas."""
    limpias, vistas = [], set()
    for g in gasolineras:
        precios = {}
        for c in combustibles:
            precio = convertir_precio(g["precios"].get(c))
            if precio is not None:
                precios[c] = precio
        clave = (normalizar(g["rotulo"]), normalizar(g["direccion"]))
        if precios and clave not in vistas:
            vistas.add(clave)
            limpias.append(dict(g, precios=precios, rotulo=" ".join(g["rotulo"].split()),
                                direccion=" ".join(g["direccion"].split())))
    return limpias


def emparejar(g, referencia):
    """Busca en la lista de referencia la misma gasolinera: por coordenadas
    (a menos de 50 m) o, si no hay, por las palabras y números de la dirección."""
    if g.get("lat"):
        for r in referencia:
            if r.get("lat") and distancia(g["lat"], g["lon"], r["lat"], r["lon"]) < 50:
                return r
    palabras = palabras_direccion(g["direccion"])
    numeros = set(re.findall(r"\d+", g["direccion"] or ""))
    mejor, mejor_parecido = None, 0.5
    for r in referencia:
        otras = palabras_direccion(r["direccion"])
        if not palabras or numeros != set(re.findall(r"\d+", r["direccion"] or "")):
            continue
        parecido = len(palabras & otras) / len(palabras | otras)
        if parecido > mejor_parecido:
            mejor, mejor_parecido = r, parecido
    return mejor


# ---------- Histórico ----------

def guardar_historico(gasolineras, sigla, municipios):
    nuevo = not os.path.exists(FICHERO_HISTORICO)
    with open(FICHERO_HISTORICO, "a", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        if nuevo:
            escritor.writerow(["fecha", "fuente", "zona", "gasolinera", "direccion", "combustible", "precio"])
        for g in gasolineras:
            for c, precio in g["precios"].items():
                escritor.writerow([date.today(), sigla, municipios, g["rotulo"], g["direccion"],
                                   COMBUSTIBLES[c], precio])


# ---------- Consulta completa ----------

def buscar_municipios(nombres, todos):
    """'torrent, paterna' -> los municipios de la lista. Lanza ValueError si no existe."""
    elegidos = []
    for nombre in nombres.split(","):
        nombre = normalizar(nombre)
        iguales = [m for m in todos if normalizar(m["nombre"]) == nombre
                   or nombre in normalizar(m["nombre"]).split("/")]
        parecidos = [m for m in todos if nombre in normalizar(m["nombre"])]
        if iguales:
            elegidos.append(iguales[0])
        elif len(parecidos) == 1:
            elegidos.append(parecidos[0])
        else:
            raise ValueError(f"no encuentro el municipio '{nombre.title()}'")
    return elegidos


def consultar(nombres, combustibles, mostrar=print):
    """Lee las cuatro fuentes y devuelve el resultado (un diccionario que se envía en JSON)."""
    municipios = buscar_municipios(nombres, leer_municipios())
    localidades = {normalizar_localidad(m["nombre"]) for m in municipios}
    zona = ", ".join(m["nombre"] for m in municipios)

    datos, estado = {}, {}
    driver = None
    for paso, sigla in enumerate(FUENTES, 1):
        mostrar(f"   [{paso}/4] {FUENTES[sigla]}...")
        try:
            if sigla == "API":
                brutos = leer_api(municipios)
            elif sigla == "DG":
                brutos = leer_dieselogasolina(localidades)
            else:
                if driver is None:
                    driver = abrir_navegador()
                if sigla == "GP":
                    brutos = leer_geoportal(driver, municipios, combustibles)
                else:
                    brutos = leer_elpreciodelagasolina(driver, municipios, localidades)
            datos[sigla] = filtrar(brutos, combustibles)
            estado[sigla] = {"ok": True, "leidas": len(brutos), "validas": len(datos[sigla])}
            guardar_historico(datos[sigla], sigla, zona)
            mostrar(f"         {len(brutos)} gasolineras leídas, {len(datos[sigla])} válidas")
        except Exception as e:                       # si una fuente falla, se sigue con las demás
            estado[sigla] = {"ok": False, "error": type(e).__name__}
            mostrar(f"         NO DISPONIBLE ({type(e).__name__})")
    if driver is not None:
        driver.quit()

    # La API es la fuente oficial. Si no responde, se usa la primera web que funcione.
    referencia = next((s for s in FUENTES if datos.get(s)), None)
    resultado = {"zona": zona, "fecha": str(date.today()), "fuentes": estado,
                 "referencia": referencia, "rankings": []}
    if referencia is None:
        return resultado

    # Precio de cada fuente para cada gasolinera de la referencia
    for g in datos[referencia]:
        g["otras"] = {}
    for sigla in datos:
        if sigla != referencia:
            for g in datos[sigla]:
                pareja = emparejar(g, datos[referencia])
                if pareja is not None:
                    pareja["otras"][sigla] = g["precios"]

    for c in combustibles:
        filas = []
        for g in datos[referencia]:
            if c not in g["precios"]:
                continue
            precio = g["precios"][c]
            otros = [p[c] for p in g["otras"].values() if c in p]
            if not otros:
                comprobacion = "solo una fuente"
            elif all(abs(p - precio) < 0.0005 for p in otros):
                comprobacion = f"coinciden las {len(otros) + 1}"
            else:
                comprobacion = "distinto en otra web"
            filas.append({"precio": precio, "rotulo": g["rotulo"], "direccion": g["direccion"],
                          "localidad": g["localidad"], "comprobacion": comprobacion})
        if not filas:
            continue
        filas.sort(key=lambda f: f["precio"])
        precios = [f["precio"] for f in filas]
        media = sum(precios) / len(precios)
        resultado["rankings"].append({
            "combustible": COMBUSTIBLES[c], "filas": filas, "minimo": precios[0],
            "media": round(media, 3), "maximo": precios[-1],
            "ahorro_media": round((media - precios[0]) * LITROS, 2),
            "ahorro_maxima": round((precios[-1] - precios[0]) * LITROS, 2)})
    return resultado
