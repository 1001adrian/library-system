# Library Management System
> **About this project:** This is a teaching/study project created in December 2026
> as portfolio material. It is based on topics commonly taught in Brazilian
> programming courses and on subjects I teach (web programming, REST APIs,
> relational databases and C# for beginners). It is not production software,
> has no clients, and was not developed over months.

## What it demonstrates
- Relational schema design (`schema.sql`): books, members, loans with foreign keys
- Python CLI over SQLite (`sqlite3`, standard library)
- Loan/return rules enforced in code and checked with tests
## How to run
```bash
python3 library.py add-book "Dom Casmurro" "Machado de Assis"
python3 library.py add-member "Ana"
python3 library.py loan 1 1
python3 library.py return 1
python3 library.py list-books
python3 -m unittest -v
```
## Architecture decisions
- SQLite keeps the lesson install-free; the SQL is standard enough to port.
- Availability is derived from open loans instead of a duplicated flag.
