# Goldenstate College – Football Club Attendance System

RFID card + facial scanner, QR backup, staff dashboard, staff login sheet, monthly
attendance sheets and printable reports – with a built-in SQLite database.

## Folder
```
goldenstate-attendance/
├── index.html             main page (also opens as /check1.html)
├── css/styles.css         print styles
├── js/app.js              all system logic
├── js/db-sync.js          saves/loads everything to the database
├── js/liveness.js         blink / smile anti-spoofing (MediaPipe)
├── js/face-id.js          face recognition: who is this? (face-api.js)
├── js/qrcode.js           QR code generator (bundled, MIT)
├── js/tailwind-config.js  club colors (blue / yellow)
├── assets/logo.png        club logo
├── vendor/                Tailwind + icons + jsQR scanner for offline use (see step 2)
├── server.py              local server + SQLite database (nothing to install)
├── setup_offline.py       one-time download of Tailwind + icons
├── start.bat              Windows double-click launcher
├── data/                  created automatically: attendance.db + backups/
└── .vscode/               VS Code settings, tasks, debug configs
```

## 1. Run it (VS Code)
1. File → Open Folder → `goldenstate-attendance`
2. Terminal → `python server.py`  (or Ctrl+Shift+B, or double-click `start.bat`)
3. Browser opens at **http://localhost:8000**

The badge at the bottom-left shows **Database: saved** when it is working.
(Live Server also opens the page, but it has no database – the badge turns
orange and data is kept in the browser only. Use `python server.py` instead.)

## 2. Look identical with no internet (do once)
```
python setup_offline.py
```
Saves Tailwind CSS, the icon font, the QR scanner (jsQR) and the MediaPipe face model into `vendor/`.

## Anti-spoofing (blink / smile)
- On the scanner screen the system asks for a **random** challenge (BLINK or SMILE). The athlete
  must first show a relaxed face for a moment, then do the action within 8 seconds, with the face
  centered. A printed photo or a still image on a phone cannot do this.
- Needs the face model from `python setup_offline.py` (falls back to the CDN if online).
  If the model can't load, the face scan stays **locked** (QR backup still works).
- Registration also requires a whole face to be detected before capture.
- Limit: a live video replay of the athlete could still pass. Using the QR backup or a staff
  member nearby covers that; stronger checks (depth / texture models) can be added later.

## Face recognition (who is it?)
- After the liveness check passes, the scanner captures a few frames, turns the face into a 128-number
  descriptor and compares it with every registered athlete (`js/face-id.js`).
- It logs an athlete only if the best match is close enough (distance < 0.50) **and** clearly better than the
  second best. Otherwise it shows **NOT RECOGNISED** and logs nobody (use the QR backup).
- Registration averages 6 frames into one descriptor and warns if the face already belongs to another athlete.
- **Athletes registered before this update have no real face data.** In the dashboard table their face button is
  a pulsing red frowning face: click it and capture their face once. Green smiling face = registered.
- Needs `python setup_offline.py` once (downloads face-api.js + 3 small models into `vendor/face-api/`).
  If the models cannot load, the face scan stays **locked** (QR backup still works).
- Tuning: `THRESHOLD` / `MARGIN` at the top of `js/face-id.js` (lower = stricter).
- Limit: a live video replay of the athlete can still pass the blink/smile check.

## RFID card (starts the face scan)
Flow at the scanner: **tap card → "look at the camera" → blink/smile liveness check → the face must
match the owner of THAT card → logs IN / OUT** (same schedule rules as before). Facial recognition
now stays asleep until a registered card is tapped, and it only has to confirm one person (the card
owner) instead of searching everyone. The QR backup still works on its own.

- **Readers that work (no drivers):**
  1. **USB RFID reader** (125 kHz EM4100 or 13.56 MHz). These act like a keyboard: they type the card
     number very fast and press Enter. The scanner page recognises that fast burst. Normal typing is never
     treated as a card, and the card is only read on the scanner page or inside the card boxes below.
  2. **Phone / tablet NFC** – the **Phone NFC** button on the scanner page (Chrome on Android, https only).
- **Give a card to an athlete:** *Register Athlete* has an **RFID Card** box (click it, tap the card), or use
  the **ID-card button** in the athlete table (red pulsing = no card yet; click to add, replace or remove).
  One card can belong to only one athlete.
- **Use the same reader for registering and for the kiosk.** A USB reader may print the card number in
  decimal while phone NFC gives the hex UID, so the same card can read differently on the two.
- **What the scanner says:** card not registered · no face registered for this card · outside logging hours /
  already logged in / already logged out (refused straight away, no face check) · face does not match the card.
- After a tap the athlete has 25 seconds to do the face check (`RFID_ARM_MS` in `js/app.js`).
- **Turn the card requirement off:** set `RFID_REQUIRED = false` at the top of the RFID section in `js/app.js`
  to get the old always-on face scan back (cards are then optional).
- Tuning for the card-reader detection: `RFID_KEY_GAP_MS`, `RFID_MIN_LEN` in the same place.
- Security note: a card plus a matching live face is required, so a lost or borrowed card alone cannot log
  anyone in. The QR code remains a weaker backup (it needs no face) and is tagged **QR** in the table.

## Staff login sheet
**Dashboard → Staff Login Sheet** lists every dashboard login: date, name, **logged in**, **logged out**,
duration and status (*Logged in*, *Logged out*, *Page closed*, or *No logout* when the browser was closed or
the device switched off – then the last-seen time is shown). The Main Admin sees all accounts (filter by
account or day, see who is logged in right now, **Export CSV**); a coach sees only their own logins.
The data is saved in the database (table `login_log`) like everything else.

## QR code backup
- Every athlete has a private QR code (created automatically, also for athletes registered earlier).
- **Dashboard → Athlete QR Codes** (admin sees all athletes, a coach sees only their own):
  download a card as PNG, print one card or the whole list, or press **New** to cancel a
  lost/shared code and issue a replacement. The QR icon in the athlete table opens one athlete.
  A new athlete's code opens right after registering.
- **Scanner screen:** the athlete holds the code up to the same webcam. It logs IN / OUT with the
  same schedule rules as the face scan. QR logins/logouts get a blue **QR** tag in the table and
  live feed so coaches can review them.
- Needs `python setup_offline.py` once (downloads the jsQR scanner). Chrome/Edge on Android and
  Mac use the browser's built-in scanner; Windows needs jsQR.

## Database
- File: `data/attendance.db` (SQLite). Copy this one file to back up everything.
- A backup is made automatically every day in `data/backups/` (last 30 kept).
- **First run:** anything already saved in the browser is moved into the database.
- **Another browser/computer pointing at the same server** sees the same data.
- If the server stops while the page is open, saving continues in the browser and
  is uploaded automatically when the server is back.
- Badge links: **Excel/CSV** (attendance export, add `?month=2026-10` to the
  address for one month) and **Backup** (downloads the .db file).

Tables (open with the *SQLite Viewer* VS Code extension or DB Browser for SQLite):
`athletes` (includes the `rfid` card number), `attendance` (one row per athlete per day),
`attendance_edits` (who edited), `audit_log`, `login_log` (staff logins), `accounts`,
`kv` (exact copy of the app's saved state).

Edit the athlete/attendance data in the app, not directly in the tables (the app's `kv`
copy is what it reads).

## Login
Default password for every account: `123456`

## Notes
- By default only this computer can reach the server. For other devices on the
  Wi-Fi run `python server.py --lan`. Their camera still needs HTTPS.
- Use `http://localhost` – the camera is blocked on plain `file://` pages.

## Publish online for free + work offline (PWA)
The app is now an installable offline web app (`manifest.webmanifest`, `sw.js`).
It is plain static files, so any free static host works. HTTPS is provided automatically
and is required for the camera.

**Fastest (no account tools): Netlify Drop** – go to https://app.netlify.com/drop and drag this
whole folder onto the page. You get a free `https://….netlify.app` link.

**GitHub Pages:** create a repo, upload this folder, then Settings → Pages → Source: *GitHub Actions*
(`.github/workflows/pages.yml` is included). Link: `https://<you>.github.io/<repo>/`.

**Cloudflare Pages:** Workers & Pages → Create → Pages → Upload assets → drop this folder.

**Offline:** open the site once while online (let the face models load by opening the scanner once),
then use the browser's *Install app* / *Add to Home screen*. After that it opens with no internet.
Run `python setup_offline.py` before uploading if you want everything bundled instead of cached on first visit.

**Important – data on the hosted version:** there is no server database there. Each device saves
to its own browser storage (same as running without `server.py`), so data is NOT shared between
devices. For shared data keep using `python server.py` on one computer.
