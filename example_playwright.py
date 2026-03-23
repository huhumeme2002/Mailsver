"""
Example: Playwright auto sign-up with verification email.

This script demonstrates how to:
1. Sign up on chat.qwen.ai with a catch-all email
2. Poll the mail API for the verification email
3. Extract and visit the activation link
"""
import httpx
import asyncio
from playwright.async_api import async_playwright

# --- Config ---
MAIL_API = "http://127.0.0.1:8899"
API_TOKEN = "your-api-token-here"
DOMAIN = "yourdomain.com"

HEADERS = {"Authorization": f"Bearer {API_TOKEN}"}


async def wait_for_verification_email(email_addr: str, timeout: int = 60) -> dict:
    """Poll mail API for verification email with long-poll."""
    async with httpx.AsyncClient(timeout=timeout + 5) as client:
        resp = await client.get(
            f"{MAIL_API}/api/mail/inbox",
            params={"to": email_addr, "wait": timeout, "search": "activate"},
            headers=HEADERS,
        )
        if resp.status_code == 200:
            return resp.json()
        raise TimeoutError(f"No verification email for {email_addr} within {timeout}s")


async def cleanup_inbox(email_addr: str):
    """Delete all emails for this address."""
    async with httpx.AsyncClient() as client:
        await client.delete(
            f"{MAIL_API}/api/mail/inbox",
            params={"to": email_addr},
            headers=HEADERS,
        )


async def main():
    import uuid
    random_user = f"user-{uuid.uuid4().hex[:8]}"
    email_addr = f"{random_user}@{DOMAIN}"

    print(f"Signing up with: {email_addr}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        # --- 1. Sign up ---
        await page.goto("https://chat.qwen.ai/sign-up")
        await page.fill('input[name="email"]', email_addr)
        await page.click('button[type="submit"]')

        # --- 2. Wait for verification email ---
        print("Waiting for verification email...")
        mail = await wait_for_verification_email(email_addr, timeout=60)

        print(f"Got email: {mail['subject']}")
        print(f"Links found: {mail['links']}")

        # --- 3. Find and visit activation link ---
        activation_link = None
        for link in mail["links"]:
            if "activate" in link or "verify" in link or "confirm" in link:
                activation_link = link
                break

        if activation_link:
            print(f"Visiting: {activation_link}")
            await page.goto(activation_link)
            await page.wait_for_load_state("networkidle")
            print("Account activated!")
        else:
            print("No activation link found in email")
            print(f"Email body: {mail['body'][:500]}")

        # --- 4. Cleanup ---
        await cleanup_inbox(email_addr)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
