import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent.parent
DATABASE = Path(__file__).resolve().parent / "contacts.db"
MAX_REQUEST_SIZE = 16_384
PASSWORD_ITERATIONS = 600_000
SESSION_TTL_SECONDS = 1_800
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SESSIONS = {}


def _password_hash(password, salt, iterations):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )


def initialize_database():
    with sqlite3.connect(DATABASE) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_users (
                username TEXT PRIMARY KEY,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                password_iterations INTEGER NOT NULL
            )
            """
        )
        admin_exists = connection.execute(
            "SELECT 1 FROM admin_users LIMIT 1"
        ).fetchone()
        if admin_exists:
            return

        username = os.environ.get("ADMIN_USERNAME")
        password = os.environ.get("ADMIN_PASSWORD")
        if not username or not password:
            raise RuntimeError(
                "No admin account exists. Set ADMIN_USERNAME and ADMIN_PASSWORD "
                "for the first server start."
            )
        if len(username) > 64 or len(password) < 12:
            raise ValueError("Admin username/password does not meet minimum requirements.")

        salt = secrets.token_bytes(16)
        password_hash = _password_hash(password, salt, PASSWORD_ITERATIONS)
        connection.execute(
            """
            INSERT INTO admin_users
                (username, password_salt, password_hash, password_iterations)
            VALUES (?, ?, ?, ?)
            """,
            (username, salt, password_hash, PASSWORD_ITERATIONS),
        )


class ContactRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _send_json(self, status_code, payload, headers=None):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if headers:
            for name, value in headers.items():
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        if self.headers.get_content_type() != "application/json":
            self._send_json(415, {"error": "Content-Type must be application/json."})
            return None

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length."})
            return None

        if content_length <= 0:
            self._send_json(400, {"error": "A JSON request body is required."})
            return None
        if content_length > MAX_REQUEST_SIZE:
            self._send_json(413, {"error": "Request is too large."})
            return None

        try:
            payload = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON."})
            return None

        if not isinstance(payload, dict):
            self._send_json(400, {"error": "Request body must be a JSON object."})
            return None
        return payload

    def _is_same_origin_request(self):
        origin = self.headers.get("Origin")
        return origin == "http://" + self.headers.get("Host", "")

    def _session_token(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        session_cookie = cookies.get("admin_session")
        return session_cookie.value if session_cookie else None

    def _is_authenticated(self):
        token = self._session_token()
        expires_at = SESSIONS.get(token)
        if expires_at is None:
            return False
        if expires_at <= time.time():
            del SESSIONS[token]
            return False
        SESSIONS[token] = time.time() + SESSION_TTL_SECONDS
        return True

    def _require_admin(self):
        if self._is_authenticated():
            return True
        self._send_json(401, {"error": "Please sign in to manage messages."})
        return False

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/admin/session":
            self._send_json(200, {"authenticated": self._is_authenticated()})
            return

        if path == "/api/admin/messages":
            if not self._require_admin():
                return
            with sqlite3.connect(DATABASE, timeout=5) as connection:
                connection.row_factory = sqlite3.Row
                messages = connection.execute(
                    """
                    SELECT id, name, email, created_at
                    FROM contacts
                    ORDER BY created_at DESC, id DESC
                    """
                ).fetchall()
            self._send_json(200, {"messages": [dict(row) for row in messages]})
            return

        if path.startswith("/api/admin/messages/"):
            if not self._require_admin():
                return
            match = re.fullmatch(r"/api/admin/messages/(\d+)", path)
            if not match:
                self._send_json(400, {"error": "Invalid message ID."})
                return
            with sqlite3.connect(DATABASE, timeout=5) as connection:
                connection.row_factory = sqlite3.Row
                message = connection.execute(
                    """
                    SELECT id, name, email, message, created_at
                    FROM contacts WHERE id = ?
                    """,
                    (int(match.group(1)),),
                ).fetchone()
            if message is None:
                self._send_json(404, {"error": "Message not found."})
                return
            self._send_json(200, dict(message))
            return

        super().do_GET()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/api/admin/login":
            if not self._is_same_origin_request():
                self._send_json(403, {"error": "Request origin is not allowed."})
                return
            payload = self._read_json_body()
            if payload is None:
                return
            username = payload.get("username")
            password = payload.get("password")
            if not isinstance(username, str) or not isinstance(password, str):
                self._send_json(400, {"error": "Username and password are required."})
                return

            with sqlite3.connect(DATABASE, timeout=5) as connection:
                admin = connection.execute(
                    """
                    SELECT password_salt, password_hash, password_iterations
                    FROM admin_users WHERE username = ?
                    """,
                    (username,),
                ).fetchone()

            salt = admin[0] if admin else bytes(16)
            iterations = admin[2] if admin else PASSWORD_ITERATIONS
            candidate_hash = _password_hash(password, salt, iterations)
            if admin is None or not hmac.compare_digest(candidate_hash, admin[1]):
                self._send_json(401, {"error": "Invalid username or password."})
                return

            token = secrets.token_urlsafe(32)
            SESSIONS[token] = time.time() + SESSION_TTL_SECONDS
            self._send_json(
                200,
                {"message": "Signed in."},
                {
                    "Set-Cookie": (
                        f"admin_session={token}; Path=/; HttpOnly; "
                        f"SameSite=Strict; Max-Age={SESSION_TTL_SECONDS}"
                    )
                },
            )
            return

        if path == "/api/admin/logout":
            if not self._is_same_origin_request():
                self._send_json(403, {"error": "Request origin is not allowed."})
                return
            token = self._session_token()
            if token:
                SESSIONS.pop(token, None)
            self._send_json(
                200,
                {"message": "Signed out."},
                {"Set-Cookie": "admin_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"},
            )
            return

        if path != "/api/contact":
            self._send_json(404, {"error": "Endpoint not found."})
            return

        payload = self._read_json_body()
        if payload is None:
            return

        name = payload.get("name")
        email = payload.get("email")
        message = payload.get("message")
        if not all(isinstance(value, str) for value in (name, email, message)):
            self._send_json(400, {"error": "Name, email, and message are required."})
            return

        name, email, message = name.strip(), email.strip(), message.strip()
        if not name or len(name) > 100:
            self._send_json(400, {"error": "Name is required and must be 100 characters or fewer."})
            return
        if not email or len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
            self._send_json(400, {"error": "Enter a valid email address."})
            return
        if not message or len(message) > 5000:
            self._send_json(400, {"error": "Message is required and must be 5000 characters or fewer."})
            return

        try:
            with sqlite3.connect(DATABASE, timeout=5) as connection:
                connection.execute(
                    "INSERT INTO contacts (name, email, message) VALUES (?, ?, ?)",
                    (name, email, message),
                )
        except sqlite3.Error as error:
            self.log_error("Could not save contact submission: %s", error)
            self._send_json(500, {"error": "Could not save your message. Please try again later."})
            return

        self._send_json(201, {"message": "Thanks! Your message has been sent."})

    def do_DELETE(self):
        if not self._is_same_origin_request():
            self._send_json(403, {"error": "Request origin is not allowed."})
            return
        if not self._require_admin():
            return

        match = re.fullmatch(r"/api/admin/messages/(\d+)", urlsplit(self.path).path)
        if not match:
            self._send_json(404, {"error": "Endpoint not found."})
            return

        with sqlite3.connect(DATABASE, timeout=5) as connection:
            cursor = connection.execute(
                "DELETE FROM contacts WHERE id = ?", (int(match.group(1)),)
            )
        if cursor.rowcount == 0:
            self._send_json(404, {"error": "Message not found."})
            return
        self._send_json(200, {"message": "Message deleted."})


if __name__ == "__main__":
    initialize_database()
    server = ThreadingHTTPServer(("127.0.0.1", 8000), ContactRequestHandler)
    print("Serving contact form and admin at http://127.0.0.1:8000 (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()
