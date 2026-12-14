"""Optional browser integration check. See frontend/README.md."""

import os
import secrets
import threading
import uvicorn
from pathlib import Path
from app.models import User
from app.services.auth import password_hasher
from main import app
from sample_events import seed
from playwright.sync_api import sync_playwright


def test_ui(auth_api, monkeypatch):
    screens = Path(os.getenv("IRL_SCREEN_DIR") or Path(__file__).resolve().parents[2] / "frontend" / "screens")
    screens.mkdir(exist_ok=True)
    client, sessions = auth_api
    password = secrets.token_hex(10)
    with sessions.begin() as db:
        seed(db)
        db.add(
            User(
                email="admin@example.com",
                password_hash=password_hasher.hash(password),
                is_admin=True,
            )
        )
    server = uvicorn.Server(uvicorn.Config(app, port=8012, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        p = browser.new_page(viewport=dict(width=1366, height=850))
        p.set_default_timeout(6000)
        p.on("pageerror", lambda e: print("ERROR", e))
        p.on("response", lambda r: print(r.url, r.status) if r.status >= 400 else None)

        def shot(name):
            p.evaluate("document.fonts.ready")
            p.wait_for_timeout(200)
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            p.screenshot(path=screens / (name + ".png"), full_page=True)

        def click(s):
            p.get_by_text(s, exact=True).first.click()

        def fill(n, v):
            p.locator("[name=" + n + "]").fill(v)

        def check_welcome(name):
            welcome = p.locator(".welcomeScreen")
            welcome.wait_for()
            assert welcome.locator("img").evaluate("""async img => {
                await img.decode()
                const r = img.getBoundingClientRect()
                return Math.abs(r.x+r.width/2-innerWidth/2)<2 && r.top>=0 &&
                    r.right<=innerWidth && r.bottom<=innerHeight
            }""")
            p.wait_for_timeout(780)
            p.screenshot(path=screens / (name + ".png"))
            welcome.wait_for(state="detached")

        try:
            # Exercise the judge path in an isolated browser session, then
            # restore the email-enabled settings for the rest of the test.
            with monkeypatch.context() as local:
                local.setenv("APP_ENV", "local")
                local.setenv("LOCAL_EMAIL_VERIFICATION", "off")
                local.setenv("PGHOST", "localhost")
                local.delenv("VERCEL", raising=False)
                judge = browser.new_page()
                judge.set_default_timeout(6000)
                judge.goto("http://localhost:5181/login")
                judge.get_by_text("Local demo", exact=False).wait_for()
                assert judge.get_by_text("Forgot password?").count() == 0
                judge.get_by_text("Create an account", exact=True).click()
                judge.get_by_label("Email address").fill("judge@example.com")
                judge.locator("[name=password]").fill(password)
                judge.locator("[name=confirm]").fill(password)
                judge.get_by_role("button", name="Create account").click()
                judge.get_by_text("All cities", exact=True).first.wait_for()
                assert not client.outbox
                judge.close()

            p.goto("http://localhost:5181", wait_until="networkidle")
            shot("login")
            p.set_viewport_size(dict(width=390, height=844))
            shot("mobile")
            click("Create an account")
            fill("email", "guest@example.com")
            fill("password", password)
            fill("confirm", password)
            click("Create account")
            p.get_by_label("Verification code").wait_for()
            assert p.url.endswith("/verify-email")
            p.reload()
            p.get_by_label("Verification code").wait_for()
            assert p.get_by_text("guest@example.com", exact=True).is_visible()
            shot("verification-mobile")
            p.get_by_label("Verification code").fill(client.outbox[-1][2])
            click("Verify email")
            check_welcome("welcome-mobile")
            click("All cities")
            p.locator(".card").first.wait_for()
            shot("explore-mobile")
            p.set_viewport_size(dict(width=1366, height=850))
            shot("explore")
            click("Filters")
            fill("venue", "Roadrunner")
            p.get_by_role("button", name="Search", exact=True).click()
            p.locator(".card").first.wait_for()
            assert p.locator(".card").count() == 1
            click("Book tickets")
            p.get_by_label("Add ticket").click()
            shot("event")

            def check_widths():
                for width, height in [
                    (320, 568),
                    (667, 375),
                    (768, 1024),
                    (900, 700),
                    (1920, 1080),
                    (390, 844),
                ]:
                    p.set_viewport_size(dict(width=width, height=height))
                    assert p.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    ), width

            check_widths()
            shot("event-mobile")
            assert p.get_by_alt_text("Booking successful").count() == 0
            click("Book tickets")
            p.get_by_role("timer").wait_for()
            check_widths()
            shot("checkout-mobile")
            p.set_viewport_size(dict(width=1366, height=850))
            shot("checkout")
            p.reload()
            p.get_by_role("timer").wait_for()
            click("Wallet")
            p.locator(".methods .primary").click()
            p.get_by_text("Payment successful!", exact=True).wait_for()
            icon = p.get_by_alt_text("Booking successful")
            icon.wait_for()
            assert p.locator("video").count() == 0
            assert p.locator(".receipt").count() == 0

            def check_animation(icon):
                for width, height in [(320, 568), (667, 320), (1440, 900), (390, 844)]:
                    p.set_viewport_size(dict(width=width, height=height))
                    assert icon.evaluate("""async img => {
                        await img.decode();
                        const r=img.getBoundingClientRect();
                        const group=img.parentElement.getBoundingClientRect();
                        return Math.abs(r.x+r.width/2-innerWidth/2)<2 &&
                               Math.abs(group.y+group.height/2-innerHeight/2)<2 &&
                               Math.abs(r.width-Math.min(420,innerWidth*.9,innerHeight*.78,innerWidth-32))<2 &&
                               group.bottom<=innerHeight;
                    }""")

            check_animation(icon)
            p.wait_for_timeout(1100)
            shot("booking-progress")
            p.get_by_text("Booking confirmed").wait_for()
            p.wait_for_timeout(600)
            shot("receipt-mobile")
            check_widths()
            p.set_viewport_size(dict(width=1366, height=850))
            shot("receipt")
            assert p.get_by_alt_text("Booking successful").count() == 0
            p.reload()
            p.get_by_text("Booking confirmed").wait_for()
            assert p.get_by_alt_text("Booking successful").count() == 0
            click("My bookings")
            p.get_by_text("Cancel booking", exact=True).first.wait_for()
            shot("wallet")
            click("Cancel booking")
            p.locator("dialog[open] .danger").click()
            cancelled = p.get_by_alt_text("Ticket cancelled")
            cancelled.wait_for()
            check_animation(cancelled)
            p.wait_for_timeout(650)
            shot("cancellation-progress")
            p.get_by_text("Cancelled (1)").wait_for()
            assert cancelled.count() == 0
            p.set_viewport_size(dict(width=1366, height=850))
            p.get_by_role("link", name="My profile").click()
            click("Sign out")
            click("Forgot password?")
            fill("email", "guest@example.com")
            click("Send code")
            p.get_by_label("Verification code").wait_for()
            shot("reset-code")
            assert client.outbox[-1][1] == "reset"
            p.get_by_label("Verification code").fill(client.outbox[-1][2])
            click("Verify code")
            replacement = secrets.token_hex(10)
            fill("password", replacement)
            fill("confirm", replacement)
            click("Reset password")
            p.get_by_text("Password updated.", exact=False).wait_for()
            fill("email", "admin@example.com")
            fill("password", password)
            click("Sign in")
            check_welcome("welcome")
            p.locator(".pulse").wait_for()
            click("Manage events")
            click("New event")
            for n, v in dict(
                name="New test",
                venue="Park",
                city="Mumbai",
                category="Sports",
                start_date="2030-01-01",
                ticket_price="14",
                seats_available="42",
            ).items():
                fill(n, v)
            p.locator('[name="hour"]').select_option("12")
            p.locator('[name="minute"]').select_option("30")
            click("Create event")
            fill("seats", "3")
            click("Add seats")
            p.get_by_text("45", exact=True).wait_for()
            click("Edit event")
            fill("name", "Edited test")
            click("Save changes")
            p.get_by_text("Edited test").first.wait_for()
            click("Delete event")
            p.locator("dialog[open] .danger").click()
            p.locator("a.eventLine").first.wait_for()
            p.locator("a.eventLine").first.click()
            p.locator(".stats").wait_for()
            p.get_by_text("cancelled", exact=True).last.wait_for()
            shot("admin")
        except:
            shot("failure")
            print(p.locator("body").inner_text()[:400])
            raise
        finally:
            browser.close()
            server.should_exit = True
            thread.join(timeout=5)
