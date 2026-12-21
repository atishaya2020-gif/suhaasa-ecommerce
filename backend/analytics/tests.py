import json

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import PageView


class AnalyticsTests(TestCase):
    def test_pageview_tracking(self):
        response = self.client.post(
            "/api/analytics/track/",
            data=json.dumps({
                "visitor_id": "visitor-1",
                "session_id": "session-1",
                "path": "/",
                "device_type": "desktop",
                "utm_source": "linkedin",
            }),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PageView.objects.count(), 1)
        self.assertEqual(PageView.objects.get().utm_source, "linkedin")

    def test_csrf_bootstrap_sets_cookie(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get('/api/analytics/csrf/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('csrftoken', response.cookies)
        self.assertTrue(response.json()['csrfToken'])

    def test_tracking_with_bootstrapped_csrf_succeeds(self):
        client = Client(enforce_csrf_checks=True)
        bootstrap = client.get('/api/analytics/csrf/')
        token = bootstrap.json()['csrfToken']
        response = client.post('/api/analytics/track/', data=json.dumps({'visitor_id': 'v', 'session_id': 's', 'path': '/'}), content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PageView.objects.count(), 1)

    def test_tracking_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        payload = json.dumps({'visitor_id': 'v', 'session_id': 's', 'path': '/'})
        response = client.post('/api/analytics/track/', data=payload, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_tracking_rejects_invalid_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.get('/api/analytics/csrf/')
        response = client.post('/api/analytics/track/', data=json.dumps({'visitor_id': 'v', 'session_id': 's', 'path': '/'}), content_type='application/json', HTTP_X_CSRFTOKEN='invalid')
        self.assertEqual(response.status_code, 403)

    def test_tracking_rejects_non_post_and_invalid_payload(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get('/api/analytics/track/').status_code, 405)
        response = client.post('/api/analytics/track/', data='not-json', content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_dashboard_requires_staff(self):
        response = self.client.get("/api/analytics/dashboard/")
        self.assertEqual(response.status_code, 302)

    def test_dashboard_for_staff(self):
        user = get_user_model().objects.create_user(username="analytics-admin", password="test-password", is_staff=True, is_superuser=True)
        self.client.force_login(user)
        PageView.objects.create(visitor_id="v1", session_id="s1", path="/", device_type="mobile")
        response = self.client.get("/api/analytics/dashboard/?period=7")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["traffic"]["visitors"], 1)
        self.assertEqual(payload["traffic"]["pageviews"], 1)
        self.assertEqual(payload["period_days"], 7)

    def test_tracking_fails_if_csrf_cookie_missing_even_with_header(self):
        client = Client(enforce_csrf_checks=True)
        # Get a valid token but don't send the cookie back.
        bootstrap = client.get('/api/analytics/csrf/')
        token = bootstrap.json()['csrfToken']

        # Clear cookies
        client.cookies.clear()

        # Try POSTing with header but no cookie
        response = client.post('/api/analytics/track/',
                               data=json.dumps({'visitor_id': 'v', 'session_id': 's', 'path': '/'}),
                               content_type='application/json',
                               HTTP_X_CSRFTOKEN=token)
        # If this is 403, it proves the cookie is necessary!
        self.assertEqual(response.status_code, 403)
