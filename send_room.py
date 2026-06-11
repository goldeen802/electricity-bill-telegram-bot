"""
Send the WhatsApp payment message to ONE or a FEW chosen rooms only
(instead of everyone). Reuses the same sending logic as whatsapp_sender.py.

Usage
-----
Easiest (double-click send_room.bat, or run with no arguments):
    python send_room.py
        -> shows a menu, you pick the room(s) by number.

By name or keyword on the command line:
    python send_room.py "Small Room"
    python send_room.py sr2
    python send_room.py sr2 br          (several rooms at once)

Skip a number that already received it (e.g. your own):
    python send_room.py sr2 --skip 60162767133
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from whatsapp_sender import send_to_recipient, validate


def _load(config):
    """Return (messages list, qr_path, messages_path)."""
    qr_path = config["messaging"]["qr_image_path"]
    messages_path = Path(config["paths"]["output"]) / "messages.json"
    if not messages_path.exists():
        print(
            f"Error: {messages_path} not found.\n"
            "Run the full pipeline first (run.bat) up to the 'Generate "
            "payment messages' step so the messages exist, then use this "
            "script to send to selected rooms.",
            file=sys.stderr,
        )
        sys.exit(1)
    with open(messages_path, encoding="utf-8") as f:
        data = json.load(f)
    return data["messages"], qr_path, str(messages_path)


def _resolve_rooms(requested, all_rooms, room_keywords):
    """
    Turn user-typed tokens (room names OR keywords like 'sr2') into the
    canonical room names from config. Case-insensitive. Returns (matched,
    unknown).
    """
    # Build a lookup: lowercased name/keyword -> canonical room name
    lookup = {}
    for room in all_rooms:
        lookup[room.lower()] = room
    for room, keywords in room_keywords.items():
        for kw in keywords:
            lookup[kw.lower()] = room

    matched, unknown = [], []
    for token in requested:
        room = lookup.get(token.strip().lower())
        if room and room not in matched:
            matched.append(room)
        elif not room:
            unknown.append(token)
    return matched, unknown


def _choose_rooms_interactively(messages):
    """Show a numbered menu and let the user pick one or more rooms."""
    print("\nWhich room(s) do you want to send to?\n")
    for i, m in enumerate(messages, 1):
        recips = ", ".join(m["recipients"])
        print(f"  {i}. {m['room']}  ({m['num_people']} person(s): {recips})")
    print("\nType the number(s), separated by space (e.g. '1' or '1 3').")
    print("Or type 'all' to send to everyone.")
    raw = input("Your choice: ").strip().lower()

    if raw == "all":
        return list(messages)
    chosen = []
    for tok in raw.split():
        if tok.isdigit() and 1 <= int(tok) <= len(messages):
            m = messages[int(tok) - 1]
            if m not in chosen:
                chosen.append(m)
    return chosen


def run_for_rooms(config, room_tokens, skip_phones):
    messages, qr_path, messages_path = _load(config)

    # --- pick which rooms ---
    if room_tokens:
        matched, unknown = _resolve_rooms(
            room_tokens, config["rooms"], config.get("room_keywords", {})
        )
        if unknown:
            print(f"Warning: unrecognised room(s): {', '.join(unknown)}", file=sys.stderr)
        selected = [m for m in messages if m["room"] in matched]
        if not selected:
            print(
                "No matching room found. Valid rooms: "
                + ", ".join(config["rooms"]),
                file=sys.stderr,
            )
            sys.exit(1)
    else:
        selected = _choose_rooms_interactively(messages)
        if not selected:
            print("Nothing selected. Exiting.")
            return

    # --- apply skip list (e.g. your own number already sent) ---
    skip = {str(p).strip() for p in skip_phones}

    # --- validate only the rooms we're about to send ---
    errors = validate(selected, qr_path, messages_path)
    if errors:
        for e in errors:
            print(e, file=sys.stderr)
        sys.exit(1)

    # --- preview + confirm ---
    print("\nAbout to send to:")
    total = 0
    for m in selected:
        recips = [p for p in m["recipients"] if p not in skip]
        skipped = [p for p in m["recipients"] if p in skip]
        total += len(recips)
        print(f"\n  --- {m['room']} ---")
        print(f"  To : {', '.join(recips) if recips else '(none — all skipped)'}")
        if skipped:
            print(f"  Skipping (already sent): {', '.join(skipped)}")
        print(f"  Msg: {m['text']}")
    if total == 0:
        print("\nEveryone in the selection is in the skip list. Nothing to send.")
        return
    print(f"\nThat is {total} message(s).")
    try:
        if input("Send now? [y/N]: ").strip().lower() != "y":
            print("Cancelled.")
            return
    except KeyboardInterrupt:
        print("\nCancelled.")
        return

    # --- send (same browser setup as whatsapp_sender.run_sender) ---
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

        print("\nWaiting for WhatsApp Web to load...")
        print("If a QR code appears in the browser window, scan it with your phone.")
        page.wait_for_selector("#pane-side", timeout=120_000)
        print("WhatsApp loaded.")

        try:
            for m in selected:
                room, text = m["room"], m["text"]
                print(f"\n--- {room} ---")
                for phone in m["recipients"]:
                    if phone in skip:
                        print(f"  Skipping {phone} (already sent).")
                        continue
                    print(f"  Sending to {phone}...")
                    if send_to_recipient(page, phone, qr_path, text):
                        print("  Sent.")
        finally:
            time.sleep(1)
            context.close()


def main():
    # Parse: positional tokens are room names/keywords; --skip <phone> repeatable
    args = sys.argv[1:]
    room_tokens, skip_phones = [], []
    i = 0
    while i < len(args):
        if args[i] == "--skip" and i + 1 < len(args):
            skip_phones.append(args[i + 1])
            i += 2
        else:
            room_tokens.append(args[i])
            i += 1

    try:
        with open("config.json", encoding="utf-8") as f:
            config = json.load(f)
        run_for_rooms(config, room_tokens, skip_phones)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except (KeyError, ValueError, json.JSONDecodeError) as e:
        print(f"Data error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
