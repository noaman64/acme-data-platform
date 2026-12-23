# Simulator

Acts out the hotels' daily life and writes it to each source system, in that system's own style. The same guest appears in several systems, under different IDs and with slightly different details.

## How it works

1. `world.py` works out each booking's whole story from a fixed random seed: when it was made, whether it was changed or cancelled, the room, the meals and the bill.
2. The stories are split into events and put in time order.
3. `booking_platform.py` and `front_desk.py` turn each event into that system's own records.
4. `tills.py` writes each hotel's sales file, and `uploads.py` sends it to AWS at 4am. From 22 December 2026 the files have a new column for tips, and a few lines without the number of covers, to test how the pipelines cope.
5. `loyalty.py` and `companies.py` fill in the outside companies: the loyalty app, purchasing and staff rotas. They have their own random numbers, so they never change the hotels' history.
6. `answers.py` saves which records are really the same person, to mark the guest matching later.

The same seed always gives the same world, so the simulator can stop, start again and carry on.

`settings.py` holds everything you can adjust, such as prices and how often things go wrong. They are estimates, not measurements of a real company. Changing them changes the whole history.

## Mistakes made on purpose

- Missing or broken emails, misspelled names, and phone numbers written in different ways
- Second guest records for the same person, some merged later, which really deletes a row
- Unknown codes and negative quantities
- Till files that arrive two days late, or twice
- Unpaid bookings that are deleted after an hour

Nobody in it is real. The email addresses end in `example.com`, `.org` or `.net`, which can't receive mail, and the postcodes have endings that are never used.

## How to run

```bash
make sources-up
make simulate-history
```

It takes about a minute and needs about 1.5 GB of memory. It refuses to run on databases that already have a history.

Then keep the hotels going in real time, in the background:

```bash
make simulator-up
docker logs --follow acme-sources-simulator-1
```

It starts again whenever Docker does, and catches up on anything it missed. `make simulator-down` stops it.

### Till files

Nothing is sent to AWS until you switch an environment on. This sends every file so far, then the simulator sends each new one:

```bash
make send-till-files ENV=dev
```

It needs a profile called `acme-<env>-tills` in `~/.aws-acme-airflow/config`. That login can only add files to the inbox.

### Catching up

When it catches up, `created_at` says when something happened, but `updated_at` is the real time it was saved. Pipelines search by `updated_at`, so they don't miss late rows.

## How to test

```bash
uv run pytest services/simulator
```
