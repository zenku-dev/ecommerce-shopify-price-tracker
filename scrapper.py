import json
import time
from datetime import datetime

import pandas as pd
import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}


def _a_float(valor):  # Devuelve el float o None en caso de error
    # Si el valor que recibe es None o "" entonces devuelve None
    if valor in (None, ""):
        return None
    try:  # intenta retornar el valor convertido en float
        return float(valor)
    except (ValueError, TypeError):  # Si falla devuelve None
        return None


def obtener_productos_coleccion(url_base, coleccion, timeout=15, pausa=1):
    url = f"{url_base.rstrip('/')}/collections/{coleccion}/products.json"  # Creamos la url de la coleccion que vamos a scrapper
    productos_totales = []  # Se guarda los productos en diccionarios
    pagina = 1

    while True:
        print(f"Consultando '{coleccion}' - página {pagina}...")

        try:
            respuesta = requests.get(  # Mandamos request a la pagina 1 de la colección correctamente
                url,
                headers=HEADERS,
                params={"limit": 250, "page": pagina},
                timeout=timeout,
            )
            respuesta.raise_for_status()

            productos = respuesta.json().get(
                "products", []
            )  # Devuelve el json convertido en diccionario, get: buscamos products en el diccionario

            if not productos:  # si nos devolvio [] entonces no hay mas productos
                break  # No quedan más páginas en esta colección

            productos_totales.extend(
                productos
            )  # añadimos a productos totales los productos que sacamos
            print(f"  [OK] {len(productos)} productos en página {pagina}.")

            if (
                len(productos) < 250
            ):  # si conseguimos menos de 250 productos termina el bucle, pues ya no hay mas paginas
                break

            pagina += 1  # Si hay mas productos seguimos
            time.sleep(pausa)

        except requests.exceptions.Timeout:
            print(f"  [ERROR] Timeout ({timeout}s) en '{coleccion}' (página {pagina}).")
            break
        except requests.exceptions.HTTPError as e:
            print(
                f"  [ERROR HTTP] Código {e.response.status_code} en '{coleccion}' (página {pagina})."
            )
            break
        except requests.exceptions.RequestException as e:
            print(f"  [ERROR DE RED] Fallo al conectar con '{coleccion}': {e}")
            break
        except ValueError:
            print(
                f"  [ERROR JSON] La respuesta de '{coleccion}' (página {pagina}) no es un JSON válido."
            )
            break

    return productos_totales


def actualizar_catalogo(catalogo, productos, coleccion, url_base):
    base_limpia = url_base.rstrip("/")
    fecha_hoy = datetime.now().strftime("%Y-%m-%d")

    for producto in productos:
        titulo_base = (producto.get("title") or "").strip()
        handle = (producto.get("handle") or "").strip()
        vendor = (producto.get("vendor") or "").strip()

        for variante in producto.get("variants", []):
            variant_id = variante.get("id")
            if variant_id is None:
                continue

            sku = (variante.get("sku") or "").strip()
            clave_unica = sku if sku else variant_id

            precio = _a_float(variante.get("price"))
            precio_anterior = _a_float(variante.get("compare_at_price"))

            en_oferta = (
                precio is not None
                and precio_anterior is not None
                and precio_anterior > precio
            )

            url_variante = (
                f"{base_limpia}/products/{handle}?variant={variant_id}"
                if handle
                else ""
            )

            descuento_pct = (
                round(((precio_anterior - precio) / precio_anterior) * 100, 1)
                if en_oferta
                else 0.0
            )

            if clave_unica in catalogo:
                if coleccion not in catalogo[clave_unica]["categorias"]:
                    catalogo[clave_unica]["categorias"].append(coleccion)

                precio_actual = catalogo[clave_unica]["precio"]
                if precio is not None and (
                    precio_actual is None or precio < precio_actual
                ):
                    catalogo[clave_unica].update(
                        {
                            "variant_id": variant_id,
                            "precio": precio,
                            "precio_anterior": precio_anterior if en_oferta else None,
                            "en_oferta": en_oferta,
                            "descuento_pct": descuento_pct,
                            "stock": bool(variante.get("available", False)),
                            "url": url_variante,
                        }
                    )
                continue

            titulo_variante = variante.get("title", "").strip()
            titulo_completo = (
                titulo_base
                if not titulo_variante or titulo_variante == "Default Title"
                else f"{titulo_base} - {titulo_variante}"
            )

            catalogo[clave_unica] = {
                "variant_id": variant_id,
                "sku": sku,
                "titulo": titulo_completo,
                "marca": vendor,
                "precio": precio,
                "precio_anterior": precio_anterior if en_oferta else None,
                "en_oferta": en_oferta,
                "descuento_pct": descuento_pct,
                "stock": bool(variante.get("available", False)),
                "categorias": [coleccion],
                "url": url_variante,
                "fecha": fecha_hoy,
            }


def exportar_catalogo_csv(catalogo, nombre_archivo="catalogo_shopify.csv"):
    """Convierte el catálogo maestro a DataFrame y lo guarda en un CSV."""
    if not catalogo:
        print("El catálogo está vacío, no se generó ningún CSV.")
        return None

    df = pd.DataFrame(catalogo.values())

    df["categorias"] = df["categorias"].apply(lambda x: ", ".join(x))

    df = df.sort_values(by=["categorias", "titulo"]).reset_index(drop=True)

    df.to_csv(nombre_archivo, index=False, encoding="utf-8-sig")
    print(f"[OK] CSV guardado en '{nombre_archivo}' ({len(df)} filas).")

    return df


if __name__ == "__main__":
    with open(
        "config.json", "r", encoding="utf-8"
    ) as archivo:  # Abrimos el json config
        config = json.load(archivo)

    url_base = config["url_base"]  # Sacamos la url base
    colecciones = config["colecciones"]  # Sacamos las colecciones
    timeout = config.get("timeout", 15)  # Sacamos el timeout para los request
    pausa = config.get("pausa_segundos", 1)  # Sacamos las pausas para las peticiones

    catalogo_global = {}  # Creamos el catalogo_global (aca van todos los productos de todas las categorias)

    for coleccion in colecciones:  # Recorremos las colecciones
        productos = obtener_productos_coleccion(
            url_base, coleccion, timeout, pausa
        )  # Obtenemos los productos de la coleccion
        actualizar_catalogo(
            catalogo_global, productos, coleccion, url_base
        )  # Susamos los productos al catalogo global
        print(f"Total descargado en '{coleccion}': {len(productos)} productos.\n")
        time.sleep(pausa)  # Pausa y se repite para la siguente colección
    print(f"Total de variantes únicas en el catálogo: {len(catalogo_global)}")
    exportar_catalogo_csv(
        catalogo_global, nombre_archivo="catalogo._shopify.csv"
    )  # Exportamos a csv para ver los datos
