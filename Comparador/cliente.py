"""Cliente TCP del comparador de precios de carburantes.

Pregunta los municipios y los combustibles, envía la petición al servidor,
enseña el ranking y lo guarda en un CSV. No entra en Internet: todo se lo da el servidor.
"""
import csv
import json
from datetime import datetime
from socket import *

SERVIDOR = 'localhost'      # o la IP de la máquina del servidor
PUERTO = 10000
COMBUSTIBLES = {"1": "Gasolina 95 E5", "3": "Gasolina 98 E5", "4": "Gasóleo A", "5": "Gasóleo Premium"}


def pedir(peticion):
    """Envía una petición al servidor y devuelve los datos de la respuesta."""
    socket_cliente = socket(AF_INET, SOCK_STREAM)
    socket_cliente.connect((SERVIDOR, PUERTO))
    socket_cliente.sendall((peticion + "\n").encode())

    recibido = b""
    while True:                     # el servidor cierra la conexión al terminar
        trozo = socket_cliente.recv(4096)
        if not trozo:
            break
        recibido += trozo
    socket_cliente.close()

    cabecera, _, datos = recibido.decode().partition("\n")
    if cabecera.startswith("ERROR"):
        raise ValueError(cabecera.split(";", 1)[1])
    return json.loads(datos)


def mostrar(resultado):
    print(f"\nConsulta: {resultado['zona']} ({resultado['fecha']})")
    for sigla, f in resultado["fuentes"].items():
        if f["ok"]:
            print(f"   {sigla:<4} {f['leidas']:>4} gasolineras leídas, {f['validas']} válidas")
        else:
            print(f"   {sigla:<4} no disponible ({f['error']})")
    if resultado["referencia"] is None:
        print("No se ha podido leer ninguna fuente.")
        return
    if resultado["referencia"] != "API":
        print(f"(La API no responde: se ordena con los precios de {resultado['referencia']})")

    for r in resultado["rankings"]:
        print(f"\n{r['combustible']} en {resultado['zona']}: {len(r['filas'])} gasolineras")
        print(f"{'#':>3} {'€/L':>6}  {'Gasolinera':<22} {'Dirección':<34} Comprobación")
        print("-" * 90)
        for i, f in enumerate(r["filas"][:10], 1):
            print(f"{i:>3} {f['precio']:>6.3f}  {f['rotulo'][:22]:<22} {f['direccion'][:34]:<34} "
                  f"{f['comprobacion']}")
        if len(r["filas"]) > 10:
            print(f"... y {len(r['filas']) - 10} más (están todas en el CSV)")
        print(f"Más barata {r['minimo']:.3f} · media {r['media']:.3f} · más cara {r['maximo']:.3f} €/L")
        print(f"Llenando 50 L en la más barata ahorras {r['ahorro_media']:.2f} € frente a la media "
              f"y {r['ahorro_maxima']:.2f} € frente a la más cara.")


def guardar_csv(resultado):
    nombre = "resultado_" + datetime.now().strftime("%Y-%m-%d_%H%M") + ".csv"
    with open(nombre, "w", newline="", encoding="utf-8-sig") as f:   # utf-8-sig y ';' para Excel
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(["Combustible", "Posición", "Precio", "Gasolinera", "Dirección",
                           "Localidad", "Comprobación"])
        for r in resultado["rankings"]:
            for i, fila in enumerate(r["filas"], 1):
                escritor.writerow([r["combustible"], i, str(fila["precio"]).replace(".", ","),
                                   fila["rotulo"], fila["direccion"], fila["localidad"],
                                   fila["comprobacion"]])
    return nombre


print("Comparador de precios de carburantes · provincia de Valencia")
while True:
    print("\n1. Consultar precios\n2. Ver la lista de municipios\n3. Salir")
    opcion = input("Opción: ").strip()
    try:
        if opcion == "1":
            municipios = input("Municipio o municipios (separados por comas): ")
            for numero, nombre in COMBUSTIBLES.items():
                print(f"   {numero}. {nombre}")
            combustibles = input("Combustibles (por ejemplo 1 o 1,4): ").replace(" ", "")
            print("Esperando al servidor (puede tardar hasta un minuto)...")
            resultado = pedir(f"CONSULTA;{municipios};{combustibles}")
            mostrar(resultado)
            if resultado["rankings"]:
                print(f"\nRanking completo guardado en {guardar_csv(resultado)}")
        elif opcion == "2":
            print(", ".join(pedir("MUNICIPIOS")))
        elif opcion == "3":
            break
    except ConnectionRefusedError:
        print("No puedo conectar con el servidor. ¿Está en marcha servidor.py?")
    except ValueError as e:
        print(f"Error: {e}")
