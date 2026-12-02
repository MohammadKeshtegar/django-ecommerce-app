# Mini Shop API: Master Plan

Django + DRF, Docker-first, TDD. Milestones M0 to M10.
Plan checked against current docs on 30 Nov 2026 and against the two roadmap PDFs.

---

## 1. Versions and Zarinpal check

- **Python:** 3.15.0 came out in Oct 2026. It is very new, so some packages may lag. Use **Python 3.14** (latest patch 3.14.8).
- **Django:** Newest is 6.1.3. DRF 3.17.1 lists Django 4.2 to 6.0 on PyPI, not 6.1. Suggested: **Django 5.2 LTS** with **DRF 3.17.1**. Security fixes for 5.2 last until April 2028.
- **Celery:** Docs say stable is 5.6. PyPI also shows a 5.7 line (needs Python 3.11+). Confirm with pip in M0.
- **PostgreSQL:** 18 (current minor 18.7) is supported until Nov 2030. 17 is also fine. Before writing the db volume, check the Docker image notes for the data folder path (it may differ in 18).
- **Redis:** Official image has an 8.x line (I saw 8.6.4). Pin a minor tag. Never use `latest`.
- **RabbitMQ:** Official image, 4.x, `management` variant. Pin a stable tag (not `rc`) from Docker Hub in M0.
- **Zarinpal:** The official page shows the v4 API. Request and verify URLs are `payment.zarinpal.com/pg/v4/payment/request.json` and `.../verify.json`. I could not open the page directly, only search excerpts.
- **Sandbox warning:** Sources disagree. One plugin says Zarinpal stopped its official sandbox. One README says it is "currently unavailable". Zarinpal SDK docs still show a sandbox option. Your hand test in M5 step 0 matters a lot.
- **Money:** Zarinpal takes an optional currency (IRR or IRT) and has a minimum amount (one SDK page says 10000 IRR). We store money as integers and pick one unit.
- **Verify codes:** A library comment says code 100 is a new success and 101 is already verified. We check the official error list at M5.

---

## 2. Global rules

- One step = one feature branch, small commits in one convention (for example Conventional Commits), one pull request.
- **Standard check (SC):** In Compose: lint, all tests, and the schema check. A step is never "done" until SC is green.
- Tests use PostgreSQL in a container, not SQLite. Row locking and constraints must behave like production.
- Money is stored as integers. No floats.
- Wrong role gives 403. An object you do not own gives 404.
- For every step we ask: "what happens if this runs twice?"
- **Milestone exit check:** `docker compose up` runs the whole stack for that milestone with no manual fixes. The docs match the API. We do a short review before the next milestone.
- **API conventions note** (written in M1 step 1): URL names, status codes (201, 204, 409), PUT vs PATCH.

---

## 3. Milestones

### M0: Foundation (medium)

**Before:** Docker works. Empty GitHub repo exists.
**Goal:** Everything runs in Compose. CI is green.

1. **Repo and Git flow**
   - Checks: `.env` is ignored by git. The first PR is merged. You make and fix one deliberate merge conflict.
   - Build: `.gitignore`, README, commit convention, PR template with a self-review checklist.
   - Done: PR merged with the convention.
2. **Compose: web and db**
   - Tests: web starts only after the db healthcheck passes. Data survives `down` and `up`.
   - Build: multi-stage Dockerfile on a slim base (pinned Python, non-root user), db service, db volume, named network, `.env` read with django-environ, `.env.example`. No extra ports open.
   - Done: `docker compose up` works. No secret is in the image or git.
3. **Django project, split settings, migrate service**
   - Tests: settings load from env. Missing `SECRET_KEY` fails fast. A minimal custom user (email as login) can be created. Creating one without an email fails.
   - Build: base, dev, test, prod settings. A users app with a minimal custom user model. A one-time `migrate` service.
   - Note: set the custom user setting before the first migrate. Full user fields come in M1.
   - Done: SC passes.
4. **pytest in the container and `/health/` (core app)**
   - Tests: `GET /health/` gives 200. Zero database queries. POST gives 405. No auth needed.
   - Build: pytest-django config, core app, a plain Django class-based view, the `/api/v1/` URL structure.
   - Done: tests run in Compose. A coverage report prints.
5. **Quality tools**
   - Tests: a badly formatted file blocks the commit.
   - Build: Black, isort, Ruff, pre-commit. Optional: one static type checker (check current docs first).
   - Done: hooks run on commit and in a Compose command.
6. **CI file**
   - Tests: a failing test turns the PR red.
   - Build: GitHub Actions workflow that builds the stack and runs lint and tests. The schema step is added in M1. Make lint and tests required checks for main (if your GitHub plan allows).
   - Done: green PR check.

**Topics:** Git workflow, split settings, .env, pytest-django, Ruff/Black/isort/pre-commit, Compose healthchecks and volumes, migrate as a release step, health, CI.
**Mistakes:** Custom user model added after the first migration. `.env` committed. Web starts before the db is ready. Images run as root.

---

### M1: Users, roles, JWT, password reset (large)

**Before:** M0 done.
**Goal:** A user can sign up, log in, log out, and reset a password. Roles are fixed.

1. **Error handler (core) and conventions note**
   - Tests: 400, 401, 403, 404 and 429 all use one error shape. An unknown server error does not leak details and is logged with its request ID.
   - Build: DRF exception handler. Shape = code, message, details. Short API conventions note. Decide: success envelope or only the error shape (suggested: only the error shape).
   - Done: SC passes.
2. **Request ID and structured logging (web)**
   - Tests: every response has a request ID header. An incoming ID is reused. Log lines contain the same ID.
   - Build: middleware, logging filter, JSON log format.
   - Done: SC passes.
3. **drf-spectacular setup**
   - Tests: schema endpoint returns 200. Schema is valid.
   - Build: schema, Swagger UI and Redoc. Schema validation step in CI. `/health/` appears in the docs.
   - Done: CI fails on an invalid schema.
4. **Full User model and factories**
   - Tests: email is unique, ignoring case. Role is customer, seller or admin. Role cannot change after creation. `create_superuser` makes an admin.
   - Build: fields (name, phone, address, city, postal code), manager, factory_boy factory.
   - Done: SC passes.
5. **Register**
   - Tests: customer and seller signup work. Role "admin" is rejected. Duplicate email is rejected (one email cannot be both roles). Weak password is rejected. The response never has the password.
   - Build: serializer with validation (password is write-only), CreateAPIView. Docs show it as public (`auth=[]`).
   - Done: SC passes.
6. **Login, refresh, logout (JWT with blacklist)**
   - Tests: wrong password gives a generic message. Refresh gives a new token. Logout blacklists the refresh token. A blacklisted refresh token fails. An expired access token gives 401 in the shared error shape.
   - Build: simplejwt settings (short access life, rotation, blacklist on). APIView for logout.
   - Extra check: try it in Swagger UI with the Authorize button.
   - Done: SC passes.
7. **Me and change password**
   - Tests: GET and PATCH work. Role cannot be changed. Anonymous gets 401. Change password needs the old password. Wrong old password is rejected.
   - Build: RetrieveUpdateAPIView for me, UpdateAPIView for change password.
   - Decide at this step: is email read-only? Do old refresh tokens stop working after a password change (suggested: yes)?
   - Done: SC passes.
8. **Password reset (request and confirm)**
   - Tests: unknown email gives the same response as a known one. Token works once. Token expires. A bad token is rejected. The email is sent (console or in-memory backend for now).
   - Build: two APIViews and a token generator.
   - Done: SC passes.
9. **Optional exercise: Token auth (throwaway branch, never merged)**
   - Tests: valid, invalid and missing tokens.
   - Build: DRF TokenAuthentication on a small test endpoint.
   - Done: you write a short note comparing Token and JWT.

**Topics:** custom user, serializers and validation, APIView/Generics, JWT with blacklist, error handler, drf-spectacular, structured logging, factory_boy.
**Mistakes:** Login errors say which part was wrong. A reset reveals whether an email exists. Role is writable in a serializer. Password hashes in logs.

---

### M2: Shops, categories, products (large)

**Before:** M1 done.
**Goal:** Sellers manage their own shop and products. Admins approve shops.

1. **Categories**
   - Tests: public can list. Customer or seller creating one gets 403. Anonymous gets 401. Admin can create. Duplicate slug is rejected. PUT and PATCH are tested separately.
   - Build: model, serializer, ModelViewSet with a Router, admin-only write permission (decide: `IsAdminUser` or our own admin-role permission). Register in Django admin.
   - Done: SC passes.
2. **Shop and approval**
   - Tests: a seller creates one shop with status pending. A second shop is rejected. A customer gets 403. A seller sees only their own shop. Only an admin approves or rejects (an `@action`). Approve works only from pending.
   - Build: model, serializer, RetrieveUpdateDestroyAPIView for the seller's own shop, admin permission, Django admin.
   - Done: SC passes.
3. **Product model and seller CRUD**
   - Tests: a seller creates a product only in their own shop. Another seller's product gives 404 on update or delete. Price must be positive. Stock cannot be negative. Image type and size are checked. Sales, view and rating fields are read-only in the API. The seller list uses a fixed number of queries.
   - Build: model with all spec fields, DB check constraints (price above 0, stock at least 0), Pillow, media volume, ModelViewSet with Router, an ownership-filter mixin (reused later for orders), object-level permission, Django admin.
   - Done: SC passes.
4. **Public product detail**
   - Tests: shown only if the shop is approved and the product is active. Otherwise 404.
   - Build: RetrieveAPIView and a queryset rule.
   - Done: SC passes.

**Topics:** ViewSets, Routers, Mixins, `@action`, object-level and role permissions, 404 vs 403, ImageField, query counts, DB constraints.
**Mistakes:** `get_queryset` not filtered by owner. Seller checks only in the view, not the queryset. Uploaded files baked into the image.

---

### M3: Product list (medium)

**Before:** M2 done.
**Goal:** A fast, documented public list.

1. **Pagination (core)**
   - Tests: default page size. Maximum size cap. A bad page gives a clean error. Stable order.
   - Build: one pagination class used everywhere.
   - Done: SC passes.
2. **Filters and search**
   - Tests: name contains (case-insensitive). Category filter. No match gives an empty list. Products from unapproved shops never appear.
   - Build: ListAPIView with django-filter.
   - Done: SC passes.
3. **Ordering**
   - Tests: sort by rating, views, sales, price, newest. Unknown sort gives 400. Ties break by id.
   - Build: ordering filter with an allowed list. Check the queries with `EXPLAIN` in psql and add indexes where needed.
   - Done: SC passes.
4. **Landing data**
   - Tests: top products and categories. Hidden products are excluded. The size is limited.
   - Build: a plain ViewSet. Uses aggregate and annotate queries.
   - Done: SC passes.
5. **Docs polish and common-errors hook**
   - Tests: the schema has examples, tags, and the shared error responses on all operations.
   - Build: a spectacular postprocessing hook.
   - Done: CI schema check passes.

**Topics:** pagination, filtering, search, ordering, SQL aggregates and indexes, drf-spectacular tags, examples, common-errors hook.
**Mistakes:** Unstable sort gives duplicate or missing items across pages. N+1 queries on category. Sorting by a field with no index.

---

### M4: Cart, checkout, order state machine (large)

**Before:** M3 done.
**Goal:** A safe checkout and a tested state machine.

1. **Cart and CartItem**
   - Tests: one cart per user. Add, update, remove work. The same product increases the quantity. Quantity is at least 1 and cannot exceed stock. Inactive or unapproved products are rejected. Only customers use carts. Another user's item gives 404.
   - Build: models, DB check constraint for quantity, GenericViewSet with chosen mixins (shows GenericAPIView + Mixins).
   - Done: SC passes.
2. **Order, OrderItem, Payment models**
   - Tests: a total equals the sum of its items. Statuses are valid choices.
   - Build: models, factories, the transition table in one place.
   - Done: SC passes.
3. **Atomic checkout**
   - Tests: two shops give two orders and one payment. Not enough stock rolls everything back and the cart stays. Two buyers for the last item: only one wins. The same idempotency key makes one checkout. An empty cart is rejected. Missing address or phone gives a clear error. A later price change does not change `unit_price`. A forced error mid-way leaves no partial rows.
   - Build: a service function in one transaction, `select_for_update` on products in a fixed order, an idempotency key table.
   - Done: SC passes, including the concurrency test.
4. **State machine**
   - Tests: one table-driven test for every allowed move (with the right role). Every other move is an error. Timestamps are set. `refund_needed` is set when cancelling from paid or processing. A customer cannot cancel after shipped. Stock is released when cancelling from pending_payment. A return can only be requested within 7 days of delivery.
   - Build: one transition function used by all views.
   - Decide at this step: stock release when cancelling from paid or processing. How to store "return requested" (suggested: a small timestamp field).
   - Done: SC passes.
5. **Order endpoints**
   - Tests: a role x action x ownership matrix. The customer list filters by status. Others' orders give 404. Sellers see only their shop's orders.
   - Build: views for list, detail (nested order items), cancel, confirm delivery, request return, seller processing, shipped, approve return (`@action`).
   - Done: SC passes.
6. **Expiry functions**
   - Tests: with frozen time, unpaid orders older than 30 minutes are cancelled and stock is released. Shipped orders older than 7 days become delivered. Running twice changes nothing more.
   - Build: two plain service functions. Beat wraps them in M8.
   - Done: SC passes.

**Topics:** mixins, `@action`, nested serializers, atomic transactions, row locking, idempotency, permissions, filtering.
**Mistakes:** Locks taken in different orders cause deadlocks. Stock is checked but not locked. State change outside the transaction. Totals computed in the view.

---

### M5: Payments (large)

**Before:** M4 done. Your sandbox merchant ID is tested by hand.
**Goal:** Pay, call back, verify, and survive repeats.

0. **Hand test (no repo code)**
   - Checks: try request and verify in the sandbox by hand. Write down if it still works.
   - Done: you know if the sandbox is alive. If not, the Fake gateway is the main target and Zarinpal is tested with mocked HTTP only.
1. **Gateway interface and Fake gateway**
   - Tests: the Fake can succeed or fail and records its calls. Test settings choose Fake. Any real network call in tests fails the test.
   - Build: an interface (start payment, verify) and the Fake class.
   - Done: SC passes.
2. **Request payment**
   - Tests: only the owner can pay (others get 404). All orders must be pending_payment. The authority is stored. A gateway error stores nothing and shows a clear message. Asking twice does not make a second authority.
   - Build: APIView and a service.
   - Done: SC passes.
3. **Callback and verify**
   - Tests: the amount comes from our database, never from the request. Success marks the payment verified (ref id, `verified_at`) and orders paid (`paid_at`). A failed status leaves orders pending. Unknown authority gives 404. A repeated callback does nothing and makes no second gateway call. Two parallel callbacks make one verify. A gateway timeout leaves the payment pending. An already cancelled order is never marked paid.
   - Build: a public callback APIView and a locked, atomic service.
   - Decide at this step: the rule for a callback that arrives after an order was cancelled.
   - Done: SC passes, including a concurrency test.
4. **Zarinpal adapter**
   - Tests (mocked HTTP): the success path, code 100, code 101, an error response shape, a timeout. The unit and minimum amount are handled.
   - Build: the adapter behind the interface. Merchant ID and base URL come from env.
   - Done: SC passes with no real calls.
5. **Docs**
   - Tests: the schema shows the callback as public and shows its errors.
   - Done: CI schema check passes.

**Topics:** interfaces and adapters, idempotent callbacks, transactions, secrets, test doubles, `auth=[]`.
**Mistakes:** Trusting the amount from the callback. Verifying before the lock. Calling the real gateway in tests. Treating code 101 as an error.

---

### M6: Reviews, wishlist, rating fields (medium)

**Before:** M4 and M5 done (a delivered order can exist).
**Goal:** Social features with strict rules.

1. **Wishlist**
   - Tests: add, remove, list. Unique pair. Adding twice is safe. A hidden product gives 404. Anonymous gets 401.
   - Build: ListCreateAPIView and DestroyAPIView.
   - Done: SC passes.
2. **Create review**
   - Tests: only a customer with a delivered order containing the product can review. One review per user per product. Rating is 1 to 5. A seller, or a customer without a delivered order, gets 403.
   - Build: ListCreateAPIView, DB check constraint for rating.
   - Done: SC passes.
3. **Rating calculation**
   - Tests: the average is recomputed from the database. Running twice gives the same value. No reviews gives a clear default. Rounding is checked.
   - Build: a service using a database aggregate, called after commit for now. M8 moves it to Celery.
   - Done: SC passes.
4. **Public review list**
   - Tests: paginated. No email leaks. A fixed number of queries.
   - Done: SC passes.

**Topics:** unique and check constraints, permissions from data (delivered order), services, aggregates, N+1.
**Mistakes:** Incremental average maths drift. Eligibility checks any order, not a delivered one. User emails in the review response.

---

### M7: Redis cache, view counter, throttling (medium)

**Before:** M6 done.
**Goal:** Fast reads and abuse limits.

1. **Redis and `/ready/`**
   - Tests: ready returns 200 when the db and cache work. It returns 503 when one fails (fake the failure). `/health/` still has no dependency checks.
   - Build: Redis service, django-redis as the cache backend.
   - Done: SC passes.
2. **Caching with invalidation**
   - Tests: the second request makes zero queries. After a product, category or shop-approval change, data is fresh. Different filters and pages do not share a key. Per-user data is never cached in a shared key.
   - Build: caches for the product list, categories and landing data. Use key versions instead of delete-by-pattern. Invalidate through signals that run on commit (compare with explicit keys).
   - Done: SC passes.
3. **View counter**
   - Tests: a detail view does INCR. The list does not. If Redis is down, the page still works.
   - Done: SC passes.
4. **Throttling**
   - Tests: login, signup and password reset get limits. The extra request gives 429 in the shared error shape. The cache is cleared between tests.
   - Done: SC passes.

**Topics:** Redis cache and invalidation, INCR, TTL, throttling, readiness.
**Mistakes:** Stale data after a write. A cache key that ignores query params. A throttle that breaks other tests. Redis failure becomes a 500.

---

### M8: Celery tasks and Beat (large)

**Before:** M7 done.
**Goal:** Background work, safe to run twice.

1. **Celery, RabbitMQ and worker in Compose**
   - Tests: a smoke task runs through the real broker. Task logic is unit tested by direct call and with eager mode. Read a task result and see it expire.
   - Build: Celery app, `celery-worker` service, RabbitMQ service with a healthcheck, retry and backoff, time limits, result backend with an expiry. Open the RabbitMQ management UI and look at the queue.
   - Done: SC passes. Worker logs show the task.
2. **Email tasks**
   - Tests: welcome, reset, order paid, and status change emails. A missing id does not crash. A repeat sends one email. An SMTP error retries. Use the pytest-django helper that runs `on_commit` callbacks in tests.
   - Build: tasks take ids only and are sent with `on_commit`. Replace the sync email calls from earlier milestones.
   - Done: SC passes.
3. **Rating task**
   - Tests: recalculates after a review. Safe to run twice. Two reviews at once give the right average.
   - Done: SC passes.
4. **Beat jobs**
   - Tests: task logic tested directly: cancel unpaid after 30 minutes, auto-deliver after 7 days, flush view counts from Redis to the database with no lost counts, clean expired blacklisted tokens.
   - Build: django-celery-beat, exactly one `celery-beat` service.
   - Done: SC passes. Logs show the jobs fire with a short interval in dev.

**Topics:** RabbitMQ and Celery, retry, idempotency, result backend, django-celery-beat, on_commit.
**Mistakes:** Passing objects, not ids. Sending a task before the commit. Two Beat processes. Counts lost between read and reset.

---

### M9: Quality gate (medium)

**Before:** M8 done.
**Goal:** Trust the code before production.

1. **Coverage target**
   - Tests: CI fails below the target. Suggested: 85% overall and near 100% for checkout, state machine and the payment callback.
   - Done: the gate is on in CI.
2. **Audit tests**
   - Tests: a permission matrix per endpoint family (anonymous, customer, seller, admin, other owner). Query-count tests on list endpoints.
   - Done: gaps found are fixed.
3. **Contract tests**
   - Tests: key responses match the OpenAPI schema. A schema change shows up in review. Import the schema into Postman for a manual check. I will check current docs for the tool when we get here.
   - Done: runs in CI.
4. **Request ID across Celery and full CI**
   - Tests: a task log has the same request ID as the request that started it.
   - Done: the full workflow (lint, tests, coverage, schema, image build) is green. Sentry is optional and skipped unless you want it.

**Topics:** coverage, contract tests, structured logging with request ID, full CI.
**Mistakes:** Chasing a number with empty tests. Tests that never assert. IDs lost at the task boundary.

---

### M10: Production (medium)

**Before:** M9 done.
**Goal:** A production-like stack and a proven backup.

1. **Production settings**
   - Tests: `check --deploy` passes. Debug is off. Cookies are secure. Secrets come only from env.
   - Done: SC passes.
2. **Gunicorn and static files**
   - Tests: the prod image has no dev tools, runs as non-root, and has no secrets in its layers.
   - Build: Gunicorn, `collectstatic`, migrate as a one-time release step before web. Compare WhiteNoise with Nginx for static files (we build with Nginx).
   - Done: the stack starts only after migrate succeeds.
3. **Nginx, media, and Compose overrides**
   - Tests: static and media are served. An upload size limit is enforced. The db, Redis and RabbitMQ ports are not exposed.
   - Build: Nginx, dev, staging and prod Compose overrides, restart policies, volumes.
   - Done: the API works through Nginx.
4. **Backup and restore test**
   - Tests: dump the database, restore into a fresh empty stack, compare row counts. Log in and read a product.
   - Done: a short runbook you wrote yourself.
5. **Handover**
   - Build (you write them): README with setup and troubleshooting, an architecture diagram of the services, and a runbook (restart worker, clear cache, re-run the Beat schedule).
   - Done: a new person can start the stack from the README.

**Topics:** production settings, Gunicorn, Nginx, static and media, dev/staging/prod overrides, backup and restore, handover docs.
**Mistakes:** A backup that was never restored. Debug left on. Open data ports. Migrate running inside web startup.

---

## 4. Learning goals map

| Goal | Milestone |
|---|---|
| Git workflow | M0 (all steps) |
| Custom user model | M0 step 3, M1 step 4 |
| Split settings, .env | M0, M10 |
| APIView, Generics | M1 |
| ViewSets, Routers, `@action` | M2, M4 |
| Mixins | M2 step 3, M4 step 1 |
| Serializers and validation | M1, M2 |
| Pagination, filter, search, ordering | M3 |
| Consistent error handler | M1 step 1 |
| JWT with blacklist | M1 step 6, M8 step 4 |
| Token auth | M1 step 9 (optional, throwaway branch) |
| Permissions (object-level, roles) | M2, M4 |
| Throttling | M7 step 4 |
| drf-spectacular (tags, examples, `auth=[]`, hook, CI) | M1 step 3, M3 step 5, M5, M9 |
| Redis cache and invalidation | M7 |
| RabbitMQ and Celery (retry, idempotency, result backend) | M8 |
| Beat with django-celery-beat | M8 step 4 |
| pytest-django, factory_boy, coverage | M0, M1, M9 |
| Contract tests | M9 step 3 |
| Ruff, Black, isort, pre-commit | M0 step 5 |
| Docker and Compose (healthchecks, volumes, migrate, overrides) | M0, M8, M10 |
| GitHub Actions CI | M0 step 6, M9 |
| Structured logging with request ID | M1 step 2, M9 step 4 |
| Health and readiness | M0 step 4, M7 step 1 |
| Production settings, Gunicorn, Nginx, static and media | M10 |
| PostgreSQL backup and restore test | M10 step 4 |

---

## 5. DRF pattern map (roadmap Phase 7)

| Pattern | Where we use it |
|---|---|
| Plain Django View | `/health/`, `/ready/` |
| APIView | login, logout, password reset, payment callback |
| CreateAPIView | register |
| ListAPIView / RetrieveAPIView | public product list / detail |
| RetrieveUpdateAPIView / UpdateAPIView | me / change password |
| ListCreateAPIView | wishlist, reviews |
| DestroyAPIView | wishlist remove |
| RetrieveUpdateDestroyAPIView | seller's own shop |
| GenericAPIView + Mixins | cart items |
| ViewSet (plain) | landing data |
| GenericViewSet + mixins | cart, orders |
| ModelViewSet + Router | categories, seller products |
| `@action` | shop approve, order cancel, and others |

---

## 6. Roadmap phases mapped to milestones

| Roadmap phase | Milestone |
|---|---|
| Git, workflow (Zero-to-Production 2) | M0 |
| Django, custom user (Z5) | M0, M1 |
| DRF and architecture (Z6, Z7, Cooperation 2) | M1 to M4 |
| Auth and access (Z8, Z9, C3) | M1, M2, M4 |
| API docs (Z10) | M1, M3, M9 |
| Redis (Z11, C4) | M7 |
| Celery, Beat (Z12, Z13) | M8 |
| Testing, quality (Z14, Z15, C5) | M0, M9 |
| Docker, CI (Z16, Z17, C6) | M0, M8, M10 |
| Observability (Z18) | M1, M7, M9 |
| Production (Z19) | M10 |
| Python, HTTP, SQL basics (Z1, Z3, Z4) | Practiced inside steps (SQL in M3, M4, M6). No separate milestone. |

---

## 7. Not covered, on purpose

- **Django Groups:** the spec uses a fixed role field. We can add a small unmerged exercise, or skip it.
- **Soft-delete mixin, digest emails, cache warmup, exports, notifications:** new features. They go in the "version 2" list.
- **Uvicorn and object storage:** reading only. The spec says Gunicorn and Nginx.

## 8. Decisions I will ask at the step

- M0 step 3: confirm Django 5.2 LTS or a newer series.
- M1 step 1: success envelope or only the error shape.
- M1 step 7: email read-only? Old refresh tokens after a password change?
- M4 step 4: stock release when cancelling from paid or processing. How to store "return requested".
- M5 step 3: the rule for a callback that arrives after an order was cancelled.

## 9. Version 2 list (out of scope)

Automatic refunds, product galleries, category trees, comment moderation, real shipping, orders export, React frontend, soft-delete, digest emails, cache warmup, notifications.
