"""Run Campus Learning AI on the local machine."""

import argparse
import html
import json
import sqlite3
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, unquote, urlsplit

from accounts import AccountError, Accounts, COOKIE_NAME, SESSION_SECONDS
from exam import build_exam_paper
from study import MAX_UPLOAD, SUMMARY_LENGTHS, StudyError, build_study_set, extract_text

PUBLIC = Path(__file__).resolve().parent / "public"
DATABASE = PUBLIC.parent / ".campus-data" / "accounts.sqlite3"
ASSETS = {
    "/studio": ("index.html", "text/html; charset=utf-8"),
    "/dashboard": ("index.html", "text/html; charset=utf-8"),
    "/exam-predictor": ("index.html", "text/html; charset=utf-8"),
    "/infographic": ("index.html", "text/html; charset=utf-8"),
    "/trailer": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/workspace-store.js": ("workspace-store.js", "text/javascript; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/exam.js": ("exam.js", "text/javascript; charset=utf-8"),
    "/infographic.js": ("infographic.js", "text/javascript; charset=utf-8"),
    "/trailer.js": ("trailer.js", "text/javascript; charset=utf-8"),
    "/theme.js": ("theme.js", "text/javascript; charset=utf-8"),
    "/study-art.png": ("study-art.png", "image/png"),
    "/campus-study-desk.webp": ("campus-study-desk.webp", "image/webp"),
    "/sample-notes.txt": ("sample-notes.txt", "text/plain; charset=utf-8"),
    "/sample-syllabus.txt": ("sample-syllabus.txt", "text/plain; charset=utf-8"),
}
ACCOUNT_MESSAGES = {
    "credentials": "The email or password is incorrect.",
    "details": "Enter a valid email address and password.",
    "password": "Choose a password with at least 12 characters.",
    "exists": "An account already exists for that email. Sign in instead.",
    "unavailable": "The account service is temporarily unavailable. Try again.",
}


class CampusHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def respond(self, status, content_type, body, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status, payload):
        self.respond(status, "application/json; charset=utf-8", json.dumps(payload).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in {"/", "/login", "/register", "/api/session"}:
            if not self.valid_account_origin():
                self.send_error(403)
                return
            email = self.server.accounts.current_email(self.session_token())
            if url.path == "/api/session":
                self.json_response(200, {"email": email})
            elif email:
                self.redirect("/dashboard")
            elif url.path == "/":
                self.redirect("/login")
            else:
                error = parse_qs(url.query).get("error", [""])[0]
                self.show_login(url.path == "/register", error)
            return
        asset = ASSETS.get(url.path)
        if asset:
            filename, content_type = asset
            path = PUBLIC / filename
            if path.is_file():
                self.respond(200, content_type, path.read_bytes())
                return
        self.send_error(404)

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path in {"/login", "/register", "/logout"}:
            self.post_account(url.path)
            return
        if url.path == "/api/infographic":
            self.post_infographic()
            return
        if url.path not in {"/api/study", "/api/exam", "/api/trailer"}:
            self.json_response(404, {"error": "This endpoint does not exist."})
            return
        options = parse_qs(url.query)
        summary_length = options.get("summary", ["standard"])[0]
        question_count = options.get("questions", ["5"])[0]
        is_exam = url.path == "/api/exam"
        is_trailer = url.path == "/api/trailer"
        download_exam = is_exam and options.get("format", [""])[0] == "pdf"
        if url.path == "/api/study" and (summary_length not in SUMMARY_LENGTHS or question_count not in {"5", "10", "15"}):
            self.json_response(400, {"error": "Choose a valid summary length and quiz size."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length < 1 or length > MAX_UPLOAD:
            self.json_response(413 if length > MAX_UPLOAD else 400,
                               {"error": "Choose a nonempty file up to 10 MB."})
            return
        filename = unquote(self.headers.get("X-File-Name", ""))
        try:
            data = self.rfile.read(length)
            if len(data) != length:
                raise StudyError("The upload ended early. Try again.")
            document = extract_text(filename, data)
            if is_trailer:
                self.send_trailer(filename, document)
                return
            result = build_exam_paper(document) if is_exam else build_study_set(document, summary_length, int(question_count))
            if download_exam:
                from exam_pdf import FILENAME, render_exam_pdf

                pdf = render_exam_pdf(result)
        except StudyError as error:
            self.json_response(422, {"error": str(error)})
            return
        except TimeoutError:
            self.json_response(408, {"error": "The upload timed out. Try again."})
            return
        except ModuleNotFoundError as error:
            if download_exam and error.name == "reportlab":
                self.json_response(503, {"error": "Install the updated requirements to enable PDF downloads."})
                return
            self.log_error("Missing document dependency: %s", error.name)
            self.json_response(500, {"error": "Install the requirements and try again."})
            return
        except Exception as error:
            self.log_error("Document generation failed: %s", type(error).__name__)
            self.json_response(500, {"error": "This file could not be processed. Try a fresh copy."})
            return
        if download_exam:
            self.respond(200, "application/pdf", pdf, [("Content-Disposition", f'attachment; filename="{FILENAME}"')])
            return
        self.json_response(200, result)

    def send_trailer(self, filename, document):
        from trailer import FILENAME, TrailerError, render_trailer

        try:
            media, narrated = render_trailer(filename, document)
        except TrailerError as error:
            self.json_response(503, {"error": str(error)})
            return
        self.respond(200, "video/mp4", media, [
            ("Content-Disposition", f'attachment; filename="{FILENAME}"'),
            ("X-Trailer-Narrated", "yes" if narrated else "no"),
        ])

    def post_infographic(self):
        if not self.valid_account_origin() or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.json_response(403, {"error": "Open Infographic Studio in the local app to generate an image."})
            return
        if self.headers.get_content_type() != "application/json":
            self.json_response(415, {"error": "Send the infographic prompt as JSON."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 80_000:
                self.json_response(413, {"error": "The infographic prompt is too large or empty."})
                return
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
            prompt = payload.get("prompt", "")
            notes = payload.get("notes", "")
            draft = payload.get("draft", False)
            if not isinstance(prompt, str) or not isinstance(notes, str) or not isinstance(draft, bool):
                raise ValueError
        except (ValueError, TimeoutError):
            self.json_response(400, {"error": "Enter a valid prompt and notes to generate the image."})
            return

        try:
            from infographic import DraftError, build_infographic
        except ModuleNotFoundError:
            self.json_response(503, {"error": "Install the updated requirements to enable infographic generation."})
            return
        try:
            result = build_infographic(prompt, notes, allow_draft=draft)
        except StudyError as error:
            self.json_response(422, {"error": str(error)})
        except DraftError as error:
            self.json_response(503, {"error": str(error)})
        except Exception as error:
            self.log_error("Infographic generation failed: %s", type(error).__name__)
            self.json_response(500, {"error": "The infographic could not be generated. Check the prompt and try again."})
        else:
            self.json_response(200, result)

    def valid_account_origin(self):
        host = self.headers.get("Host", "").lower()
        port = self.server.server_port
        local_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            local_hosts.update({"127.0.0.1", "localhost"})
        origin = self.headers.get("Origin")
        return host in local_hosts and (origin is None or origin == f"http://{host}")

    def session_token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else ""

    def redirect(self, location, cookie=None):
        headers = [("Location", location)]
        if cookie is not None:
            age = SESSION_SECONDS if cookie else 0
            headers.append(("Set-Cookie", f"{COOKIE_NAME}={cookie}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax"))
        self.respond(303, "text/plain; charset=utf-8", b"", headers)

    def show_login(self, register, error):
        title = "Create an account" if register else "Sign in"
        message = ACCOUNT_MESSAGES.get(error, "")
        template = Template((PUBLIC / "login.html").read_text(encoding="utf-8"))
        body = template.substitute(
            title=title,
            action="/register" if register else "/login",
            description="Create an account for this local workspace." if register else "Use your Campus Learning AI account.",
            password_type="new-password" if register else "current-password",
            password_minimum=' minlength="12" aria-describedby="password-hint"' if register else "",
            password_hint='<small id="password-hint">Use at least 12 characters.</small>' if register else "",
            error=f'<p class="account-error" role="alert">{html.escape(message)}</p>' if message else "",
            switch_text="Already have an account?" if register else "New to Campus Learning AI?",
            switch_link="/login" if register else "/register",
            switch_label="Sign in" if register else "Create an account",
        )
        self.respond(200, "text/html; charset=utf-8", body.encode())

    def post_account(self, path):
        if not self.valid_account_origin() or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.send_error(403)
            return
        token = self.session_token()
        try:
            if path == "/logout":
                self.server.accounts.sign_out(token)
                self.redirect("/login", cookie="")
                return
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                self.send_error(415)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                self.send_error(400)
                return
            data = self.rfile.read(length)
            if len(data) != length:
                self.send_error(400)
                return
            fields = parse_qs(data.decode("ascii"), encoding="utf-8", errors="strict", max_num_fields=4)
            token = self.server.accounts.authenticate(
                fields.get("email", [""])[0], fields.get("password", [""])[0],
                register=path == "/register", previous_token=token,
            )
        except AccountError as error:
            self.redirect(f"{path}?error={error.code}")
        except (ValueError, TimeoutError):
            self.send_error(400)
        except sqlite3.Error as error:
            self.log_error("Account operation failed: %s", type(error).__name__)
            self.redirect(f"{path}?error=unavailable" if path != "/logout" else "/dashboard")
        else:
            self.redirect("/dashboard", cookie=token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), CampusHandler) as server:
        server.accounts = Accounts(DATABASE)
        print(f"Campus Learning AI is running at http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
