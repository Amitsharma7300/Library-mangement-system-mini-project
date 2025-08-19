import http.server
import socketserver
import json
import os
from urllib.parse import urlparse, parse_qs

PORT = 8000
DATA_FILE = "books.json"
FINES_FILE = "fines.json"

# ---------- Data helpers ----------
def ensure_data_file():
    if not os.path.exists(DATA_FILE):
        seed = [
            {"id": 1, "title": "The Alchemist", "author": "Paulo Coelho", "category": "Fiction",
             "available": True, "borrower": None, "due_date": None},
            {"id": 2, "title": "Python Crash Course", "author": "Eric Matthes", "category": "Programming",
             "available": True, "borrower": None, "due_date": None},
            {"id": 3, "title": "1984", "author": "George Orwell", "category": "Fiction",
             "available": False, "borrower": "Amit", "due_date": "2025-08-22"}
        ]
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(seed, f, indent=2)

    if not os.path.exists(FINES_FILE):
        with open(FINES_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2)

def load_books():
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_books(books):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(books, f, indent=2)

def load_fines():
    with open(FINES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_fines(fines):
    with open(FINES_FILE, "w", encoding="utf-8") as f:
        json.dump(fines, f, indent=2)

def next_id(books):
    return (max((b["id"] for b in books), default=0) + 1)

# ---------- HTTP Handler ----------
class LibraryHandler(http.server.SimpleHTTPRequestHandler):
    def _send_json(self, obj, status=200):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else ""
        try:
            return json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return {k: v[0] for k, v in parse_qs(raw).items()}

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.path = "index.html"
            return http.server.SimpleHTTPRequestHandler.do_GET(self)

        if parsed.path == "/api/books":
            books = load_books()
            return self._send_json({"ok": True, "books": books})

        if parsed.path == "/api/fines":
            fines = load_fines()
            return self._send_json({"ok": True, "fines": fines})

        return http.server.SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        parsed = urlparse(self.path)

        # Add book
        if parsed.path == "/api/books":
            body = self._read_json()
            title = (body.get("title") or "").strip()
            author = (body.get("author") or "").strip()
            category = (body.get("category") or "General").strip() or "General"

            if not title or not author:
                return self._send_json({"ok": False, "error": "Title and author are required."}, 400)

            books = load_books()
            book = {
                "id": next_id(books),
                "title": title,
                "author": author,
                "category": category,
                "available": True,
                "borrower": None,
                "due_date": None
            }
            books.append(book)
            save_books(books)
            return self._send_json({"ok": True, "book": book}, 201)

        # Borrow
        if parsed.path == "/api/borrow":
            body = self._read_json()
            try:
                book_id = int(body.get("id"))
            except (TypeError, ValueError):
                return self._send_json({"ok": False, "error": "Invalid book id."}, 400)

            borrower = (body.get("borrower") or "").strip()
            if not borrower:
                return self._send_json({"ok": False, "error": "Borrower name is required."}, 400)

            from datetime import datetime, timedelta
            books = load_books()
            for b in books:
                if b["id"] == book_id:
                    if not b["available"]:
                        return self._send_json({"ok": False, "error": "Book already borrowed."}, 409)
                    b["available"] = False
                    b["borrower"] = borrower
                    b["due_date"] = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
                    save_books(books)
                    return self._send_json({"ok": True, "book": b})
            return self._send_json({"ok": False, "error": "Book not found."}, 404)

        # Return
        if parsed.path == "/api/return":
            body = self._read_json()
            try:
                book_id = int(body.get("id"))
            except (TypeError, ValueError):
                return self._send_json({"ok": False, "error": "Invalid book id."}, 400)

            from datetime import datetime
            books = load_books()
            fines = load_fines()
            for b in books:
                if b["id"] == book_id:
                    if b["available"]:
                        return self._send_json({"ok": False, "error": "Book is not borrowed."}, 409)
                    fine = 0
                    if b["due_date"]:
                        try:
                            due = datetime.strptime(b["due_date"], "%Y-%m-%d")
                            if datetime.now() > due:
                                fine = (datetime.now() - due).days * 10
                        except ValueError:
                            fine = 0
                    borrower = b["borrower"]
                    b["available"] = True
                    b["borrower"] = None
                    b["due_date"] = None
                    save_books(books)
                    if fine > 0 and borrower:
                        fines.append({"borrower": borrower, "fine": fine})
                        save_fines(fines)
                    return self._send_json({"ok": True, "book": b, "fine": fine})
            return self._send_json({"ok": False, "error": "Book not found."}, 404)

        # Delete
        if parsed.path == "/api/delete":
            body = self._read_json()
            try:
                book_id = int(body.get("id"))
            except (TypeError, ValueError):
                return self._send_json({"ok": False, "error": "Invalid book id."}, 400)

            books = load_books()
            new_books = [b for b in books if b["id"] != book_id]
            if len(new_books) == len(books):
                return self._send_json({"ok": False, "error": "Book not found."}, 404)
            save_books(new_books)
            return self._send_json({"ok": True})

        return self._send_json({"ok": False, "error": "Unknown endpoint."}, 404)


if __name__ == "__main__":
    ensure_data_file()
    with socketserver.TCPServer(("", PORT), LibraryHandler) as httpd:
        print(f"🚀 Serving at http://localhost:{PORT}")
        print("Press CTRL+C to stop")
        httpd.serve_forever()

