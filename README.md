# SkillLedger

A DBMS Lab marketplace built with Streamlit, PostgreSQL 16 and pgvector. A client posts work, a freelancer bids, and a contract divides payment into milestones. Every transfer has a balanced, append-only record.

![SkillLedger home with open projects](docs/home.png)

## Run a fresh lab

Use Python 3.10 or newer, Docker Compose and a **disposable database**. Run these commands from the repository root. The default connection is `postgresql://postgres:postgres@localhost:5432/skillledger`. Set `DATABASE_URL` to use another database. The setup role needs schema creation privileges and access to the vector and pgcrypto extensions.

**Data loss warning** — `setup_db.py` drops and recreates the public, payment_lab and race_lab schemas. `seed.py` truncates marketplace data. Neither is an upgrade migration. Never point them at data you need to keep.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d
docker compose exec db pg_isready -U postgres -d skillledger
# Wait for "accepting connections" before continuing.
docker compose exec db createdb -U postgres skillledger_test  # once per volume
python setup_db.py
python seed.py --scale 0.05
python -m streamlit run app.py
```

Open [localhost:8501](http://localhost:8501). The quick seed creates 5,000 marketplace users plus the admin and 5,000 projects. Each synthetic client and freelancer starts with ₹5,000.00. Scale 1 creates about 1.45 million rows. The seed is synthetic and does not initiate external payments.

For MiniLM semantic matching, install `sentence-transformers` before seeding and allow the initial model download. Use the same backend for seeding and running the app. Without it the 384-dimensional hash fallback measures lexical similarity only. Set `SKILLLEDGER_EMBED=hash` to force the fallback.

### Demo accounts

Choose **Client**, **Freelancer** or **Admin** on the sign-in screen. This passwordless role picker is for a local classroom demo only. Sign out in the sidebar to switch roles while keeping the selected project.

| Account | Available pages |
| --- | --- |
| Client | Home, Browse Projects, Post Project, Matches, Contracts, Payment Simulation |
| Freelancer | Home, Browse Projects, Contracts, Payment Simulation |
| Admin | Admin / Analytics, Database Design & Integrity, Payment Simulation |

The marketplace pages use real project records. Use Payment Simulation or the admin demonstrations for isolated practice.

![Ranked freelancer profiles with skills, rate, availability and score](docs/matches.png)

## Five-minute presentation

| Time | Action | Evidence |
| --- | --- | --- |
| 0:00–0:45 | Sign in as client. Post a ₹100.00 project with Frontend selected. Open Matches. | Compare the three rankings under **Under the hood**. The graph walks from required skills to descendants. |
| 0:45–1:30 | Open Contracts. Switch to freelancer and send a ₹100.00 offer. Return to client and accept. | The selected project persists. Acceptance creates one contract and rejects remaining pending offers. |
| 1:30–2:15 | Add a ₹100.00 milestone, fund it, release it and publish a review. | Read the debit and credit columns. Release moves ₹95.00 to the freelancer and ₹5.00 to the platform. |
| 2:15–3:30 | Open Payment Simulation, create accounts, deposit, lock, submit work and release. | The four balances and SQL definitions show the effects of each step. |
| 3:30–4:00 | Switch to admin. In Payment Simulation, create accounts, deposit, lock and refund. | The client gets ₹100.00 back with no fee. Reset creates new accounts and keeps earlier entries. |
| 4:00–5:00 | Open Admin / Analytics. Inspect totals, projects by status and reconciliation. Run both race buttons under **Under the hood**. | Two requests without locking can pay twice. With locking one succeeds and one is rejected. Marketplace balances stay unchanged. |

## Architecture

```mermaid
flowchart LR
  UI["Streamlit app.py"] --> V["views/ page modules"]
  V --> E["embed.py · 384 dimensions"]
  V --> D["db.py · psycopg2 transactions"]
  D --> P["public · marketplace"]
  D --> S["payment_lab · practice accounts"]
  D --> R["race_lab · concurrent workers"]
  P --> M["Recursive graph and pgvector HNSW"]
  P --> L["SQL functions, constraints and ledger"]
  S --> L
  R --> L
```

Each schema owns separate tables, wallets and function instances. Runtime connections select one schema with no fallback to public. Only race_lab allows the unsafe release branch. The second funded race milestone provides enough escrow to reproduce the bug. Both workers start at a barrier. The deliberate delay makes the race likely, but thread scheduling can vary.

Simulation uses real database functions. Its escrow and platform cards show only the current milestone's signed totals, so concurrent sessions and old runs do not pollute the display. Work submission sets `submitted_at` while the money remains funded. Release and receipt are one atomic transaction. Marketplace contracts retain the direct client release path.

### Entity relationships

```mermaid
erDiagram
    USERS ||--o| DEMO_LOGINS : authenticates
    USERS ||--o| WALLETS : owns
    USERS ||--o{ PROJECTS : posts
    USERS ||--o{ FREELANCER_SKILLS : has
    SKILLS ||--o{ FREELANCER_SKILLS : measures
    SKILLS ||--o{ SKILL_RELATIONS : parent
    SKILLS ||--o{ SKILL_RELATIONS : child
    SKILLS ||--o{ PROJECT_SKILLS : required
    PROJECTS ||--o{ PROJECT_SKILLS : needs
    PROJECTS ||--o{ PROPOSALS : receives
    USERS ||--o{ PROPOSALS : submits
    PROPOSALS ||--o| CONTRACTS : accepted
    PROJECTS ||--o| CONTRACTS : creates
    CONTRACTS ||--o{ MILESTONES : divides
    CONTRACTS ||--o{ REVIEWS : receives
    USERS ||--o{ REVIEWS : writes
    MILESTONES ||--o{ DISPUTES : concerns
    USERS ||--o{ DISPUTES : raises
    MILESTONES o|--o{ LEDGER_ENTRIES : references
    WALLETS ||--o{ LEDGER_ENTRIES : records
```

### Accounting and concurrency

- Posting and skill assignment share one transaction. Allocation writes a parent contract row version before checking the milestone sum. Competing inserts serialize and a stale repeatable-read transaction must retry.
- Each UUID groups signed ledger legs. The deferred trigger checks their sum at commit. Update and delete triggers reject changes. The interface displays outgoing magnitudes as Debit and incoming magnitudes as Credit. The external funding source has the negative counterpart of all user deposits.
- Release and refund lock the milestone first and wallets in ascending ID order. A dispute locks the same milestone. An open dispute prevents release. A refund returns the full amount and resolves an open dispute. When all milestones are terminal, any refund cancels the contract, otherwise it completes. Create all intended milestones before releasing the last one.
- Analytics uses the marketplace only. Gross release includes fees. Wallet reconciliation compares cached balances with the signed ledger sum. The UI displays a sample of up to 50 wallets. Check all wallets with the queries below.

```sql
SELECT txn_id, sum(amount) FROM ledger_entries GROUP BY txn_id HAVING sum(amount) <> 0;
SELECT * FROM v_wallet_reconciliation WHERE NOT ok;
```

Both queries should return zero rows.

## Database Design & Integrity

Sign in as **admin** and choose **Database Design & Integrity** from the workspace sidebar.

- **ER Diagram** reads the current marketplace catalog, including composite keys. Choose a module or all tables. Expand the columns table for the exact foreign key targets.
- **Integrity Checks** shows the marketplace enforcement SQL. Each attempt builds the repository schema in a fresh transaction in `skillledger_test`, forces deferred checks, captures the PostgreSQL error and rolls back.
- **Refunds** replays a selected example with real SQL functions. Lock and refund to see a second refund rejected. Reset, lock and release to see a refund after release rejected. For marketplace funds, clients give their reason to the admin outside the app. Only the admin can confirm a milestone refund or cancel an active contract in **Admin / Analytics → Refunds / Cancellations**. Cancellation returns all funded milestones in one transaction, preserves released payments and blocks further payments. Clients and freelancers settle disputes directly. A refunded allocation frees budget while the contract remains active.
- **Test Results** runs pytest and reads its JUnit report. Results and UTC finish time are kept in the current Streamlit session.

The test database must be named `skillledger_test`. The app derives its connection from `DATABASE_URL` by changing only the database name. For a different host or role set `TEST_DATABASE_URL` explicitly. Use a role that can create scratch schemas and install vector and pgcrypto there. No marketplace seed is needed in the test database.

### Existing Compose installations

Keep existing data. Install the updated requirements, create the test database once if missing and apply the cancellation migration and update the allocation function. The following commands target the default Compose marketplace. Do not run setup or seed during this update.

```bash
python -m pip install -r requirements.txt
docker compose exec db createdb -U postgres skillledger_test
docker compose exec -T db psql -v ON_ERROR_STOP=1 -1 -U postgres -d skillledger < sql/04_cancellation.sql
sed -n '/^CREATE OR REPLACE FUNCTION fn_limit_milestones()/,/^END /p' sql/01_schema.sql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d skillledger
```

## Verification and experiments

Run after setup. Tests use only `skillledger_test`, create a unique scratch schema per test and remove only that schema. Benchmarking drops and recreates matching indexes, so use a lab database without other active work.

```bash
python -m pytest -q
python demo_race.py
python benchmark.py
python evaluate.py
```

The benchmark reports median latency across up to eight open projects and prints an EXPLAIN ANALYZE plan. Evaluation samples up to 40 open projects at K=20 using synthetic domain labels. Its precision is a dataset sanity check, not evidence of real-world ranking quality. The hybrid model combines graph and cosine scores with rating, availability and budget fit. See `sql/02_matching.sql` and `sql/03_indexes.sql`.
