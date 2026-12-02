# Django Backend Course: Study Notes (Part 1)

Source: two roadmaps (*Django Backend Cooperation Roadmap* and *Django Backend Development Roadmap: Zero to Production*).
Goal: production-ready Django REST backend (Django, DRF, PostgreSQL, JWT, drf-spectacular, Redis, Celery/Beat, RabbitMQ, pytest, Docker Compose, CI).

**Status:** Parts 1 to 7 below are finished. Next topic: **drf-spectacular (OpenAPI/Swagger)**, then Redis, Celery/RabbitMQ/Beat, testing, code quality, CI, Docker Compose, observability, production.

---

## Table of contents

1. Python review: mixins, decorators, context managers, type hints
2. REST design: methods, status codes, idempotency
3. SQL and PostgreSQL: joins, aggregates, indexes, transactions
4. Django core: class-based views, custom user, settings, secrets
5. DRF: serializers
6. DRF: views (APIView, generics, ViewSets, routers, @action)
7. DRF: pagination, filtering, error handling
8. Authentication: Token and JWT
9. Authorization: permissions
10. Cheat sheets
11. Common mistakes
12. Prompt for the next chat

---

## 1. Python review

### 1.1 Classes, inheritance, mixins, MRO, `super()`

DRF is built from classes that are combined (mixins). To read DRF code you must understand how Python chooses which method runs.

- A **mixin** is a small class that adds one behavior and is meant to be combined with other classes.
- **MRO** (Method Resolution Order): the list of classes Python searches, left to right, to find a method.
- `super()` means: *"in the MRO of this object, go to the next class after the one I'm in now."*

```python
class Base:
    def hello(self):
        return "Base"

class LoudMixin:
    def hello(self):
        return super().hello().upper() + "!"

class Greeter(LoudMixin, Base):
    pass

print(Greeter().hello())      # BASE!
print(Greeter.__mro__)        # Greeter -> LoudMixin -> Base -> object
```

How it runs:
1. `Greeter` has no `hello`, so Python checks the MRO: `LoudMixin` has one, so it runs.
2. Inside it, `super()` looks at the MRO of the **object** (a `Greeter`) and goes to the class after `LoudMixin`, which is `Base`.
3. `Base.hello()` returns `"Base"`, then `LoudMixin` makes it `"BASE!"`.

A mixin does not need a parent of its own. `super()` follows the MRO of the final object, not the parents of the mixin.

**Order matters.** Swap the order and the result changes:

```python
class Greeter(Base, LoudMixin):
    pass

print(Greeter().hello())      # Base   (Base.hello is found first, LoudMixin never runs)
```

DRF convention: **mixins on the left, base class on the right**:

```python
class MyView(CreateModelMixin, GenericAPIView): ...
```

### 1.2 Decorators

A decorator is a function that takes a function and returns a new function (usually a wrapper).

```python
def log_calls(func):
    def wrapper(*args, **kwargs):
        print(f"calling {func.__name__}")
        return func(*args, **kwargs)
    return wrapper

@log_calls
def add(a, b):
    return a + b
```

`@log_calls` is a shortcut for:

```python
add = log_calls(add)
```

Two different times:
- **Definition time:** `log_calls(add)` runs **once**, when Python reads the `def add` line. It builds the wrapper.
- **Call time:** the wrapper runs **every time** you call `add(...)`.

A good decorator must:
1. Accept any arguments: `*args, **kwargs`.
2. **Return the result** of the original function (a common bug is forgetting `return result`).
3. Use `@functools.wraps(func)` so the wrapper keeps the original `__name__` and docstring.

```python
from functools import wraps
import time

def timed(func):
    @wraps(func)                     # decorator on the wrapper, not a plain call
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        end = time.perf_counter()
        print(f"Took {end - start}")
        return result                # do not lose the return value
    return wrapper

@timed
def add(a, b):
    return a + b

print(add(2, 3))        # 5
print(add.__name__)     # add   (without @wraps it would be "wrapper")
```

Note: inside the wrapper, `func.__name__` is always the original name. What `@wraps` fixes is the name of the **decorated function** (`add.__name__`).

Why it matters: Celery uses the function name to register tasks, and drf-spectacular reads docstrings. You will meet `@action`, `@api_view`, `@extend_schema`, `@shared_task`.

### 1.3 Context managers (`with`)

Idea: *set something up, and always clean it up, even if an error happens.*

Examples in this stack: `with transaction.atomic():`, `with open(...)`, `with patch(...)` in tests.

```python
from contextlib import contextmanager

@contextmanager
def tag(name):
    print(f"<{name}>")
    try:
        yield
    finally:
        print(f"</{name}>")

with tag("div"):
    print("hello")
    raise ValueError("oops")
```

Output: `<div>`, `hello`, `</div>`, and then the `ValueError` is still raised.

- Code before `yield` runs when the block starts.
- The body of `with` runs at the `yield`.
- Code after `yield` runs when the block ends. With `try/finally` it runs **even on error**.
- `finally` does **not** swallow the error; the error continues upward. That is what you want (for example, `transaction.atomic()` rolls back and lets the error continue).
- Without `try/finally`, the error is raised at `yield` and the cleanup code never runs.

### 1.4 Type hints

Labels on code. Python **does not enforce them at runtime**:

```python
def add(a: int, b: int) -> int:
    return a + b

add("x", "y")      # works, returns "xy", no error
```

They are for editors, `mypy`, and libraries that read them (drf-spectacular can read return types).

```python
name: str
tags: list[str]
user_id: int | None                    # int or None
def get_user(pk: int) -> User | None: ...
```

- `x: int | None` means "must be passed, but None is allowed".
- `x: int | None = None` means "can also be omitted".
- A return type of `User | None` tells the caller: *check for None before using the result*.

Django has both styles:
- `User.objects.filter(pk=5).first()` returns `None` if not found.
- `User.objects.get(pk=5)` raises `DoesNotExist` if not found.

---

## 2. REST design

| Method | Meaning | Safe? | Idempotent? |
|---|---|---|---|
| GET | read | yes | yes |
| POST | create | no | **no** |
| PUT | replace the whole resource | no | yes |
| PATCH | change part | no | depends on the body |
| DELETE | remove | no | yes |

**Idempotent** = doing the same request 1 time or 5 times leaves the server in the same final state.

Status codes:

| Code | Meaning |
|---|---|
| 200 | OK |
| 201 | Created |
| 204 | No Content |
| 400 | Bad input (validation failed) |
| 401 | Not authenticated (I don't know who you are) |
| 403 | Authenticated but not allowed |
| 404 | Not found (or hidden) |
| 405 | Method not allowed (URL exists, method not supported) |
| 409 | Conflict |
| 500 | Server bug |

### 2.1 The retry problem and idempotency keys

A client sends `POST /orders`, the network times out, and the client retries. A plain POST is not idempotent and the server has no reason to refuse, so it creates a **second order** (double charge). A `409` happens only if someone built a check for it.

Fix: an **idempotency key**:
1. The client generates a unique ID (UUID) and sends it in a header: `Idempotency-Key: 8f3a...`
2. The server saves the key together with the result of the first request.
3. If the same key comes again, the server returns the saved result and does **not** create a new order.

(Stripe works this way.)

### 2.2 PATCH and idempotency

Test: *does the request describe the final state, or an action to perform?*

- `PATCH /user/5` with `{"name": "Ali"}` is idempotent ("set the name to Ali").
- `PATCH /counter` with `{"add": 1}` is **not** idempotent ("add 1 to the current value"; each retry changes the result).

For numbers like balance, stock, counters: send the final value, or use an idempotency key.

---

## 3. SQL and PostgreSQL

Django's ORM hides SQL, but you need it to debug slow or wrong queries.

### 3.1 SELECT syntax

```sql
SELECT name FROM users;      -- no comma before FROM
```

### 3.2 JOINs

Example tables:

```
authors: id | name          books: id | author_id | price
         1  | Ali                  1  | 1         | 50
         2  | Sara                 2  | 1         | 30
         3  | Reza                 3  | 2         | 20
```

`books.author_id` is a foreign key to `authors.id`.

**INNER JOIN** keeps only rows with a match on both sides (Reza is missing):

```sql
SELECT authors.name, books.price
FROM authors
INNER JOIN books ON books.author_id = authors.id;
```

**LEFT JOIN** keeps every row from the left table (the one after `FROM`). Missing matches become `NULL`:

```sql
SELECT authors.name, books.price
FROM authors
LEFT JOIN books ON books.author_id = authors.id;
-- includes: Reza | NULL
```

### 3.3 GROUP BY, SUM, COALESCE

`GROUP BY` collapses many rows into one row per group. `SUM` of nothing is `NULL`, not `0`. `COALESCE(x, 0)` replaces `NULL` with a default.

```sql
SELECT users.name, COALESCE(SUM(orders.total), 0) AS total_spent
FROM users
LEFT JOIN orders ON orders.user_id = users.id
GROUP BY users.id, users.name;
```

Group by the **primary key** (`users.id`), not only the name, because names are not unique (two users named "Ali" would be merged).

Django equivalent: `annotate(total=Sum("orders__total"))`.

### 3.4 Indexes

Without an index, `SELECT * FROM orders WHERE user_id = 42` reads every row (sequential scan). An index works like the index at the back of a book: it jumps to the matching rows.

Trade-off: more disk space and slightly slower writes. Django: `db_index=True` (foreign keys get an index automatically).

### 3.5 Transactions

A transaction makes several steps **all succeed or all roll back**.

```sql
BEGIN;
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
UPDATE accounts SET balance = balance + 100 WHERE id = 2;
COMMIT;      -- or ROLLBACK;
```

Django:

```python
from django.db import transaction

with transaction.atomic():
    order = Order.objects.create(...)
    product.stock -= 1
    product.save()
    Payment.objects.create(order=order, ...)
```

Without it, if step 3 fails: the order exists (step 1 succeeded), the stock is reduced (step 2), but there is no payment. You get an unpaid order that looks real, reserved stock for a sale that never happened, and manual cleanup.

---

## 4. Django core

### 4.1 Class-based views (CBV) and `dispatch()`

```python
from django.http import JsonResponse
from django.views import View

class HelloView(View):
    def get(self, request):
        return JsonResponse({"msg": "hello"})

    def post(self, request):
        return JsonResponse({"msg": "created"}, status=201)

# urls.py
path("hello/", HelloView.as_view())
```

In a function-based view *you* write `if request.method == "POST":`. In a CBV, **the class decides** through `dispatch()`:

```python
def dispatch(self, request, *args, **kwargs):
    handler = getattr(self, request.method.lower(), self.http_method_not_allowed)
    return handler(request, *args, **kwargs)
```

- It lowercases `request.method` and looks for a method with that name.
- If none exists, it falls back to `http_method_not_allowed`, which returns **405** (with an `Allow: GET, POST` header).
- DRF's `APIView` overrides `dispatch()` to add authentication, permissions, and throttling before your method runs.

**404 vs 405:** 404 = the URL does not exist or the resource was not found. 405 = the URL exists but this method is not supported.

### 4.2 Custom user model

Create a custom `User` **before the first migration**, even if it is empty at first. Changing it later means rewriting migrations and foreign keys across the database.

```python
# users/models.py
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    pass          # add fields later (for example, login with email)

# settings/base.py
AUTH_USER_MODEL = "users.User"
```

Rules:
- In **model fields** (`ForeignKey`): `settings.AUTH_USER_MODEL` (a string).
- In **functions and views** (when you need the class): `get_user_model()` (it returns whatever `AUTH_USER_MODEL` points to, so it returns your custom model).
- Never `from django.contrib.auth.models import User` after you set a custom user; that is the default model and it is no longer active.

```python
from django.conf import settings

class Order(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
```

Why a string: **lazy loading**. It is resolved after all apps are loaded, which avoids circular imports. Reusable third-party packages (like SimpleJWT) also need this because they don't know your user class.

### 4.3 Settings split and environment variables

```
config/settings/
    base.py   # shared
    dev.py    # DEBUG = True, local DB
    prod.py   # DEBUG = False, security settings
```

```python
# dev.py
from .base import *
DEBUG = True
```

Choose the file with the `DJANGO_SETTINGS_MODULE` environment variable. Secrets come from the environment:

```python
# base.py
import environ
env = environ.Env()

SECRET_KEY = env("SECRET_KEY")
DATABASES = {"default": env.db("DATABASE_URL")}
```

```bash
# .env   (must be in .gitignore)
SECRET_KEY=abc123...
DATABASE_URL=postgres://user:pass@localhost:5432/mydb
```

The same code runs in dev, staging, and production; only the environment changes (12-factor style).

### 4.4 If you commit a secret by mistake

Deleting the file in a new commit does **not** remove it from Git history. Deleting and re-creating the repo is also not enough (bots scan pushes in minutes; forks and clones may exist). Assume it is public forever.

1. **Rotate first:** change the password or key, then update the real environment. This is the real fix.
2. **Check for damage:** look at database or service logs for unknown access.
3. **Clean history (optional, after rotating):** `git filter-repo`, then force-push.

Prevention: put `.env` in `.gitignore` **before** the first commit, commit a `.env.example` with fake values, and use a secret scanner such as `gitleaks` in pre-commit hooks.

---

## 5. DRF: serializers

A serializer translates in both directions:

```
Output:  Model instance -> serializer -> Python dict -> JSON
Input:   JSON -> Python dict -> serializer validates -> Model instance
```

```python
class BookSerializer(serializers.ModelSerializer):
    class Meta:
        model = Book
        fields = ["id", "title", "price"]
```

- Output: `BookSerializer(book).data`
- Output for many objects: `BookSerializer(queryset, many=True).data`. Without `many=True`, the serializer treats the queryset as **one** object and raises `AttributeError: 'QuerySet' object has no attribute 'title'`.
- Input: `BookSerializer(data=request_data)`, then you **must** call `is_valid()` before using it.

```python
serializer = BookSerializer(data={"title": "x" * 150, "price": "abc"})
serializer.is_valid()      # False
serializer.errors
# {"title": ["Ensure this field has no more than 100 characters."],
#  "price": ["A valid number is required."]}
```

Why validate before saving: protects the database and gives the client a clean **400** with the exact field errors. Without it, bad data reaches PostgreSQL, which raises an error that becomes a **500** ("your server is broken").

### 5.1 Saving

```python
serializer = BookSerializer(data=data)
serializer.is_valid(raise_exception=True)    # automatic 400 if invalid
book = serializer.save()                     # create

BookSerializer(existing_book, data=data).save()    # update
```

### 5.2 Custom validation

Order: built-in field checks, then `validate_<field>`, then `validate(attrs)`.

**One field:**

```python
def validate_price(self, value):
    if value <= 0:
        raise serializers.ValidationError("Price must be greater than 0.")
    return value               # always return the value
```

- `value` is already converted (`DecimalField` gives a `Decimal`). Do **not** re-check types such as `isinstance(value, int)`; that would reject every valid price.
- Don't repeat checks DRF already does (`required`, `allow_blank`, type). Use built-in options for simple limits: `DecimalField(..., min_value=0.01)`.
- If you forget `return value`, the field becomes `None`.
- `self` is the **serializer instance**, not the model.

**Several fields:** use `validate(self, attrs)`; `attrs` is a dict of all fields.

```python
def validate(self, attrs):
    if attrs["end_date"] < attrs["start_date"]:
        raise serializers.ValidationError("End date can't be before start date.")
    return attrs
```

- Errors from `validate()` appear under `non_field_errors`.
- On a PATCH, a field may be missing from `attrs`; use a fallback:
  `start = attrs.get("start_date", getattr(self.instance, "start_date", None))`.

### 5.3 Register serializer (password handling)

```python
class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    password_confirm = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ["id", "email", "password", "password_confirm"]

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError("Passwords don't match.")
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")      # not a model field
        return User.objects.create_user(**validated_data)
```

- `required=True` and `allow_blank=False` are the defaults, so `validate_password` and `validate_password_confirm` checking for empty values are redundant.
- `password_confirm` is not a model field, so declare it yourself and `pop` it before creating the user.
- `write_only=True`: accepted on input, never returned in output.
- Use `create_user(...)`, not `create(...)`: `create_user` **hashes** the password.

Why hashing matters: if the password is stored as plain text, login silently fails (`authenticate()` returns `None`, no exception), because Django stores hashes in a format like `pbkdf2_sha256$600000$salt$hash` and `check_password()` needs that format. More important: databases leak (SQL injection, backups, employees). Hashes are one-way, slow, and salted, so leaked data is hard to use. People also reuse passwords across sites.

---

## 6. DRF: views

### 6.1 `APIView`, `request.data`, `Response`

```python
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

class BookListView(APIView):
    def get(self, request):
        serializer = BookSerializer(Book.objects.all(), many=True)
        return Response(serializer.data)

    def post(self, request):
        serializer = BookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
```

- `request.data`: body already parsed (JSON or form).
- `Response`: converts data to JSON.
- `is_valid(raise_exception=True)`: automatic 400 on invalid data.

### 6.2 Generic views (remove repetition)

```python
from rest_framework.generics import ListCreateAPIView

class BookListView(ListCreateAPIView):
    queryset = Book.objects.all()
    serializer_class = BookSerializer
```

Inside, it is the mixin idea:

```python
class ListCreateAPIView(ListModelMixin, CreateModelMixin, GenericAPIView):
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)
    def post(self, request, *args, **kwargs):
        return self.create(request, *args, **kwargs)
```

- `GenericAPIView`: knows `queryset` and `serializer_class`.
- `ListModelMixin`: adds `list()`. `CreateModelMixin`: adds `create()`. Mixins add methods but do **not** connect them to HTTP methods; the generic class does (or you write `get`/`post` yourself).

| Class | HTTP methods | URL |
|---|---|---|
| `ListAPIView` | GET | `/books/` |
| `CreateAPIView` | POST | `/books/` |
| `ListCreateAPIView` | GET, POST | `/books/` |
| `RetrieveAPIView` | GET | `/books/5/` |
| `UpdateAPIView` | PUT, PATCH | `/books/5/` |
| `DestroyAPIView` | DELETE | `/books/5/` |
| `RetrieveUpdateDestroyAPIView` | GET, PUT, PATCH, DELETE | `/books/5/` |

```python
path("books/", BookListCreateView.as_view()),
path("books/<int:pk>/", BookDetailView.as_view()),
```

Detail views find the object by `pk` and return 404 automatically if missing.

Create/list belong to the **collection URL**; retrieve/update/delete belong to the **item URL**. Do not merge them into one class on one URL.

### 6.3 ViewSets and routers

A ViewSet holds all actions of a resource (`list`, `create`, `retrieve`, `update`, `partial_update`, `destroy`). A router creates both URLs.

```python
class BookViewSet(ModelViewSet):
    queryset = Book.objects.all()
    serializer_class = BookSerializer

# urls.py
router = DefaultRouter()
router.register("books", BookViewSet)
urlpatterns = router.urls
```

| URL | Method | Action |
|---|---|---|
| `/books/` | GET | list |
| `/books/` | POST | create |
| `/books/5/` | GET | retrieve |
| `/books/5/` | PUT / PATCH | update / partial_update |
| `/books/5/` | DELETE | destroy |

`ModelViewSet` = `GenericViewSet` + all five mixins. Build read-only versions by choosing mixins:

```python
class BookReadOnlyViewSet(mixins.ListModelMixin,
                          mixins.RetrieveModelMixin,
                          GenericViewSet):
    ...
```

This supports GET on `/books/` and `/books/5/` only. Other methods return 405 with an `Allow` header. The router registers a route only for actions that exist.

### 6.4 Customizing: `get_queryset` and `perform_create`

```python
class OrderViewSet(ModelViewSet):
    serializer_class = OrderSerializer

    def get_queryset(self):
        return Order.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
```

- `get_queryset()` runs per request and can use `self.request`. Retrieve/update/delete use it too, so someone else's order returns **404** (hidden).
- `perform_create` adds values that did not come from the client.

**Mass assignment:** never let the client send `"user": 3`. They could act in someone else's name (create orders or payments for another user). *The client may only send what they want, never who they are.* Identity comes from `request.user`. Also mark such fields read-only:

```python
class Meta:
    model = Order
    fields = ["id", "user", "total", "created_at"]
    read_only_fields = ["user", "created_at"]
```

Same idea for `is_admin`, `status`, `created_at`, etc.

### 6.5 Custom actions with `@action`

```python
from rest_framework.decorators import action

class ArticleViewSet(ModelViewSet):
    queryset = Article.objects.all()
    serializer_class = ArticleSerializer

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        article = self.get_object()
        article.is_published = True
        article.save()
        return Response({"status": "published"})

    @action(detail=False, methods=["get"])
    def mine(self, request):
        articles = self.get_queryset().filter(author=request.user)
        return Response(self.get_serializer(articles, many=True).data)
```

- `detail=True`: works on **one object**; URL has the pk: `POST /articles/5/publish/`. `self.get_object()` finds it (404 if missing).
- `detail=False`: works on the **collection**; no pk: `GET /articles/mine/`.
- `detail` is about the URL shape, not about how many users are involved.

Example: mark all notifications as read:

```python
@action(detail=False, methods=["post"], url_path="mark-all-read")
def mark_all_read(self, request):
    self.get_queryset().update(is_read=True)
    return Response(status=status.HTTP_204_NO_CONTENT)
# POST /notifications/mark-all-read/   (idempotent)
```

---

## 7. DRF: pagination, filtering, error handling

### 7.1 Pagination

```python
REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}
```

Response shape: `{"count": ..., "next": ..., "previous": ..., "results": [...]}` (the list is inside `results`; React must read `data.results`).

**Offset problem:** page 25000 = `OFFSET 499980`; PostgreSQL reads and discards ~500,000 rows, so deep pages get slow. Also, if a row is inserted while the client reads, items shift and the client sees duplicates or misses items.

**Cursor pagination:** "give me 20 rows after this one":

```sql
SELECT * FROM books WHERE id > 480 ORDER BY id LIMIT 20;
```

With an index, page 1 and page 25000 cost the same.

```python
from rest_framework.pagination import CursorPagination

class BookCursorPagination(CursorPagination):
    page_size = 20
    ordering = "-created_at"      # stable, indexed field
```

Trade-off: no jumping to "page 500", only next/previous. Page numbers: small data, admin panels. Cursor: big or fast-changing data, infinite scroll, feeds.

### 7.2 Filtering, search, ordering

```python
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters

class BookViewSet(ModelViewSet):
    queryset = Book.objects.all()
    serializer_class = BookSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["author", "price"]
    search_fields = ["title"]
    ordering_fields = ["price", "created_at"]
```

Examples: `/books/?author=3`, `/books/?search=django`, `/books/?ordering=-price` (`-` = descending), and combined: `/books/?author=3&ordering=-price&page=2`.

### 7.3 Consistent error handling

DRF's default error shapes differ (`{"title": [...]}` for validation, `{"detail": "..."}` for others). A custom exception handler gives the frontend one shape. This version matches the React `ApiError` (`code`, `message`, `details` as an array of `{field, message}`):

```python
# core/exceptions.py
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler


def flatten_errors(data, parent=""):
    """{"title": ["Too long."]} -> [{"field": "title", "message": "Too long."}]"""
    items = []
    if isinstance(data, dict):
        for key, value in data.items():
            path = f"{parent}.{key}" if parent else key
            items.extend(flatten_errors(value, path))
    elif isinstance(data, list):
        for value in data:
            items.extend(flatten_errors(value, parent))
    else:
        items.append({"field": parent, "message": str(data)})
    return items


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)   # DRF's default first
    if response is None:
        return None                               # real bug: Django returns 500

    if isinstance(exc, ValidationError):
        code = "validation_error"
        message = "Validation failed."
        details = flatten_errors(response.data)
    else:
        code = getattr(exc, "default_code", "error")
        message = response.data.get("detail", "Request failed.")
        details = None

    response.data = {"code": code, "message": message, "details": details}
    return response

# settings
REST_FRAMEWORK = {"EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler"}
```

- Call DRF's handler **first**; it already picks the right status codes. We only reshape the body.
- `ValidationError` from `validate()` has field name `non_field_errors`.
- The default handler only handles `APIException` subclasses and Django's `Http404` / `PermissionDenied`. For anything else (`ZeroDivisionError`, `KeyError`, DB crash) it returns `None`, and Django returns a **500 HTML page**, not JSON.
- Never put Python error messages in a 500 response: they can leak file paths, SQL, library versions. The client should learn only "something went wrong". Developers read **logs** (later Sentry).
- Frontend: when the response is HTML, `response.json()` throws; catch it and convert it to a generic `ApiError`.

---

## 8. Authentication

### 8.1 Authentication vs authorization

- **Authentication** = who are you? Sets `request.user`.
- **Authorization** = what can you do? (permissions)

Order per request: `authentication -> permissions -> throttling -> your view`.

`request.user` is never `None`. If nobody is identified, it is `AnonymousUser` (`is_authenticated` is `False`). Use `request.user.is_authenticated`, not `if request.user:` (an `AnonymousUser` is truthy).

### 8.2 Simple Token authentication

The server creates a random token at login and stores it in the database. The client sends it in every request:

```
Authorization: Token 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b
```

The server looks it up in the database (a query on every request).

### 8.3 Where to store tokens in the browser

- Common good pattern: short-lived **access token** in `localStorage` (or memory) and long-lived **refresh token** in an **httpOnly cookie**.
- `localStorage` is readable by any JavaScript on the page, so **XSS** (for example a malicious npm package or unescaped content) can steal the token.
- `httpOnly` cookies cannot be read by JavaScript at all (you can see them in DevTools because you are the user). Their risk is **CSRF** (another site makes the browser send the cookie). Reduce it with `SameSite=Lax/Strict` and by using the cookie only on the refresh endpoint.

### 8.4 JWT

Format: `header.payload.signature`. The payload (`{"user_id": 7, "exp": ...}`) is base64 JSON. The server signs with a secret (`SECRET_KEY` by default) and verifies the signature without a database lookup (**stateless**).

- A JWT is **signed, not encrypted**: anyone can read the payload, so never put secrets inside.
- The server can't easily cancel a JWT before `exp`.
- So we use two tokens:
  - **Access token**: short life (5 to 15 min), sent with every request.
  - **Refresh token**: long life (days), used **only** to get a new access token.
- A stolen access token = up to ~15 minutes of API calls. It **cannot** call the refresh endpoint (that needs the refresh token).
- A stolen refresh token = new access tokens for days. This is the more valuable target.

### 8.5 SimpleJWT setup, rotation, logout

```python
# settings
INSTALLED_APPS += ["rest_framework_simplejwt", "rest_framework_simplejwt.token_blacklist"]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

# urls.py
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
path("auth/token/", TokenObtainPairView.as_view()),          # login: access + refresh
path("auth/token/refresh/", TokenRefreshView.as_view()),     # new access (+ new refresh)
```

- `ROTATE_REFRESH_TOKENS`: each refresh returns a **new refresh token**, so a refresh token is used once.
- `BLACKLIST_AFTER_ROTATION`: the old refresh token is banned. If it is used again (for example by a thief and by the real user), the second use is rejected, which helps detect theft.

**Logout** = blacklist the refresh token (JWTs are stateless):

```python
from rest_framework_simplejwt.tokens import RefreshToken

class LogoutView(APIView):
    def post(self, request):
        token = RefreshToken(request.data["refresh"])
        token.blacklist()
        return Response(status=status.HTTP_205_RESET_CONTENT)
```

After logout, the old access token still works until it expires (up to 15 min). Blacklisting the refresh token stops the attacker from getting **new** access tokens, so the remaining risk is at most the access token's lifetime. That is the trade-off of stateless tokens.

---

## 9. Authorization: permissions

### 9.1 Built-in permissions and secure default

```python
from rest_framework.permissions import IsAuthenticated, IsAdminUser, AllowAny

class BookViewSet(ModelViewSet):
    permission_classes = [IsAuthenticated]
```

- `AllowAny`: everyone (login, register).
- `IsAuthenticated`: logged-in users.
- `IsAdminUser`: `is_staff=True`.

Secure default for the whole project (open endpoints with `AllowAny`):

```python
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
}
```

### 9.2 Custom permissions: two levels

```python
from rest_framework.permissions import BasePermission, SAFE_METHODS

class IsOwner(BasePermission):
    def has_permission(self, request, view):            # level 1: the endpoint
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):   # level 2: one object
        return obj.user == request.user

class IsOwnerOrReadOnly(BasePermission):
    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:     # GET, HEAD, OPTIONS
            return True
        return obj.author == request.user
```

- `has_object_permission` runs only when the view calls `self.get_object()` (retrieve, update, delete; not list or create).
- `obj` comes from the **database**; `request.user` comes from the **token**. The check compares the two.
- Non-author: `GET` is `True` (SAFE_METHODS); `DELETE` is `False`, so **403**.

### 9.3 Queryset filtering vs permissions

| | Response | Notes |
|---|---|---|
| `get_queryset()` filtering | **404** (hides the object) | good for private data |
| Permission class | **403** | needed when everyone may read but only the owner may write (for example, articles) |

Use both for defense in depth: if someone later changes `get_queryset()` and forgets the filter, the permission still protects the data.

### 9.4 Per-action permissions and combining

```python
class ArticleViewSet(ModelViewSet):
    queryset = Article.objects.all()
    serializer_class = ArticleSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [AllowAny()]
        if self.action == "create":
            return [IsAuthenticated()]
        return [IsAuthenticated(), IsOwner()]      # update, partial_update, destroy
```

- `get_permissions()` returns **instances** (`AllowAny()`); the `permission_classes` attribute holds **classes** (`AllowAny`). Mixing them up is a common mistake.
- Several permissions in a list = **all must pass** (AND). Operators: `IsAdminUser | IsOwner`, `IsAuthenticated & ~IsBanned`.

### 9.5 Order in `permission_classes`

DRF checks permissions **left to right and stops at the first one that says no**. The final allow/deny result does not depend on order (AND). But order matters because a later check may **crash** if an earlier check has not filtered the request first:

```python
class IsManager(BasePermission):
    def has_permission(self, request, view):
        return request.user.profile.role == "manager"   # AnonymousUser has no profile -> 500
```

- `[IsManager()]` crashes for anonymous users.
- `[IsAuthenticated(), IsManager()]` is safe.
- Also put cheap checks before expensive (database) checks.

### 9.6 401 vs 403

- **401**: I don't know who you are (no token, invalid, expired). The client should refresh the token or log in.
- **403**: I know who you are, but you can't do this. Logging in again will not help.

DRF returns 401 only if the **first** authentication class defines `authenticate_header` (SimpleJWT's `JWTAuthentication` does); otherwise it returns 403 for "not logged in". So put `JWTAuthentication` **first** in `DEFAULT_AUTHENTICATION_CLASSES`.

Frontend rule: on 401, do nothing in the toast hook and let the interceptor refresh or redirect. If the backend wrongly sent 403 for an expired token, the user would see "not allowed" and the refresh would never happen.

---

## 10. Cheat sheets

### Status codes and frontend action

| Code | Meaning | Frontend action |
|---|---|---|
| 400 | validation error | show field errors |
| 401 | I don't know who you are | refresh the token or go to login |
| 403 | known user, not allowed | show "not allowed" |
| 404 | not found (or hidden) | show "not found" |
| 405 | method not supported on this URL | developer bug |
| 500 | server bug | show a generic message |

### Which DRF view to use

| Need | Use |
|---|---|
| fully custom logic | `APIView` |
| one or two standard actions | a generic view (`ListAPIView`, `RetrieveUpdateDestroyAPIView`, ...) |
| full CRUD for a resource | `ModelViewSet` + router |
| subset of CRUD | `GenericViewSet` + chosen mixins |
| non-CRUD endpoint | `@action(detail=True/False)` |

### Request flow in DRF

```
request -> authentication (sets request.user) -> permissions -> throttling -> view method
```

---

## 11. Common mistakes (from the practice questions)

1. Thinking mixin order does not matter. It decides which method runs first.
2. Forgetting `return result` in a decorator, and forgetting `@wraps(func)`.
3. Writing `wraps(func)` as a plain call instead of using it as a decorator on the wrapper.
4. Using `isinstance` in `validate_<field>` after DRF already converted the type.
5. Forgetting `return value` / `return attrs` in validators.
6. Writing redundant `validate_password` for "required" (DRF already checks it).
7. Using `User.objects.create(...)` instead of `create_user(...)` (plain-text password).
8. Forgetting `many=True` for querysets.
9. Importing `User` directly instead of `settings.AUTH_USER_MODEL` / `get_user_model()`.
10. Deleting a leaked secret from the repo instead of rotating it.
11. Letting the client send `user` instead of using `request.user` in `perform_create`.
12. Confusing 404 and 405, and 401 and 403.
13. Saying `request.user` is `None` for anonymous users (it is `AnonymousUser`).
14. Using the access token to refresh (only the refresh token can).
15. Confusing `permission_classes` (classes) and `get_permissions()` (instances).
16. Setting `detail=True` just because the action is "for one user". `detail` is about the URL having a pk.

---

## 12. Prompt for the next chat

Upload the two roadmap PDFs and this file, then paste:

> I'm learning Django backend step by step from these two roadmaps. Teach me with short steps, one question at a time, in simple English (my English is intermediate). The attached notes file shows everything we already finished (Python review, REST/idempotency, SQL basics, Django core, DRF serializers/views/viewsets/pagination/filtering/exception handler/@action, JWT auth, permissions). Please continue from **API documentation with drf-spectacular**, then Redis, Celery/RabbitMQ/Beat, testing, code quality, CI, Docker Compose, observability, and production.
