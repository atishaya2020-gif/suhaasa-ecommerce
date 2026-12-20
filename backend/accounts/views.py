from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
import logging

from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .throttles import LoginThrottle, RefreshThrottle, RegistrationThrottle

from commerce.views import merge_guest_into_user, session_payload

from .models import Address, CustomerProfile
from .serializers import AddressSerializer, CustomerProfileSerializer, LoginSerializer, RegisterSerializer, UserSerializer

User = get_user_model()
logger = logging.getLogger(__name__)


REFRESH_COOKIE = "suhaasa_refresh"
REFRESH_COOKIE_MAX_AGE = 7 * 24 * 60 * 60


def set_refresh_cookie(response, refresh):
    response.set_cookie(
        REFRESH_COOKIE,
        str(refresh),
        max_age=REFRESH_COOKIE_MAX_AGE,
        httponly=True,
        secure=settings.DJANGO_SECURE_COOKIES,
        samesite="Lax",
        path="/api/auth/",
    )
    return response


def auth_payload(user, request):
    refresh = RefreshToken.for_user(user)
    guest_token = request.META.get("HTTP_X_SUHAASA_GUEST_TOKEN", "").strip()
    session, merge_details = merge_guest_into_user(user, guest_token or None, return_details=True)
    commerce = session_payload(session)
    commerce["merge_status"] = merge_details["merge_status"]
    commerce["merge_skipped"] = merge_details["skipped"]
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "user": UserSerializer(user).data,
        "commerce": commerce,
    }


class RegisterAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [RegistrationThrottle]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            logger.warning("Registration validation failed", extra={"event": "auth_registration_failed"})
            raise
        user = serializer.save()
        payload = auth_payload(user, request)
        response = Response({key: value for key, value in payload.items() if key != "refresh"}, status=status.HTTP_201_CREATED)
        return set_refresh_cookie(response, payload["refresh"])


class LoginAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            logger.warning("Login validation failed", extra={"event": "auth_login_failed"})
            raise
        payload = auth_payload(serializer.validated_data["user"], request)
        response = Response({key: value for key, value in payload.items() if key != "refresh"})
        return set_refresh_cookie(response, payload["refresh"])


class RefreshAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [RefreshThrottle]

    @method_decorator(csrf_protect)
    def post(self, request):
        raw_token = request.COOKIES.get(REFRESH_COOKIE)
        if not raw_token:
            return Response({"detail": "Refresh authentication required."}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            refresh = RefreshToken(raw_token)
            rotated = RefreshToken.for_user(User.objects.get(pk=refresh["user_id"]))
            refresh.blacklist()
            access = str(rotated.access_token)
        except (TokenError, User.DoesNotExist, KeyError):
            response = Response({"detail": "Refresh authentication is invalid or expired."}, status=status.HTTP_401_UNAUTHORIZED)
            response.delete_cookie(REFRESH_COOKIE, path="/api/auth/")
            return response
        response = Response({"access": access})
        return set_refresh_cookie(response, rotated)


class LogoutAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = []

    @method_decorator(csrf_protect)
    def post(self, request):
        raw_token = request.COOKIES.get(REFRESH_COOKIE)
        if raw_token:
            try:
                RefreshToken(raw_token).blacklist()
            except TokenError:
                pass
        response = Response({"detail": "Signed out."})
        response.delete_cookie(REFRESH_COOKIE, path="/api/auth/")
        return response


class MeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        session = merge_guest_into_user(request.user, None)
        profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
        return Response({
            "user": UserSerializer(request.user).data,
            "profile": CustomerProfileSerializer(profile).data,
            "commerce": session_payload(session),
        })

    def patch(self, request):
        user = request.user
        user_serializer = UserSerializer(user, data=request.data, partial=True)
        user_serializer.is_valid(raise_exception=True)
        profile, _ = CustomerProfile.objects.get_or_create(user=user)
        profile_serializer = CustomerProfileSerializer(profile, data=request.data, partial=True)
        profile_serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            user_serializer.save()
            profile_serializer.save()
        return Response({"user": user_serializer.data, "profile": profile_serializer.data})


class AddressListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(AddressSerializer(request.user.addresses.all(), many=True).data)

    def post(self, request):
        serializer = AddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        address = serializer.save(user=request.user)
        return Response(AddressSerializer(address).data, status=status.HTTP_201_CREATED)


class AddressDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, pk):
        return Address.objects.filter(user=request.user, pk=pk).first()

    def patch(self, request, pk):
        address = self.get_object(request, pk)
        if not address:
            return Response({"detail": "Address not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = AddressSerializer(address, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(AddressSerializer(serializer.save()).data)

    def delete(self, request, pk):
        address = self.get_object(request, pk)
        if not address:
            return Response({"detail": "Address not found."}, status=status.HTTP_404_NOT_FOUND)
        was_default = address.is_default
        address.delete()
        if was_default:
            replacement = request.user.addresses.order_by("-updated_at").first()
            if replacement:
                replacement.is_default = True
                replacement.save(update_fields=["is_default", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
