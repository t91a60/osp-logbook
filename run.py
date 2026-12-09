import os

from app import app
from backend.config import production_mode

if __name__ == "__main__":
    if production_mode():
        raise SystemExit("W produkcji użyj Gunicorna.")
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("OSP_DEV_HOST", "127.0.0.1")
    use_https = app.config.get("USE_HTTPS", False)
    debug = app.config.get("DEBUG", True)

    print(f"\nOSP Logbook w trybie deweloperskim ({host}:{port}, debug={debug}).\n")

    if use_https:
        cert_path = os.environ.get("OSP_SSL_CERT", "cert.pem")
        key_path = os.environ.get("OSP_SSL_KEY", "key.pem")
        if os.path.exists(cert_path) and os.path.exists(key_path):
            app.run(host=host, port=port, debug=False, ssl_context=(cert_path, key_path))
        else:
            print("  HTTPS włączone: fallback do adhoc")
            app.run(host=host, port=port, debug=False, ssl_context="adhoc")
    else:
        app.run(host=host, port=port, debug=debug)
