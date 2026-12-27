"""Library CLI over SQLite."""
import sqlite3, sys, pathlib

SCHEMA = pathlib.Path(__file__).with_name("schema.sql").read_text()

class Library:
    def __init__(self, db="library.db"):
        self.conn = sqlite3.connect(db)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
    def add_book(self, title, author):
        cur = self.conn.execute("INSERT INTO books(title, author) VALUES (?,?)", (title, author))
        self.conn.commit(); return cur.lastrowid
    def add_member(self, name):
        cur = self.conn.execute("INSERT INTO members(name) VALUES (?)", (name,))
        self.conn.commit(); return cur.lastrowid
    def is_available(self, book_id):
        row = self.conn.execute(
            "SELECT COUNT(*) c FROM loans WHERE book_id=? AND returned_at IS NULL", (book_id,)).fetchone()
        return row["c"] == 0
    def loan(self, book_id, member_id):
        if not self.is_available(book_id):
            raise ValueError("book is already on loan")
        cur = self.conn.execute("INSERT INTO loans(book_id, member_id) VALUES (?,?)", (book_id, member_id))
        self.conn.commit(); return cur.lastrowid
    def return_book(self, book_id):
        cur = self.conn.execute(
            "UPDATE loans SET returned_at=date('now') WHERE book_id=? AND returned_at IS NULL", (book_id,))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError("no open loan for this book")
    def list_books(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM books ORDER BY id")]

def main(argv):
    lib = Library()
    cmd, args = argv[1], argv[2:]
    if cmd == "add-book": print(lib.add_book(args[0], args[1]))
    elif cmd == "add-member": print(lib.add_member(args[0]))
    elif cmd == "loan": print(lib.loan(int(args[0]), int(args[1])))
    elif cmd == "return": lib.return_book(int(args[0])); print("returned")
    elif cmd == "list-books":
        for b in lib.list_books():
            print(b["id"], b["title"], "-", b["author"], "(available)" if lib.is_available(b["id"]) else "(on loan)")
    else: raise SystemExit(f"unknown command: {cmd}")

if __name__ == "__main__":
    main(sys.argv)
