"""Cambiar la clave del admin con `flask crear-admin` debe invalidar las cookies viejas."""

from conftest import crear_admin, login


def test_cambiar_clave_admin_invalida_cookie_vieja(app):
    email, clave = crear_admin(app)
    cliente = app.test_client()
    login(cliente, email, clave)
    assert cliente.get("/admin/").status_code == 200

    # El dueño cambia la clave porque cree que se la robaron.
    with app.app_context():
        resultado = app.test_cli_runner().invoke(
            args=["crear-admin", email, "--clave", "otra-clave-nueva-456"]
        )
    assert resultado.exit_code == 0, resultado.output

    # La cookie vieja (la que pudo haber robado alguien) ya no abre el panel.
    assert cliente.get("/admin/").status_code != 200
