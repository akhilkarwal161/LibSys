from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.contrib.auth.models import User
from Home.models import Books, Issued
from playwright.sync_api import sync_playwright
import os
import time

@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class LibSysPlaywrightTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        cls._prev_allow_async_unsafe = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        super().setUpClass()
        cls.playwright = sync_playwright().start()
        # Launch browser in headless mode
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.playwright.stop()
            super().tearDownClass()
        finally:
            if cls._prev_allow_async_unsafe is None:
                os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
            else:
                os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = cls._prev_allow_async_unsafe

    def setUp(self):
        # Create a test superuser for testing
        self.user = User.objects.create_superuser(username="admin", password="adminpassword", email="admin@test.com")
        self.book = Books.objects.create(
            book_name="Playwright Guide",
            quantity=5,
            author="Test Author",
            genre="Educational",
            fine=20
        )
        self.context = self.browser.new_context(service_workers="block")
        self.context.route("**/preload.js*", lambda route: route.abort())
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()

    def test_full_user_flow(self):
        print("\n--- Starting Playwright End-to-End Test Execution ---")
        
        # Step 1: Navigate to Home Page
        print("[Step 1] Navigating to Home Page...")
        self.page.goto(self.live_server_url)
        print(f"Loaded page: {self.page.title()}")
        self.assertIn("Home", self.page.title())

        # Step 2: Go to Login Page and Authenticate
        print("[Step 2] Logging in...")
        self.page.goto(f"{self.live_server_url}/login/")
        self.page.fill("input[name='username']", "admin")
        self.page.fill("input[name='password']", "adminpassword")
        with self.page.expect_navigation():
            self.page.click("input[type='submit'], button[type='submit']")
        
        # Verify redirect to dashboard
        print(f"Redirected to: {self.page.url} (title: {self.page.title()})")
        if "dashboard" not in self.page.url:
            print("Page body:", self.page.inner_text("body")[:500])
        self.assertIn("dashboard", self.page.url)

        # Step 3: Verify book list matches database inventory
        print("[Step 3] Verifying book inventory on Dashboard...")
        self.page.wait_for_selector("text=Playwright Guide")
        self.assertTrue(self.page.is_visible("text=Playwright Guide"))
        self.assertEqual(self.page.locator("table").first.locator("tr", has_text="Playwright Guide").locator("td").nth(2).inner_text().strip(), "5")

        # Step 4: Add a new book (Superuser function)
        print("[Step 4] Superuser adding a new book...")
        self.page.goto(f"{self.live_server_url}/manage_books/")
        self.page.fill("input[name='book_name']", "Automation 101")
        self.page.fill("input[name='quantity']", "2")
        self.page.fill("input[name='author']", "QA Expert")
        self.page.fill("input[name='genre']", "Tech")
        self.page.fill("input[name='fine']", "15")
        with self.page.expect_navigation():
            self.page.click("button[name='add_book']")
        
        # Verify book added
        self.page.goto(f"{self.live_server_url}/dashboard/")
        self.assertTrue(self.page.is_visible("text=Automation 101"))
        print("Success: New book created.")

        # Step 5: Issue a book
        print("[Step 5] Issuing a book...")
        # Get checkout link
        book_id = Books.objects.get(book_name="Playwright Guide").pk
        self.page.goto(f"{self.live_server_url}/books/{book_id}/issue/")
        with self.page.expect_navigation():
            self.page.click("button[type='submit']")
        
        # Verify checkout count changes on dashboard
        self.page.goto(f"{self.live_server_url}/dashboard/")
        self.assertEqual(self.page.locator("table").first.locator("tr", has_text="Playwright Guide").locator("td").nth(2).inner_text().strip(), "4")
        print("Success: Book checked out; stock decremented correctly.")

        # Step 6: Return the book
        print("[Step 6] Returning the book...")
        issued_record = Issued.objects.get(book__book_name="Playwright Guide", user=self.user)
        self.page.goto(f"{self.live_server_url}/return_book/{issued_record.pk}/")
        with self.page.expect_navigation():
            self.page.click("button[type='submit']")
        
        # Verify stock incremented
        self.page.goto(f"{self.live_server_url}/dashboard/")
        self.assertEqual(self.page.locator("table").first.locator("tr", has_text="Playwright Guide").locator("td").nth(2).inner_text().strip(), "5")
        print("Success: Book returned; stock incremented correctly.")

        # Step 7: Logout (Django 5 LogoutView requires POST with CSRF token)
        print("[Step 7] Logging out...")
        csrf_cookie = next((c["value"] for c in self.page.context.cookies() if c["name"] == "csrftoken"), "")
        resp = self.page.request.post(
            f"{self.live_server_url}/logout/",
            headers={"X-CSRFToken": csrf_cookie, "Referer": f"{self.live_server_url}/dashboard/"},
        )
        self.assertIn(resp.status, (200, 302))
        self.page.goto(f"{self.live_server_url}/dashboard/")
        self.assertIn("login", self.page.url)
        print("Success: Logged out cleanly.")
        print("--- All Playwright End-to-End Tests Succeeded! ---")
