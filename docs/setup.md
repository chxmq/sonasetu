# Setting up the outside services

Each is optional. Without it, that part is switched off and the rest of SonaSetu works. Put every key in
`sonasetu/.env` (copy `.env.example`). `.env` is never committed. Do not paste keys into chats or issues.

## 1. WhatsApp (Meta Cloud API test number, free)

1. Go to developers.facebook.com, then **My Apps → Create app**. Choose the **Business** type, and add the
   **WhatsApp** product. Meta creates a test business and a test phone number for you.
2. In **WhatsApp → API Setup**, copy the **Phone number ID** into `WHATSAPP_PHONE_NUMBER_ID`.
3. In the **To** box on the same page, add each phone that will act as a karigar or jeweller in the demo
   (up to 5) and confirm each with the code WhatsApp sends.
4. A token that does not expire: business.facebook.com → **Business settings → Users → System users → Add**
   (admin). **Assign assets**: your app, full control. **Generate token** for the app with the permissions
   `whatsapp_business_messaging` and `whatsapp_business_management`, set to never expire. Put it in
   `WHATSAPP_TOKEN`. (The token on the API Setup page expires after 24 hours; it is fine for a first try.)
5. **App settings → Basic → App secret → Show**: put it in `WHATSAPP_APP_SECRET`. SonaSetu uses it to check
   that webhook calls really come from Meta.
6. Make up a long random string and put it in `WHATSAPP_VERIFY_TOKEN`.
7. After the app is deployed: **WhatsApp → Configuration → Webhook → Edit**. Callback URL:
   `https://<your app>/webhook/whatsapp`. Verify token: the string from step 6. Then subscribe to the
   **messages** field.
8. From each tester phone, send "hi" to the test number. WhatsApp lets a business send free-form messages
   only within 24 hours of the person's last message. SonaSetu holds anything sent outside that window and
   delivers it the moment he writes again.
9. So that held messages reach people who have not written recently, create one template:
   **WhatsApp Manager → Message templates → Create template**, category **Utility**, name `sonasetu_update`,
   in three languages:
   - Hindi (`hi`): `SonaSetu पर {{1}} से जुड़ा एक नया अपडेट है। देखने के लिए नीचे दबाएँ।`
   - Kannada (`kn`): `SonaSetu ನಲ್ಲಿ {{1}} ಅವರಿಂದ ಹೊಸ ಅಪ್‌ಡೇಟ್ ಇದೆ. ನೋಡಲು ಕೆಳಗೆ ಒತ್ತಿ.`
   - English (`en`): `You have a new update on SonaSetu about {{1}}. Tap below to see it.`

   Add one **Quick reply** button: `देखें` in Hindi, `ನೋಡಿ` in Kannada, `Show` in English. When Meta approves it, set
   `WHATSAPP_TEMPLATE=sonasetu_update`. SonaSetu then sends it at most once a day to someone whose messages are
   waiting (`{{1}}` is the jeweller's name for a karigar, or the karigar's name for a jeweller's alert), and his
   tap delivers everything that was held.

Karigars and jewellers in the demo data have made-up 555 numbers, which no real phone can have. SonaSetu never
messages them, and only they can be answered on the app's simulated phone. A real karigar answers only on
WhatsApp, so no shop can confirm a line on his behalf.

In the app, give each karigar the same phone number he uses on WhatsApp.

## 2. Voice notes (Sarvam)

Sign up at dashboard.sarvam.ai, create an API key, put it in `SARVAM_API_KEY`. New accounts get free credit.
The one key does both directions: the karigar's voice notes to text (saaras:v4), and every message to him read
aloud (bulbul:v3) and sent as a WhatsApp voice note after the text. Without the key, voice notes he sends get a
"please type" reply and messages go as text only. On the demo phone, each message gets a Listen button.

## 3. Understanding questions (Lyzr, then Claude)

- Lyzr: see `docs/lyzr-agent.md`. Sets `LYZR_API_KEY` and `LYZR_AGENT_ID`.
- Claude: create an API key in the Claude Console (platform.claude.com → API keys) and put it in
  `ANTHROPIC_API_KEY`. The model is `claude-haiku-5-5`; a demo costs a few rupees.

## 4. Hosting (Google Cloud Run)

The `Dockerfile` builds the app and the server into one image. With the gcloud CLI signed in, and a project
with billing linked:

```sh
P=<project> R=asia-south1
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --project $P
gcloud artifacts repositories create cloud-run-source-deploy --repository-format=docker --location=$R --project $P
gcloud run deploy sonasetu --source . --project $P --region $R --allow-unauthenticated --max-instances 1 \
  --set-env-vars "SONASETU_ENV=prod,SEED_DEMO=1,DEMO_PASSWORD=<choose one>,SESSION_SECRET=$(openssl rand -hex 32),CRON_TOKEN=$(openssl rand -hex 24)"
# the keys from .env, whenever you have them:
gcloud run services update sonasetu --project $P --region $R --update-env-vars SARVAM_API_KEY=...,WHATSAPP_TOKEN=...
```

Run the same `deploy` line again to ship a new version. `--max-instances 1` keeps a single server, because the
database is one SQLite file. Cloud Run stops the server when nobody has visited for a while and starts it on
the next visit, and its disk does not last: every start loads a fresh demo shop (`SEED_DEMO=1`). For real shops,
run the image where the database file survives restarts (a VM with a disk), still as one instance.

**Shop accounts.** There is no public sign-up. Add each jeweller from a shell where the database lives:

```sh
python -m sonasetu.admin add-shop "Lakshmi Jewellers" 9845012345   # asks for the password
python -m sonasetu.admin set-password 9845012345                   # also logs out every session
python -m sonasetu.admin backup data/manual-copy.db
python -m sonasetu.admin export-karigar 9876543210 > karigar.json   # a karigar asks what is held about him
python -m sonasetu.admin forget-karigar 9876543210                 # he asks for his messages to be erased
```

**Backups and upgrades.** The server copies the database once a day to `backups/` next to it and keeps the
last 14. When a new version changes the database structure, it upgrades the database on start, after saving a
copy as `backups/before-schema-N-*.db`. Keep the database on a persistent disk, and copy the backups off it.

## 5. The reminder schedule

In the GitHub repository settings, add the secrets `APP_URL` (`https://<your app>`, no trailing slash) and
`CRON_TOKEN` (the same value as on the server). `.github/workflows/reminders.yml` then runs the deadline check at
9 AM and 5 PM India time. The home screen's "Check now" button does the same for one shop.
