# Groundplan

Draws the software architecture while you talk to a customer.

[![A practice meeting with a supplier of pneumatic fittings: Groundplan listens, draws the architecture, finds a security hole and fixes it](media/groundplan.gif)](media/groundplan.mp4)

This is the short version. **[Watch the whole meeting](media/groundplan.mp4)**: a supplier of pneumatic fittings needs two days for every tender from a big company. Two and a half minutes, from the first sentence to the build file. The customer is invented and has a computer voice, the models are real, and only the waiting is sped up.

## Why

After a customer meeting, an engineer often goes home with notes and draws the architecture days later. The misunderstanding shows up in the second meeting. Groundplan puts the drawing on the table in the first one, while the customer can still say "no, not like that".

## What it does

- **It listens.** Words appear while people talk. What matters becomes a note, and the drawing follows. When they change their mind, it changes too.
- **It designs this project, not a template.** A search tool, a 3D pipeline and a phone agent come out as different drawings. It leaves out AI where AI isn't needed, and says so.
- **You correct it.** Drag parts, enter your real setup, ask "what if". A new drawing never undoes your changes.
- **Security first.** Every design lists the attacks that matter, what stops each one and how to test that. Before you can take the build file home, a second AI tries to break the design.
- **It reads up.** Research on current tools and known problems, with links to pages the search really found.
- **Two pictures.** One for engineers. One for the customer: what they get, a first look at the app, the plan and the costs.
- **It remembers.** The next meeting goes on from the last drawing, and you can make it forget a fact.

![The same design, as the customer sees it](media/customer.jpg)

## Install

You need three things:

- [uv](https://docs.astral.sh/uv/getting-started/installation/), for Python
- [Node.js](https://nodejs.org) 22.18 or newer
- An [OpenAI API key](https://platform.openai.com/api-keys) with a few dollars on it

Get the code. In its folder, copy `.env.example` to `.env` and put your key behind `OPENAI_API_KEY=`. Then:

```
cd server
uv run python -m groundplan
```

The first time, this builds the page. Then open http://127.0.0.1:8000 and make your account there. The same command starts it every time.

## Use it

1. Press **Listen**, or write down what the customer says and press **Draw it**.
2. Ask the questions under **Ask next**. The drawing follows the answers.
3. Click a part to enter your real setup, or drag it.
4. Ask what would change, for example "what if we run this on Azure?", and accept what you like.
5. Switch to **For the customer** and show them what they get.
6. Press **Build file**. Fix the holes it finds, or accept the risk. You get one file with everything decided.
7. They come back? Press **Next meeting**.

**On your phone:** start it with `uv run python -m groundplan --phone`. It shows the address. Phone and computer must be in the same Wi-Fi. Make your account on the computer first. Listening works on the computer only, because browsers allow the microphone only there or on https. Nothing is encrypted on the way: do this at home only, with a password you use nowhere else.

**For more people:** `uv run python -m groundplan.people NAME` makes an account or gives it a new password. Everybody sees only their own meetings. To run it on a server, read [Put it on a server](DEPLOY.md).

## What it costs

The first drawing, its research and the customer's picture cost about 14 cents. Each new drawing costs about 4 cents, a security check 2. While it listens the drawing follows the talk, so an hour of talk can cost up to 5 dollars. It stops at `DAILY_LIMIT_USD` in `.env`, 5 dollars at first. **AI cost** on the page shows every call.

## Where the words go

What you say or write goes to OpenAI, which may keep it for up to 30 days and doesn't train on it. Groundplan keeps the words on your computer, in `data/`, and never the sound. The web search sees the parts of the design, never the conversation. Your key stays in `.env`, and the page never gets it.

## How good is it?

Measured with the real models, on invented meetings:

| Question | Result |
|---|---|
| Would a second AI, told to be hard to please, build the design? | 6 of 10 written meetings, counting the newest run of each. One changed from yes to no when repeated |
| Does a change of mind reach the drawing? | 10 of 10, in two runs. Six bits of small talk changed nothing |
| Does the security check find planted holes? | 28 and 29 of 30, in two runs. The prompt was tuned on the same designs, so expect less on new ones |
| How long from a sentence to its note? | 1 to 2 seconds, sometimes 3 or 4 |
| Can 50 people use it at once? | Yes, with a stand-in for OpenAI: 95 of 100 quick requests under 0.7 seconds, drawings not counted |

It can still be wrong. It drafts, and an engineer decides.

## Limits

- It has only been tested with computer voices, not yet with a real room full of people.
- It doesn't know who is talking. **Switch to me** tells it that you are talking now.
- The daily limit is for everybody on the same server together.

## Work on it

| What | Folder | Command |
|---|---|---|
| Server tests | `server` | `uv run pytest` |
| Code style | `server` | `uv run ruff check` |
| 50 people at once, with the fake OpenAI | `server` | `uv run python -m tests.load` |
| Layout tests | `web` | `npm test` |
| End-to-end tests | `web` | `npm run e2e` |
| Page that updates while you edit (start Groundplan too) | `web` | `npm run dev` |
| The app with a fake OpenAI, free | `server` | `uv run python -m tests.serve 8100` |
| Evals with the real model, 2 to 60 cents each | `server` | `uv run python ../evals/run.py`, or `follow.py`, `review.py`, `listen.py` |

The end-to-end tests use Chrome. For another browser set `E2E_BROWSER`, for example to `msedge`.

## Licence

[MIT](LICENSE)
