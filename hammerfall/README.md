# Hammerfall: real-time auction platform

List an item, bid live, and watch prices and countdowns update in every open browser.

**Stack:** Django 5.2, Django REST Framework, SimpleJWT, Django Channels + Daphne, Celery, Redis, PostgreSQL, plain HTML/CSS/JS.

![Browse](docs/home.png)
![Live auction](docs/auction.png)

## Features
- Register, log in (JWT), edit profile
- Create, edit and delete listings (only while there are no bids), with photo upload
- Search, filter by category and status (upcoming, live, ended)
- Live bids over WebSockets, one group per auction, with auto reconnect
- Automatic closing with a Celery `eta` task; outbid and winner emails
- Responsive layout, light and dark mode, keyboard focus styles
- API docs at `/api/docs/`, admin at `/admin/`

## How the race condition is handled
```mermaid
sequenceDiagram
  participant A as Bidder A
  participant B as Bidder B
  participant DB as PostgreSQL
  A->>DB: SELECT auction FOR UPDATE
  B->>DB: SELECT auction FOR UPDATE (waits)
  A->>DB: validate, save bid, COMMIT
  DB-->>B: lock released, returns new price
  B->>DB: validate against new price, reject if not higher
```
1. `place_bid` locks the auction row inside one transaction (`auctions/services.py`).
2. The end time is checked **after** the lock, so a bid that waited past the deadline is rejected.
3. Closing, editing and deleting take the same lock.
4. Redis caching, broadcasts and emails run in `on_commit`, never for a rolled back bid.
5. Redis only caches the price for display (a Lua script stops it moving backwards). Validation reads PostgreSQL.
6. A unique `(auction, amount)` constraint is a last safety net.

A test fires 8 equal bids from 8 threads and asserts exactly one wins. It fails if the lock is removed.

## Setup

Needs Python 3.12+, PostgreSQL 14+ and Redis 6.2+.

**Services**
- Ubuntu: `sudo apt install postgresql redis-server python3-venv && sudo service postgresql start && sudo service redis-server start`
- macOS: `brew install postgresql@16 redis && brew services start postgresql@16 && brew services start redis`
- Windows: install PostgreSQL; run Redis inside WSL or use Memurai.

**Database** (in `psql` as the postgres user; `CREATEDB` is needed by the tests)
```sql
CREATE USER hammerfall PASSWORD 'hammerfall' CREATEDB;
CREATE DATABASE hammerfall OWNER hammerfall;
```

**App**
```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # Windows: copy .env.example .env
py manage.py migrate
py manage.py createsuperuser  # optional
py manage.py seed_auctions
```
In `.env`, set `SECRET_KEY`, `AUTHOR_NAME` and `PORTFOLIO_URL` (shown in the footer).

## Run (two terminals, venv active in both)
```bash
python manage.py runserver                 # terminal 1: Daphne serves HTTP + WebSockets
celery -A config worker -l info            # terminal 2 (Windows: add --pool=solo)
```
Alternative for terminal 1: `daphne -p 8000 config.asgi:application` (with `DEBUG=1`).

Fallback for missed tasks (run by hand or every minute from cron):
```bash
python manage.py close_expired_auctions
```

## Tests
```bash
python manage.py test     # PostgreSQL and Redis must be running
```

## Two minute demo
Demo users: `sana_seller`, `ali_bidder`, `maria_bidder`, password `Demo!pass123`.
1. Log in as `ali_bidder` and open the camera auction.
2. Open the same auction in a private window as `maria_bidder`.
3. Bid in one window. The other updates instantly, and the outbid email prints in the Celery terminal.
4. Create a listing that ends in 2 minutes, bid on it from another account, and watch it close and email the winner.

## API
| Method | URL | Auth |
|---|---|---|
| POST | `/api/auth/register/`, `/api/auth/token/`, `/api/auth/token/refresh/` | no |
| GET, PATCH | `/api/profile/` | yes |
| GET | `/api/auctions/?status=live&category=art&search=rug` | no |
| POST | `/api/auctions/` | yes |
| GET / PATCH, DELETE | `/api/auctions/{id}/` | no / seller |
| POST | `/api/auctions/{id}/bid/` `{"amount": "500"}` | yes |
| GET | `/api/auctions/{id}/bids/` | no |
| WS | `/ws/auctions/{id}/` | no (read only) |

## Design decisions and limits
- Auctions are capped at 7 days, and the Redis `visibility_timeout` is set above that so ETA tasks are not redelivered early.
- JWTs are kept in `localStorage` for simplicity. A public deployment should move the refresh token to an HttpOnly cookie.
- Not included: payments, email verification, password reset, anti-sniping time extension.
- Before deploying: `DEBUG=0`, real SMTP, HTTPS, and a web server or storage service for static and media files.
