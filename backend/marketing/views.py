from decimal import Decimal
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from admin_api.permissions import IsStaffAdmin
from .models import Promotion
from .serializers import OwnerPromotionSerializer
from .services import validate_promotion

class PromotionValidationAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            subtotal = Decimal(str(request.data.get("subtotal", "")))
            if subtotal < 0: raise ValueError
        except (ArithmeticError, ValueError):
            return Response({"detail": "subtotal must be a non-negative amount."}, status=status.HTTP_400_BAD_REQUEST)
        promotion, discount, error = validate_promotion(request.data.get("code"), subtotal)
        if error: return Response({"valid": False, "detail": error}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"valid": True, "code": promotion.code, "discount_amount": str(discount), "subtotal_after": str(subtotal - discount)})

class OwnerPromotionListAPIView(generics.ListCreateAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "marketing.view_promotion"
    serializer_class = OwnerPromotionSerializer
    queryset = Promotion.objects.all().order_by("-created_at")
    def get_permissions(self):
        self.required_permission = "marketing.add_promotion" if self.request.method == "POST" else "marketing.view_promotion"
        return super().get_permissions()

class OwnerPromotionDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsStaffAdmin]
    required_permission = "marketing.view_promotion"
    serializer_class = OwnerPromotionSerializer
    queryset = Promotion.objects.all()
    def get_permissions(self):
        self.required_permission = "marketing.change_promotion" if self.request.method in {"PUT", "PATCH"} else "marketing.delete_promotion" if self.request.method == "DELETE" else "marketing.view_promotion"
        return super().get_permissions()
