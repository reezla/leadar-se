# Private hosting (Boris + one colleague)

Target: Streamlit Community Cloud, app set to **private**, plus a shared password.

## Layers of protection

1. **Streamlit viewer allowlist** (main lock). In the app's *Share* settings choose
   "Only specific people can view this app" and invite two email addresses. Viewers
   sign in with Google, GitHub or an emailed link before the app loads.
2. **`APP_PASSWORD`** (backup lock). When this secret is set the app asks for it once
   per browser session. It protects you if the app is ever switched to public by
   mistake, or if you move to a host without a viewer allowlist (Render, Fly, a VPS).
   Without `APP_PASSWORD` (local runs) the app opens directly.

## Steps

1. Commit your work on `develop`, merge this branch, push.
2. share.streamlit.io → Create app → `reezla/leadar-se`, branch `develop` (or merge
   to `main` first), file `app.py`, Python 3.11.
3. Advanced settings → Secrets, paste root-level TOML:

   ```toml
   APP_PASSWORD = "long-random-phrase"
   SCB_API_KEY = "..."
   OPENAI_API_KEY = "..."
   OPENAI_MODEL = "gpt-4o-mini"
   SERPER_API_KEY = "..."
   WEBSITE_SEARCH_PROVIDER = "serper"
   SUPABASE_URL = "https://<project-ref>.supabase.co"
   SUPABASE_SECRET_KEY = "..."
   ```

4. Share → make the app private → invite yourself and your colleague.
5. Send the colleague the URL and, separately, the password.

## Known limits on Community Cloud

- No Chromium: Playwright rendering of JavaScript-only sites is skipped (the crawl
  logs a warning and reads the plain HTML). Add a `packages.txt` with `chromium` only
  if you miss those sites.
- Google/DuckDuckGo scraping from a shared cloud IP gets blocked fast. Use
  `WEBSITE_SEARCH_PROVIDER = "serper"`.
- The app sleeps after a few days without visits. Opening it wakes it (about a minute).
- Both users share one Supabase table set and the same API keys. That is fine for two
  people in one company; it is not multi-tenant.
