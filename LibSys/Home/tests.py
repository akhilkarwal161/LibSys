from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import resolve, reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from Home.api.serializers import IssuedListSerializer, IssuedSerializer
from Home.models import Books, Issued
from Home.views import CustomLoginView, CustomlogoutView


class LibrarySystemTestCase(TestCase):
    def setUp(self):
        cache.clear()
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


class IssuedOverduePropertiesTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="reader", password="password")
        self.book = Books.objects.create(
            book_name="Clean Code",
            quantity=3,
            author="Robert Martin",
            genre="Tech",
            fine=15,
        )

    def _create_loan(self, days_ago: float, loan_days: int = 10, submit: bool = False) -> Issued:
        issue = Issued.objects.create(
            user=self.user,
            book=self.book,
            days=loan_days,
            submit=submit,
        )
        created_at = timezone.now() - timedelta(days=days_ago)
        Issued.objects.filter(pk=issue.pk).update(create=created_at)
        issue.refresh_from_db()
        return issue

    def test_on_time_loan(self):
        issue = self._create_loan(days_ago=3, loan_days=10, submit=False)
        self.assertEqual(issue.due_date, issue.create + timedelta(days=10))
        self.assertFalse(issue.is_overdue)
        self.assertEqual(issue.accrued_fine, 0)

    def test_overdue_loan_multiple_days(self):
        issue = self._create_loan(days_ago=13, loan_days=10, submit=False)
        self.assertEqual(issue.due_date, issue.create + timedelta(days=10))
        self.assertTrue(issue.is_overdue)
        self.assertEqual(issue.accrued_fine, 3 * self.book.fine)

    def test_overdue_loan_less_than_one_full_day(self):
        issue = Issued.objects.create(user=self.user, book=self.book, days=10, submit=False)
        created_at = timezone.now() - timedelta(days=10, hours=2)
        Issued.objects.filter(pk=issue.pk).update(create=created_at)
        issue.refresh_from_db()
        self.assertTrue(issue.is_overdue)
        self.assertEqual(issue.accrued_fine, self.book.fine)

    def test_returned_loan_past_due_date_has_no_overdue_or_fine(self):
        issue = self._create_loan(days_ago=20, loan_days=10, submit=True)
        self.assertEqual(issue.due_date, issue.create + timedelta(days=10))
        self.assertFalse(issue.is_overdue)
        self.assertEqual(issue.accrued_fine, 0)

    def test_unsaved_loan_properties(self):
        issue = Issued(user=self.user, book=self.book, days=10, submit=False)
        self.assertIsNone(issue.due_date)
        self.assertFalse(issue.is_overdue)
        self.assertEqual(issue.accrued_fine, 0)


@override_settings(
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)
class DashboardCatalogAndOverdueViewTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="dash_user", password="password")
        self.client.force_login(self.user)

        self.book_dune = Books.objects.create(
            book_name="Dune",
            quantity=2,
            author="Frank Herbert",
            genre="Sci-Fi",
            fine=20,
        )
        self.book_python = Books.objects.create(
            book_name="Fluent Python",
            quantity=1,
            author="Luciano Ramalho",
            genre="Tech",
            fine=25,
        )
        self.book_out = Books.objects.create(
            book_name="Out of Stock Novel",
            quantity=1,
            author="Jane Doe",
            genre="Sci-Fi",
            fine=10,
        )
        # Exhaust self.book_out with an active issue
        Issued.objects.create(user=self.user, book=self.book_out, days=10, submit=False)

    def test_dashboard_search_by_book_name_and_author(self):
        resp_title = self.client.get(reverse('dashboard'), {'q': 'dune'})
        self.assertEqual(resp_title.status_code, 200)
        names = [b.book_name for b in resp_title.context['books']]
        self.assertEqual(names, ['Dune'])

        resp_author = self.client.get(reverse('dashboard'), {'q': 'ramalho'})
        self.assertEqual(resp_author.status_code, 200)
        names = [b.book_name for b in resp_author.context['books']]
        self.assertEqual(names, ['Fluent Python'])

    def test_dashboard_filter_by_genre_and_availability(self):
        resp_genre = self.client.get(reverse('dashboard'), {'genre': 'Sci-Fi'})
        self.assertEqual(resp_genre.status_code, 200)
        self.assertEqual(
            {b.book_name for b in resp_genre.context['books']},
            {'Dune', 'Out of Stock Novel'},
        )

        resp_avail = self.client.get(
            reverse('dashboard'), {'genre': 'Sci-Fi', 'available': '1'}
        )
        self.assertEqual(resp_avail.status_code, 200)
        self.assertEqual(
            [b.book_name for b in resp_avail.context['books']],
            ['Dune'],
        )

    def test_dashboard_pagination_and_query_preservation(self):
        for i in range(25):
            Books.objects.create(
                book_name=f"Batch Book {i:02d}",
                quantity=2,
                author="Batch Author",
                genre="Batch",
                fine=5,
            )

        resp_p1 = self.client.get(
            reverse('dashboard'), {'q': 'Batch', 'genre': 'Batch', 'available': '1'}
        )
        self.assertEqual(resp_p1.status_code, 200)
        page1 = resp_p1.context['page_obj']
        self.assertEqual(len(page1), 20)
        self.assertTrue(page1.has_next())
        self.assertContains(resp_p1, 'q=Batch&amp;genre=Batch&amp;available=1&amp;page=2')

        resp_p2 = self.client.get(
            reverse('dashboard'),
            {'q': 'Batch', 'genre': 'Batch', 'available': '1', 'page': 2},
        )
        self.assertEqual(resp_p2.status_code, 200)
        page2 = resp_p2.context['page_obj']
        self.assertEqual(len(page2), 5)
        self.assertTrue(page2.has_previous())
        self.assertFalse(page2.has_next())
        self.assertContains(resp_p2, 'q=Batch&amp;genre=Batch&amp;available=1&amp;page=1')

    def test_overdue_visibility_on_dashboard_and_issued_books_pages(self):
        overdue_issue = Issued.objects.create(
            user=self.user, book=self.book_dune, days=10, submit=False
        )
        Issued.objects.filter(pk=overdue_issue.pk).update(
            create=timezone.now() - timedelta(days=14)
        )
        overdue_issue.refresh_from_db()
        expected_due = overdue_issue.due_date.strftime('%Y-%m-%d %H:%M')
        expected_fine = str(4 * self.book_dune.fine)

        dash_resp = self.client.get(reverse('dashboard'))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, expected_due)
        self.assertContains(dash_resp, 'Overdue')
        self.assertContains(dash_resp, f'<td>{expected_fine}</td>')

        history_resp = self.client.get(reverse('issued_books'))
        self.assertEqual(history_resp.status_code, 200)
        self.assertContains(history_resp, expected_due)
        self.assertContains(history_resp, 'Overdue')
        self.assertContains(history_resp, f'<td>{expected_fine}</td>')


class LibraryAPITestCase(APITestCase):
    def setUp(self):
        cache.clear()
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

    def test_issued_serializers_expose_overdue_fields(self):
        issue = Issued.objects.create(
            book=self.book, user=self.user, days=7, submit=False
        )
        Issued.objects.filter(pk=issue.pk).update(
            create=timezone.now() - timedelta(days=10)
        )
        issue.refresh_from_db()

        for serializer_cls in (IssuedSerializer, IssuedListSerializer):
            data = serializer_cls(issue).data
            self.assertIn('due_date', data)
            self.assertIsNotNone(data['due_date'])
            self.assertTrue(data['is_overdue'])
            self.assertEqual(data['accrued_fine'], 3 * self.book.fine)

        # Returned loan should report not overdue and 0 fine
        issue.submit = True
        issue.save()
        for serializer_cls in (IssuedSerializer, IssuedListSerializer):
            data = serializer_cls(issue).data
            self.assertFalse(data['is_overdue'])
            self.assertEqual(data['accrued_fine'], 0)

    def test_api_endpoints_return_read_only_overdue_fields(self):
        self.client.force_login(self.user)
        create_resp = self.client.post('/api/issue/create/', {
            'user': self.user.id,
            'book': self.book.pk,
            'days': 10,
            'is_overdue': True,
            'accrued_fine': 999,
        })
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        self.assertIn('due_date', create_resp.data)
        self.assertFalse(create_resp.data['is_overdue'])
        self.assertEqual(create_resp.data['accrued_fine'], 0)

        issue = Issued.objects.get(book=self.book, user=self.user)
        Issued.objects.filter(pk=issue.pk).update(
            create=timezone.now() - timedelta(days=12)
        )

        list_resp = self.client.get('/api/issued_books/')
        self.assertEqual(list_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_resp.data), 1)
        self.assertTrue(list_resp.data[0]['is_overdue'])
        self.assertEqual(list_resp.data[0]['accrued_fine'], 2 * self.book.fine)
        self.assertIn('due_date', list_resp.data[0])

        detail_resp = self.client.get(f'/api/issue/{issue.pk}/')
        self.assertEqual(detail_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(detail_resp.data['is_overdue'])
        self.assertEqual(detail_resp.data['accrued_fine'], 2 * self.book.fine)
        self.assertIn('due_date', detail_resp.data)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class AuthRoutingTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="auth_reader", password="readerpassword")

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
            {'username': 'auth_reader', 'password': 'readerpassword'},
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
                'username': 'auth_reader',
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


