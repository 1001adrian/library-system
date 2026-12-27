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
- Object Calisthenics (Jeff Bay's nine rules) applied to a small domain model

## Object Calisthenics refactor (December 2026)
The original procedural-style module was refactored in December 2026 to follow
Jeff Bay's nine Object Calisthenics rules, keeping the CLI commands and output
unchanged:

1. **One level of indentation per method** — guard clauses and early returns
   instead of nested blocks.
2. **No `else`** — the command dispatch and `Availability` use early returns.
3. **Wrap primitives and strings** — `Title`, `Author`, `MemberName`,
   `BookIdentifier`, `MemberIdentifier`, `LoanIdentifier` and `Availability`
   are value objects; blank text and non-positive identifiers are rejected.
4. **First-class collections** — `Books`, `Parameters` and `LineParts` wrap
   their lists and own the behavior over them.
5. **One dot per line** — collaborators are extracted to locals before use,
   so no line chains through another object's internals.
6. **Don't abbreviate** — `database`, `command`, `arguments`, `identifier`
   instead of `db`, `cmd`, `args`, `id`.
7. **Small entities** — every class is under 50 lines.
8. **At most two instance variables per class** — for example `Book` holds
   only a title and an author, and `BookListing` composes a `RegisteredBook`
   with an `Availability` instead of holding four fields.
9. **No getters, setters or public properties** — objects are told what to do
   (`register_in`, `add_to_parameters`, `add_to_line`, `display`) instead of
   being asked for their data.

Deliberate exceptions, where common sense beats purism:

- Primitives still exist at the system boundaries: `sys.argv`, SQLite rows,
  the database path string and `print`. They are wrapped as soon as they
  enter the domain and unwrapped only when leaving it (`Parameters.as_tuple`
  for the SQLite driver, `__str__`/`__bool__` protocols for printing and
  truthiness).
- The text and identifier wrappers share small `TextValue`/`Identifier` base
  classes instead of duplicating the same validation in six classes; each
  wrapper is still its own distinct type.
- SQL statements are module-level constants so the `Database` class stays
  under 50 lines.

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
- Availability is derived from open loans instead of a duplicated flag; the
  book listing counts open loans with a `LEFT JOIN` instead of one query
  per book.
