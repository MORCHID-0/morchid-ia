# MORCHID AI — Hotel marketplace MVP

A mobile-first hotel marketplace starter with:
- Hotel discovery and filtering
- Guest registration/login
- Hotel partner registration and property management
- Booking requests and partner booking dashboard
- AI travel assistant (OpenAI API when configured; safe rule-based fallback otherwise)
- SQLite for local/demo use; persistent disk or managed database is recommended for production

## Run locally
Python 3.11+ is recommended.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000

## Deploy from a phone
1. Create a GitHub repository and upload the project files.
2. Create a new Web Service on Render and connect the repository.
3. Render detects `render.yaml`. Set `OPENAI_API_KEY` in the service environment if you want live AI responses.
4. Deploy. Your site will receive a public URL.

Do not commit `.env`. Keep `SECRET_KEY` private. Free hosting may sleep and may not provide durable local disk.
For production, use managed PostgreSQL, HTTPS, backups, email verification, rate limiting, monitoring, and a real payment provider.

## AI configuration
Set `OPENAI_API_KEY` on the server. The key is never sent to the browser. Without it, the assistant uses a local fallback that can still suggest hotels and provide a basic trip outline. Model availability and pricing depend on your OpenAI account.

## Important MVP limitations
- Bookings are **requests**, not confirmed supplier reservations.
- No live inventory feed from global hotel suppliers is included.
- No real payment processing is included.
- Demo seed hotels are sample data, not live offers.
- Partner-created properties are stored in the app database; verify property ownership before public launch.
- SQLite is suitable for a demo, not a high-volume global marketplace.
- Before taking real bookings, implement inventory locking, cancellation/refund rules, taxes, currency conversion, email/SMS notifications, fraud controls, legal terms, privacy policy, and supplier/payment contracts.

## API
- `GET /api/health`
- `GET /api/hotels?q=&city=&guests=`
- `GET /api/hotels/{id}`
- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/me`
- `POST /api/hotels` (partner)
- `GET /api/partner/bookings` (partner)
- `POST /api/bookings`
- `GET /api/my-bookings`
- `POST /api/ai/assistant`
- `POST /api/ai/recommend`

API docs: `/docs`
