"""Scrape the BH Electricity Bill WhatsApp group and write data/raw/manifest.json."""
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright


# ---------------------------------------------------------------------------
# Pure helpers — no browser dependency, fully unit-testable
# ---------------------------------------------------------------------------

def _parse_date_separator(text):
    """
    Convert WhatsApp date separator text to YYYY-MM-DD string.
    Handles: 'Today', 'Yesterday', 'May 23, 2026'. Falls back to today.
    """
    clean = text.strip()
    lower = clean.lower()
    today = date.today()

    if lower == "today":
        return today.isoformat()
    if lower == "yesterday":
        return (today - timedelta(days=1)).isoformat()

    for fmt in ("%B %d, %Y", "%d/%m/%Y", "%d %B %Y"):
        try:
            return datetime.strptime(clean, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return today.isoformat()


def _make_pdf_filename(date_str):
    """
    Return a filename like 'tnb_bill_may2026.pdf' from a YYYY-MM-DD date string.
    """
    dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
    return f"tnb_bill_{dt.strftime('%b%Y').lower()}.pdf"


def build_manifest(items, group_name):
    """
    Return the manifest dict (does NOT write to disk).
    """
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        "group": group_name,
        "items": items,
    }


# ---------------------------------------------------------------------------
# Browser logic — covered by integration test only
# ---------------------------------------------------------------------------

class WhatsAppScraper:
    # Selectors — update here if WhatsApp Web DOM changes
    SEL_SIDEBAR     = '#pane-side'   # stable; appears once logged in
    SEL_MAIN        = '#main'
    SEL_SEARCH_CANDIDATES = [
        'input[aria-label="Search or start a new chat"]',
        'input[placeholder="Search or start a new chat"]',
        'input[data-tab="3"][role="textbox"]',
        '[data-testid="chat-list-search"]',
        '[aria-label="Search input textbox"]',
        '[aria-label="Search or start new chat"]',
        '#side input[role="textbox"]',
        '#pane-side input[role="textbox"]',
    ]
    SEL_SEARCH_ITEM   = '[data-testid="cell-frame-title"], span[title]'
    SEL_MSG_BUBBLE    = '[data-pre-plain-text]'   # current WA: each user message bubble
    SEL_MSG_TEXT      = 'span[data-testid="selectable-text"] span'
    SEL_MSG_CONTAINER = '[data-testid="msg-container"]'
    # PDF indicators inside a message container
    SEL_PDF_HINTS = [
        '[data-icon="document-pdf"]',
        '[data-icon="audio-pdf"]',
        'span[data-icon*="pdf"]',
        'div[title$=".pdf"]',
    ]
    SEL_DOWNLOAD_HINTS = [
        '[aria-label="Download"]',
        '[data-icon="audio-download"]',
        'span[data-icon="download"]',
        'div[role="button"][title*="Download"]',
    ]

    def __init__(self, page, config):
        self.page = page
        self.config = config
        self.group_name = config["whatsapp_group_name"]
        self.raw_dir = Path(config["paths"]["raw"])
        self.raw_dir.mkdir(parents=True, exist_ok=True)

    def _save_debug_info(self):
        """Save current page screenshot + HTML for diagnosing selector failures."""
        debug_dir = Path("data/debug")
        debug_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.page.screenshot(path=str(debug_dir / "whatsapp_state.png"), full_page=True)
        except Exception as e:
            print(f"  (screenshot failed: {e})", file=sys.stderr)
        try:
            html = self.page.content()
            with open(debug_dir / "whatsapp_state.html", "w", encoding="utf-8") as f:
                f.write(html)
        except Exception as e:
            print(f"  (html dump failed: {e})", file=sys.stderr)

    def navigate_to_group(self):
        """Open WhatsApp Web, wait for load, search for group, open it."""
        self.page.goto("https://web.whatsapp.com")
        self.page.wait_for_load_state("domcontentloaded")

        print("Waiting for WhatsApp Web to load...")
        print("If a QR code appears in the browser window, scan it with your phone.")
        # Wait for sidebar — stable indicator that user is logged in
        self.page.wait_for_selector(self.SEL_SIDEBAR, timeout=120_000)
        print("WhatsApp loaded.")

        # Let the chat list finish rendering
        try:
            self.page.wait_for_load_state("networkidle", timeout=20_000)
        except Exception:
            pass
        time.sleep(3)

        # Find and click the search box (try each candidate selector in order)
        search_sel = None
        for sel in self.SEL_SEARCH_CANDIDATES:
            if self.page.locator(sel).count() > 0:
                search_sel = sel
                print(f"Search box found: {sel}")
                break
        if not search_sel:
            self._save_debug_info()
            raise RuntimeError(
                "Could not find the WhatsApp Web search box.\n"
                "Debug screenshot + HTML saved to data/debug/.\n"
                "Open data/debug/whatsapp_state.html, find the search box element,\n"
                "and add its selector to SEL_SEARCH_CANDIDATES in whatsapp_scraper.py."
            )
        self.page.click(search_sel)
        self.page.keyboard.type(self.group_name, delay=80)
        time.sleep(1.5)

        # Click the first result whose title matches the group name exactly
        items = self.page.locator(self.SEL_SEARCH_ITEM).all()
        for item in items:
            if self.group_name in (item.text_content() or ""):
                item.click()
                break
        else:
            raise RuntimeError(
                f"Group '{self.group_name}' not found in search results. "
                "Check the group name in config.json."
            )

        # Wait for the main chat area to be ready
        self.page.wait_for_selector(self.SEL_MAIN, timeout=15_000)
        time.sleep(2)

    def _scroll_history(self, scrolls=5):
        """Scroll the message list up to load older messages (e.g. monthly PDF)."""
        for _ in range(scrolls):
            try:
                # Try scrolling the conversation panel container
                self.page.evaluate("""
                    () => {
                        const main = document.querySelector('#main');
                        if (!main) return;
                        // Find the scrollable inner container
                        const scrollable = main.querySelector('div[tabindex="0"]') ||
                                           main.querySelector('[role="application"]') ||
                                           main;
                        scrollable.scrollTop = 0;
                    }
                """)
                time.sleep(1.2)
            except Exception:
                break

    def scrape_messages(self, limit=200):
        """
        Parse visible messages: text bubbles (with data-pre-plain-text)
        and PDF attachments (with document-thumb) are detected separately.
        """
        # Load older history so the monthly PDF gets into the DOM
        self._scroll_history(scrolls=6)

        items = []

        # --- Text messages ---
        bubbles = self.page.locator(self.SEL_MSG_BUBBLE).all()[-limit:]
        print(f"  Found {len(bubbles)} text bubble(s).")
        for bubble in bubbles:
            ppt = bubble.get_attribute("data-pre-plain-text") or ""
            m = re.match(r'\[(\d{1,2}:\d{2}),\s*(\d{1,2}/\d{1,2}/\d{4})\]\s*([^:]+):', ppt)
            if not m:
                continue
            time_str, date_str, sender = m.group(1), m.group(2), m.group(3).strip()
            try:
                dt = datetime.strptime(f"{date_str} {time_str}", "%d/%m/%Y %H:%M")
                timestamp = dt.strftime("%Y-%m-%dT%H:%M:00")
            except ValueError:
                timestamp = f"{date.today().isoformat()}T{time_str}:00"

            msg_text = ""
            text_loc = bubble.locator(self.SEL_MSG_TEXT)
            if text_loc.count() > 0:
                try:
                    msg_text = (text_loc.first.text_content() or "").strip()
                except Exception:
                    pass
            if msg_text:
                items.append({
                    "type": "text",
                    "sender": sender,
                    "timestamp": timestamp,
                    "message_text": msg_text,
                })

        # --- PDF attachments ---
        thumbs = self.page.locator('[data-testid="document-thumb"]').all()
        print(f"  Found {len(thumbs)} document thumbnail(s).")
        for thumb in thumbs:
            title = thumb.get_attribute("title") or ""
            mname = re.search(r'"([^"]+\.pdf)"', title, re.IGNORECASE)
            if not mname:
                continue
            filename = mname.group(1)

            container = thumb.locator("xpath=ancestor::*[@data-testid='msg-container']").first
            sender = "Me" if container.locator('[aria-label="You:"]').count() > 0 else "Unknown"

            # Timestamp: try msg-meta within container, else today
            timestamp = date.today().isoformat() + "T00:00:00"
            try:
                meta = container.locator('[data-testid="msg-meta"]').first
                if meta.count() > 0:
                    raw = (meta.text_content() or "").strip()
                    tm = re.search(r'(\d{1,2}:\d{2})', raw)
                    if tm:
                        timestamp = f"{date.today().isoformat()}T{tm.group(1)}:00"
            except Exception:
                pass

            pdf_path = self._download_pdf_via_preview(thumb, date.today().isoformat())
            if pdf_path:
                items.append({
                    "type": "pdf",
                    "file": str(pdf_path),
                    "sender": sender,
                    "timestamp": timestamp,
                    "message_text": filename,
                })

        return items

    def _download_pdf_via_preview(self, thumb, current_date):
        """Click thumb → preview opens → click Download → capture file → close."""
        try:
            thumb.scroll_into_view_if_needed(timeout=5_000)
            thumb.click()
            time.sleep(2)

            dl_btn = self.page.locator('[aria-label="Download"]').first
            try:
                dl_btn.wait_for(state="visible", timeout=10_000)
            except Exception:
                print("Warning: Download button did not appear in PDF preview.", file=sys.stderr)
                self.page.keyboard.press("Escape")
                return None

            output_path = self.raw_dir / _make_pdf_filename(current_date)
            with self.page.expect_download(timeout=30_000) as dl_info:
                dl_btn.click()
            dl_info.value.save_as(str(output_path))
            print(f"  Downloaded: {output_path}")

            self.page.keyboard.press("Escape")
            time.sleep(1)
            return output_path
        except Exception as e:
            print(f"Warning: PDF download failed — {e}", file=sys.stderr)
            try:
                self.page.keyboard.press("Escape")
            except Exception:
                pass
            return None


def run_scraper(config):
    """Open persistent browser, scrape group, write manifest.json."""
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir="data/playwright_profile",
            headless=False,
            args=["--no-sandbox", "--start-maximized"],
            no_viewport=True,
        )
        page = context.pages[0] if context.pages else context.new_page()
        try:
            scraper = WhatsAppScraper(page, config)
            scraper.navigate_to_group()
            items = scraper.scrape_messages()

            if not items:
                print("Warning: no messages found. Saving debug info...", file=sys.stderr)
                scraper._save_debug_info()
                print(
                    "Debug screenshot + HTML saved to data/debug/.\n"
                    "  Open data/debug/whatsapp_state.html and inspect a message element\n"
                    "  to find the correct selectors.",
                    file=sys.stderr,
                )

            manifest = build_manifest(items, config["whatsapp_group_name"])

            manifest_path = Path(config["paths"]["raw"]) / "manifest.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2, ensure_ascii=False)

            print(f"Manifest written: {manifest_path}")
            pdf_count = sum(1 for i in items if i["type"] == "pdf")
            txt_count = sum(1 for i in items if i["type"] == "text")
            print(f"  {pdf_count} PDF(s), {txt_count} text message(s)")
        finally:
            time.sleep(1)
            context.close()


def main():
    try:
        with open("config.json", encoding="utf-8") as f:
            config = json.load(f)
        run_scraper(config)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
