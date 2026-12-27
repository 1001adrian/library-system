CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    author TEXT NOT NULL CHECK (length(trim(author)) > 0)
);
CREATE TABLE IF NOT EXISTS members (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0)
);
CREATE TABLE IF NOT EXISTS loans (
    id INTEGER PRIMARY KEY,
    book_id INTEGER NOT NULL REFERENCES books(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    loaned_at TEXT NOT NULL DEFAULT (date('now')),
    due_at TEXT NOT NULL,
    returned_at TEXT,
    fine_cents INTEGER NOT NULL DEFAULT 0 CHECK (fine_cents >= 0),
    CHECK (due_at > loaned_at),
    CHECK (returned_at IS NULL OR returned_at >= loaned_at)
);
CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_author ON books(author);
CREATE INDEX IF NOT EXISTS idx_loans_member ON loans(member_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_loans_one_open_per_book
    ON loans(book_id) WHERE returned_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_loans_open_due
    ON loans(due_at) WHERE returned_at IS NULL;
