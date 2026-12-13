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

## 4. Hosting (Azure App Service, with Azure for Students)

1. Activate Azure for Students at azure.microsoft.com/free/students with your college email (no card).
2. On the laptop: `brew install azure-cli`, then `az login` (opens the browser).
3. Create the app (names must be unique; pick your own `APP`):

```sh
APP=sonasetu-demo RG=sonasetu LOC=centralindia
az group create -n $RG -l $LOC
az appservice plan create -g $RG -n $APP-plan --is-linux --sku B1 -l $LOC
az webapp create -g $RG -p $APP-plan -n $APP --runtime "PYTHON:3.12"
az webapp update -g $RG -n $APP --https-only true
az webapp config set -g $RG -n $APP --always-on true \
  --startup-file "python -m uvicorn sonasetu.app:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=*"
az webapp config appsettings set -g $RG -n $APP --settings SCM_DO_BUILD_DURING_DEPLOYMENT=true \
  SONASETU_ENV=prod SONASETU_DB=/home/data/sonasetu.db MEDIA_DIR=/home/data/media SQLITE_JOURNAL=DELETE \
  SEED_DEMO=1 SESSION_SECRET=$(openssl rand -hex 32) CRON_TOKEN=$(openssl rand -hex 24) DEMO_PASSWORD=<choose one>
# then the keys from .env, the same way: WHATSAPP_TOKEN=... SARVAM_API_KEY=... and so on
git archive --format zip -o /tmp/sonasetu.zip HEAD
pnpm --dir web install && pnpm --dir web build && zip -qr /tmp/sonasetu.zip web/dist   # the built app is not in git
az webapp deploy -g $RG -n $APP --src-path /tmp/sonasetu.zip --type zip
curl https://$APP.azurewebsites.net/health
```

`/home` on App Service survives restarts and redeploys, so the database stays. SQLite's WAL mode does not work
on that file share, which is why `SQLITE_JOURNAL=DELETE` is set. Keep one instance and one worker.

**Shop accounts.** There is no public sign-up. Add each jeweller from a shell on the server (App Service:
**SSH** in the portal) or locally against the same database:

```sh
python -m sonasetu.admin add-shop "Lakshmi Jewellers" 9845012345   # asks for the password
python -m sonasetu.admin set-password 9845012345                   # also logs out every session
python -m sonasetu.admin backup /home/data/manual-copy.db
python -m sonasetu.admin export-karigar 9876543210 > karigar.json   # a karigar asks what is held about him
python -m sonasetu.admin forget-karigar 9876543210                 # he asks for his messages to be erased
```

**Backups and upgrades.** The server copies the database once a day to `/home/data/backups/` and keeps the
last 14. When a new version changes the database structure, it upgrades the database on start, after saving a
copy as `backups/before-schema-N-*.db`.
Download them now and then with the portal's file browser (Kudu) or `az webapp ssh`.

## 5. The reminder schedule

In the GitHub repository settings, add the secrets `APP_URL` (`https://<your app>`, no trailing slash) and
`CRON_TOKEN` (the same value as on Azure). `.github/workflows/reminders.yml` then runs the deadline check at
9 AM and 5 PM India time. The dashboard's "Run the reminder check now" button does the same for one shop.
