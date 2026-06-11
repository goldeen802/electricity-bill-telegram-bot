"""Send WhatsApp messages with QR image attachment via WhatsApp Web."""
import json
import sys
import time
import random
from pathlib import Path

from playwright.sync_api import sync_playwright


# Selectors — update here if WhatsApp Web DOM changes
SEL_COMPOSE     = '[data-testid="conversation-compose-box-input"]'
SEL_ATTACH      = '[data-icon="plus-rounded"]'
SEL_PHOTOS_ITEM = '[aria-label="Photos & videos"]'
SEL_IMG_PREVIEW = '[data-testid="media-caption-input-container"]'
SEL_SEND_IMAGE  = '[data-icon="wds-ic-send-filled"]'


def validate(messages, qr_path, messages_path):
    """Pre-flight checks. Returns list of error strings (empty = all good)."""
    errors = []
    if not Path(messages_path).exists():
        errors.append(
            f"messages.json not found: {messages_path}. Run message_generator.py first."
        )
    if not Path(qr_path).exists():
        errors.append(f"QR image not found: {qr_path}.")
    for msg in messages:
        room = msg["room"]
        n_recipients = len(msg["recipients"])
        n_people = msg["num_people"]
        if n_recipients != n_people:
            errors.append(
                f"ERROR: {room} has {n_people} people in Excel but "
                f"{n_recipients} phone number(s) in config. "
                "Fix room_contacts in config.json."
            )
    return errors


def send_to_recipient(page, phone, qr_path, text):
    """
    Navigate to a WhatsApp chat, send QR image then payment text.
    Returns True on success, False if the chat fails to load.
    """
    page.goto(f"https://web.whatsapp.com/send?phone={phone}")

    try:
        page.wait_for_selector(SEL_COMPOSE, timeout=30_000)
    except Exception:
        print(f"  Warning: chat for {phone} failed to load — skipping.", file=sys.stderr)
        return False

    # --- Attach QR image via Photos & videos menu ---
    # (Setting file directly on the hidden image input would send it as a sticker.)
    page.click(SEL_ATTACH)
    photos_btn = page.locator(SEL_PHOTOS_ITEM)
    photos_btn.wait_for(state="visible", timeout=10_000)
    time.sleep(0.6)   # let menu animation finish so element stays stable

    abs_qr = str(Path(qr_path).resolve())
    with page.expect_file_chooser(timeout=10_000) as fc_info:
        photos_btn.click()
    fc_info.value.set_files(abs_qr)

    # Wait for the send button (real preview-ready signal) and click it
    page.locator(SEL_SEND_IMAGE).wait_for(state="visible", timeout=15_000)
    time.sleep(0.4)
    page.click(SEL_SEND_IMAGE)
    time.sleep(0.8)

    # --- Send text message via clipboard paste (much faster than typing) ---
    page.evaluate("(t) => navigator.clipboard.writeText(t)", text)
    page.click(SEL_COMPOSE)
    page.keyboard.press("Control+V")
    page.keyboard.press("Enter")

    time.sleep(random.uniform(0.8, 1.2))
    return True


def run_sender(config):
    """Load messages.json, validate, open browser, send all messages."""
    qr_path = config["messaging"]["qr_image_path"]
    messages_path = Path(config["paths"]["output"]) / "messages.json"

    with open(messages_path, encoding="utf-8") as f:
        data = json.load(f)
    messages = data["messages"]

    errors = validate(messages, qr_path, str(messages_path))
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        sys.exit(1)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir="data/playwright_profile",
            headless=False,
            args=["--no-sandbox", "--start-maximized"],
            no_viewport=True,
        )
        context.grant_permissions(["clipboard-read", "clipboard-write"])
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://web.whatsapp.com")
        page.wait_for_load_state("domcontentloaded")

        print("Waiting for WhatsApp Web to load...")
        print("If a QR code appears in the browser window, scan it with your phone.")
        page.wait_for_selector('#pane-side', timeout=120_000)
        print("WhatsApp loaded.")

        try:
            for msg in messages:
                room = msg["room"]
                text = msg["text"]
                print(f"\n--- {room} ---")
                for phone in msg["recipients"]:
                    print(f"  Sending to {phone}...")
                    ok = send_to_recipient(page, phone, qr_path, text)
                    if ok:
                        print(f"  Sent.")
        finally:
            time.sleep(1)
            context.close()


def main():
    try:
        with open("config.json", encoding="utf-8") as f:
            config = json.load(f)
        run_sender(config)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        print(f"Data error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
