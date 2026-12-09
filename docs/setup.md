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
   only within 24 hours of the person's last message, so do this before a demo.

In the app, give each karigar the same phone number he uses on WhatsApp.

## 2. Voice notes (Sarvam)

Sign up at dashboard.sarvam.ai, create an API key, put it in `SARVAM_API_KEY`. New accounts get free credit.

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
az webapp config set -g $RG -n $APP --always-on true \
  --startup-file "python -m uvicorn sonasetu.app:app --host 0.0.0.0 --port 8000"
az webapp config appsettings set -g $RG -n $APP --settings SCM_DO_BUILD_DURING_DEPLOYMENT=true \
  SONASETU_ENV=prod SONASETU_DB=/home/data/sonasetu.db MEDIA_DIR=/home/data/media SQLITE_JOURNAL=DELETE \
  SEED_DEMO=1 SESSION_SECRET=$(openssl rand -hex 32) CRON_TOKEN=$(openssl rand -hex 24) DEMO_PASSWORD=<choose one>
# then the keys from .env, the same way: WHATSAPP_TOKEN=... SARVAM_API_KEY=... and so on
git archive --format zip -o /tmp/sonasetu.zip HEAD
az webapp deploy -g $RG -n $APP --src-path /tmp/sonasetu.zip --type zip
curl https://$APP.azurewebsites.net/health
```

`/home` on App Service survives restarts and redeploys, so the database stays. SQLite's WAL mode does not work
on that file share, which is why `SQLITE_JOURNAL=DELETE` is set. Keep one instance and one worker.

## 5. The reminder schedule

In the GitHub repository settings, add the secrets `APP_URL` (`https://<your app>`, no trailing slash) and
`CRON_TOKEN` (the same value as on Azure). `.github/workflows/reminders.yml` then runs the deadline check at
9 AM and 5 PM India time. The dashboard's "Run the reminder check now" button does the same for one shop.
