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


def _a_float(valor):
    if valor in (None, ""):
        return None
    try:
        return float(valor)
    except (ValueError, TypeError):
        return None


def obtener_productos_coleccion(url_base, coleccion, timeout=15, pausa=1):
    url = f"{url_base.rstrip('/')}/collections/{coleccion}/products.json"
    productos_totales = []
    pagina = 1

    while True:
        print(f"Consultando '{coleccion}' - página {pagina}...")

        try:
            respuesta = requests.get(
                url,
                headers=HEADERS,
                params={"limit": 250, "page": pagina},
                timeout=timeout,
            )
            respuesta.raise_for_status()

            productos = respuesta.json().get("products", [])

            if not productos:
                break  # No quedan más páginas en esta colección

            productos_totales.extend(productos)
            print(f"  [OK] {len(productos)} productos en página {pagina}.")

            if len(productos) < 250:
                break

            pagina += 1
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
    with open("config.json", "r", encoding="utf-8") as archivo:
        config = json.load(archivo)

    url_base = config["url_base"]
    colecciones = config["colecciones"]
    timeout = config.get("timeout", 15)
    pausa = config.get("pausa_segundos", 1)

    catalogo_global = {}

    for coleccion in colecciones:
        productos = obtener_productos_coleccion(url_base, coleccion, timeout, pausa)
        actualizar_catalogo(catalogo_global, productos, coleccion, url_base)
        print(f"Total descargado en '{coleccion}': {len(productos)} productos.\n")
        time.sleep(pausa)
    print(f"Total de variantes únicas en el catálogo: {len(catalogo_global)}")
    exportar_catalogo_csv(catalogo_global, nombre_archivo="catalogo._shopify.csv")
