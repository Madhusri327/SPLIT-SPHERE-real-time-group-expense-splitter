import json
import os
import re
import sqlite3
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "instance"
DB_PATH = DATA_DIR / "splitsphere.sqlite3"
PORT = int(os.environ.get("PORT", "8000"))


@contextmanager
def connect_db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_db():
    DATA_DIR.mkdir(exist_ok=True)
    with connect_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(group_id, name)
            );
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                description TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
                paid_by INTEGER NOT NULL REFERENCES members(id),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS expense_shares (
                expense_id INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
                member_id INTEGER NOT NULL REFERENCES members(id),
                amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0),
                PRIMARY KEY(expense_id, member_id)
            );
            """
        )


def group_state(db, group_id):
    group = db.execute("SELECT id, name FROM groups WHERE id = ?", (group_id,)).fetchone()
    if group is None:
        return None

    members = db.execute(
        "SELECT id, name FROM members WHERE group_id = ? ORDER BY id", (group_id,)
    ).fetchall()
    expenses = db.execute(
        """
        SELECT e.id, e.description, e.amount_cents, e.created_at, m.id AS payer_id,
               m.name AS payer_name
        FROM expenses e
        JOIN members m ON m.id = e.paid_by
        WHERE e.group_id = ?
        ORDER BY e.id DESC
        """,
        (group_id,),
    ).fetchall()

    balances = {member["id"]: 0 for member in members}
    expense_data = []
    for expense in expenses:
        balances[expense["payer_id"]] += expense["amount_cents"]
        shares = db.execute(
            """
            SELECT s.member_id, s.amount_cents, m.name
            FROM expense_shares s JOIN members m ON m.id = s.member_id
            WHERE s.expense_id = ? ORDER BY s.member_id
            """,
            (expense["id"],),
        ).fetchall()
        for share in shares:
            balances[share["member_id"]] -= share["amount_cents"]
        expense_data.append(
            {
                "id": expense["id"],
                "description": expense["description"],
                "amount": expense["amount_cents"] / 100,
                "paid_by": expense["payer_name"],
                "created_at": expense["created_at"],
                "shares": [
                    {
                        "member": share["name"],
                        "amount": share["amount_cents"] / 100,
                    }
                    for share in shares
                ],
            }
        )

    debtors = [
        {"member": member["name"], "cents": -balances[member["id"]]}
        for member in members
        if balances[member["id"]] < 0
    ]
    creditors = [
        {"member": member["name"], "cents": balances[member["id"]]}
        for member in members
        if balances[member["id"]] > 0
    ]
    settlements = []
    debtor_index = creditor_index = 0
    while debtor_index < len(debtors) and creditor_index < len(creditors):
        debtor = debtors[debtor_index]
        creditor = creditors[creditor_index]
        amount = min(debtor["cents"], creditor["cents"])
        settlements.append(
            {
                "from": debtor["member"],
                "to": creditor["member"],
                "amount": amount / 100,
            }
        )
        debtor["cents"] -= amount
        creditor["cents"] -= amount
        if debtor["cents"] == 0:
            debtor_index += 1
        if creditor["cents"] == 0:
            creditor_index += 1

    return {
        "id": group["id"],
        "name": group["name"],
        "members": [{"id": member["id"], "name": member["name"]} for member in members],
        "balances": [
            {"member": member["name"], "amount": balances[member["id"]] / 100}
            for member in members
        ],
        "expenses": expense_data,
        "settlements": settlements,
        "total_spent": sum(expense["amount_cents"] for expense in expenses) / 100,
    }


class AppHandler(BaseHTTPRequestHandler):
    server_version = "SplitSphere/1.0"

    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 16_384:
            raise ValueError("Request is too large.")
        if length == 0:
            return {}
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        return payload

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/groups":
            with connect_db() as db:
                groups = db.execute("SELECT id, name FROM groups ORDER BY id").fetchall()
                self.send_json(
                    200,
                    {"groups": [group_state(db, group["id"]) for group in groups]},
                )
            return

        match = re.fullmatch(r"/api/groups/(\d+)", path)
        if match:
            with connect_db() as db:
                state = group_state(db, int(match.group(1)))
            if state is None:
                self.send_json(404, {"error": "Group not found."})
            else:
                self.send_json(200, state)
            return

        if path == "/" or path == "/index.html":
            file_path = STATIC_DIR / "index.html"
        elif path in ("/style.css", "/app.js"):
            file_path = STATIC_DIR / path.lstrip("/")
        else:
            self.send_json(404, {"error": "Not found."})
            return
        try:
            body = file_path.read_bytes()
        except OSError:
            self.send_json(500, {"error": "The app's static files could not be loaded."})
            return
        content_type = "text/html; charset=utf-8" if file_path.suffix == ".html" else (
            "text/css; charset=utf-8" if file_path.suffix == ".css" else "text/javascript; charset=utf-8"
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = self.read_json()
            if path == "/api/groups":
                name = str(payload.get("name", "")).strip()
                if not name or len(name) > 60:
                    self.send_json(400, {"error": "Group name must be between 1 and 60 characters."})
                    return
                with connect_db() as db:
                    cursor = db.execute("INSERT INTO groups (name) VALUES (?)", (name,))
                    state = group_state(db, cursor.lastrowid)
                self.send_json(201, state)
                return

            match = re.fullmatch(r"/api/groups/(\d+)/members", path)
            if match:
                group_id = int(match.group(1))
                name = str(payload.get("name", "")).strip()
                if not name or len(name) > 40:
                    self.send_json(400, {"error": "Member name must be between 1 and 40 characters."})
                    return
                with connect_db() as db:
                    if db.execute("SELECT 1 FROM groups WHERE id = ?", (group_id,)).fetchone() is None:
                        self.send_json(404, {"error": "Group not found."})
                        return
                    try:
                        db.execute(
                            "INSERT INTO members (group_id, name) VALUES (?, ?)",
                            (group_id, name),
                        )
                    except sqlite3.IntegrityError:
                        self.send_json(409, {"error": "That person is already in this group."})
                        return
                    state = group_state(db, group_id)
                self.send_json(201, state)
                return

            match = re.fullmatch(r"/api/groups/(\d+)/expenses", path)
            if match:
                group_id = int(match.group(1))
                description = str(payload.get("description", "")).strip()
                if not description or len(description) > 100:
                    self.send_json(400, {"error": "Description must be between 1 and 100 characters."})
                    return
                try:
                    amount = Decimal(str(payload.get("amount", "")))
                    if not amount.is_finite():
                        raise InvalidOperation
                    amount_cents = int((amount * 100).quantize(Decimal("1")))
                except (InvalidOperation, ValueError):
                    self.send_json(400, {"error": "Enter a valid amount."})
                    return
                if amount_cents <= 0 or amount_cents > 100_000_000:
                    self.send_json(400, {"error": "Amount must be greater than zero and at most 1,000,000."})
                    return

                with connect_db() as db:
                    members = db.execute(
                        "SELECT id FROM members WHERE group_id = ? ORDER BY id", (group_id,)
                    ).fetchall()
                    if not members:
                        self.send_json(400, {"error": "Add at least one group member before recording an expense."})
                        return
                    payer_id = payload.get("paid_by")
                    try:
                        payer_id = int(payer_id)
                    except (TypeError, ValueError):
                        payer_id = -1
                    member_ids = [member["id"] for member in members]
                    if payer_id not in member_ids:
                        self.send_json(400, {"error": "Choose a payer from this group."})
                        return

                    cursor = db.execute(
                        """
                        INSERT INTO expenses (group_id, description, amount_cents, paid_by)
                        VALUES (?, ?, ?, ?)
                        """,
                        (group_id, description, amount_cents, payer_id),
                    )
                    base_share, remainder = divmod(amount_cents, len(member_ids))
                    db.executemany(
                        "INSERT INTO expense_shares (expense_id, member_id, amount_cents) VALUES (?, ?, ?)",
                        [
                            (cursor.lastrowid, member_id, base_share + (1 if index < remainder else 0))
                            for index, member_id in enumerate(member_ids)
                        ],
                    )
                    state = group_state(db, group_id)
                self.send_json(201, state)
                return

            self.send_json(404, {"error": "Not found."})
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
            self.send_json(400, {"error": str(error) or "Invalid request."})
        except sqlite3.Error:
            self.send_json(500, {"error": "The database could not complete this request."})

    def log_message(self, format_string, *args):
        print("%s - %s" % (self.address_string(), format_string % args))


if __name__ == "__main__":
    initialize_db()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), AppHandler)
    print("SplitSphere is running at http://127.0.0.1:%s" % PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down SplitSphere.")
    finally:
        server.server_close()
