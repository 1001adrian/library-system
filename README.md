<div align="center">

# 📚 Library System

### Catalog, loans, due dates and late fines — a lending domain modeled properly.

[![CI](https://github.com/1001adrian/library-system/actions/workflows/ci.yml/badge.svg)](https://github.com/1001adrian/library-system/actions/workflows/ci.yml) ![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![60 tests](https://img.shields.io/badge/tests-60%20passing-brightgreen) ![Zero dependencies](https://img.shields.io/badge/dependencies-none%20(stdlib%20only)-blue) ![DDD + Object Calisthenics](https://img.shields.io/badge/design-DDD%20%2B%20Object%20Calisthenics-purple)

</div>

A library is a deceptively rich domain: books go out, come back late, accrue
fines, and every rule has an edge case. This system models all of it —
**catalog, members, loans with configurable periods, overdue reports with
accrued fines, accent-insensitive search and versioned schema migration** —
in pure Python standard library over SQLite, with a validated CLI that never
answers with a traceback. **60 tests** and CI on every push keep the rules
honest.

**✨ Highlights**

- 📅 **Deterministic time** — an injectable clock (`--today` / `ManualClock`)
  makes due dates, overdue reports and fines exact in tests and demos
- 💸 **Fines computed, stored, reported** — R$ 1.50 per overdue day, returning
  on the due date is on time
- 🔎 **Search that speaks Portuguese** — `MEMÓRIAS` finds `Memórias Póstumas`;
  `%` and `_` are literal characters, not SQL wildcards
- 🗄️ **Schema that evolves** — versioned database with automatic migration
  from the original v1 layout
- 🧱 **DDD + Object Calisthenics** — aggregates protect the lending invariants;
  repositories keep SQL out of the domain

## 🏗️ Architecture

```mermaid
flowchart TD
    CLI["Interface — validated CLI<br/>exit 2 usage · exit 1 domain error"] --> Services["Application services<br/>CatalogService · LendingService · ReportService"]
    Services --> Domain["Domain — Book · Member · Loan aggregate<br/>Money · LoanPeriod · value objects"]
    Services --> Repos["Repositories<br/>SqliteBookRepository · SqliteMemberRepository · SqliteLoanRepository"]
    Repos --> DB[("SQLite — versioned schema<br/>automatic migration")]
```

## ⚡ Try it in 30 seconds

```bash
python3 library.py --database demo.db --today 2026-12-27 add-book "Dom Casmurro" "Machado de Assis"
python3 library.py --database demo.db add-member "Ana"
python3 library.py --database demo.db --today 2026-12-27 loan 1 1 --days 7
python3 library.py --database demo.db --today 2027-01-05 report overdue
python3 -m unittest discover -v
```

> **📌 About this project — proudly, and honestly.** Built in **December
> 2026** as a teaching/study project and portfolio piece, drawing on subjects
> I teach (web programming, REST APIs, relational databases, C# for
> beginners). It is not production software, has no clients, and was not
> developed over months — the initial version, the Object Calisthenics
> refactor and the DDD expansion all happened in that same month, as study
> work. The point is the engineering on display: read the code and judge the
> design, the tests and the trade-offs for yourself.

---

## Features

- Register books and members; loan and return books.
- Loan period of 14 days by default, configurable per loan (`--days`, 1–90) or
  by explicit due date (`--due YYYY-MM-DD`).
- Late fine of R$ 1.50 per overdue day, computed on return and stored with the
  loan. Returning on the due date is on time.
- Search by title or author: substring match, case-insensitive including
  accented text (`MEMÓRIAS` finds `Memórias Póstumas`); `%` and `_` are literal
  characters, not wildcards.
- Reports: most borrowed books, currently overdue loans with accrued fine, and
  availability counts.
- Consistent CLI errors: usage/validation problems exit with code 2 and print
  usage; domain problems (book not found, already on loan, no open loan) exit
  with code 1. Errors go to stderr as `error: ...`, never as a traceback.
- Injectable clock (`--today` on the CLI, `ManualClock` in code) so due dates,
  overdue reports and fines are deterministic in tests and demos.
- Versioned schema with automatic migration from the original v1 layout.

## Quick start

Global options (`--database`, `--today`) come before the command. Without
`--database` it uses `library.db` in the current directory; without `--today`
it uses the real current date.

```bash
python3 library.py --database demo.db --today 2026-12-27 add-book "Dom Casmurro" "Machado de Assis"
# 1
python3 library.py --database demo.db add-member "Ana"
# 1
python3 library.py --database demo.db --today 2026-12-27 loan 1 1 --days 7
# loan 1 due 2027-01-03
python3 library.py --database demo.db search machado
# 1 Dom Casmurro - Machado de Assis (on loan)
python3 library.py --database demo.db --today 2027-01-05 report overdue
# 1 Dom Casmurro - Machado de Assis borrowed by Ana due 2027-01-03 2 days overdue fine R$ 3.00
python3 library.py --database demo.db --today 2027-01-05 return 1
# returned 2 days late with fine R$ 3.00
python3 library.py --database demo.db report availability
# books: 1
# available: 1
# on loan: 0
```

## Commands

| Command | Meaning |
|---|---|
| `add-book TITLE AUTHOR` | Register a book, print its identifier |
| `add-member NAME` | Register a member, print its identifier |
| `loan BOOK_ID MEMBER_ID [--days DAYS \| --due YYYY-MM-DD]` | Start a loan, print loan identifier and due date |
| `return BOOK_ID` | Return the open loan of a book, print on-time/late result and fine |
| `list-books` | List every book with `(available)` or `(on loan)` |
| `search TERM` | Books whose title or author contains `TERM` |
| `report most-borrowed [LIMIT]` | Books ranked by total loans (default limit 10, max 100) |
| `report overdue` | Open loans past their due date, oldest due date first, with accrued fine |
| `report availability` | Counts of books, available and on loan |
| `help` / `--help` | Print usage |

Validation rules: titles, authors, member names and search terms must be
non-blank text up to 200 characters without control characters (so a stored
title can never inject terminal escape sequences or fake output lines);
identifiers must be positive whole numbers within SQLite's integer range, and
oversized or malformed numbers are usage errors, never tracebacks; dates must
be real calendar dates in `YYYY-MM-DD` form; the due date
must be after the loan date; a return date before the loan date is rejected
and the loan stays open. Loaning an unavailable book, loaning to/from unknown
identifiers, and returning a book with no open loan are domain errors.

## Domain-Driven Design

### Bounded context

The single bounded context is **Library Lending**: the catalog of lendable
books, the members who borrow them, and the loans between them, including due
dates, overdue detection and the fine charged at return. Outside the context,
deliberately: acquisitions/purchasing, reservations, renewals, fine payment or
accounting (the fine is recorded, never collected), authentication, and
multi-branch inventory. Each book row is one lendable copy; two copies of the
same title are two rows.

### Ubiquitous language

The same words are used in conversation, code, CLI and schema:

| Term | Meaning | In code |
|---|---|---|
| Book | A lendable copy in the catalog | `Book`, `RegisteredBook` once identified |
| Member | A person who may borrow | `Member`, `RegisteredMember` once identified |
| Loan | A book lent to a member between loan date and return | `Loan` (aggregate root) |
| Loan period | How many days a loan may last | `LoanPeriod` (default 14, max 90) |
| Due date | Last on-time day of a loan | `LoanSchedule` |
| Overdue | Open loan whose due date has passed | `OverdueDays`, `report overdue` |
| Fine | Charge for returning late, R$ 1.50/day | `Money`, `LoanPolicy.fine_for` |
| Availability | A book with no open loan is available | `Availability`, derived, never stored |
| Catalog | Registering, listing and searching books/members | `CatalogService` |
| Report | Read-only summaries for the librarian | `ReportService` |

### Entities and value objects

Entities have identity and compare by it; value objects are immutable,
validate themselves on construction, and compare by value (and by type, so a
`Title("Ana")` never equals an `Author("Ana")`):

- **Entities:** `RegisteredBook` and `RegisteredMember` (a `Book`/`Member`
  plus the identifier the repository assigned), and `Loan`.
- **Value objects:** `Title`, `Author`, `MemberName`, `SearchTerm`,
  `BookIdentifier`, `MemberIdentifier`, `LoanIdentifier`, `LoanDate`,
  `LoanPeriod`, `LoanSchedule`, `LoanParties`, `Availability`, `OverdueDays`,
  `Money`, `Count`, `ReportLimit`, and the receipts `LoanReceipt` /
  `ReturnReceipt`.
- Objects are told what to do instead of being asked for data
  (tell-don't-ask): `book.register_in(repository)`,
  `loan.return_on(date, repository, policy)`, `receipt.display()`,
  `term.add_to_parameters(parameters)`. There are no getters, setters or
  public properties; primitives exist only at the boundaries (`sys.argv`,
  SQLite rows, `print`) and are wrapped as soon as they enter the domain.

### Aggregates and invariants

`Loan` is the aggregate root. It holds its identity, its parties and its
schedule, and it protects its invariants itself:

- A loan can only start for an available book (`Loan.start` refuses an
  unavailable one). The application service checks existence and counts open
  loans, but the decision lives in the aggregate, and a partial unique index
  (`one open loan per book`) is the database backstop against races.
- The due date is always after the loan date (`LoanSchedule`).
- A loan can only be returned once it is registered, never before its loan
  date, and closing affects exactly that open loan (`Loan.return_on`).
- Other aggregates are referenced **by identity only**: a loan holds
  `BookIdentifier` and `MemberIdentifier`, never a `Book` or `Member` object,
  so aggregates stay small and consistency boundaries stay clear.
  `RegisteredBook` does not contain its loans; availability is derived from
  open loans instead of being a duplicated flag that could drift.

### Services and repositories

- **Domain service:** `LoanPolicy` owns the lending rules that belong to no
  single entity — the default period, choosing a schedule from `--days` or
  `--due`, and pricing a fine from overdue days.
- **Application services:** `CatalogService`, `LendingService` and
  `ReportService` coordinate one use case each: check existence
  (`ExistenceChecker`), ask the clock for today, delegate decisions to the
  aggregate/policy, and persist through repositories. They contain no SQL.
- **Repositories:** the domain and application layers depend on repository
  behavior (`insert`, `count`, `search`, `fetch_open`, ...), never on SQLite.
  `SqliteBookRepository`, `SqliteMemberRepository` and `SqliteLoanRepository`
  are the infrastructure adapters; they also reconstitute aggregates from rows
  (for example `fetch_open` returns a `Loan`, not a row). `Library` is the
  composition root that wires database, clock, policy and services together.
- **Clock port:** `SystemClock` for real use, `ManualClock` for tests and the
  `--today` option. Nothing in the domain reads the wall clock directly.
- **Presentation:** CLI parsing/validation and the listing/report objects
  (`BookListing`, `OverdueListing`, `AvailabilityReport`, first-class
  collections `Books`, `MostBorrowedBooks`, `OverdueLoans`) that render lines.

## Object Calisthenics

The code also follows Jeff Bay's nine Object Calisthenics rules, merged with
the DDD design above; the code contains no comments:

1. **One level of indentation per method** — guard clauses and early returns
   instead of nested blocks; no loop or branch nests inside another.
2. **No `else`** — dispatch and value objects use early returns.
3. **Wrap primitives and strings** — the value objects listed above; blank
   text, non-positive identifiers and invalid dates are rejected at
   construction.
4. **First-class collections** — `Books`, `MostBorrowedBooks`, `OverdueLoans`,
   `Parameters` and `LineParts` wrap their lists and own the behavior.
5. **One dot per line** — collaborators are extracted to locals before use,
   so no line chains through another object's internals.
6. **Don't abbreviate** — `database`, `command`, `arguments`, `identifier`
   instead of `db`, `cmd`, `args`, `id`.
7. **Small entities** — every production class is at most 50 lines of code.
8. **At most two instance variables per class** — with the documented DDD
   exceptions below.
9. **No getters, setters or public properties** — tell, don't ask.

Where DDD clarity and the rules conflicted, DDD won and the exception is
deliberate and documented here:

- **`Loan` (aggregate root) holds three instance variables** — identity,
  parties and schedule — because splitting the aggregate's identity away from
  its state would weaken the invariant protection that is the point of an
  aggregate. It is also the largest class, at the 50-line ceiling.
- **`LendingService` and `ReportService` hold four injected collaborators**
  (repositories, existence checker, clock, policy) and `LibraryServices`
  holds the three application services. Constructor injection keeps the
  dependencies explicit; hiding them inside a bundle object would satisfy the
  letter of rule 8 while making the wiring harder to follow.
- The text and identifier wrappers share small `TextValue`/`Identifier` base
  classes instead of duplicating validation in every wrapper; each wrapper is
  still its own distinct type with its own label in error messages.
- SQL statements are module-level constants so repository classes stay small,
  and the listing collections share a `ListingCollection` base for the
  display/empty-message behavior.
- Test classes are exempt from the size/variable rules; production classes
  are not.

## Data and schema migration

`schema.sql` is the current schema (version 2): `books`, `members` and
`loans` with foreign keys enforced (`PRAGMA foreign_keys = ON`), `CHECK`
constraints (non-blank text, `due_at > loaned_at`, non-negative fine), indexes
for title/author/member lookups, the partial unique index for one open loan
per book, and a partial index on open loans' due dates. The schema version is
stored in `PRAGMA user_version`.

Opening a database migrates it automatically and idempotently:

- **Fresh database:** create the v2 schema, set `user_version = 2`.
- **Legacy v1 database** (the original layout, no version): add `due_at` and
  `fine_cents` columns, apply the current schema (tables/indexes), backfill
  each loan's due date as loan date + 14 days, then set `user_version = 2`.
- **Blocked migration:** legacy data that violates the new rules — duplicate
  open loans for one book, or an unparseable loan date — fails with a clear
  error and leaves the version untouched, so fixing the data and reopening
  retries the migration cleanly.
- **Newer database:** a `user_version` above 2 is rejected instead of being
  silently misread.

Search uses a `casefold` SQL function registered on the connection, so
substring matching is Unicode-aware; availability and reports are single
aggregate queries, not one query per book.

## Tests

```bash
python3 -m unittest -v
```

60 tests, standard library only, covering: value-object validation and
equality, entity identity, aggregate invariants, lending rules (default/custom
period, explicit due date, unavailable book, unknown book/member, on-time and
late returns with exact fines, return before loan date), search (title,
author, accents, literal wildcards, no results), reports (ranking, limit,
overdue-only, availability counts), persistence across reopen, v1→v2
migration including blocked-and-retried cases, and the CLI end to end against
a temporary database (exit codes, stderr messages, no tracebacks).

## Limitations

Honest scope for a study project: a single-module CLI for one user at a time
(SQLite, no authentication, no server); each book row is one copy, with no
ISBN/copy management; fines are recorded but there is no payment, waiver or
member-balance flow; no reservations, renewals or per-member loan limits;
dates have day granularity (no times or time zones); search is substring-only
(no ranking or fuzzy matching); and reports are plain text. The domain model
is intentionally small — one bounded context, one aggregate root — because
the goal is demonstrating the design rules clearly, not simulating a real
library system.

## Evolution (December 2026)

1. Initial version: books, members, loans and returns over SQLite.
2. Object Calisthenics refactor: value objects, first-class collections,
   tell-don't-ask, same CLI behavior.
3. Robustness + DDD expansion: due dates and fines, search, reports, CLI
   validation with consistent exit codes, injectable clock, schema versioning
   and migration, explicit entities/aggregates/services/repositories, and the
   expanded test suite. All within December 2026, as study/portfolio work.
