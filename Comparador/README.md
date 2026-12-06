# Comparador de precios de carburantes · provincia de Valencia

Proyecto de **Adquisición y Transmisión de Datos** (Grado en Ciencia de Datos, UPV, curso 2026/27).

Aplicación **cliente/servidor con sockets TCP** que ordena las gasolineras de uno o varios
municipios de Valencia de la más barata a la más cara y calcula cuánto se ahorra al llenar 50 L.

**Integrantes:** Juan Pablo Cuenca Espinosa · Abderrahmane Mazouz · Álvaro Martín Benavent · Diego Navarro Gil

## Ficheros

| Fichero | Qué hace |
|---|---|
| `servidor.py` | Servidor TCP (puerto 10000): recibe las peticiones y envía las respuestas |
| `cliente.py` | Cliente TCP: pregunta al usuario, envía la petición y enseña el ranking |
| `comparador.py` | Lee las 4 fuentes, filtra los datos, guarda el histórico y hace el ranking |
| `Datos/` | `municipios.csv` (copia de la API) e `historico_precios.csv` |

Fuentes: API del Ministerio (`requests` + JSON), dieselogasolina.com (`requests` +
`BeautifulSoup`), geoportalgasolineras.es y elpreciodelagasolina.com (`Selenium`).

## Cómo ejecutarlo

Requisitos: Python 3, Google Chrome y

```
pip install -r requirements.txt
```

En una terminal:

```
python servidor.py
```

En otra terminal:

```
python cliente.py
```

Para usar un servidor de otra máquina, cambiar `SERVIDOR = 'localhost'` en `cliente.py` por su IP.

## Protocolo

Una petición por conexión, en una línea terminada en `\n`:

| Petición | Respuesta |
|---|---|
| `MUNICIPIOS` | `OK` + JSON con los 266 municipios |
| `CONSULTA;Torrent,Paterna;1,4` | `OK` + JSON con el ranking de cada combustible |
| otra cosa | `ERROR;motivo` |

Combustibles: `1` Gasolina 95 E5 · `3` Gasolina 98 E5 · `4` Gasóleo A · `5` Gasóleo Premium.
El servidor cierra la conexión al terminar de enviar: así el cliente sabe que ya tiene toda la respuesta.
Se puede probar con `telnet localhost 10000`.

## Uso de IA

Parte del código lo ha escrito Claude (Anthropic) a partir de nuestro trabajo de las entregas
anteriores. El detalle está en la sección «Credenciales IA» de la memoria.
