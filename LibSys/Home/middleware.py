import time
from django.core.cache import cache
from django.db import connection
from django.http import HttpResponse
from django.template.loader import render_to_string

class RateLimitMiddleware:
    """Rate limiting middleware allowing up to 30 requests per minute per IP."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith('/static/') or path.startswith('/media/'):
            return self.get_response(request)

        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0].strip()
        else:
            ip = request.META.get('REMOTE_ADDR')

        if not ip:
            return self.get_response(request)

        cache_key = f"rate_limit_{ip}"
        history = cache.get(cache_key, [])

        now = time.time()
        history = [timestamp for timestamp in history if now - timestamp < 60]

        if len(history) >= 30:
            html_content = render_to_string('429.html', request=request)
            return HttpResponse(html_content, status=429)

        history.append(now)
        cache.set(cache_key, history, 60)

        return self.get_response(request)


class ServerTimingMiddleware:
    """Middleware that exposes backend and database durations via Server-Timing."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start_time = time.time()

        try:
            db_start_time = sum(float(q.get('time', 0)) for q in getattr(connection, 'queries', []))
        except Exception:
            db_start_time = 0.0

        response = self.get_response(request)

        total_duration_ms = (time.time() - start_time) * 1000
        try:
            db_end_time = sum(float(q.get('time', 0)) for q in getattr(connection, 'queries', []))
            db_duration_ms = (db_end_time - db_start_time) * 1000
        except Exception:
            db_duration_ms = 0.0

        if not request.path.startswith('/static/') and not request.path.startswith('/media/'):
            server_timing_value = f"db;dur={db_duration_ms:.2f}, total;dur={total_duration_ms:.2f}"
            response['Server-Timing'] = server_timing_value

        return response

