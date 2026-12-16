import logging

from rest_framework.throttling import AnonRateThrottle


logger = logging.getLogger(__name__)


class LoggingAuthThrottle(AnonRateThrottle):
    def throttle_failure(self):
        logger.warning("Authentication request throttled", extra={"event": "auth_throttled", "count": 1})
        return super().throttle_failure()


class LoginThrottle(LoggingAuthThrottle):
    scope = "auth_login"


class RegistrationThrottle(LoggingAuthThrottle):
    scope = "auth_register"


class RefreshThrottle(LoggingAuthThrottle):
    scope = "auth_refresh"
