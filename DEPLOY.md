# Deployment Guide — House Bot on an Always-On Oracle VM

How to move the Telegram bot off your laptop and onto a **free, always-on**
Oracle Cloud VM, so scheduled jobs (e.g. the Monday 08:00 chores assignment)
fire reliably even when your laptop is off.

> **One bot, one process.** The chores feature is integrated into the existing
> bill bot — same codebase, same token, same `bot.py`. You run **one** systemd
> service, not two.

> **Catch-up safety net.** Chores assignment is driven by an hourly heartbeat,
> not a single fixed alarm. If the host happens to be off at Monday 08:00, the
> assignment goes out on the next boot/heartbeat instead — late, but never
> skipped and never sent twice (guarded by the stored `last_assigned_iso_week`).
> An always-on VM simply means it lands on time.

---

## 0. Before you start

### What you need
- An email + a phone number + a credit/debit card (for identity only — you stay
  $0 inside the Always Free limits).
- An SSH client. Windows 10/11 already has one (`ssh` in PowerShell).
- Your project folder locally, including its **state**, not just the code:
  - `bot.py`, `*.py`, `requirements.txt`
  - `config.json` (the real one, not `config.example.json`)
  - `.env` (holds `TELEGRAM_BOT_TOKEN`)
  - `data/` (`registry.json`, `cycle.json`, the Excel ledger) ← **the bot's memory**
  - the QR image referenced by `config.json` (e.g. `qr.png`)

### Why a cloud VM (and not the Cloudera/VirtualBox VM)
A VirtualBox VM runs **on your laptop**, so it sleeps when the laptop sleeps —
it does nothing for 24/7 uptime. You need a machine that is *itself* always
powered. An Oracle Always Free VM is that machine, at no cost.

### What this guide does NOT require
- **No inbound ports / no domain / no SSL.** The bot uses long-polling, which
  makes only **outbound** HTTPS calls to Telegram. Leave the firewall default
  (SSH only). You never expose the bot to the internet.

---

## 1. Create the Oracle VM

1. Sign up at **oracle.com/cloud/free**.
2. **Choose your home region carefully — it is permanent.** Pick one near
   Malaysia: **Singapore (`ap-singapore-1`)**.
3. After signup, in the console go to **Billing → Upgrade to Pay As You Go**
   and add a card.
   - You remain **$0** as long as you only use Always Free shapes.
   - This **stops Oracle from reclaiming the instance when idle** (a real risk
     on un-upgraded free accounts).
4. Create the instance:
   - **Menu → Compute → Instances → Create Instance**
   - **Image:** Canonical **Ubuntu 22.04** (or 24.04) LTS
   - **Shape:** **VM.Standard.E2.1.Micro** (AMD x86, 1/8 OCPU, 1 GB RAM,
     Always Free eligible)
   - **SSH keys:** choose **Generate a key pair**, then **download the private
     key** (`.key` / `.pem`). Keep it safe — you can't re-download it.
   - Leave networking at defaults (a VCN + public IP are created; SSH/22 is
     already allowed).
   - Click **Create**, wait for state **Running**, and note the **public IP**.

> **"Out of host capacity"?** E2.1.Micro is popular. Retry in a different
> Availability Domain, or temporarily pick the **A1 (Ampere ARM)** Always Free
> shape — all dependencies have ARM wheels, so it works too. x86 is just the
> safer default.

---

## 2. Connect via SSH

From your laptop (PowerShell on Windows). The default Ubuntu user is `ubuntu`:

```bash
# Lock down the key file's permissions first (Windows: skip; Linux/macOS:)
chmod 600 /path/to/your_key.key

ssh -i /path/to/your_key.key ubuntu@<public-ip>
```

If it asks to trust the host, type `yes`. You're now on the server.

---

## 3. Install the base system packages

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-venv python3-pip
```

Ubuntu 22.04 ships Python 3.10; 24.04 ships 3.12. Either satisfies the bot's
requirement of **Python 3.9+**.

---

## 4. Set the timezone

So the scheduled jobs fire at Malaysian local time:

```bash
sudo timedatectl set-timezone Asia/Kuala_Lumpur
timedatectl        # verify "Time zone: Asia/Kuala_Lumpur (+08, ...)"
```

(The bot's scheduler is *also* configured with this timezone explicitly, so
this is belt-and-suspenders — but set it anyway; it keeps logs sane too.)

---

## 5. Add a 1 GB swap file (recommended)

The E2.1.Micro has only 1 GB of RAM. The bot idles small, but parsing a PDF can
spike memory; swap prevents an out-of-memory kill.

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab   # persist across reboots
free -h        # verify Swap shows 1.0Gi
```

---

## 6. Copy the project onto the server

Run these **from your laptop** (a second terminal, not the SSH session).
Replace `<ip>` and the key path.

```bash
# Code + config
scp -i your_key.key -r ./Electricity-Bill-Splitter ubuntu@<ip>:/home/ubuntu/

# Make sure STATE came along (these are easy to forget — they are the bot's memory):
scp -i your_key.key -r ./Electricity-Bill-Splitter/data    ubuntu@<ip>:/home/ubuntu/Electricity-Bill-Splitter/
scp -i your_key.key      ./Electricity-Bill-Splitter/config.json ubuntu@<ip>:/home/ubuntu/Electricity-Bill-Splitter/
scp -i your_key.key      ./Electricity-Bill-Splitter/qr.png      ubuntu@<ip>:/home/ubuntu/Electricity-Bill-Splitter/
```

> **Do NOT copy `.env` this way.** Editing it on Windows can leave Windows line
> endings (CRLF) that corrupt the token line. Recreate it on the server in the
> next step.

---

## 7. Recreate the secrets file (`.env`) on the server

```bash
nano /home/ubuntu/Electricity-Bill-Splitter/.env
```

Put your token in it (the bot reads this via `load_dotenv()`):

```
TELEGRAM_BOT_TOKEN=123456789:your-real-bot-token-here
```

Save with `Ctrl+O`, `Enter`, then exit with `Ctrl+X`.

---

## 8. Create the Python virtual environment and install dependencies

```bash
cd /home/ubuntu/Electricity-Bill-Splitter
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

# The scheduled-jobs feature (chores) needs the JobQueue extra:
.venv/bin/pip install "python-telegram-bot[job-queue]==21.6"
```

Quick sanity check that it imports cleanly:

```bash
.venv/bin/python -c "import telegram, telegram.ext; print('telegram OK')"
```

---

## 9. Run the bot as a systemd service

This replaces the Windows Startup-folder trick. systemd **auto-starts on boot**,
**auto-restarts on crash**, and gives you **real logs**.

Create the unit file:

```bash
sudo nano /etc/systemd/system/housebot.service
```

Paste:

```ini
[Unit]
Description=House Telegram Bot (bills + chores)
After=network-online.target
Wants=network-online.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/Electricity-Bill-Splitter
ExecStart=/home/ubuntu/Electricity-Bill-Splitter/.venv/bin/python bot.py
Restart=always
RestartSec=5
Environment=TZ=Asia/Kuala_Lumpur

[Install]
WantedBy=multi-user.target
```

Enable and start it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now housebot
```

---

## 10. Verify it's running

```bash
systemctl status housebot        # should say "active (running)"
journalctl -u housebot -f        # live logs — watch it poll Telegram; Ctrl+C to stop watching
```

Then, from Telegram, send the bot a command (e.g. `/start` or `/status`) and
confirm it responds. Done — it now runs 24/7.

---

## 11. Day-to-day operations

| Task | Command |
|---|---|
| View live logs | `journalctl -u housebot -f` |
| View recent logs | `journalctl -u housebot -n 100 --no-pager` |
| Restart the bot | `sudo systemctl restart housebot` |
| Stop the bot | `sudo systemctl stop housebot` |
| Start the bot | `sudo systemctl start housebot` |
| Check status | `systemctl status housebot` |

### Deploying a code update later
```bash
# from laptop: copy changed files up (example: the whole repo, excluding state)
scp -i your_key.key ./Electricity-Bill-Splitter/*.py ubuntu@<ip>:/home/ubuntu/Electricity-Bill-Splitter/

# on the server: (re)install deps if requirements changed, then restart
cd /home/ubuntu/Electricity-Bill-Splitter
.venv/bin/pip install -r requirements.txt
sudo systemctl restart housebot
```

> When updating, **never overwrite `data/`, `config.json`, or `.env`** on the
> server — those hold live state and secrets. Copy only code files.

### Back up the bot's memory
The important state is tiny. Pull it down occasionally:
```bash
# from laptop
scp -i your_key.key -r ubuntu@<ip>:/home/ubuntu/Electricity-Bill-Splitter/data ./backup-$(date +%F)
```

---

## 12. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `systemctl status` shows `failed` | Run `journalctl -u housebot -n 50` to read the traceback. |
| `KeyError: 'TELEGRAM_BOT_TOKEN'` | `.env` missing or in the wrong folder; must be in `WorkingDirectory`. |
| Bot starts then exits, `config.json` error | `config.json` wasn't copied, or is invalid JSON. |
| Everyone has to `/start` again | You forgot to copy `data/` — restore it from backup. |
| Scheduled job fires at the wrong hour | OS tz not set (Step 4) **and/or** scheduler tz not `Asia/Kuala_Lumpur`. |
| Can't SSH in | Wrong key, wrong user (must be `ubuntu`), or instance not `Running`. |
| Instance disappeared | Free account idle-reclaimed it — do the **PAYG upgrade** (Step 1.3). |
| Out-of-memory / random restarts | Add the swap file (Step 5). |

---

## 13. Migration effort summary

**Low — roughly 1–2 hours, mostly one-time.**

- The Python code is unchanged: it already uses long-polling (no URL/port/
  webhook work) and `pathlib`, so paths work on Linux.
- You drop the Windows-specific auto-start (`setup.bat`, Startup folder) —
  `systemctl enable --now` is the more robust Linux equivalent.
- Watch for: copying the `data/` state, recreating `.env` fresh on the server
  (CRLF), and confirming the timezone.
- Both the bill and chores features run inside the **one** service on the 1 GB
  VM with room to spare.
