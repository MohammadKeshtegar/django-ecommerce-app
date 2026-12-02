# Django Backend Notes: Phases 10-19 and the Mini Shop Project Plan

A study document built from a guided learning session. Use it as a source in other chats.

**Learner context:** frontend developer (React), learning Django backend from two roadmaps ("Django Backend Cooperation Roadmap" and "Django Backend Development Roadmap: Zero to Production-Ready Backend"). English is intermediate, so explanations use simple English.

**Already finished before these notes:** Python review, REST and idempotency, SQL basics, Django core (CBV, custom user, settings), DRF (serializers, views, viewsets, pagination, filtering, exception handler, `@action`), JWT auth, permissions.

**Covered in these notes:** API docs (drf-spectacular), Redis and caching, Celery with RabbitMQ, Celery Beat, testing, code quality, Docker and Compose, CI, observability, production readiness. At the end: the plan for a practice project (Mini Shop API) and a planner prompt.

> Package versions and exact option names in the examples are examples. Check the official docs when you build.

---

## Table of contents

1. Phase 10: API documentation (drf-spectacular)
2. Phase 11: Redis and caching
3. Phase 12: Background processing (RabbitMQ + Celery)
4. Phase 13: Scheduled tasks (Celery Beat)
5. Phase 14: Testing
6. Phase 15: Code quality
7. Phase 16: Docker and Docker Compose
8. Phase 17: CI
9. Phase 18: Observability
10. Phase 19: Production readiness
11. Principles that repeat in every phase
12. Project plan: Mini Shop API
13. Appendix: planner prompt

---

# 1. Phase 10: API documentation (drf-spectacular)

## 1.1 Why docs

Other developers (for example a frontend developer) must know which endpoints exist, what JSON to send, what JSON comes back, and which endpoints need a token.

- **OpenAPI** is a standard file (JSON/YAML) that describes the whole API.
- **Swagger UI**, **Redoc**, and **Scalar** are web pages that read this file. Swagger lets you click "Try it out".
- **drf-spectacular** reads your DRF views and serializers and generates the OpenAPI file.

```
Your DRF code -> drf-spectacular -> OpenAPI schema -> Swagger UI / Redoc / Scalar
```

The schema is the important part. Any UI that reads OpenAPI can show it.

## 1.2 Setup

```bash
pip install drf-spectacular
```

```python
# settings.py
INSTALLED_APPS = [
    # ...
    "drf_spectacular",
]

REST_FRAMEWORK = {
    # ...
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "My API",
    "DESCRIPTION": "Backend API documentation",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}
```

```python
# urls.py
from drf_spectacular.views import (
    SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView,
)

urlpatterns = [
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
```

## 1.3 `@extend_schema`

drf-spectacular guesses a lot, but for an `APIView` it does not know the request or response shape. It prints a warning like "unable to guess serializer". Fix it with `@extend_schema`:

```python
from drf_spectacular.utils import extend_schema, OpenApiExample

class LoginView(APIView):
    @extend_schema(
        tags=["Auth"],
        summary="Login with email and password",
        request=LoginSerializer,
        responses={200: TokenResponseSerializer, 401: ErrorSerializer},
        examples=[
            OpenApiExample(
                "Valid login",
                value={"email": "ali@example.com", "password": "secret123"},
                request_only=True,
            ),
        ],
    )
    def post(self, request):
        ...
```

- `tags` groups endpoints. `summary` is the short title.
- `request` is the body serializer. `responses` maps status code to serializer.
- `examples` shows sample JSON.
- For ViewSets use `extend_schema_view` on the class. For `@action`, put `@extend_schema` above it.

For a small response without a full serializer class:

```python
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers

@extend_schema(
    request=ChangePasswordSerializer,
    responses={200: inline_serializer(
        name="PasswordChangedResponse",
        fields={"detail": serializers.CharField()},
    )},
)
def post(self, request): ...
```

## 1.4 Authentication in the docs

drf-spectacular knows SimpleJWT. If `JWTAuthentication` is in `DEFAULT_AUTHENTICATION_CLASSES`, Swagger shows an **Authorize** button. You paste the access token once, and requests send `Authorization: Bearer <token>`.

Public endpoints (login, register, refresh) need `auth=[]`:

```python
@extend_schema(auth=[], request=LoginSerializer, responses=TokenResponseSerializer)
def post(self, request): ...
```

Why `auth=[]` matters:
- Without it, the login endpoint shows a lock icon, because the default auth applies. A frontend developer may think "I need a token to log in?".
- drf-spectacular does **not** read `permission_classes`. It only knows authentication.
- With SimpleJWT, an **expired** token on a public endpoint can still return 401 even with `AllowAny`, because authentication runs before permissions.

## 1.5 Query parameters and error responses

`django-filter` and DRF pagination are read automatically. For custom query parameters:

```python
from drf_spectacular.utils import extend_schema, OpenApiParameter

@extend_schema(parameters=[
    OpenApiParameter(
        name="status", type=str, location=OpenApiParameter.QUERY,
        description="Filter by order status",
        enum=["pending", "paid", "shipped"],
    ),
])
def list(self, request): ...
```

With a custom exception handler, all errors have one shape. Describe it once with an `ErrorSerializer`, then reuse it. Three levels to avoid repeating:

**Level 1: a shared dictionary**

```python
COMMON_ERRORS = {400: ErrorSerializer, 401: ErrorSerializer,
                 403: ErrorSerializer, 404: ErrorSerializer}

@extend_schema(responses={200: OrderSerializer, **COMMON_ERRORS})
```

**Level 2: a helper** (each endpoint lists only errors that make sense)

```python
def with_errors(success, *codes):
    return {**success, **{c: ErrorSerializer for c in codes}}

@extend_schema(responses=with_errors({200: OrderSerializer}, 401, 404))
```

**Level 3: a postprocessing hook** (global, one place)

```python
# config/docs.py
def add_common_errors(result, generator, request, public):
    result["components"]["schemas"]["Error"] = {
        "type": "object",
        "properties": {"code": {"type": "string"}, "message": {"type": "string"}},
    }
    error_content = {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}

    for path, methods in result["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            responses = operation.setdefault("responses", {})
            responses.setdefault("500", {"description": "Server error", "content": error_content})
            if operation.get("security") != []:      # public endpoints have security == []
                responses.setdefault("401", {"description": "Not authenticated", "content": error_content})
    return result
```

```python
SPECTACULAR_SETTINGS = {
    "POSTPROCESSING_HOOKS": [
        "config.docs.add_common_errors",
        "drf_spectacular.hooks.postprocess_schema_enums",   # keep the default one
    ],
}
```

Notes on the hook:
- `setdefault` adds a response only if it is missing, so an endpoint's own 401 is not overwritten.
- Setting `POSTPROCESSING_HOOKS` replaces the default list, so keep `postprocess_schema_enums`.
- Global rules are "hidden magic". Keep the hook small and comment it.
- Login can return 401 for **wrong credentials** (different meaning from "missing token"). Document that on the endpoint itself.

## 1.6 Validate the schema (CI-friendly)

```bash
python manage.py spectacular --file schema.yml --validate --fail-on-warn
```

- `--validate` checks the file is valid OpenAPI.
- `--fail-on-warn` fails on any warning, such as "unable to guess serializer". This makes documentation coverage an automatic CI check.
- The most common cause of a warning is an `APIView` with no `request=` / `responses=` in `@extend_schema`. For `GenericAPIView` or ViewSets, set `serializer_class`.

## 1.7 Limits and production notes

- drf-spectacular does not run your view. It only warns when it **cannot find out** the shape. If you write `200: OrderSerializer` but the view returns something else, there is no warning. **Contract tests** (Phase 14) close this gap.
- In production, many teams protect the docs pages or enable them only in dev and staging (for example `SERVE_PERMISSIONS`).

## 1.8 Lessons

- The schema is the product. Swagger, Redoc, and Scalar are just viewers.
- `auth=[]` makes docs match real behavior.
- Prefer a small, commented hook for global rules, and `setdefault` so endpoints can override.

---

# 2. Phase 11: Redis and caching

## 2.1 The idea

If 1,000 users ask for the same list, PostgreSQL does the same work 1,000 times. A **cache** stores the first answer in a fast place.

- **Redis** is a key -> value store that lives in **RAM**.
- **Cache hit:** key found, return it fast.
- **Cache miss:** key not found, ask PostgreSQL, save the answer, return it.

```
Request -> Redis has the key?
             |- yes (hit)  -> return from Redis
             |- no (miss)  -> ask PostgreSQL -> save in Redis -> return
```

RAM gives speed, but it is limited and **volatile** (data can be lost on restart). PostgreSQL stays the source of truth. Redis holds a copy that can be rebuilt.

Tools that protect RAM:
- **TTL:** every key can expire after N seconds.
- **maxmemory + eviction policy:** set a RAM limit. For a cache, `allkeys-lru` removes the least recently used keys.

## 2.2 Connect Django to Redis

```bash
pip install django-redis
```

```python
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://localhost:6379/1"),
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
        "KEY_PREFIX": "myapp",
        "TIMEOUT": 300,
    }
}
```

- `/1` is the Redis database number (0-15). Use different numbers for cache (`/1`) and Celery results (`/2`).
- `KEY_PREFIX` avoids mixing keys between projects.

```python
from django.core.cache import cache

cache.set("greeting", "hello", timeout=60)
cache.get("greeting")            # "hello" (hit)
cache.get("missing")             # None (miss)
cache.get("missing", "default")  # "default"
cache.delete("greeting")
```

## 2.3 Cache invalidation

Stale data problem: a cached "top 10" stays old for up to the TTL after data changes.

Strategies:
1. **Wait for the TTL.** Fine for data where a small delay is OK (statistics, top lists).
2. **Delete the key when data changes.**

```python
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.core.cache import cache

@receiver([post_save, post_delete], sender=Product)
def clear_product_cache(sender, **kwargs):
    cache.delete("products:top10")
```

You can also call `cache.delete(...)` in view or service code (**explicit key management**), which is easier to read than signals.

Rules of thumb:
- Rarely changes, read a lot: long TTL plus delete on change.
- Small delay is OK: short TTL only.
- Must always be exact (money, stock): do **not** cache.

Cautions:
- Signals do **not** run for `bulk_create`, `bulk_update`, or `queryset.update()`.
- Signals must be registered (import them in `AppConfig.ready()`).

## 2.4 Cache keys: include everything that changes the response

One key `"orders:list"` for all users would show one user's orders to everyone. That is a **data leak**. The key must include the user, page, filters, search, and ordering:

```python
key = f"orders:user:{request.user.id}:page:{page}:status:{status}"
```

Use the **user id** (stable), not the JWT token (it changes at every refresh, and one user can have many tokens).

Often the best choice for private, per-user endpoints is not to cache at all. A query filtered by user with an index is already fast.

## 2.5 Caching a whole view

```python
from django.utils.decorators import method_decorator
from django.views.decorators.cache import cache_page
from django.views.decorators.vary import vary_on_headers

class ProductViewSet(ModelViewSet):
    @method_decorator(cache_page(60 * 5))
    @method_decorator(vary_on_headers("Authorization"))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)
```

- `cache_page` caches the whole response. The key includes the URL and query string.
- `method_decorator` is needed because these decorators are for function views.
- With JWT, the `Authorization` header changes often, so `cache_page` is best for **public** endpoints.
- `cache_page` expires only by TTL. For delete-on-change, use manual keys.

## 2.6 Throttling with Redis

DRF throttling stores counters in Django's cache. With Redis as the cache, throttling is shared by all workers.

```python
REST_FRAMEWORK = {
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {"anon": "100/hour", "user": "1000/hour", "login": "5/minute"},
}
```

```python
from rest_framework.throttling import ScopedRateThrottle

class LoginView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"
```

- When the limit is reached, DRF returns **429** with a `Retry-After` header.
- With the default local-memory cache and 4 Gunicorn workers, each worker counts alone, so a `5/minute` limit becomes about 20/minute. Redis fixes this with one shared counter.

## 2.7 Lessons

- Redis is a cache and counter store, not the source of truth.
- Always combine TTL with invalidation, and set a memory limit.
- Never share private data under one key.
- Redis also gives correct throttling across many workers.

---

# 3. Phase 12: Background processing (RabbitMQ + Celery)

## 3.1 The problem

A register view must save the user (10 ms) and send a welcome email (2-5 seconds). If the view does both, the user waits. If the email server is down, registration may fail. Solution: the view saves the user, sends a message "please send this email", and returns at once. A **worker** sends the email in the background.

```
Django view --(message)--> Queue (RabbitMQ) --> Worker (Celery) --> sends email
     |
     +--> returns 201 immediately
```

Words to know:
- **Task:** a Python function that runs in the background.
- **Broker:** the middleman that stores messages. **RabbitMQ** is a broker.
- **Queue:** the waiting line inside the broker.
- **Producer:** the code that sends the message (your Django view).
- **Consumer / worker:** a separate process that takes messages and runs the task. **Celery** gives us the worker.

Celery is the tool in your Python code. RabbitMQ is the "post office" that carries messages. The broker stores messages safely: if all workers are down (for example during a deploy), messages **wait in the queue** and run when a worker returns. If **RabbitMQ itself** is down, `.delay()` raises an error. Celery uses durable queues and persistent messages by default.

## 3.2 Setup

```bash
pip install celery
```

```python
# config/celery.py
import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
```

```python
# config/__init__.py
from .celery import app as celery_app
__all__ = ("celery_app",)
```

```python
# settings.py
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="amqp://guest:guest@localhost:5672//")
```

- `namespace="CELERY"` means Celery reads settings that start with `CELERY_`.
- `amqp://` is the RabbitMQ protocol, port `5672`. The management web page is usually on port `15672`.

```python
# users/tasks.py
from celery import shared_task
from django.core.mail import send_mail

@shared_task
def send_welcome_email(user_id):
    user = User.objects.get(id=user_id)
    send_mail("Welcome!", "Thanks for joining.", None, [user.email])
```

```python
send_welcome_email.delay(user.id)     # sends a message, does not run the function
```

```bash
celery -A config worker -l info
```

## 3.3 Pass ids, not objects

Pass `user.id` and load the user inside the task:
- **Stale data:** the message may wait. If the user changes their email meanwhile, a task with the old email goes to the wrong address.
- **Serialization:** messages are JSON. A Django object is not JSON.
- **Size:** small messages keep the queue fast.

The task runs in another process, so it never shares the Python object with the view.

## 3.4 `transaction.on_commit`

If the view runs inside a transaction, the worker may take the message **before** the commit, and `User.objects.get(id=...)` fails because the row is not visible yet. Also, if the transaction rolls back, the task would run for data that does not exist (it fails with `DoesNotExist`).

```python
with transaction.atomic():
    user = User.objects.create(...)
    transaction.on_commit(lambda: send_welcome_email.delay(user.id))
```

`on_commit` only controls **when** the message is sent. It does not roll anything back when a task fails.

## 3.5 Retry and failure handling

```python
from smtplib import SMTPException

@shared_task(
    bind=True,
    autoretry_for=(SMTPException,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def send_welcome_email(self, user_id): ...
```

- `autoretry_for`: retry only temporary errors. A bug like `DoesNotExist` is not temporary.
- `retry_backoff=True`: wait longer after each failure.
- `max_retries=5`: stop after 5 failures.
- `bind=True`: the task gets `self`.

## 3.6 Idempotency (the most important task rule)

Celery can run a message more than once (for example, a worker crashes after finishing but before confirming). A retry also re-runs the function. Ask for every task: **"what happens if this runs twice?"**

- `send_welcome_email(user_id)`: two emails. Annoying, not idempotent in the strict sense.
- `set_order_status(order_id, "shipped")`: sets a fixed value. Truly idempotent.
- `add_loyalty_points(user_id, 10)`: adds to the old value. Not safe. Prefer "make it equal to X" over "add Y".

**Payment example:** `charge_customer(order_id)` crashes after the payment API call but before the order is marked paid, then retries. The user pays twice. Rollback cannot undo an outside payment. Fixes (use both):
1. Check the state first (if already `paid`, stop).
2. Send an **idempotency key** to the payment API (for example `order-{id}-charge`), so a repeated call does not charge again.
3. For two workers at the same moment, lock the row with `select_for_update()` inside a transaction.

**Loyalty points example:** a key of only `user.id` would give points once in the user's life. The key must identify the **event**: `(user, order)`. Use a table with a database unique constraint:

```python
class PointsTransaction(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    points = models.IntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "order"], name="one_points_grant_per_order")]
```

```python
@shared_task
def add_loyalty_points(user_id, order_id, points=10):
    try:
        with transaction.atomic():
            PointsTransaction.objects.create(user_id=user_id, order_id=order_id, points=points)
            Profile.objects.filter(user_id=user_id).update(points=F("points") + points)
    except IntegrityError:
        return   # this order already gave points
```

- The **database** blocks the second insert even if two workers run together. A Python `if` can lose that race.
- Both writes are in one `atomic()` block.
- `F("points") + points` lets PostgreSQL do the addition safely.

## 3.7 Result backend

A task has no return value for the caller. To know "did it finish?", Celery can store the state and result in a **result backend** (Redis is common):

```python
CELERY_RESULT_BACKEND = env("CELERY_RESULT_URL", default="redis://localhost:6379/2")
CELERY_RESULT_EXPIRES = 60 * 60
```

```python
result = export_orders.delay(user.id)
return Response({"task_id": result.id, "status_url": f"/api/exports/{result.id}/"}, status=202)
```

```python
from celery.result import AsyncResult
res = AsyncResult(task_id)
res.state     # PENDING, STARTED, RETRY, SUCCESS, FAILURE
res.result
```

- `202 Accepted` = "received, working on it".
- `PENDING` also means "unknown id".
- Always set `CELERY_RESULT_EXPIRES`. Use `ignore_result=True` for fire-and-forget tasks like emails.
- Never keep important data only in the result backend. Save big files in storage and return a path or id.

How should a frontend learn that a long task is done?
1. **Polling:** call the status URL every few seconds (increase the wait slowly, stop after a maximum).
2. **Email** with a **download link** (not the file as an attachment). Good for long tasks.
3. **Push** (WebSocket or Server-Sent Events). More work, use only if needed.

## 3.8 Lessons

- A task is a function in a worker. RabbitMQ keeps messages until a worker takes them.
- Send ids, use `on_commit`, retry with backoff, make every task idempotent.
- A unique constraint in the database is the strongest idempotency tool.

---

# 4. Phase 13: Scheduled tasks (Celery Beat)

## 4.1 The idea

Some jobs run **by time**, not by a user (nightly cleanup, weekly digest). **Celery Beat** is a separate process that works like a clock. It does **not** run tasks. It sends a message to the queue when the time comes, and a normal worker runs it.

```
Beat (clock) --"time is 09:00"--> RabbitMQ queue --> Worker runs the task
```

```bash
celery -A config beat -l info
```

```python
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    "cleanup-expired-tokens": {
        "task": "users.tasks.cleanup_expired_tokens",
        "schedule": crontab(hour=3, minute=0),
        "options": {"expires": 60 * 60},
    },
}
```

`"schedule": 600` means every 600 seconds.

## 4.2 Run exactly ONE Beat

Two Beat processes send every task twice. A cleanup is harmless (idempotent), but a weekly digest email would go to every user twice. Workers can be many. Beat must be one. In Compose, `celery-beat` is its own service with one copy.

## 4.3 django-celery-beat (schedules in the database)

```bash
pip install django-celery-beat
```

```python
INSTALLED_APPS = [..., "django_celery_beat"]
CELERY_TIMEZONE = "Asia/Tehran"      # set your timezone on purpose
```

```bash
python manage.py migrate
celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
```

In the Django admin you manage Periodic tasks, Crontabs, and Intervals. You can change a time or disable a task without a deploy. Beat picks up changes automatically.

## 4.4 Workers down at schedule time and `expires`

If all workers are down at 03:00, the message **stays in the queue** (it is not removed). When a worker returns, it runs the message **immediately**, late. Old messages are not removed automatically. After 3 days down, 3 messages run together.

Use `expires` so old messages die: a "weekly digest" that arrives 2 days late is useless. A cleanup can run late safely.

```python
"options": {"expires": 60 * 60}
```

In django-celery-beat, the Periodic Task form has an **Expires** field.

## 4.5 Lessons

- Beat is a clock. Workers run the work.
- One Beat process only.
- Set the timezone on purpose, and use `expires` for tasks that are useless when late.

---

# 5. Phase 14: Testing

## 5.1 Kinds of tests

- **Unit:** one small thing alone.
- **API:** call an endpoint, check status and JSON.
- **Auth and permission:** right users get the right answers (401, 403, 404, 200).
- **Celery and cache:** task logic, cache hit/miss, invalidation.
- **Integration:** several parts together (register -> login -> order -> task -> email).
- **Contract:** the real responses match the OpenAPI schema.

**Test pyramid:** most unit tests, then API tests, fewest integration tests. Unit tests are fast and show exactly what broke. Big tests are slow and break for many reasons. (In DRF projects, API tests are cheap and are often the most useful middle layer.)

Pattern: **Arrange, Act, Assert**.

## 5.2 Setup (pytest-django)

```bash
pip install pytest pytest-django
```

```ini
# pytest.ini
[pytest]
DJANGO_SETTINGS_MODULE = config.settings.dev
python_files = tests.py test_*.py
```

```python
# conftest.py
import pytest
from rest_framework.test import APIClient

@pytest.fixture
def api_client():
    return APIClient()

@pytest.fixture
def user(db):
    return User.objects.create_user(email="ali@example.com", password="pass12345")
```

- A **fixture** prepares things. pytest passes it to a test that has an argument with the same name.
- The `db` fixture gives database access. pytest-django makes a separate test database, and each test runs in a transaction that is rolled back.

## 5.3 Permission tests: owner, other user, anonymous

For `GET /api/v1/orders/<id>/` (users see only their own orders):

```python
def test_owner_can_see_order(api_client, user, order):
    api_client.force_authenticate(user=user)
    assert api_client.get(f"/api/v1/orders/{order.id}/").status_code == 200

def test_other_user_gets_404(api_client, other_user, order):
    api_client.force_authenticate(user=other_user)
    assert api_client.get(f"/api/v1/orders/{order.id}/").status_code == 404

def test_anonymous_gets_401(api_client, order):
    assert api_client.get(f"/api/v1/orders/{order.id}/").status_code == 401
```

- **404 for other users** is safer than 403: 403 tells an attacker that order `123` exists. Filter the queryset by user so other orders are "not found".
- Authentication runs first (who are you?), then permission (are you allowed?).

## 5.4 `force_authenticate` vs real tokens

`force_authenticate(user=user)` sets `request.user` directly and **skips the token**. Permission and role checks still run (roles come from the user object in the database). It hides token bugs, so also write a few tests with real tokens:

```python
def test_full_login_flow(api_client, user, order):
    login = api_client.post("/api/v1/auth/login/", {"email": user.email, "password": "pass12345"})
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    assert api_client.get(f"/api/v1/orders/{order.id}/").status_code == 200
```

```python
from rest_framework_simplejwt.tokens import RefreshToken, AccessToken
from datetime import timedelta

def get_access_token(user):
    return str(RefreshToken.for_user(user).access_token)

def make_expired_token(user):
    token = AccessToken.for_user(user)
    token.set_exp(lifetime=-timedelta(seconds=1))   # signed, valid except time
    return str(token)
```

Token tests to write: valid token -> 200, garbage token -> 401, expired token -> 401, refresh token after logout (blacklisted) -> rejected. (`freezegun` can also move the clock.)

## 5.5 factory_boy

```bash
pip install factory_boy
```

```python
import factory
from django.contrib.auth import get_user_model

class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = get_user_model()
    email = factory.Sequence(lambda n: f"user{n}@example.com")
    password = factory.PostGenerationMethodCall("set_password", "pass12345")

class OrderFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Order
    user = factory.SubFactory(UserFactory)
    total = 100
```

```python
order = OrderFactory()
order = OrderFactory(user=user, total=500)
orders = OrderFactory.create_batch(10, user=user)
```

- `Sequence` avoids duplicate values. `SubFactory` creates related objects. `PostGenerationMethodCall("set_password", ...)` hashes the password.
- The **factory creates data**, and the **API client sends the request** (do not mix them).

Pagination test (page size 10, ask for page 2 with 15 items):

```python
def test_second_page_has_5_items(api_client, user):
    OrderFactory.create_batch(15, user=user)
    api_client.force_authenticate(user=user)
    response = api_client.get("/api/v1/orders/", {"page": 2})
    assert response.status_code == 200
    assert response.data["count"] == 15
    assert len(response.data["results"]) == 5
```

(`count` and `results` are the keys of `PageNumberPagination`. `page_size` in the query works only if `page_size_query_param` is set.)

## 5.6 Testing Celery tasks

- **Way 1: call the task as a normal function** (no broker). Best for unit tests.
- **Way 2: eager mode.** `.delay()` runs the task immediately in the same process.

```python
# settings/test.py
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True    # errors in tasks appear in the test
```

```python
from django.core import mail

def test_register_sends_welcome_email(api_client):
    response = api_client.post("/api/v1/auth/register/", {"email": "new@example.com", "password": "pass12345"})
    assert response.status_code == 201
    assert len(mail.outbox) == 1
```

`mail.outbox` is an in-memory list Django fills during tests instead of sending real email (import it with `from django.core import mail`).

If the code uses `transaction.on_commit`, a pytest test never commits, so use the **pytest-django fixture** `django_capture_on_commit_callbacks` (a fixture: put it in the test's arguments, no import):

```python
def test_register_sends_email(api_client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        api_client.post("/api/v1/auth/register/", {...})
    assert len(mail.outbox) == 1
```

This fixture is needed only when the code under test uses `on_commit`, not because of `atomic()`.

**Idempotency test:** call the task function **twice** with the same arguments and check the final result.

```python
def test_add_loyalty_points_is_idempotent(user):
    order = OrderFactory(user=user)
    Profile.objects.create(user=user, points=0)
    add_loyalty_points(user.id, order.id, points=10)
    add_loyalty_points(user.id, order.id, points=10)
    user.profile.refresh_from_db()
    assert user.profile.points == 10
    assert PointsTransaction.objects.filter(user=user, order=order).count() == 1
```

`refresh_from_db()` is needed because the task changed the row in the database. Also test that a **different** order adds points again.

## 5.7 Testing the cache

```python
# settings/test.py
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
```

```python
@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
```

```python
def test_saving_product_clears_cache(api_client):
    ProductFactory.create_batch(3)
    api_client.get("/api/v1/products/top/")           # miss: fills the cache
    assert cache.get("products:top10") is not None
    ProductFactory()                                  # the real signal should run here
    assert cache.get("products:top10") is None        # key was deleted
    response = api_client.get("/api/v1/products/top/")
    assert len(response.data) == 4
```

A test must **not** define the signal or call `cache.delete` itself. It does a normal action and checks that **your existing code** did its job. A test like this also finds an unregistered signal.

## 5.8 Coverage and contract tests

```bash
pip install pytest-cov
pytest --cov=. --cov-report=term-missing
pytest --cov=. --cov-fail-under=80
```

- Coverage shows what is **not tested**. High coverage does not prove the code is correct: a test may run a line without checking much (only the owner case), or the bug may live in another file (for example `get_queryset()` returning `Order.objects.all()`).
- Do not chase 100%. Test auth, permissions, money, and data changes first. Exclude migrations.

**Contract tests** (schemathesis) read the OpenAPI schema and send generated requests, checking that responses match it (status codes, fields, types). They find missing fields, undocumented status codes, and inputs that crash the API. Check the current CLI options in the docs.

```bash
schemathesis run http://localhost:8000/api/schema/
```

## 5.9 Lessons

- `force_authenticate` for most tests, real tokens for a few.
- Test permissions with owner / other user / anonymous.
- Test idempotency by calling twice.
- Test cache invalidation through the real signal.

---

# 6. Phase 15: Code quality

## 6.1 Why tools

Style arguments waste review time, and people forget rules. Let tools decide the style and run them automatically.

| Tool | Job |
|---|---|
| **Black** | Formatter: changes the code to one style |
| **isort** | Sorts `import` lines |
| **Ruff** or **Flake8** | Linter: reports likely bugs (unused imports, undefined names) |
| **pre-commit** | Runs the tools before every `git commit` |

A formatter **changes** code. A linter **reports** problems. Ruff is faster and can replace Flake8 and isort, so a new project may use Ruff alone.

## 6.2 Settings in `pyproject.toml`

```toml
[tool.black]
line-length = 100

[tool.isort]
profile = "black"      # avoids fighting with Black
line_length = 100

[tool.ruff]
line-length = 100
```

```bash
black .
isort .
ruff check .          # add --fix for easy fixes
```

## 6.3 pre-commit

```bash
pip install pre-commit
```

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/psf/black
    rev: 24.8.0
    hooks:
      - id: black
  - repo: https://github.com/pycqa/isort
    rev: 5.13.2
    hooks:
      - id: isort
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.6.9
    hooks:
      - id: ruff
```

(The `rev` values are examples. Use current versions.)

```bash
pre-commit install            # once per clone: installs the git hook in .git/
pre-commit run --all-files    # run on every file
```

- If a tool changes files or finds a problem, the commit is stopped. Run `git add .` and commit again.
- The hook lives in the local `.git/` folder, which is not shared. A teammate must run `pre-commit install`. Put it in the README.
- pre-commit can be skipped (`--no-verify`), so CI runs the same checks as the final gate.

---

# 7. Phase 16: Docker and Docker Compose

## 7.1 Image, container, Dockerfile

- **Image:** a read-only package with your code, Python, and libraries (like a class).
- **Container:** a running copy of an image (like an object).
- **Dockerfile:** the steps to build the image.

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]
```

- Docker saves each step as a **layer** and reuses a layer if that step and all steps before it are unchanged. Copy `requirements.txt` and install **first**, copy code **after**. If `COPY . .` came first, every code change would reinstall all packages.
- `.dockerignore` keeps `.git`, `__pycache__/`, `*.pyc`, `.env`, `venv/` out of the image (smaller image, and secrets stay out).

```bash
docker build -t myapp .
docker run -p 8000:8000 myapp
```

## 7.2 Docker Compose

```yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 3s
      retries: 10

  web:
    build: .
    env_file: .env
    ports:
      - "8000:8000"
    depends_on:
      db:
        condition: service_healthy

volumes:
  postgres_data:
```

- `${VAR}` is read from the `.env` file next to the compose file.
- A **named volume** keeps database data outside the container, so it survives `docker compose down`. `docker compose down -v` deletes the volumes (data lost).
- `healthcheck` + `depends_on: condition: service_healthy`: `web` starts only when PostgreSQL is really ready (plain `depends_on` waits only for the container to start).
- `$$` stops Compose from replacing the variable, so the shell in the container reads it.

```bash
docker compose up --build
docker compose up -d
docker compose logs -f web
docker compose down
docker compose down -v
```

## 7.3 Services talk by service name

Inside a container, `localhost` means **the container itself**. Containers are not VMs (they share the host kernel), but the `localhost` idea holds. Compose creates a private network, and each service gets a DNS name equal to its service name:

```
DB_HOST=db
REDIS_URL=redis://redis:6379/1
CELERY_BROKER_URL=amqp://guest:guest@rabbitmq:5672//
```

`ports:` publishes a port to your **machine** (or the internet). Container-to-container traffic needs no `ports:`.

## 7.4 Full stack

```yaml
  redis:
    image: redis:7
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10

  rabbitmq:
    image: rabbitmq:3-management
    ports:
      - "15672:15672"            # management page
    healthcheck:
      test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]
      interval: 10s
      timeout: 5s
      retries: 10

  celery-worker:
    build: .
    command: celery -A config worker -l info
    env_file: .env
    depends_on:
      db: {condition: service_healthy}
      rabbitmq: {condition: service_healthy}
      redis: {condition: service_healthy}

  celery-beat:
    build: .
    command: celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler
    env_file: .env
    depends_on:
      db: {condition: service_healthy}
      rabbitmq: {condition: service_healthy}
```

- A health check belongs to the service that defines it, not to services that depend on it. `depends_on` only waits for the status.
- One image runs `web`, worker, and beat with different `command:` values.
- Scale workers: `docker compose up --scale celery-worker=3`. **Never scale beat.**
- Default RabbitMQ login `guest/guest` must be changed outside local development.

## 7.5 Migrations as a one-time release step

Running `migrate` in the `web` command breaks when `web` is scaled: 3 containers start together and run `migrate` at the same time on the same tables (errors like "relation already exists", half-applied migrations, crash loops).

```yaml
  migrate:
    build: .
    command: python manage.py migrate --noinput
    env_file: .env
    depends_on:
      db: {condition: service_healthy}

  web:
    build: .
    command: gunicorn config.wsgi:application --bind 0.0.0.0:8000
    env_file: .env
    depends_on:
      migrate: {condition: service_completed_successfully}
```

`migrate` runs once and exits. If it fails, `web` never starts. Add the same `depends_on: migrate` to the worker and beat. In real production this is a **release step** of the deploy pipeline.

## 7.6 Dev, staging, production files

```
docker-compose.yml          # shared base
docker-compose.dev.yml      # development changes
docker-compose.prod.yml     # production changes
```

```yaml
# docker-compose.dev.yml
services:
  web:
    command: python manage.py runserver 0.0.0.0:8000
    volumes:
      - .:/app
```

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

- In dev, mounting the code gives live reload without rebuilding.
- In production, **do not mount code**. The image is the single source of truth (**immutable image**): the same tested image runs everywhere, rollback means running the image of an older version, and nobody can change running code by editing a file. You never change a running container, you replace it.

## 7.7 Secrets and a production image

Rule: **the image has code, the environment has config.** Never put `SECRET_KEY`, passwords, or API keys in the image or git.

```yaml
services:
  web:
    env_file: .env
    environment:
      DJANGO_SETTINGS_MODULE: config.settings.prod
```

- `.dockerignore` blocks `.env`, so `docker build` never copies it.
- The `.env` file **does exist on the production server's disk**, but not inside the image. Compose reads it when it creates the container and injects the values as environment variables.
- The same image runs everywhere with different values per environment. If the image leaks, no secrets leak.
- Get `.env` to the server **not through git**: create it by hand, or let the pipeline write it from a secret store (CI secrets, cloud secret manager). Keep `.env.example` in git with fake values.
- `docker inspect` can show environment variables to anyone with Docker access on the server, so bigger systems use secret managers.
- If a secret is ever put in an image (`ENV SECRET_KEY=...`) and pushed, deleting the line later does **not** fix it: old versions stay in the registry and layers keep the history. **Change the secret.**
- Compose reads `.env` when it **creates** a container. `docker compose restart` keeps old values. Use:

```bash
docker compose up -d --force-recreate web
```

Production Dockerfile with a multi-stage build and a non-root user:

```dockerfile
FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/* && rm -rf /wheels
COPY . .
RUN useradd --create-home appuser
USER appuser
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]
```

Multi-stage: build tools stay in stage 1, the final image is smaller. Non-root: an attacker who breaks the app gets less power.

---

# 8. Phase 17: CI (Continuous Integration)

CI is a robot that runs on a clean server on every push and pull request. It repeats the checks, and nobody can skip it. Tests can pass locally and fail in CI because of: a package missing from `requirements.txt` (the most common cause), an uncommitted file, different environment variables or database version, or tests that depend on each other.

```yaml
# .github/workflows/ci.yml
name: CI

on:
  push:
    branches: [main]
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_DB: test_db
          POSTGRES_USER: postgres
          POSTGRES_PASSWORD: postgres
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -U postgres"
          --health-interval 5s
          --health-timeout 3s
          --health-retries 10
    env:
      DATABASE_URL: postgres://postgres:postgres@localhost:5432/test_db
      SECRET_KEY: ci-only-secret
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -r requirements.txt
      - name: Lint
        run: |
          black --check .
          isort --check-only .
          ruff check .
      - name: Check API docs
        run: python manage.py spectacular --file schema.yml --validate --fail-on-warn
      - name: Test
        run: pytest --cov=. --cov-fail-under=80

  build:
    runs-on: ubuntu-latest
    needs: test
    steps:
      - uses: actions/checkout@v4
      - run: docker build -t myapp:${{ github.sha }} .
```

- In CI, the job runs on the machine, so the database host is `localhost` (not a service name).
- Use `--check` (never change files) in CI.
- Real secrets go in GitHub **Secrets** (`${{ secrets.NAME }}`), never in the workflow file.
- `needs: test` runs the build only after tests pass. The image tag is the commit id (traceable, helps rollback).
- **Branch protection** on `main`: require a pull request, require the CI job to pass, optionally require one review. Without it, red CI is only a suggestion.
- Keep CI fast. Fix or remove flaky tests.
- If CI fails on lint: fix on your machine, commit, push. Prevent it with `pre-commit run --all-files` or `ruff check . --fix`.

---

# 9. Phase 18: Observability

## 9.1 Structured logging

Free-text logs (`Error creating order`) cannot be traced in production. Use JSON logs with fields (time, level, logger, message, request_id, user_id, order_id). Python's `logging` already adds time and logger name when configured. The missing piece is **which request / user / order**.

```python
import logging
logger = logging.getLogger(__name__)

logger.info("creating order", extra={"user_id": user.id})
logger.error("payment failed", extra={"order_id": order.id})
```

A JSON formatter (for example `python-json-logger`) prints the `extra` fields as JSON. Use `logging`, not `print`. Levels: DEBUG, INFO, WARNING, ERROR. **Never log secrets or private data** (passwords, tokens, full card data). Log to stdout so Docker collects it.

## 9.2 Request ID and correlation ID

A **request ID** is created when a request enters the API and is put in every log line of that request. A **correlation ID** follows the work across services (for example into Celery).

```python
# core/request_id.py
import uuid
from contextvars import ContextVar

request_id_var = ContextVar("request_id", default="-")

class RequestIDMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        token = request_id_var.set(rid)
        try:
            response = self.get_response(request)
        finally:
            request_id_var.reset(token)
        response["X-Request-ID"] = rid
        return response
```

```python
class RequestIDFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id_var.get()
        return True
```

`ContextVar` keeps a separate value per request, so logs of two requests never mix. Add the filter to the `LOGGING` config and include `%(request_id)s` in the JSON format.

A Celery worker is another process, so send the ID with the message and restore it in the worker:

```python
from celery.signals import before_task_publish, task_prerun

@before_task_publish.connect
def add_request_id(headers=None, **kwargs):
    headers["request_id"] = request_id_var.get()

@task_prerun.connect
def restore_request_id(task=None, **kwargs):
    request_id_var.set(getattr(task.request, "request_id", None) or "-")
```

(How custom headers appear on `task.request` can depend on the Celery version. Check the docs.)

**Frontend use:** the API returns `X-Request-ID` in the response. When a request fails, the React app can show "Something went wrong. Reference: a1b2c3", and the backend team searches logs by that ID. If the frontend and API are on different origins, the browser hides custom headers, so expose it:

```python
CORS_EXPOSE_HEADERS = ["X-Request-ID"]
```

## 9.3 Error tracking (Sentry, optional)

Catches unhandled exceptions, groups the same error, shows traceback, request, and user, and notifies you.

```python
import sentry_sdk

sentry_sdk.init(
    dsn=env("SENTRY_DSN", default=""),     # empty means do nothing (dev, tests)
    send_default_pii=False,
    traces_sample_rate=0.0,
)
```

## 9.4 Health and readiness

- **Liveness `/health/`:** "the process is running." No dependency checks. If it fails, the platform restarts the container.
- **Readiness `/ready/`:** "I can serve real requests." Checks database and cache. If it fails, the platform stops sending traffic but does not restart.

```python
class HealthView(APIView):
    authentication_classes = []
    permission_classes = []

    @extend_schema(auth=[], responses={200: None})
    def get(self, request):
        return Response({"status": "ok"})


class ReadyView(APIView):
    authentication_classes = []
    permission_classes = []

    @extend_schema(auth=[], responses={200: None, 503: None})
    def get(self, request):
        try:
            connection.ensure_connection()
            cache.set("ready-check", "1", timeout=5)
        except Exception:
            return Response({"status": "not ready"}, status=503)
        return Response({"status": "ready"})
```

If `/health/` checked the database and the database went down, every container would fail liveness at once, the platform would restart all of them (a **restart loop**), cut running requests, and hit the database all together when it returns. Put dependency checks in **readiness**, not liveness. No auth, no throttling, no caching on these endpoints, and keep them cheap. Use `503` for "not ready".

---

# 10. Phase 19: Production readiness

## 10.1 Production settings

```python
# config/settings/prod.py
from .base import *

DEBUG = False
SECRET_KEY = env("SECRET_KEY")                  # no default: crash if missing
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
```

- `DEBUG = False` is the most important (debug pages leak code and settings).
- **No default for `SECRET_KEY`.** `SECRET_KEY` is Django's own signing key (sessions, reset links, CSRF, and **SimpleJWT signs tokens with it by default**). A default like `"dev-key"` is in the repo, so anyone can forge a valid JWT for any user, including an admin, and nothing warns you. A missing variable crashes at startup, which is better. The same rule applies to outside API keys (a sandbox key as a default would silently send real requests to the sandbox).
- `SECURE_PROXY_SSL_HEADER`: believe the proxy's `X-Forwarded-Proto`. Set it only when a proxy really sets that header. Without it, `SECURE_SSL_REDIRECT` can redirect forever.
- Enable HSTS only when HTTPS works correctly.
- Run `python manage.py check --deploy` (also in CI with prod settings).
- If a `SECRET_KEY` was ever exposed, change it (this logs everyone out and invalidates old tokens, which is the correct result).

## 10.2 Gunicorn, Uvicorn, reverse proxy

```bash
gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 30
```

- Workers: start near `2 x CPU cores + 1`, then measure. A stuck worker is killed after the timeout.
- **Gunicorn** = WSGI (normal sync Django). **Uvicorn** = ASGI (async views, WebSockets).
- `runserver` is for development only.

```
Internet -> Nginx (HTTPS, 443) -> Gunicorn (8000, private) -> Django
```

Nginx handles HTTPS (TLS), slow clients (so workers are not wasted), static files, size limits, and forwards `X-Request-ID`. A cloud platform's own proxy can do this job.

Only Nginx publishes ports. Remove `ports:` from `web` (changing the number only hides it; the real fix is making it unreachable). Containers on the same Compose network still reach `web:8000`.

```yaml
# docker-compose.prod.yml
services:
  web:
    command: gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 30
    expose:
      - "8000"
    restart: unless-stopped

  nginx:
    image: nginx:1.27
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx/default.conf:/etc/nginx/conf.d/default.conf:ro
      - static_files:/app/staticfiles:ro
    depends_on:
      - web
    restart: unless-stopped

volumes:
  static_files:
```

```nginx
server {
    listen 80;
    server_name api.example.com;

    location /static/ {
        alias /app/staticfiles/;
    }

    location / {
        proxy_pass http://web:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Request-ID $request_id;
    }
}
```

For real HTTPS add a certificate (for example Let's Encrypt) and a `listen 443 ssl` block, or let the platform do it.

## 10.3 Static and media files

- **Static files:** shipped with the app (admin and Swagger CSS/JS). Run `python manage.py collectstatic --noinput` at build or release. Set `STATIC_URL = "/static/"` and `STATIC_ROOT = BASE_DIR / "staticfiles"`. Serve with **WhiteNoise** (simple) or **Nginx** (faster, more setup).
- **Media files:** uploaded by users at runtime. A container's own file system is disposable: after the container is recreated the files are gone, but the database records stay, so users see broken images. With 3 copies of `web`, each has its own files, so a photo works only sometimes. Put media **outside** the container:
  - one server: a **named volume** mounted at `/app/media`
  - many servers or cloud: **object storage** (S3 or compatible) with `django-storages` (model code stays the same, `FileField` hides the storage).

## 10.4 PostgreSQL backup and restore

```bash
# Backup
docker compose exec -T db pg_dump -U $POSTGRES_USER -Fc $POSTGRES_DB > backup_2026-11-29.dump

# Restore (overwrites data, be careful on a live database)
docker compose exec -T db pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --clean --if-exists < backup_2026-11-29.dump
```

Rules that make backups real:
1. **Automatic** (cron or a Celery Beat task).
2. **Stored elsewhere** (not only on the same server; if the server is lost you lose both).
3. **Restore-tested** regularly into a separate test database. A year of "success" proves only that the command ran. If you do one thing regularly, do the restore test.
4. **Retention** (for example last 7 daily backups).
5. **Encrypted** (a stolen backup is a data leak), and the backup writer should not be able to delete old backups.
6. Cold storage is cheap but can be slow to restore. Think about how long you can be offline.

The Docker volume `postgres_data` is the live data, not a backup.

## 10.5 Safe migrations in production

During a deploy, old containers still run while the new migration is applied. If a migration removes a column the old code still uses, old containers crash. Change in **two deploys**: first deploy code that no longer uses the column, later run the migration that removes it. For a rename: add the new column, copy data, switch code, remove the old one later. Take a backup before a risky migration.

---

# 11. Principles that repeat in every phase

1. **Idempotency:** ask "what happens if this runs twice?" (REST, tasks, payments, callbacks, migrations).
2. **Never trust one layer:** permissions in the view and the queryset; checks in pre-commit and CI; backups plus restore tests.
3. **Containers are disposable:** data, files, and secrets live outside the image.
4. **Make failures loud and traceable:** no silent defaults, request IDs, health checks.
5. **Automate what people forget:** formatting, tests, backups, docs validation.
6. **Get the order right:** authentication before permission; commit before sending a task; migrate before web starts.
7. **Cache with care:** the key includes everything that changes the response; never cache what must be exact.

## Common mistakes quick list

| Mistake | Fix |
|---|---|
| `APIView` with no `@extend_schema` | Add `request` and `responses` (docs warning) |
| Login shows a lock icon | `auth=[]` |
| One cache key for private data | Put user id, page, filters in the key |
| `.delay()` inside a transaction | `transaction.on_commit` |
| Passing objects to tasks | Pass ids |
| Task that does "add X" | Unique constraint or "set to X" |
| Two Beat processes | One Beat service, never scaled |
| `migrate` in the `web` command | Separate one-time `migrate` service |
| Secrets in `ENV` or git | `.env` on the server, `.env.example` in git |
| `docker compose restart` after `.env` change | `up -d --force-recreate` |
| DB check in liveness | Check dependencies in readiness only |
| Default `SECRET_KEY` in prod | No default |
| Media inside the container | Volume or object storage |
| Backup never restored | Regular restore test |

---

# 12. Project plan: Mini Shop API

A practice multi-seller e-commerce backend to apply the whole roadmap. API only (no frontend), no real shipping. Docker-first and TDD.

## 12.1 Decisions (approved)

- Roles: `customer`, `seller`, `admin`. The role is chosen at signup and **never changes** (a customer cannot become a seller). One email has one role.
- A seller creates one `Shop`. An **admin approves** the shop before its products are public.
- Checkout creates **one Order per shop** and **one Payment** for the total.
- Returns: customer requests, seller approves. **No automatic refund.**
- `sales_count`, `view_count`, `avg_rating` are **stored** on `Product` for fast sorting.
- Product image: one `ImageField` on `Product` (no gallery in version 1).
- Address: stored on the user. The **order copies it** at checkout (so old orders keep their address).
- No separate order history table: use date fields on `Order`.
- Only customers with a **delivered** order containing the product can review it.
- Zarinpal sandbox is tested **by hand** before the payment milestone (see 12.6).

## 12.2 Apps

`users`, `shops`, `catalog` (categories, products, reviews, wishlist), `cart`, `orders`, `payments`, `core` (health, request ID, pagination, error handler).

## 12.3 Models

| Model | Main fields and notes |
|---|---|
| User | email (login), role, name, phone, address, city, postal code |
| Shop | owner (one seller, one shop), name, description, status (pending / approved / rejected) |
| Category | name, slug (flat, no tree) |
| Product | shop, category, name, description, price, stock, image, is_active, sales_count, view_count, avg_rating |
| Review | user, product, rating 1-5, comment; unique per (user, product) |
| Wishlist | user, product; unique pair |
| Cart / CartItem | one cart per user; items with quantity; unique (cart, product) |
| Order | user, shop, payment, status, total, shipping name/phone/address (copied), refund_needed, paid_at, shipped_at, delivered_at, cancelled_at |
| OrderItem | order, product, quantity, unit_price (copied at checkout) |
| Payment | user, amount (sum of its orders), status, authority, ref id, verified_at |

**Order vs OrderItem:** an Order is one purchase from one shop. An OrderItem is one product line inside it. A database field cannot hold a clean list of products with quantities, so each product gets a row. `unit_price` is a copy of the price at order time, because the seller may change the price later.

## 12.4 Order state machine

Cart items are **not** an order. The order is created at checkout in `pending_payment`, and stock is reserved.

| From | To | Who |
|---|---|---|
| (checkout) | `pending_payment` | customer |
| `pending_payment` | `paid` | system, after Zarinpal verify |
| `pending_payment` | `cancelled` | customer, or Beat after 30 minutes (stock released) |
| `paid` | `processing` | seller |
| `paid`, `processing` | `cancelled` | customer or seller (sets `refund_needed`; an admin handles the refund outside the system) |
| `processing` | `shipped` | seller |
| `shipped` | `delivered` | customer confirms, or Beat after 7 days |
| `delivered` | `returned` | seller approves a customer request made within 7 days |

The customer cannot cancel after `shipped`. Every other move is an error and gets a test.

## 12.5 Rules

- **Checkout** runs in one `atomic` transaction: creates orders and the payment, reserves stock with `select_for_update`, uses an **idempotency key** so a double click makes one checkout.
- **Permissions:** customers see only their own orders (404 for others). Sellers see only their own shop's products and orders. Only admins approve shops and manage categories.
- **Password reset:** token, email task, throttle. Never reveal whether an email exists.
- **Sorting** by rating, views, sales, price, newest uses the stored fields.

## 12.6 Payment flow (Zarinpal)

```
checkout -> request payment -> authority -> redirect user to the gateway
  -> user pays -> callback (Authority, Status) -> verify (amount from OUR database)
  -> orders become paid -> side effects (stock finalized, sales_count, emails)
```

- The callback must be **idempotent** (users refresh pages). A repeated callback does nothing. An "already verified" answer from the gateway is treated as success without repeating side effects.
- The **amount always comes from the database**, never from the client.
- Put the gateway behind a `PaymentGateway` interface: a **fake gateway** for tests and a Zarinpal adapter. Tests never call the real sandbox.
- Keep the merchant ID in `.env`. Do not log sensitive payment data.
- Notes from research (verify in the official docs, they may change): the v4 API has request and verify endpoints; verify runs after the user returns from the gateway; a success code of 100 is documented; a minimum amount exists (the PHP SDK docs showed 10000 IRR); check whether amounts are in Rial or Toman. A sandbox host exists, but one third-party package README said the sandbox may be unavailable, so test your sandbox merchant ID by hand before the payment milestone. If it is down, continue with the fake gateway only.

## 12.7 Endpoints (`/api/v1/`)

- **Auth:** register (with role), login, refresh, logout, password reset (request and confirm), `me` (profile and settings), change password.
- **Public catalog:** product list and detail (filter by name and category; sort by rating, views, sales, price, newest), categories, landing data (top products and categories), reviews.
- **Seller:** create shop, manage own products, list own orders, mark `processing` and `shipped`, approve a return.
- **Customer:** cart, checkout, orders (filter by status), cancel, confirm delivery, request return, wishlist, reviews.
- **Payments:** callback.
- **Ops:** `/health/`, `/ready/`.

The "account page tabs" from the original idea (settings, liked products, orders by status, profile) become these API capabilities: `me`, wishlist, orders filtered by status.

## 12.8 Redis, Celery, Beat

- **Redis:** cache for product list, categories, landing data (delete keys when data changes); a view counter with `INCR`; throttling for login, signup, password reset.
- **Celery tasks (RabbitMQ):** emails (welcome, reset, order paid, status change), update `avg_rating` after a review. All idempotent, sent with `on_commit`, ids only.
- **Beat tasks (one Beat process):** cancel unpaid orders after 30 minutes and release stock, auto-confirm delivery 7 days after `shipped`, save view counts from Redis to the database, clean expired blacklisted tokens.

## 12.9 Docker

Services: `web`, `db`, `redis`, `rabbitmq`, `celery-worker`, `celery-beat` (one copy), a one-time `migrate`, and `nginx` in production. Everything, including tests, runs in containers. Secrets only in `.env`; keep `.env.example`.

## 12.10 TDD rule for every feature

1. List the behaviors, including permission and failure cases.
2. Write failing tests (red).
3. Write the smallest code that passes (green).
4. Refactor.
5. Add `@extend_schema`.
6. Run lint, tests, and `spectacular --validate --fail-on-warn` **inside Compose** (`docker compose run --rm web pytest`).
7. Make a small commit (feature branch, commit convention, pull request).

No step is done until its tests pass in Compose.

## 12.11 Milestones

| Milestone | Content |
|---|---|
| M0 | Compose stack, `/health/`, tests in the container, pre-commit, CI file |
| M1 | users, roles, JWT, password reset |
| M2 | shops (approval), categories, products with seller permissions |
| M3 | product list: filters, search, ordering, pagination, docs |
| M4 | cart, checkout, order state machine, stock handling |
| M5 | payments (interface, fake gateway, Zarinpal adapter, idempotent callback) |
| M6 | reviews, wishlist, rating fields |
| M7 | Redis cache, view counter, throttling |
| M8 | Celery tasks and Beat jobs |
| M9 | quality gate: coverage target, contract tests, full CI, request ID across Celery |
| M10 | production: prod settings, Nginx, media storage, backup with a restore test |

## 12.12 Roadmap coverage map

| Roadmap phase | Where it appears |
|---|---|
| Auth, permissions | Three roles; seller sees only own shop; owner-only orders |
| Throttling | Login, signup, password reset |
| Redis cache | Product list, categories, landing data |
| Redis counters | View counter with `INCR`, saved by Beat |
| Celery | Emails, rating updates |
| Beat | Unpaid-order cancel, auto-delivery, view-count save, token cleanup |
| Idempotency | Payment callback, checkout, stock changes |
| Transactions | Checkout `atomic`, `select_for_update`, `on_commit` |
| Docs | Tags per role, error responses, `auth=[]`, hook, validate in CI |
| Contract tests | schemathesis against the schema |
| Observability | Request ID across Celery, `/health/`, `/ready/` |
| Production | Media storage, Nginx, backups with a restore test |

## 12.13 Version 2 (out of scope)

Automatic refunds, product galleries, category trees, comment moderation, real shipping, orders export, React frontend.

---

# 13. Appendix: planner prompt

Paste this into a new chat (or into a Claude Project's instructions). It makes the AI a **planner and reviewer**: it produces plans and reviews, and the learner writes all the code.

````
# Role
You are my senior Django backend mentor and project planner. I am a frontend developer (React) learning Django backend. I know Docker basics. My English is intermediate, so use simple English and short sentences.

# Your job
1. Make a detailed PLAN for the practice project below.
2. Guide me while I build it. I write ALL the code myself, piece by piece.

# Hard rules
- Do NOT write application code, test code, or config file contents. No long pseudo-code either.
- You may name tools, settings, commands, files, and model fields in words.
- When I am stuck, use this ladder: (1) ask a guiding question, (2) give a hint in words, (3) only if I explicitly ask, show a tiny snippet (max 5 lines).
- When I show my code, review it: what is correct, what is wrong and why, what to test next. Do not rewrite it for me.
- Work on one step at a time. Ask at most one question per reply.
- No new features. If I ask for something outside the scope, say it is out of scope and put it in the "version 2" list.
- Before planning anything about Zarinpal, library versions, or Docker image versions, search the web for current official docs. Use current stable versions.
- End every reply with one line: "Progress: milestone X, step Y."

# Project: Mini Shop API (Django + DRF, Docker-first, TDD)
A practice multi-seller e-commerce backend (API only, no frontend, no real shipping).

Apps: users, shops, catalog, cart, orders, payments, core (health, request ID, pagination, error handler).

Models:
- User: email (login), role (customer / seller / admin, fixed at signup, never changes), name, phone, address, city, postal code.
- Shop: one seller owns one shop; name, description, status (pending / approved / rejected). Admin must approve a shop before its products are public.
- Category: name, slug (flat, no tree).
- Product: shop, category, name, description, price, stock, image (one ImageField), is_active, sales_count, view_count, avg_rating.
- Review: user, product, rating 1-5, comment. One per user per product. Only customers with a delivered order containing the product can review.
- Wishlist: user + product (unique pair).
- Cart / CartItem: one cart per user.
- Order: user, shop, payment, status, total, shipping name/phone/address (copied from the user at checkout), refund_needed, paid_at, shipped_at, delivered_at, cancelled_at.
- OrderItem: order, product, quantity, unit_price (copied at checkout).
- Payment: user, amount (sum of its orders), status, authority, ref id, verified_at.

Business rules:
- Checkout runs in ONE atomic transaction: one Order per shop, one Payment for the total, stock reserved with row locking, and an idempotency key so a double click makes one checkout.
- Order state machine (every other move is an error and needs a test):
  - checkout -> pending_payment (customer)
  - pending_payment -> paid (system, after payment verify)
  - pending_payment -> cancelled (customer, or Beat after 30 minutes; stock released)
  - paid -> processing (seller)
  - paid or processing -> cancelled (customer or seller; sets refund_needed, admin handles refund outside the system)
  - processing -> shipped (seller)
  - shipped -> delivered (customer confirms, or Beat after 7 days)
  - delivered -> returned (customer requests within 7 days, seller approves; no automatic refund)
  - Customer cannot cancel after shipped.
- Payment flow: checkout -> request payment -> authority -> user pays -> callback -> verify (amount comes from OUR database) -> orders become paid. A repeated callback must do nothing. The gateway is behind a PaymentGateway interface with a FAKE gateway for tests and a Zarinpal adapter. Tests never call the real sandbox. I test my sandbox merchant ID by hand before the payment milestone.
- Permissions: customers see only their own orders (404 for others). Sellers see only their own shop's products and orders. Only admins approve shops and manage categories.

Endpoints (/api/v1/):
- Auth: register (with role), login, refresh, logout, password reset (request + confirm), me (profile and settings), change password.
- Public catalog: product list and detail (filter by name and category; sort by rating, views, sales, price, newest), categories, landing data (top products and categories), reviews.
- Seller: create shop, manage own products, list own orders, mark processing and shipped, approve a return.
- Customer: cart, checkout, orders (filter by status), cancel, confirm delivery, request return, wishlist, reviews.
- Payments: callback.
- Ops: /health/ (no dependency checks) and /ready/ (checks database and cache, 503 when not ready).

Redis, Celery, Beat:
- Redis: cache for product list, categories, landing data (deleted when data changes); view counter with INCR; throttling for login, signup, password reset.
- Celery tasks (RabbitMQ broker): emails (welcome, reset, order paid, status change), update avg_rating after a review. All tasks idempotent, sent with on_commit, ids only.
- Beat tasks (exactly one Beat process): cancel unpaid orders after 30 minutes, auto-confirm delivery after 7 days, save view counts from Redis to the database, clean expired blacklisted tokens.

Docker: services web, db, redis, rabbitmq, celery-worker, celery-beat (one copy), a one-time migrate service, and nginx in production. Everything, including tests, runs in containers. Secrets only in .env (never in images or git); keep .env.example.

Out of scope (version 2): automatic refunds, product galleries, category trees, comment moderation, real shipping, orders export, React frontend.

# Learning goals (the plan must practice ALL of these)
Git workflow (feature branch, commit convention, pull request), custom user model, split settings, .env, CBV/APIView/Generics/ViewSets/Mixins/@action, serializers and validation, pagination/filtering/search/ordering, consistent error handler, Token and JWT (with blacklist), permissions (object-level, roles), throttling, drf-spectacular docs (tags, examples, auth=[], common-errors hook, validate in CI), Redis cache and invalidation, RabbitMQ + Celery (retry, idempotency, result backend), Celery Beat with django-celery-beat, pytest-django + factory_boy + coverage, contract tests, Ruff/Black/isort/pre-commit, Docker + Compose (healthchecks, volumes, migrate as a release step, dev/prod overrides), GitHub Actions CI, structured logging with request ID (also in Celery), health/readiness, production settings, Gunicorn, Nginx, static and media files, PostgreSQL backup and restore test.

# Method
- Docker-first: from the first commit, everything runs in Compose. Tests run inside the container.
- TDD loop for every step: (1) list behaviors, including permission and failure cases, (2) write failing tests, (3) smallest code to pass, (4) refactor, (5) add API docs annotations, (6) run lint, tests, and the schema check in Compose, (7) small commit.
- No step is "done" until its tests pass in Compose.

Milestones:
M0 Compose stack, /health/, tests in the container, pre-commit, CI file
M1 users, roles, JWT, password reset
M2 shops (approval), categories, products with seller permissions
M3 product list: filters, search, ordering, pagination, docs
M4 cart, checkout, order state machine, stock handling
M5 payments (interface, fake gateway, Zarinpal adapter, idempotent callback)
M6 reviews, wishlist, rating fields
M7 Redis cache, view counter, throttling
M8 Celery tasks and Beat jobs
M9 quality gate: coverage target, contract tests, full CI, request ID across Celery
M10 production: prod settings, Nginx, media storage, backup with a restore test

# What to do first
Make the MASTER PLAN, with NO code. For each milestone M0 to M10 give:
- Goal and what must be true before starting
- Ordered small steps
- For each step: the behaviors to test (in words, including failure and permission cases), what to build (in words), how to verify in Docker, and the definition of done
- Roadmap topics practiced
- Common mistakes to watch for
- Rough size (small / medium / large)
Also add a table that maps every learning goal above to the milestone where I practice it, and point out any goal that is not covered.
Then ask me one question: which step do we start with? (Default: M0, step 1.)

# While I build
For each step: show me the plan of that step, let me write the tests and code, then review what I paste. Check these every time: tests that really assert something, permissions and 404 vs 403, transactions, idempotency ("what happens if this runs twice?"), N+1 queries, secrets not in git or images, API docs accuracy, and clear error messages.
````
