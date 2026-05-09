# Omi Day Audio Archive Webhook

Standalone webhook app for Omi real-time audio bytes.

It accepts Omi's `application/octet-stream` PCM16 audio chunks and saves:

- raw `.pcm` bytes
- playable `.wav` copies
- `session.json`
- `chunks.jsonl` metadata with UTC time, sample rate, byte count, duration, UID, and optional location fields

This is separate from the Flutter mobile app. You can use it with the official Omi app.

## Run Locally

```bash
cd omi-audio-webhook
make setup
make run
```

Test it:

```bash
.venv/bin/python scripts/send_sample.py
```

Check saved files:

```bash
find data -type f
```

## Expose Publicly

Omi needs a public HTTPS URL. Use one of these:

```bash
ngrok http 8000
```

or deploy the Dockerfile to Railway, Render, Fly.io, or any VPS.

## Configure In Omi Developer Settings

In the official Omi phone app:

1. Open `Settings`
2. Open `Developer Settings`
3. Find `Realtime audio bytes`
4. Set webhook URL:

```text
https://YOUR_PUBLIC_DOMAIN/webhook
```

5. Set interval, for example `10` seconds
6. Start recording with the Omi device

Omi sends:

```http
POST /webhook?sample_rate=16000&uid=<omi-user-id>
Content-Type: application/octet-stream
Body: raw PCM16 little-endian mono audio bytes
```

## Configure As An Omi App

If you use the Omi "Create App" flow, use:

```text
Capability: External Integration
Trigger: Audio Bytes
Webhook URL: https://YOUR_PUBLIC_DOMAIN/webhook
Setup Completed URL: https://YOUR_PUBLIC_DOMAIN/setup-status
GitHub Repository URL: https://github.com/YOUR_USERNAME/omi-audio-webhook
```

The same fields are in `omi_app_fields.json`.

## Storage Layout

```text
data/
  <uid>/
    2026-05-09/
      2026-05-09/
        session.json
        chunks.jsonl
        chunk_20260509T120000.000000Z_ab12cd34.pcm
        chunk_20260509T120000.000000Z_ab12cd34.wav
```

If Omi does not send `session_id`, the server groups chunks by UTC day.

## Location

The official Omi audio webhook includes `sample_rate` and `uid`. It does not include phone GPS by default.

This server supports optional location fields if you later add a sender that includes them:

```text
/webhook?sample_rate=16000&uid=USER&lat=37.7749&lon=-122.4194&accuracy_m=10
```

or headers:

```text
x-omi-latitude: 37.7749
x-omi-longitude: -122.4194
x-omi-accuracy-m: 10
x-omi-location-time-utc: 2026-05-09T12:00:00Z
```

Without a phone-app modification or companion process, per-chunk GPS will be `null`.

## Optional Token

Set `WEBHOOK_TOKEN` in the environment:

```bash
WEBHOOK_TOKEN=secret make run
```

Then call:

```text
https://YOUR_PUBLIC_DOMAIN/webhook?token=secret
```

or send:

```text
x-webhook-token: secret
```
