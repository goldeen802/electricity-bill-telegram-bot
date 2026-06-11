# 🏠 Electricity Bill Splitter

This little program splits the monthly electricity bill for our house and
sends each room a WhatsApp message telling them how much to pay — automatically.

You don't need to be good with computers to use it. Just follow the steps
below **in order**. It looks long because every click is explained, but the
whole thing takes about 10 minutes the first time, and under a minute after that.

---

## 🧠 What does it actually do?

Every month it does these things for you:

1. Opens WhatsApp and reads the **electricity bill PDF** and the **meter
   readings** people typed in the group (like `BR 3069`, `SR1 1290`, `SR2 2960`).
2. Works out **how much each room owes** using the House Fund spreadsheet.
3. Writes a friendly payment message for each room (with the Maybank QR code).
4. Sends those messages back in WhatsApp.

You stay in control — it **pauses and shows you everything** before sending,
so nothing goes out without your OK.

---

## ✅ What you need before you start

- A **Windows computer** (Windows 10 or 11).
- **Microsoft Excel** installed (the bill calculation uses it).
- A **phone with WhatsApp** (to scan a QR code the first time, just like
  WhatsApp Web).

That's it.

---

## 🟢 STEP 1 — Install Python (one time only)

Python is the engine this program runs on. You only install it once.

1. Go to **https://www.python.org/downloads/**
2. Click the big yellow **"Download Python"** button.
3. Open the file you just downloaded.
4. **VERY IMPORTANT:** on the first screen, tick the box at the bottom that
   says **"Add python.exe to PATH"**. Then click **"Install Now"**.

   ![tick add to path](https://docs.python.org/3/_images/win_installer.png)

   > Don't worry if you forget to tick it — this program is built to still
   > find Python anyway. But ticking it makes life easier.
5. Wait for it to finish, then click **Close**.

---

## 🟢 STEP 2 — Download this program

If you're reading this on GitHub:

1. Click the green **`< > Code`** button near the top of the page.
2. Click **"Download ZIP"**.
3. Find the downloaded ZIP file (usually in your **Downloads** folder),
   **right-click it → "Extract All" → "Extract"**.
4. You now have a folder with all the files inside. Keep it somewhere easy,
   like your Desktop.

---

## 🟢 STEP 3 — First-time setup (one time only)

1. Open the program folder.
2. Double-click **`setup.bat`**.
3. A black window opens and starts installing things. **Just wait** — it can
   take a few minutes. When it says **"Setup complete!"**, you can close it.

   > If Windows shows a blue "Windows protected your PC" box, click
   > **"More info" → "Run anyway"**. This is normal for `.bat` files.

---

## 🟢 STEP 4 — Add your own details (one time only)

The program needs to know **your** phone numbers, spreadsheet, and QR code.

1. In the folder, find the file **`config.example.json`**. Make a copy of it
   and **rename the copy to `config.json`** (exactly that name).
2. Open `config.json` with **Notepad** (right-click → Open with → Notepad).
3. Under **`room_contacts`**, replace the fake numbers with the **real
   WhatsApp numbers** of each room's people.
   - Use **country code, digits only, no `+` and no spaces.**
   - Malaysia example: the number `012-345 6789` is written as `60123456789`.
4. Save the file (Ctrl + S) and close Notepad.
5. Put your spreadsheet file **`House Fund.xlsm`** into the same folder.
6. Put your Maybank QR code picture into the **`assets`** folder, named
   **`maybank_qr.jpeg`**.

> 💡 How people should type readings in the WhatsApp group:
> `BR 3069` for the Big Room, `SR1 1290` for the Single Room, `SR2 2960`
> for the Small Room. It also understands them stuck together, like
> `BR3069`, `SR11290`, `SR22960`.

---

## 🟢 STEP 5 — Run it (every month)

1. Double-click **`run.bat`**.
2. Follow the messages on screen. It walks you through 6 steps and **pauses**
   so you can check each one:
   - **First time only:** a browser opens showing a WhatsApp QR code — open
     WhatsApp on your phone → **Settings → Linked Devices → Link a Device** →
     scan the code. (Next months it stays logged in, no scanning needed.)
   - It reads the bill and the readings, calculates each room's share, and
     **shows you the exact messages** it's about to send.
   - When you're happy, press **Enter** to send them. To stop at any time,
     close the window or press **Ctrl + C**.

Done! Each room gets their message. 🎉

---

## ❓ Something went wrong?

| What you see | What to do |
|---|---|
| "Python not found" | Re-do **STEP 1** and make sure you tick **"Add python.exe to PATH"**. Then run `setup.bat` again. |
| "Excel workbook not found" | Make sure **`House Fund.xlsm`** is in the program folder (STEP 4.5). |
| "QR image not found" | Make sure your QR picture is at **`assets/maybank_qr.jpeg`** (STEP 4.6). |
| "Placeholder phone number" | You still have fake numbers in `config.json`. Put the real ones in (STEP 4.3). |
| A room shows **MISSING** | Nobody typed that room's reading in WhatsApp, or it was typed in a way it didn't understand. Ask them to send e.g. `SR1 1290`, then run again. |
| The window closes too fast | Run `setup.bat` again — error messages now stay on screen so you can read them. |

---

## 🔒 A note on privacy

This folder contains personal things — phone numbers, your payment QR, the
House Fund spreadsheet, and your saved WhatsApp login. **These are NOT shared
on GitHub** (a `.gitignore` file keeps them on your computer only). If you ever
share this project, only the program code and this guide go out, never your
private files.

---

## 🛠️ For curious / technical users

The pipeline is 6 file-based steps, each independently runnable. See
[`00-overview.md`](00-overview.md) for the architecture and the numbered
`0X-*.md` docs for each part. Run the tests with:

```bash
python -m unittest discover -s tests
```
