from django.test import TestCase, override_settings
from django.contrib.auth.models import User
from Home.models import Books, Issued
from Home.views import CustomLoginView, CustomlogoutView
from rest_framework.test import APITestCase
from rest_framework import status
from django.urls import resolve, reverse

class LibrarySystemTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="borrower", password="password")
        self.book = Books.objects.create(
            book_name="Test Book",
            quantity=1,
            author="Author",
            genre="Fiction",
            fine=10
        )

    def test_successful_checkout_and_decrement(self):
        self.client.force_login(self.user)
        # Issue book
        response = self.client.post(reverse('issue_book', kwargs={'pk': self.book.pk}))
        self.assertEqual(response.status_code, 302)
        
        # Verify Issued record exists and submit is False
        issue = Issued.objects.get(book=self.book, user=self.user)
        self.assertFalse(issue.submit)
        
        # Verify stock decrement
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_quantity, 0)

    def test_blocked_checkout_when_out_of_stock(self):
        # Create issue record to exhaust stock
        Issued.objects.create(book=self.book, user=self.user, submit=False)
        self.book.available_quantity = 0
        self.book.save()

        # Try to issue again
        self.client.force_login(self.user)
        response = self.client.post(reverse('issue_book', kwargs={'pk': self.book.pk}))
        self.assertEqual(response.status_code, 302)
        
        # Verify no second Issued record was created
        self.assertEqual(Issued.objects.filter(book=self.book, user=self.user).count(), 1)


class LibraryAPITestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="api_user", password="password")
        self.book = Books.objects.create(
            book_name="API Book",
            quantity=1,
            author="Author",
            genre="Fiction",
            fine=10
        )

    def test_api_checkout_validation_failures(self):
        # Create an active issue to exhaust stock
        Issued.objects.create(book=self.book, user=self.user, submit=False)
        
        # Attempt API issue for the same user (violates stock AND user borrowing same book rules)
        self.client.force_login(self.user)
        response = self.client.post('/api/issue/create/', {
            'user': self.user.id,
            'book': self.book.pk,
            'days': 10
        })
        # Should raise bad request validation error (400)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class AuthRoutingTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reader", password="readerpassword")

    def test_login_and_logout_urls_resolve_to_home_views(self):
        self.assertEqual(reverse('login'), '/login/')
        self.assertEqual(reverse('logout'), '/logout/')
        self.assertEqual(resolve('/login/').func.view_class, CustomLoginView)
        self.assertEqual(resolve('/logout/').func.view_class, CustomlogoutView)
        self.assertEqual(reverse('auth:login'), '/users/login/')
        self.assertEqual(reverse('auth:logout'), '/users/logout/')

    def test_login_page_form_action_points_to_login_route(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'action="/login/"')
        self.assertNotContains(response, 'action="/users/login/"')

    def test_login_redirects_to_dashboard_and_logout_protects_dashboard(self):
        unauth_resp = self.client.get(reverse('dashboard'))
        self.assertRedirects(unauth_resp, f"{reverse('login')}?next={reverse('dashboard')}")

        login_resp = self.client.post(
            reverse('login'),
            {'username': 'reader', 'password': 'readerpassword'},
        )
        self.assertRedirects(login_resp, reverse('dashboard'))

        dash_resp = self.client.get(reverse('dashboard'))
        self.assertEqual(dash_resp.status_code, 200)

        logout_resp = self.client.post(reverse('logout'))
        self.assertRedirects(logout_resp, reverse('login'))

        post_logout_resp = self.client.get(reverse('dashboard'))
        self.assertRedirects(post_logout_resp, f"{reverse('login')}?next={reverse('dashboard')}")

    def test_csrf_enforced_login_and_logout_flow(self):
        csrf_client = self.client_class(enforce_csrf_checks=True)
        get_login = csrf_client.get(reverse('login'))
        self.assertEqual(get_login.status_code, 200)
        csrf_token = get_login.cookies['csrftoken'].value

        post_login = csrf_client.post(
            reverse('login'),
            {
                'username': 'reader',
                'password': 'readerpassword',
                'csrfmiddlewaretoken': csrf_token,
            },
        )
        self.assertRedirects(post_login, reverse('dashboard'))

        post_logout = csrf_client.post(
            reverse('logout'),
            HTTP_X_CSRFTOKEN=csrf_client.cookies['csrftoken'].value,
        )
        self.assertRedirects(post_logout, reverse('login'))