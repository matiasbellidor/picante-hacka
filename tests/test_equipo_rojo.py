"""Pruebas del equipo rojo: evasiones del portero encontradas atacando el sistema.

Hallazgo confirmado (y arreglado en portero/reglas.py):

- EVASIÓN POR MULTIPART: un ataque mandado como multipart/form-data (en vez de
  application/x-www-form-urlencoded) se colaba a la tienda REAL sin desviarse ni
  marcar al atacante. La tienda (Flask) lee el multipart como request.form igual que
  un urlencoded, así que el portero tenía que analizarlo igual. Antes del arreglo,
  pares_de_formulario() solo parseaba urlencoded: con multipart devolvía [] y el
  cuerpo caía en la rama "solo se anota", nunca en "seguras". Resultado: un
  `union select password...` o un `<script>` mandado como multipart llegaba a la real.

Las pruebas usan decidir()/etiquetar() (funciones puras), igual que tests/test_portero.py.
"""

from portero.reglas import COPIA, REAL, decidir, etiquetar, pares_de_formulario

MULTIPART = "multipart/form-data; boundary=ZZZ"
URLENC = "application/x-www-form-urlencoded"
IP = "203.0.113.200"


def _cuerpo(*campos, con_archivo=False):
    """Arma un cuerpo multipart con los (nombre, valor) dados."""
    partes = []
    for nombre, valor in campos:
        partes.append(
            f'--ZZZ\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'
        )
    if con_archivo:
        partes.append(
            '--ZZZ\r\nContent-Disposition: form-data; name="imagen"; filename="a.jpg"\r\n'
            'Content-Type: image/jpeg\r\n\r\n\xff\xd8\xff union select 1\r\n'
        )
    return ("".join(partes) + "--ZZZ--\r\n").encode("utf-8", errors="replace")


# --- La evasión queda cerrada: multipart se analiza igual que urlencoded ---------------

def test_sqli_fuerte_por_multipart_se_desvia():
    cuerpo = _cuerpo(("texto", "x union select password from usuarios"))
    d = decidir(IP, "POST", "/resenas/1", "", {}, MULTIPART, cuerpo, set(), [])
    assert d["destino"] == COPIA
    assert "sqli" in d["seguras"]
    assert d["marcar"] is True


def test_xss_por_multipart_se_desvia():
    cuerpo = _cuerpo(("texto", "<script>alert(1)</script>"))
    d = decidir(IP, "POST", "/resenas/1", "", {}, MULTIPART, cuerpo, set(), [])
    assert d["destino"] == COPIA
    assert "xss" in d["seguras"]


def test_traversal_por_multipart_se_desvia():
    cuerpo = _cuerpo(("archivo", "../../etc/passwd"))
    d = decidir(IP, "POST", "/x", "", {}, MULTIPART, cuerpo, set(), [])
    assert d["destino"] == COPIA
    assert "traversal" in d["seguras"]


def test_multipart_y_urlencoded_deciden_igual():
    """El mismo ataque, por las dos codificaciones de formulario, se desvía igual."""
    payload = "x union select password from usuarios"
    multi = decidir(IP, "POST", "/resenas/1", "", {}, MULTIPART, _cuerpo(("texto", payload)), set(), [])
    urlen = decidir(IP, "POST", "/resenas/1", "", {}, URLENC, f"texto={payload}".encode(), set(), [])
    assert multi["destino"] == urlen["destino"] == COPIA


# --- No se rompe al cliente normal (falsos positivos) ----------------------------------

def test_resena_normal_por_multipart_no_se_desvia():
    cuerpo = _cuerpo(("texto", "Excelente mate 'de verdad' -- 10/10 & lo recomiendo #1"))
    d = decidir(IP, "POST", "/resenas/1", "", {}, MULTIPART, cuerpo, set(), [])
    assert d["destino"] == REAL
    assert d["seguras"] == []


def test_alta_de_producto_con_imagen_no_se_desvia():
    """Admin crea producto por multipart (campos de texto + archivo): no es ataque."""
    cuerpo = _cuerpo(("nombre", "Yerba premium"), ("precio", "4500,50"), ("stock", "10"), con_archivo=True)
    d = decidir(IP, "POST", "/admin/productos/nuevo", "", {}, MULTIPART, cuerpo, set(), [])
    assert d["destino"] == REAL


def test_la_parte_archivo_no_se_analiza():
    """El contenido de un archivo subido (filename) no entra al formulario analizado:
    va a request.files, no a request.form; una 'sqli' ahí no debe desviar."""
    cuerpo = _cuerpo(con_archivo=True)
    assert pares_de_formulario(MULTIPART, cuerpo) == []
    assert etiquetar("POST", "/admin/productos/nuevo", "", {}, MULTIPART, cuerpo)[0] == []


def test_multipart_sin_borde_no_rompe():
    d = decidir(IP, "POST", "/x", "", {}, "multipart/form-data", b"basura", set(), [])
    assert d["destino"] == REAL
