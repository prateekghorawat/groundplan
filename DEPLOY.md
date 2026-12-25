# Put it on a server

For more than one computer you need three things: a place that runs a container, a Postgres database, and https in front. Render, Fly.io, or a small server with Caddy all work. The tests on GitHub build the container and start it.

## 1. Settings
Give the container these as environment variables, never in the image:

| Name | Value |
|---|---|
| `OPENAI_API_KEY` | Your key. Set a spending limit for it at OpenAI too |
| `DATABASE_URL` | `postgresql://user:password@host/name` |
| `ALLOWED_HOSTS` | `["groundplan.example.com"]`, your address without `https://` |
| `DAILY_LIMIT_USD` | For everybody together. An hour of talk can cost 5 |

Without `DATABASE_URL` everything is in one file in `/app/data`. Then keep that folder on a disk that survives a restart.

## 2. Start
```
docker build -t groundplan .
docker run -d --name groundplan --restart unless-stopped --env-file .env -p 127.0.0.1:8000:8000 groundplan
```
Put https in front. The proxy must pass on the `Host` header and WebSockets. In Caddy that is one line: `reverse_proxy 127.0.0.1:8000`. The microphone works only with https.

## 3. Accounts
Before anybody can reach the address, make the first one:
```
docker exec -it groundplan python -m groundplan.people NAME
```
The same command makes more accounts, or gives one a new password and signs it out everywhere. Do that when somebody leaves.

## Look after it
- **Is it alive?** `GET /api/health` answers 200 when the server and the database work. A check that calls the server by its IP address gets 400: let it send your name as `Host`.
- **What happens?** The log has a line for each AI call: job, model, time, cost, error. The table `ai_calls` keeps them. For every prompt and answer, add the Langfuse keys, and ask your customers first.
- **Backups.** Everything is in the database. Use the backups of your Postgres host, and try once to restore one.
- **Updates.** Build the new image and start it instead of the old one. A drawing that is being made stops, and "Draw now" starts it again. New columns are not added by themselves yet: see how `person_id` was added in `server/groundplan/db.py` before you change a table.

## Limits
- **One container.** The daily limit and the count of wrong passwords live in its memory, so two containers would each count alone. One was enough for 50 people at once.
- **No sign-up page.** You make each account.
