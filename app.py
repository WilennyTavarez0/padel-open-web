"""Servidor Flask para Padel Open. SQL Server es la fuente de datos del sistema."""
import csv
import hmac
import io
import os
import secrets
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory, session
from werkzeug.exceptions import RequestEntityTooLarge

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("APP_SECRET_KEY"),
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("APP_ENV") == "production",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
)
MEDIA_DIR = Path(os.environ.get("MEDIA_DIR", Path(app.instance_path) / "media"))
IMAGE_FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}


def get_connection():
    """Abre SQL Server con variables de entorno y parámetros cifrados."""
    try:
        import pyodbc
    except ImportError as error:
        raise RuntimeError("Falta instalar pyodbc para conectar con SQL Server.") from error
    server = os.environ.get("SQLSERVER_HOST")
    database = os.environ.get("SQLSERVER_DATABASE")
    username = os.environ.get("SQLSERVER_USER")
    password = os.environ.get("SQLSERVER_PASSWORD")
    driver = os.environ.get("SQLSERVER_DRIVER", "ODBC Driver 18 for SQL Server")
    if not all([server, database, username, password]):
        raise RuntimeError("La conexión SQL Server no está configurada.")
    connection_string = (
        f"DRIVER={{{driver}}};SERVER={server};DATABASE={database};"
        f"UID={username};PWD={password};Encrypt=yes;TrustServerCertificate=no;"
        "Connection Timeout=5;"
    )
    return pyodbc.connect(connection_string, timeout=5)


def admin_required(view):
    """Restringe operaciones de administración a sesiones autenticadas con CSRF."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return jsonify({"error": "Inicia sesión como administrador para continuar."}), 401
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            token = request.headers.get("X-CSRF-Token", "")
            if not token or not hmac.compare_digest(token, session.get("csrf_token", "")):
                return jsonify({"error": "La sesión expiró. Inicia sesión nuevamente."}), 403
        return view(*args, **kwargs)
    return wrapped


def public_or_admin_rows(rows):
    """Convierte resultados SQL a JSON; los nombres de campo permanecen explícitos."""
    return [
        {key: value.isoformat() if isinstance(value, (datetime, date)) else float(value) if hasattr(value, "as_tuple") else value
         for key, value in zip(rows.columns, row)}
        for row in rows
    ]


def query_rows(sql, *params):
    connection = get_connection()
    try:
        cursor = connection.cursor()
        result = cursor.execute(sql, *params)
        columns = [column[0] for column in result.description]
        return [{key: value.isoformat() if isinstance(value, (datetime, date)) else float(value) if hasattr(value, "as_tuple") else value
                 for key, value in zip(columns, row)} for row in result.fetchall()]
    finally:
        connection.close()


def save_uploaded_image(file):
    """Verifica el contenido real de la imagen, normaliza el formato y asigna nombre aleatorio."""
    if not file or not file.filename:
        raise ValueError("Selecciona un archivo de imagen.")
    from PIL import Image, ImageOps

    try:
        source = Image.open(file.stream)
        if source.width * source.height > 30_000_000:
            raise ValueError("La imagen debe tener menos de 30 megapíxeles.")
        source.verify()
        file.stream.seek(0)
        source = Image.open(file.stream)
        image_format = source.format
        if image_format not in IMAGE_FORMATS:
            raise ValueError("Usa una imagen PNG, JPG o WebP.")
        image = ImageOps.exif_transpose(source)
        image.thumbnail((3000, 3000))
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
        suffix = IMAGE_FORMATS[image_format]
        filename = f"{uuid.uuid4().hex}{suffix}"
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        image.save(MEDIA_DIR / filename, format=image_format, optimize=True)
        return filename
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("El archivo no es una imagen válida o excede el tamaño permitido.") from error


def execute_write(sql, *params):
    connection = get_connection()
    try:
        cursor = connection.cursor()
        cursor.execute(sql, *params)
        identity = None
        if cursor.description:
            row = cursor.fetchone()
            identity = row[0] if row else None
        connection.commit()
        return identity
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def safe_db_error():
    return jsonify({"error": "SQL Server no está disponible o aún no se ha configurado."}), 503


@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.is_secure or os.environ.get("APP_ENV") == "production":
        response.headers["Strict-Transport-Security"] = "max-age=63072000"
    return response


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/media/<path:filename>")
def media(filename):
    return send_from_directory(MEDIA_DIR, filename, max_age=3600)


@app.get("/health")
def health():
    try:
        connection = get_connection()
        connection.close()
        return jsonify({"status": "connected", "database": "SQL Server"})
    except Exception:
        return jsonify({"status": "not_configured", "database": "SQL Server"}), 503


@app.post("/api/admin/login")
def admin_login():
    data = request.get_json(silent=True) or {}
    username = os.environ.get("ADMIN_USERNAME")
    password = os.environ.get("ADMIN_PASSWORD")
    if not app.config["SECRET_KEY"] or not username or not password:
        return jsonify({"error": "El acceso de administrador requiere configurar APP_SECRET_KEY, ADMIN_USERNAME y ADMIN_PASSWORD."}), 503
    if not (hmac.compare_digest(str(data.get("username", "")).encode("utf-8"), username.encode("utf-8"))
            and hmac.compare_digest(str(data.get("password", "")).encode("utf-8"), password.encode("utf-8"))):
        return jsonify({"error": "Usuario o contraseña incorrectos."}), 401
    session.clear()
    session.permanent = True
    session["admin"] = True
    session["csrf_token"] = secrets.token_urlsafe(32)
    return jsonify({"authenticated": True, "csrf_token": session["csrf_token"]})


@app.post("/api/admin/logout")
@admin_required
def admin_logout():
    session.clear()
    return jsonify({"authenticated": False})


@app.get("/api/admin/session")
def admin_session():
    return jsonify({"authenticated": bool(session.get("admin")), "csrf_token": session.get("csrf_token")})


@app.get("/api/dashboard")
def dashboard():
    try:
        counts = query_rows("""
            SELECT (SELECT COUNT(*) FROM dbo.Jugador WHERE Activo = 1) AS players,
                   (SELECT COUNT(*) FROM dbo.Torneo WHERE Estado = N'Activo') AS tournaments,
                   (SELECT COUNT(*) FROM dbo.Partido WHERE Estado = N'Programado') AS matches;
        """)[0]
        matches = query_rows("""
            SELECT TOP 4 PartidoId AS id, CONVERT(varchar(10), FechaHora, 105) AS fecha,
                   EquipoLocal AS equipo_local, EquipoVisitante AS equipo_visitante,
                   Genero + N' · ' + Division AS categoria, Cancha AS cancha, Estado AS estado
            FROM dbo.Partido WHERE FechaHora >= GETDATE() AND Estado = N'Programado'
            ORDER BY FechaHora;
        """)
        return jsonify({**counts, "upcoming_matches": matches})
    except Exception:
        return safe_db_error()


@app.get("/api/players")
@admin_required
def list_players():
    try:
        players = query_rows("""
            SELECT TOP 200 p.ParticipacionId AS participacion_id, j.JugadorId AS id,
                   j.Cedula AS cedula, j.NombreCompleto AS nombre, j.Telefono AS telefono,
                   j.Correo AS correo, COALESCE(p.LigaClub, j.LigaClub) AS liga_club,
                   p.Genero + N' · ' + p.Division AS categoria, p.Companero AS companero,
                   t.Nombre AS torneo, p.TallaCamiseta AS talla, p.Estado AS estado,
                   p.FechaInscripcion AS fecha_inscripcion
            FROM dbo.ParticipacionTorneo AS p
            INNER JOIN dbo.Jugador AS j ON j.JugadorId = p.JugadorId
            INNER JOIN dbo.Torneo AS t ON t.TorneoId = p.TorneoId
            ORDER BY p.FechaInscripcion DESC;
        """)
        return jsonify({"players": players})
    except Exception:
        return safe_db_error()


@app.patch("/api/participations/<int:participation_id>")
@admin_required
def update_participation(participation_id):
    state = (request.get_json(silent=True) or {}).get("estado")
    if state not in ("Pendiente", "Activa", "Cancelada", "Finalizada"):
        return jsonify({"error": "Estado de participación inválido."}), 400
    try:
        execute_write("UPDATE dbo.ParticipacionTorneo SET Estado = ? WHERE ParticipacionId = ?", state, participation_id)
        return jsonify({"status": "updated"})
    except Exception:
        return safe_db_error()


@app.post("/api/players")
def create_player():
    data = request.get_json(silent=True) or {}
    required = ["cedula", "nombre", "telefono", "correo", "categoria"]
    if any(not str(data.get(field, "")).strip() for field in required):
        return jsonify({"error": "Completa los campos obligatorios para continuar."}), 400
    category = data["categoria"].split(" · ")
    if len(category) != 2 or category[0] not in ("Masculino", "Femenino") or category[1] not in ("2da", "3era", "4ta", "5ta"):
        return jsonify({"error": "La categoría seleccionada no es válida."}), 400
    if data.get("talla") and data["talla"] not in ("XS", "XL", "XXL"):
        return jsonify({"error": "La talla seleccionada no es válida."}), 400
    try:
        connection = get_connection()
        cursor = connection.cursor()
        player = cursor.execute("SELECT JugadorId FROM dbo.Jugador WHERE Cedula = ?", data["cedula"].strip()).fetchone()
        if player:
            player_id = player[0]
            cursor.execute("""
                UPDATE dbo.Jugador SET NombreCompleto = ?, Telefono = ?, Correo = ?,
                    Direccion = ?, LigaClub = ? WHERE JugadorId = ?;
            """, data["nombre"].strip(), data["telefono"].strip(), data["correo"].strip(),
                data.get("direccion", "").strip() or None, data.get("liga_club", "").strip() or None, player_id)
        else:
            cursor.execute("""
                INSERT INTO dbo.Jugador (Cedula, NombreCompleto, Telefono, Correo, Direccion, LigaClub)
                OUTPUT INSERTED.JugadorId
                VALUES (?, ?, ?, ?, ?, ?);
            """, data["cedula"].strip(), data["nombre"].strip(), data["telefono"].strip(),
                data["correo"].strip(), data.get("direccion", "").strip() or None,
                data.get("liga_club", "").strip() or None)
            player_id = cursor.fetchone()[0]
        tournament = cursor.execute("SELECT TOP 1 TorneoId FROM dbo.Torneo WHERE Estado = N'Activo' ORDER BY Anio DESC").fetchone()
        if not tournament:
            connection.rollback()
            return jsonify({"error": "No hay un torneo activo configurado."}), 409
        cursor.execute("""
            INSERT INTO dbo.ParticipacionTorneo (JugadorId, TorneoId, Genero, Division, Companero, LigaClub, TallaCamiseta)
            VALUES (?, ?, ?, ?, ?, ?, ?);
        """, player_id, tournament[0], category[0], category[1],
            data.get("companero", "").strip() or None, data.get("liga_club", "").strip() or None,
            data.get("talla") or None)
        connection.commit()
        return jsonify({"status": "created"}), 201
    except Exception as error:
        if "connection" in locals():
            connection.rollback()
        if "2601" in str(error) or "2627" in str(error):
            return jsonify({"error": "Este jugador ya está inscrito en ese torneo y categoría."}), 409
        return safe_db_error()
    finally:
        if "connection" in locals():
            connection.close()


@app.get("/api/tournaments")
def list_tournaments():
    try:
        return jsonify({"tournaments": query_rows("""
            SELECT TorneoId AS id, Nombre AS nombre, Anio AS anio, FechaInicio AS fecha_inicio,
                   FechaFin AS fecha_fin, Estado AS estado
            FROM dbo.Torneo ORDER BY Anio DESC, FechaInicio DESC;
        """)})
    except Exception:
        return safe_db_error()


@app.post("/api/tournaments")
@admin_required
def create_tournament():
    data = request.get_json(silent=True) or {}
    if not data.get("nombre", "").strip() or not str(data.get("anio", "")).isdigit():
        return jsonify({"error": "Indica el nombre y año del torneo."}), 400
    if data.get("estado", "Planificado") not in ("Planificado", "Activo", "Finalizado"):
        return jsonify({"error": "El estado del torneo no es válido."}), 400
    try:
        tournament_id = execute_write("""
            INSERT INTO dbo.Torneo (Nombre, Anio, FechaInicio, FechaFin, Estado)
            OUTPUT INSERTED.TorneoId
            VALUES (?, ?, ?, ?, ?);
        """, data["nombre"].strip(), int(data["anio"]), data.get("fecha_inicio") or None,
            data.get("fecha_fin") or None, data.get("estado", "Planificado"))
        return jsonify({"id": tournament_id}), 201
    except Exception:
        return safe_db_error()


@app.patch("/api/tournaments/<int:tournament_id>")
@admin_required
def update_tournament(tournament_id):
    state = (request.get_json(silent=True) or {}).get("estado")
    if state not in ("Planificado", "Activo", "Finalizado"):
        return jsonify({"error": "Estado del torneo inválido."}), 400
    try:
        execute_write("UPDATE dbo.Torneo SET Estado = ? WHERE TorneoId = ?", state, tournament_id)
        return jsonify({"status": "updated"})
    except Exception:
        return safe_db_error()


@app.get("/api/matches")
def list_matches():
    try:
        filters = []
        params = []
        for field, column in (("tournament", "p.TorneoId"), ("gender", "p.Genero"), ("division", "p.Division"), ("status", "p.Estado")):
            if request.args.get(field):
                filters.append(f"{column} = ?")
                params.append(request.args[field])
        if request.args.get("year"):
            try:
                params.append(int(request.args["year"]))
            except ValueError:
                return jsonify({"error": "Año de torneo inválido."}), 400
            filters.append("t.Anio = ?")
        if request.args.get("date"):
            filters.append("CONVERT(date, p.FechaHora) = ?")
            params.append(request.args["date"])
        where = " WHERE " + " AND ".join(filters) if filters else ""
        matches = query_rows(f"""
            SELECT p.PartidoId AS id, p.TorneoId AS torneo_id, p.Genero AS genero, p.Division AS division,
                   p.Ronda AS ronda, p.EquipoLocal AS equipo_local, p.EquipoVisitante AS equipo_visitante,
                   p.FechaHora AS fecha_hora, p.Cancha AS cancha, p.Estado AS estado, p.Ganador AS ganador,
                   p.MarcadorLocal AS marcador_local, p.MarcadorVisitante AS marcador_visitante
            FROM dbo.Partido AS p INNER JOIN dbo.Torneo AS t ON t.TorneoId = p.TorneoId{where}
            ORDER BY p.FechaHora;
        """, *params)
        return jsonify({"matches": matches})
    except Exception:
        return safe_db_error()


@app.get("/api/standings")
def list_standings():
    try:
        return jsonify({"standings": query_rows("""
            SELECT Genero AS genero, Division AS division, Ganador AS equipo,
                   COUNT(*) AS victorias
            FROM dbo.Partido
            WHERE Estado = N'Finalizado' AND Ganador IS NOT NULL
            GROUP BY Genero, Division, Ganador
            ORDER BY Genero, Division, victorias DESC, equipo;
        """)})
    except Exception:
        return safe_db_error()


@app.post("/api/matches")
@admin_required
def create_match():
    data = request.get_json(silent=True) or {}
    fields = ["torneo_id", "genero", "division", "equipo_local", "equipo_visitante", "fecha_hora", "cancha"]
    if any(not str(data.get(field, "")).strip() for field in fields):
        return jsonify({"error": "Completa todos los campos obligatorios del partido."}), 400
    if data["genero"] not in ("Masculino", "Femenino") or data["division"] not in ("2da", "3era", "4ta", "5ta"):
        return jsonify({"error": "Selecciona una división válida."}), 400
    try:
        match_id = execute_write("""
            INSERT INTO dbo.Partido (TorneoId, Genero, Division, Ronda, EquipoLocal, EquipoVisitante, FechaHora, Cancha)
            OUTPUT INSERTED.PartidoId
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """, int(data["torneo_id"]), data["genero"], data["division"], data.get("ronda", ""),
            data["equipo_local"].strip(), data["equipo_visitante"].strip(), data["fecha_hora"], data["cancha"].strip())
        return jsonify({"id": match_id}), 201
    except Exception:
        return safe_db_error()


@app.patch("/api/matches/<int:match_id>")
@admin_required
def update_match(match_id):
    data = request.get_json(silent=True) or {}
    states = ("Programado", "En curso", "Finalizado", "Suspendido", "Cancelado")
    if data.get("estado") not in states:
        return jsonify({"error": "Estado de partido inválido."}), 400
    try:
        execute_write("""
            UPDATE dbo.Partido SET Estado = ?, MarcadorLocal = ?, MarcadorVisitante = ?, Ganador = ?
            WHERE PartidoId = ?;
        """, data["estado"], data.get("marcador_local") or None,
            data.get("marcador_visitante") or None, data.get("ganador") or None, match_id)
        return jsonify({"status": "updated"})
    except Exception:
        return safe_db_error()


@app.get("/api/payments")
@admin_required
def list_payments():
    try:
        return jsonify({"payments": query_rows("""
            SELECT p.PagoId AS id, c.CargoId AS cargo_id, j.NombreCompleto AS jugador,
                   t.Nombre AS torneo, c.Concepto AS concepto, c.Monto AS monto_cargo,
                   COALESCE(p.Monto, 0) AS monto_pagado, p.Fecha AS fecha,
                   p.Metodo AS metodo, p.Estado AS estado,
                   SUM(CASE WHEN p.Estado = N'Validado' THEN p.Monto ELSE 0 END)
                       OVER (PARTITION BY c.CargoId) AS monto_confirmado,
                   CASE
                     WHEN SUM(CASE WHEN p.Estado = N'Validado' THEN p.Monto ELSE 0 END)
                          OVER (PARTITION BY c.CargoId) = 0 THEN N'Pendiente'
                     WHEN SUM(CASE WHEN p.Estado = N'Validado' THEN p.Monto ELSE 0 END)
                          OVER (PARTITION BY c.CargoId) < c.Monto THEN N'Incompleto'
                     ELSE N'Completado'
                   END AS estado_cargo
            FROM dbo.Cargo AS c LEFT JOIN dbo.Pago AS p ON p.CargoId = c.CargoId
            INNER JOIN dbo.ParticipacionTorneo AS pt ON pt.ParticipacionId = c.ParticipacionId
            INNER JOIN dbo.Jugador AS j ON j.JugadorId = pt.JugadorId
            INNER JOIN dbo.Torneo AS t ON t.TorneoId = pt.TorneoId
            ORDER BY p.Fecha DESC;
        """)})
    except Exception:
        return safe_db_error()


@app.post("/api/payments")
@admin_required
def create_payment():
    data = request.get_json(silent=True) or {}
    existing_charge = str(data.get("cargo_id", "")).strip()
    try:
        paid = Decimal(str(data.get("monto_pagado", "")))
        if paid <= 0:
            return jsonify({"error": "El monto recibido debe ser mayor que cero."}), 400
        amount = Decimal(str(data["monto"])) if not existing_charge else None
        if not existing_charge and (not data.get("participacion_id") or not data.get("concepto")):
            return jsonify({"error": "Indica participación, concepto y monto del cargo."}), 400
        if amount is not None and (amount <= 0 or paid > amount):
            return jsonify({"error": "El abono debe ser mayor que cero y no puede superar el cargo."}), 400
        if not existing_charge and data["concepto"] not in ("Inscripcion", "Camiseta", "Otro"):
            return jsonify({"error": "Concepto de pago inválido."}), 400
    except (InvalidOperation, ValueError, KeyError):
        return jsonify({"error": "Monto o identificador de pago inválido."}), 400

    try:
        connection = get_connection()
        cursor = connection.cursor()
        if existing_charge:
            if not existing_charge.isdigit():
                return jsonify({"error": "El ID del cargo debe ser numérico."}), 400
            charge = cursor.execute("SELECT Monto FROM dbo.Cargo WHERE CargoId = ?", int(existing_charge)).fetchone()
            if not charge:
                return jsonify({"error": "No se encontró el cargo indicado."}), 404
            received = cursor.execute("""
                SELECT COALESCE(SUM(Monto), 0) FROM dbo.Pago
                WHERE CargoId = ? AND Estado IN (N'Validado', N'Pendiente');
            """, int(existing_charge)).fetchone()[0]
            if Decimal(str(received)) + paid > Decimal(str(charge[0])):
                return jsonify({"error": "El abono supera el saldo pendiente del cargo."}), 400
            cursor.execute("""
                INSERT INTO dbo.Pago (CargoId, Monto, Metodo, Referencia, Estado)
                VALUES (?, ?, ?, ?, N'Pendiente');
            """, int(existing_charge), paid, data.get("metodo"), data.get("referencia"))
        else:
            cursor.execute("INSERT INTO dbo.Cargo (ParticipacionId, Concepto, Monto) VALUES (?, ?, ?)", int(data["participacion_id"]), data["concepto"], amount)
            cursor.execute("""
                INSERT INTO dbo.Pago (CargoId, Monto, Metodo, Referencia, Estado)
                VALUES (SCOPE_IDENTITY(), ?, ?, ?, N'Pendiente');
            """, paid, data.get("metodo"), data.get("referencia"))
        connection.commit()
        return jsonify({"status": "created"}), 201
    except Exception:
        if "connection" in locals():
            connection.rollback()
        return safe_db_error()
    finally:
        if "connection" in locals():
            connection.close()


@app.patch("/api/payments/<int:payment_id>")
@admin_required
def validate_payment(payment_id):
    state = (request.get_json(silent=True) or {}).get("estado")
    if state not in ("Validado", "Rechazado"):
        return jsonify({"error": "El pago debe validarse o rechazarse."}), 400
    try:
        execute_write("UPDATE dbo.Pago SET Estado = ? WHERE PagoId = ?", state, payment_id)
        return jsonify({"status": "updated"})
    except Exception:
        return safe_db_error()


@app.get("/api/sponsors")
def list_sponsors():
    try:
        sponsors = query_rows("""
            SELECT PatrocinadorId AS id, Nombre AS nombre, LogoRuta AS logo
            FROM dbo.Patrocinador WHERE Publicado = 1 ORDER BY Orden, PatrocinadorId;
        """)
        return jsonify({"sponsors": sponsors})
    except Exception:
        return safe_db_error()


@app.post("/api/sponsors")
@admin_required
def create_sponsor():
    name = request.form.get("nombre", "").strip()
    if not name or len(name) > 120:
        return jsonify({"error": "Escribe el nombre del patrocinador (máximo 120 caracteres)."}), 400
    filename = None
    try:
        filename = save_uploaded_image(request.files.get("logo"))
        sponsor_id = execute_write("""
            INSERT INTO dbo.Patrocinador (Nombre, LogoRuta, Orden, Publicado)
            OUTPUT INSERTED.PatrocinadorId VALUES (?, ?, ?, 1);
        """, name, f"/media/{filename}", int(request.form.get("orden", "0")))
        return jsonify({"id": sponsor_id}), 201
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except Exception:
        if filename:
            (MEDIA_DIR / filename).unlink(missing_ok=True)
        return safe_db_error()


@app.delete("/api/sponsors/<int:sponsor_id>")
@admin_required
def delete_sponsor(sponsor_id):
    try:
        execute_write("UPDATE dbo.Patrocinador SET Publicado = 0 WHERE PatrocinadorId = ?", sponsor_id)
        return jsonify({"status": "hidden"})
    except Exception:
        return safe_db_error()


@app.get("/api/gallery")
def list_gallery():
    try:
        photos = query_rows("""
            SELECT f.FotografiaId AS id, f.Titulo AS titulo, f.ArchivoRuta AS imagen,
                   f.Album AS album, f.FechaFotografia AS fecha, t.Nombre AS torneo
            FROM dbo.Fotografia AS f LEFT JOIN dbo.Torneo AS t ON t.TorneoId = f.TorneoId
            WHERE f.Publicada = 1 ORDER BY f.Orden, f.FechaFotografia DESC;
        """)
        return jsonify({"photos": photos})
    except Exception:
        return safe_db_error()


@app.post("/api/gallery")
@admin_required
def create_photo():
    title = request.form.get("titulo", "").strip()
    if not title or len(title) > 150:
        return jsonify({"error": "Agrega un título corto para la fotografía."}), 400
    filename = None
    try:
        filename = save_uploaded_image(request.files.get("foto"))
        photo_id = execute_write("""
            INSERT INTO dbo.Fotografia (TorneoId, Titulo, ArchivoRuta, Album, FechaFotografia, Orden, Publicada)
            OUTPUT INSERTED.FotografiaId VALUES (?, ?, ?, ?, ?, ?, 1);
        """, int(request.form["torneo_id"]) if request.form.get("torneo_id") else None,
            title, f"/media/{filename}", request.form.get("album", "").strip() or None,
            request.form.get("fecha") or date.today().isoformat(), int(request.form.get("orden", "0")))
        return jsonify({"id": photo_id}), 201
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except Exception:
        if filename:
            (MEDIA_DIR / filename).unlink(missing_ok=True)
        return safe_db_error()


@app.delete("/api/gallery/<int:photo_id>")
@admin_required
def delete_photo(photo_id):
    try:
        execute_write("UPDATE dbo.Fotografia SET Publicada = 0 WHERE FotografiaId = ?", photo_id)
        return jsonify({"status": "hidden"})
    except Exception:
        return safe_db_error()


@app.get("/api/export/players.csv")
@admin_required
def export_players():
    try:
        players = query_rows("""
            SELECT j.Cedula AS Cedula, j.NombreCompleto AS Nombre, j.Telefono AS Telefono,
                   j.Correo AS Correo, COALESCE(p.LigaClub, j.LigaClub) AS LigaClub,
                   t.Nombre AS Torneo, p.Companero AS Companero, p.Genero AS Genero,
                   p.Division AS Division, p.TallaCamiseta AS Talla,
                   p.Estado AS Estado
            FROM dbo.ParticipacionTorneo AS p INNER JOIN dbo.Jugador AS j ON j.JugadorId = p.JugadorId
            INNER JOIN dbo.Torneo AS t ON t.TorneoId = p.TorneoId ORDER BY t.Anio DESC, j.NombreCompleto;
        """)
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=players[0].keys() if players else ["Cedula", "Nombre", "Telefono", "Correo", "LigaClub", "Torneo", "Companero", "Genero", "Division", "Talla", "Estado"])
        writer.writeheader()
        writer.writerows(players)
        return app.response_class("\ufeff" + output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=jugadores-padel-open.csv"})
    except Exception:
        return safe_db_error()


@app.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify({"error": "La imagen supera el límite de 8 MB."}), 413


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
