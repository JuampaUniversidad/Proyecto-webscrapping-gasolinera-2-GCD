"""Servidor TCP del comparador de precios de carburantes (como en la práctica L8).

Peticiones (una por conexión, en una línea que termina en '\\n'):
    MUNICIPIOS                      -> lista de municipios
    CONSULTA;Torrent,Paterna;1,4    -> ranking de esos municipios y combustibles
Respuesta: 'OK\\n' + datos en JSON, o 'ERROR;motivo'.
El servidor cierra la conexión al terminar: así el cliente sabe que ya lo tiene todo.
"""
import json
from socket import *

import comparador

PUERTO = 10000

socket_servidor = socket(AF_INET, SOCK_STREAM)
socket_servidor.setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)   # poder reiniciarlo sin esperar
socket_servidor.bind(('', PUERTO))
socket_servidor.listen()
print(f"Servidor escuchando en el puerto {PUERTO}. Ctrl+C para pararlo.")

while True:
    (socket_conexion, direccion) = socket_servidor.accept()

    # Leer la petición hasta el salto de línea (puede llegar en varios trozos)
    recibido = b""
    while not recibido.endswith(b"\n"):
        trozo = socket_conexion.recv(4096)
        if not trozo:
            break
        recibido += trozo
    peticion = recibido.decode().rstrip('\r\n')
    print(f"\n{direccion[0]}:{direccion[1]} -> {peticion}")

    partes = peticion.split(";")
    try:
        if partes[0] == "MUNICIPIOS":
            datos = [m["nombre"] for m in comparador.leer_municipios()]
        elif partes[0] == "CONSULTA" and len(partes) == 3:
            combustibles = partes[2].split(",")
            if any(c not in ("1", "3", "4", "5") for c in combustibles):
                raise ValueError("combustible no válido (1, 3, 4 o 5)")
            combustibles = [int(c) for c in combustibles]
            datos = comparador.consultar(partes[1], combustibles)
        else:
            raise ValueError("petición no válida")
        respuesta = "OK\n" + json.dumps(datos, ensure_ascii=False)
    except ValueError as e:
        respuesta = f"ERROR;{e}"

    socket_conexion.sendall(respuesta.encode())
    socket_conexion.close()
    print(f"   respuesta enviada ({len(respuesta.encode())} bytes)")
