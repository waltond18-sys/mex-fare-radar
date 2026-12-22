# ✈️ MEX Fare Radar — ELI5 setup

Think of it as **three pieces**:

1. **A robot** that checks flight-deal websites every ~5 minutes.
2. **A website** where you browse what it found.
3. **Your phone**, which buzzes when the robot finds something crazy.

**GitHub** is the free computer where the robot lives and the website is
hosted. **ntfy** is the free app that makes your phone buzz. You set it
up once, in about 10 minutes. No coding. Ever.

It only looks for flights from **Mexico City (MEX)** — never NLU — and
every price is **per person**.

---

## Step 1 — Install ntfy and invent your secret topic name (2 min)

1. On your iPhone, install **ntfy** from the App Store (free).
2. Open it and tap **+** (Subscribe to topic).
3. Invent a topic name that is **long and random, like a password**.
   Example shape (make up your own, don't copy this one):
   `dan-mex-radar-x7k2p9q4w8`
4. Tap **Subscribe**. Allow notifications when iPhone asks.

> ⚠️ **Treat the topic name like a password.** ntfy topics are public:
> anyone who knows the exact name can read your alerts and send fake
> ones. A long random name makes it practically unguessable. Never post
> it anywhere public. You'll paste it into GitHub in Step 4, where it's
> stored as a secret.

## Step 2 — Make a free GitHub account + repo (3 min)

1. Go to **github.com** and sign up (free).
2. Click **+** (top right) → **New repository**.
3. Name it exactly: `mex-fare-radar`
4. Set it to **Public** (the free robot minutes and free website need
   a public repo — your ntfy topic stays secret either way, it's stored
   separately in Step 4).
5. Do **not** tick "Add a README". Click **Create repository**.

## Step 3 — Upload these files (2 min)

1. Unzip `mex-fare-radar-github.zip` on your computer.
2. On your new empty repo page, click **uploading an existing file**
   (or **Add file → Upload files**).
3. Open the unzipped folder, select **everything inside it** (not the
   folder itself) and drag it into the GitHub upload box.

   You should see this structure — the folders must stay folders:

   ```
   .github/workflows/radar.yml   <- the robot's schedule
   scripts/check_deals.py        <- the robot's brain
   data/deals.json               <- deals the robot found (starts empty)
   data/seen.json                <- deals already seen (no double buzz)
   index.html                    <- your website
   README.md                     <- this file
   ```

   > 💡 **Hidden-folder tip:** `.github` starts with a dot, so some
   > computers hide it. On Mac press `Cmd + Shift + .` in Finder to show
   > hidden files; on Windows enable "Hidden items" in File Explorer's
   > View menu. If dragging still skips it, upload the rest first, then
   > in GitHub use **Add file → Create new file**, type
   > `.github/workflows/radar.yml` as the name (GitHub creates the
   > folders for you) and paste in that file's contents.

4. Scroll down, click **Commit changes**.

## Step 4 — Give the robot your secret topic (1 min)

1. In your repo: **Settings → Secrets and variables → Actions**.
2. Click **New repository secret**.
3. Name: `NTFY_TOPIC`
4. Secret: your exact topic name from Step 1.
5. Click **Add secret**.

## Step 5 — Turn the robot on + send yourself a test buzz (1 min)

1. Click the **Actions** tab. If GitHub asks, click
   **"I understand my workflows, enable them"**.
2. Click **MEX Fare Radar** in the left list.
3. Click **Run workflow** (right side).
4. Tick **"Send a test buzz…"** → **Run workflow**.
5. Within about a minute, your phone should buzz:
   *"MEX Fare Radar test — It works."* 🎉

   No buzz? Check: ntfy app subscribed to the exact same topic name
   (copy-paste beats typing), iPhone notifications allowed for ntfy,
   and the secret is named exactly `NTFY_TOPIC`.

6. Run it once more **without** the test tick — that's a real check.
   From now on it runs itself every ~5 minutes.

## Step 6 — Turn on your website (1 min)

1. **Settings → Pages**.
2. Under "Build and deployment": Source = **Deploy from a branch**,
   Branch = **main**, folder = **/ (root)**. Click **Save**.
3. Wait a minute, refresh the Pages settings — your website URL appears:
   `https://YOUR-USERNAME.github.io/mex-fare-radar/`
4. Open it on your iPhone in Safari → **Share → Add to Home Screen**.
   Now it's an app icon on your phone. 📱

The website starts empty ("The radar is on") and fills itself as the
robot finds real deals. Tap any deal card to open it and book.

---

## How it works, in plain words

- Every ~5 minutes, GitHub wakes the robot for a few seconds.
- The robot reads the public feeds of Fly4Free, The Flight Deal,
  Thrifty Traveler, Fare Deal Alert and Travel Pirates (Secret Flying
  blocks robots, so it usually can't be read — the robot tries anyway
  and moves on).
- It keeps only deals mentioning **Mexico City / MEX**, throws away
  NLU/Felipe Ángeles/Toluca, and never buzzes twice for the same deal.
- **Buzz rule:** mistake/error fare → buzz immediately. Priced around
  **US$300 per person or less** → buzz. Anything else is quietly saved
  to your website for browsing.
- New deals are saved back into the repo, so your website updates
  itself. Those saves also keep GitHub from switching the robot off
  (it auto-disables schedules after 60 days of total inactivity — if
  that ever happens, open the Actions tab and re-enable it).

## Honest limits

- **Near-instant, not instant.** GitHub checks every ~5 minutes and can
  delay runs at busy times. A mistake fare that lives for 3 minutes
  can be missed. Most live longer — and you'll still beat everyone
  refreshing websites by hand.
- **Feed headlines only.** The robot sees what deal sites post. It
  doesn't search every airline itself, so it can miss deals nobody
  posted about, and a headline price can occasionally be wrong or
  already gone. **Always verify the fare on the booking page before
  paying**, and book fast — crazy fares vanish.
- **Prices are per person**, roundtrip, unless the deal post says
  otherwise. Budget airlines may add bag/seat fees on top.
- **Your topic name is the only lock** on your alerts. Keep it long,
  random, and private (Step 1).

## Files

| File | What it is |
|---|---|
| `.github/workflows/radar.yml` | The robot's schedule (every 5 min) + manual run/test button |
| `scripts/check_deals.py` | The robot: reads feeds, filters MEX, saves deals, buzzes ntfy |
| `data/deals.json` | Deals for the website (robot writes this) |
| `data/seen.json` | Already-seen deals, so you never get buzzed twice |
| `index.html` | Your deals website (GitHub Pages) |
