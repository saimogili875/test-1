import csv
import hmac
import uuid
import hashlib
import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import timedelta

from django.conf import settings
from django.db import transaction, models
from django.http import HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError
from apps.core.exceptions import R2StorageNotConfiguredError
import razorpay

from rest_framework import generics, viewsets, permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination

from apps.accounts.permissions import IsAdminRole
from apps.academics.models import AcademicClass
from .models import (
    BookProduct,
    BookPackage,
    BookOrder,
    BookOrderEntitlement,
    LandingShowcaseSettings,
    LandingShowcaseItem,
)
from .serializers import (
    BookAcademicClassSerializer,
    BookProductPublicSerializer,
    BookProductAdminSerializer,
    BookPackagePublicSerializer,
    BookPackageAdminSerializer,
    BookOrderCreateSerializer,
    BookOrderPublicSerializer,
    BookOrderAdminSerializer,
    BookOrderUpdateShippingSerializer,
    LandingShowcaseSettingsSerializer,
    LandingShowcaseItemAdminSerializer,
)
from .showcase_services import (
    PUBLIC_LANDING_SHOWCASE_CACHE_KEY,
    add_showcase_package,
    evaluate_package_visibility,
    invalidate_landing_showcase_cache,
    move_showcase_item,
    remove_showcase_item,
    reorder_showcase_items,
)
from .services import (
    get_book_download_url,
    process_and_upload_book_cover,
    upload_book_pdf_private,
    generate_cover_from_pdf,
    send_order_confirmation_email,
    send_admin_order_notification,
    send_shipping_update_email,
    get_client_ip,
    finalize_book_order,
)
from .throttles import (
    BookOrderCreateIPMinThrottle,
    BookOrderCreateIPHourThrottle,
    BookOrderCreatePhoneThrottle,
    BookOrderVerifyIPThrottle,
    BookOrderDownloadIPThrottle,
)

logger = logging.getLogger(__name__)


def get_razorpay_keys():
    raw_id = getattr(settings, 'RAZORPAY_KEY_ID', '')
    raw_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '')
    key_id = str(raw_id).strip().strip("'\"") if raw_id else ""
    key_secret = str(raw_secret).strip().strip("'\"") if raw_secret else ""
    return key_id, key_secret


def get_razorpay_client():
    key_id, key_secret = get_razorpay_keys()
    if not key_id or not key_secret:
        logger.error("Razorpay API credentials not configured in environment (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET missing).")
        raise ValueError("Payment gateway credentials unconfigured.")
    return razorpay.Client(auth=(key_id, key_secret))


class AdminPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


# ==============================================================================
# PUBLIC GUEST-FACING BOOKS ENDPOINTS
# ==============================================================================

class BookProductListView(generics.ListAPIView):
    """
    GET /api/books/
    Returns list of all published books sorted by display_order.
    Optional ?class=<slug> filters to books linked to that AcademicClass.
    Strictly excludes pdf_key.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = BookProductPublicSerializer
    pagination_class = None

    def get_queryset(self):
        qs = BookProduct.objects.filter(is_published=True).prefetch_related('academic_classes').order_by('display_order', 'created_at')
        class_slug = (self.request.query_params.get('class') or '').strip()
        if class_slug:
            qs = qs.filter(academic_classes__slug=class_slug).distinct()
        return qs


class BookClassListView(generics.ListAPIView):
    """
    GET /api/books/classes/
    Returns academic classes that have at least one published book.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = BookAcademicClassSerializer
    pagination_class = None

    def get_queryset(self):
        return AcademicClass.objects.filter(books__is_published=True).distinct().order_by('order', 'name')


class BookAllClassesListView(generics.ListAPIView):
    """
    GET /api/books/all-classes/
    Returns all AcademicClass options for checkout student class dropdown.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = BookAcademicClassSerializer
    pagination_class = None

    def get_queryset(self):
        return AcademicClass.objects.all().order_by('order', 'name')


class BookProductDetailView(generics.RetrieveAPIView):
    """
    GET /api/books/<slug>/
    Returns single published book details.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = BookProductPublicSerializer
    queryset = BookProduct.objects.filter(is_published=True)
    lookup_field = 'slug'


PUBLIC_PACKAGES_CACHE_KEY = 'books:packages:public:v1'


class BookPackageListView(APIView):
    """
    GET /api/books/packages/
    Returns cached list of published book packages with live pricing & savings.
    Strictly excludes pdf_key.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from django.core.cache import cache
        cached = cache.get(PUBLIC_PACKAGES_CACHE_KEY)
        if cached is not None:
            return Response(cached)

        qs = (
            BookPackage.objects.filter(is_published=True)
            .prefetch_related('items__book__academic_classes')
            .order_by('display_order', 'created_at')
        )
        data = BookPackagePublicSerializer(qs, many=True).data
        cache.set(PUBLIC_PACKAGES_CACHE_KEY, data, timeout=300)
        return Response(data)


class BookPackageDetailView(generics.RetrieveAPIView):
    """
    GET /api/books/packages/<slug>/
    Returns single published book package with included published books.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = BookPackagePublicSerializer
    lookup_field = 'slug'

    def get_queryset(self):
        return BookPackage.objects.filter(is_published=True).prefetch_related('items__book__academic_classes')


class BookOrderCreateView(APIView):
    """
    POST /api/books/orders/
    Guest checkout endpoint: initiates purchase for a digital or physical book.
    Prices and GST are strictly computed on the server from the database.
    Throttled: 5/min & 20/hour per IP, 3/hour per buyer_phone.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [
        BookOrderCreateIPMinThrottle,
        BookOrderCreateIPHourThrottle,
        BookOrderCreatePhoneThrottle,
    ]

    def post(self, request):
        serializer = BookOrderCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        product_slug = data.get('product_slug', '')
        package_slug = data.get('package_slug', '')
        order_format = data['format']

        product = None
        package = None
        package_books_snapshot = []
        package_price_snapshot = None

        if package_slug:
            try:
                package = BookPackage.objects.prefetch_related('items__book').get(
                    slug=package_slug, is_published=True
                )
            except BookPackage.DoesNotExist:
                return Response(
                    {'error': f"Package '{package_slug}' not found or unpublished."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            published_items = [item for item in package.items.all() if item.book and item.book.is_published]
            if not published_items:
                return Response(
                    {'error': 'This package has no published books available.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            for item in published_items:
                if not item.book.pdf_key:
                    return Response(
                        {'error': f"Digital package cannot be purchased because '{item.book.title}' has no PDF document attached."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            base_amount = package.package_price
            gst_raw = package.gst_percent
            package_price_snapshot = Decimal(str(base_amount)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            package_books_snapshot = [
                {
                    'book_id': str(item.book_id),
                    'slug': item.book.slug,
                    'title': item.book.title,
                    'cover_image': item.book.cover_image or '',
                    'digital_price': str(item.book.digital_price),
                }
                for item in published_items
            ]
        else:
            try:
                product = BookProduct.objects.get(slug=product_slug, is_published=True)
            except BookProduct.DoesNotExist:
                return Response({'error': f"Book '{product_slug}' not found or unpublished."}, status=status.HTTP_404_NOT_FOUND)

            # Server-side pricing calculation strictly using Decimal (no float)
            if order_format == BookOrder.Format.HARDCOPY:
                base_amount = product.hardcopy_price
                if product.stock_hardcopy is not None and product.stock_hardcopy <= 0:
                    return Response({'error': "Hard copy is currently out of stock."}, status=status.HTTP_400_BAD_REQUEST)
            else:
                if not product.pdf_key:
                    return Response({'error': "Digital copy cannot be purchased because no PDF document is attached to this book."}, status=status.HTTP_400_BAD_REQUEST)
                base_amount = product.digital_price
            gst_raw = product.gst_percent

        base_amount = Decimal(str(base_amount)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        gst_percent = Decimal(str(gst_raw if gst_raw is not None else '18.00'))
        gst_amount = (base_amount * (gst_percent / Decimal('100.00'))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        total_amount = (base_amount + gst_amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        total_amount_paise = int((total_amount * Decimal('100')).to_integral_value())

        # Initialize Razorpay order
        try:
            key_id, _ = get_razorpay_keys()
            client = get_razorpay_client()
        except ValueError as e:
            logger.exception("Book checkout failed due to missing gateway credentials: %s", e)
            return Response({'error': 'Payment gateway service is currently unavailable. Please contact support.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        public_order_id = uuid.uuid4()
        receipt = f"bk_{public_order_id.hex[:12]}"
        notes = {
            'order_public_id': str(public_order_id),
            'product_slug': package.slug if package else product.slug,
            'is_package': 'true' if package else 'false',
            'format': order_format,
            'buyer_phone': data['buyer_phone'],
        }

        try:
            rzp_order = client.order.create({
                'amount': total_amount_paise,
                'currency': 'INR',
                'receipt': receipt,
                'notes': notes,
            })
        except Exception as exc:
            logger.exception("Failed to create Razorpay order for book checkout: %s", exc)
            return Response({'error': 'Payment gateway error initiating order. Please try again.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # Client IP for audit using NUM_PROXIES
        ip = get_client_ip(request)

        # Create BookOrder record
        visitor_id = (data.get('visitor_id') or '').strip()[:64]
        academic_class = data['academic_class']
        book_order = BookOrder.objects.create(
            public_id=public_order_id,
            product=product,
            package=package,
            package_price_snapshot=package_price_snapshot,
            package_books_snapshot=package_books_snapshot,
            format=order_format,
            buyer_name=data['buyer_name'],
            buyer_phone=data['buyer_phone'],
            buyer_email=data['buyer_email'],
            buyer_class=academic_class.name,
            academic_class=academic_class,
            visitor_id=visitor_id,
            shipping_address=data.get('shipping_address', ''),
            city=data.get('city', ''),
            state=data.get('state', ''),
            pincode=data.get('pincode', ''),
            base_amount=base_amount,
            gst_amount=gst_amount,
            total_amount_paise=total_amount_paise,
            razorpay_order_id=rzp_order['id'],
            status=BookOrder.Status.CREATED,
            shipping_status=BookOrder.ShippingStatus.NA if order_format == BookOrder.Format.DIGITAL else BookOrder.ShippingStatus.PENDING,
            ip_address=ip,
            user=request.user if request.user.is_authenticated else None,
        )

        # Link any recent anonymous visitor events to this order
        if visitor_id:
            from apps.accounts.models import ActivityEvent
            cutoff = timezone.now() - timedelta(days=30)
            update_kwargs = {'order_public_id': book_order.public_id}
            ActivityEvent.objects.filter(
                visitor_id=visitor_id,
                order_public_id__isnull=True,
                created_at__gte=cutoff,
            ).update(**update_kwargs)
            if request.user.is_authenticated:
                ActivityEvent.objects.filter(
                    visitor_id=visitor_id,
                    user__isnull=True,
                    created_at__gte=cutoff,
                ).update(user=request.user)

        return Response({
            'order_public_id': str(book_order.public_id),
            'razorpay_order_id': rzp_order['id'],
            'amount_paise': total_amount_paise,
            'currency': 'INR',
            'key_id': key_id,
            'is_package': bool(package),
            'product': {
                'title': package.title if package else product.title,
                'slug': package.slug if package else product.slug,
                'format': order_format,
                'base_amount': float(base_amount),
                'gst_amount': float(gst_amount),
                'total_amount': float(total_amount),
            }
        }, status=status.HTTP_201_CREATED)


class BookOrderVerifyView(APIView):
    """
    POST /api/books/orders/verify/
    Verifies Razorpay payment signature, marks order PAID idempotently via shared finalize_book_order,
    generates secure download tokens for digital books, and triggers email receipts.
    Throttled: 20/min per IP.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [BookOrderVerifyIPThrottle]

    def post(self, request):
        data = request.data
        razorpay_order_id = data.get('razorpay_order_id') or data.get('order_id')
        razorpay_payment_id = data.get('razorpay_payment_id') or data.get('payment_id')
        razorpay_signature = data.get('razorpay_signature') or data.get('signature')

        if not (razorpay_order_id and razorpay_payment_id and razorpay_signature):
            return Response(
                {'error': 'razorpay_order_id, razorpay_payment_id, and razorpay_signature are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        order = BookOrder.objects.filter(razorpay_order_id=razorpay_order_id).select_related('product', 'package').first()
        if not order:
            return Response({'error': 'Book order not found.'}, status=status.HTTP_404_NOT_FOUND)

        _, key_secret = get_razorpay_keys()
        if not key_secret:
            logger.error("RAZORPAY_KEY_SECRET missing during book order verify.")
            return Response({'error': 'Payment gateway credentials unconfigured.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # 1. Verify HMAC signature FIRST (before already PAID shortcut)
        is_valid = False
        try:
            client = get_razorpay_client()
            client.utility.verify_payment_signature({
                'razorpay_order_id': razorpay_order_id,
                'razorpay_payment_id': razorpay_payment_id,
                'razorpay_signature': razorpay_signature,
            })
            is_valid = True
        except Exception:
            is_valid = False

        if not is_valid:
            msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode('utf-8')
            dig = hmac.new(key_secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()
            if hmac.compare_digest(dig, razorpay_signature):
                is_valid = True

        if not is_valid:
            # Do NOT set order.status = FAILED on a bad signature (just return 400 and log)
            logger.warning("Invalid payment signature attempt for book order %s (status remains %s)", order.public_id, order.status)
            return Response({'error': 'Invalid payment signature.'}, status=status.HTTP_400_BAD_REQUEST)

        # 2. Check if already PAID (idempotent shortcut now safe because signature is verified)
        if order.status == BookOrder.Status.PAID:
            from django.core.cache import cache
            raw_token = cache.get(f"book_raw_token_{order.id}")
            download_url = None
            if order.format == BookOrder.Format.DIGITAL and raw_token:
                download_url = f"/api/books/orders/{order.public_id}/download/?token={raw_token}"

            return Response({
                'success': True,
                'message': 'Order already verified.',
                'order_public_id': str(order.public_id),
                'format': order.format,
                'invoice_number': order.invoice_number,
                'download_token': raw_token if order.format == BookOrder.Format.DIGITAL else None,
                'download_url': download_url,
            }, status=status.HTTP_200_OK)

        # Optional: check payment status and amount with Razorpay API
        try:
            client = get_razorpay_client()
            payment_info = client.payment.fetch(razorpay_payment_id)
            if payment_info.get('status') not in ('captured', 'authorized'):
                return Response({'error': f"Payment status '{payment_info.get('status')}' is not authorized/captured."}, status=status.HTTP_400_BAD_REQUEST)
            paid_amount = payment_info.get('amount')
            if paid_amount != order.total_amount_paise:
                logger.error("Payment amount mismatch for order %s: expected %s, got %s", order.public_id, order.total_amount_paise, paid_amount)
                return Response({'error': 'Paid amount mismatch.'}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.warning("Could not fetch payment from Razorpay API (proceeding with HMAC check): %s", exc)

        # 3. Finalize order via shared finalize_book_order service
        try:
            order, raw_token = finalize_book_order(order, razorpay_payment_id, razorpay_signature)
        except ValidationError as e:
            logger.warning("Order %s verification failed: %s", order.public_id, e)
            return Response({'error': str(e.detail if hasattr(e, 'detail') else e)}, status=status.HTTP_400_BAD_REQUEST)

        download_url = None
        if order.format == BookOrder.Format.DIGITAL and raw_token:
            download_url = f"/api/books/orders/{order.public_id}/download/?token={raw_token}"

        return Response({
            'success': True,
            'message': 'Book purchase verified successfully.',
            'order_public_id': str(order.public_id),
            'format': order.format,
            'invoice_number': order.invoice_number,
            'download_token': raw_token if order.format == BookOrder.Format.DIGITAL else None,
            'download_url': download_url,
        }, status=status.HTTP_200_OK)


class BookWebhookView(APIView):
    """
    POST /api/books/webhook/
    Listens for Razorpay webhook events ('payment.captured' or 'order.paid').
    Verifies raw body signature and idempotently marks order PAID via shared finalize_book_order.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        webhook_secret = getattr(settings, 'RAZORPAY_WEBHOOK_SECRET', '')
        if not webhook_secret:
            logger.error("RAZORPAY_WEBHOOK_SECRET not configured.")
            return Response({'error': 'Webhook secret unconfigured.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        signature = request.headers.get('X-Razorpay-Signature') or request.META.get('HTTP_X_RAZORPAY_SIGNATURE')
        if not signature:
            return Response({'error': 'Missing X-Razorpay-Signature header.'}, status=status.HTTP_400_BAD_REQUEST)

        body = request.body
        expected_sig = hmac.new(webhook_secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, signature):
            logger.warning("Invalid Razorpay webhook signature attempt.")
            return Response({'error': 'Invalid webhook signature.'}, status=status.HTTP_400_BAD_REQUEST)

        event = request.data.get('event')
        payload = request.data.get('payload', {})

        if event in ('payment.captured', 'order.paid'):
            payment_entity = payload.get('payment', {}).get('entity', {})
            order_id = payment_entity.get('order_id') or payload.get('order', {}).get('entity', {}).get('id')
            payment_id = payment_entity.get('id')

            if order_id:
                order = BookOrder.objects.filter(razorpay_order_id=order_id).select_related('product', 'package').first()
                if order:
                    try:
                        finalize_book_order(order, payment_id)
                    except Exception as e:
                        logger.exception("Error finalizing book order %s from books webhook: %s", order.id, e)

        return Response({'status': 'ok'}, status=status.HTTP_200_OK)


class BookOrderDownloadView(APIView):
    """
    GET /api/books/orders/<public_id>/download/?token=<download_token>
    Verifies order is PAID, format is DIGITAL, token matches SHA-256 hash in DB,
    expiry has not passed, and download limit has not been exceeded.
    Returns 302 redirect to 10-minute presigned R2 URL, or JSON URL if requested.
    Throttled: 30/min per IP.
    """
    permission_classes = [permissions.AllowAny]
    throttle_classes = [BookOrderDownloadIPThrottle]

    def get(self, request, public_id):
        token = request.query_params.get('token')
        if not token:
            return Response({'error': 'Missing download token.'}, status=status.HTTP_400_BAD_REQUEST)

        order = BookOrder.objects.filter(
            public_id=public_id,
            status=BookOrder.Status.PAID,
            format=BookOrder.Format.DIGITAL
        ).select_related('product', 'package').first()

        if not order:
            return Response({'error': 'Order not found, unpaid, or not a digital purchase.'}, status=status.HTTP_404_NOT_FOUND)

        # Hash incoming token with SHA-256 and compare with stored hash using constant-time comparison
        incoming_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        if not hmac.compare_digest(order.download_token or '', incoming_hash):
            return Response({'error': 'Invalid download token.'}, status=status.HTTP_403_FORBIDDEN)

        if order.download_expires_at and timezone.now() > order.download_expires_at:
            return Response({'error': 'Download link has expired (7-day validity). Please contact support.'}, status=status.HTTP_410_GONE)

        if order.package_id:
            book_slug = (request.query_params.get('book') or '').strip()
            ent_qs = BookOrderEntitlement.objects.filter(order=order).select_related('book')
            if book_slug:
                ent = ent_qs.filter(book_slug_snapshot=book_slug).first()
            elif ent_qs.count() == 1:
                ent = ent_qs.first()
            else:
                return Response({'error': 'Missing book parameter for package download.'}, status=status.HTTP_400_BAD_REQUEST)

            if not ent:
                return Response({'error': 'Book is not part of this package order.'}, status=status.HTTP_404_NOT_FOUND)

            if ent.download_count >= ent.max_downloads:
                return Response({
                    'error': f'Maximum download limit ({ent.max_downloads} downloads) exceeded for this book.'
                }, status=status.HTTP_429_TOO_MANY_REQUESTS)

            target_book = ent.book
            if not getattr(target_book, 'pdf_key', None):
                return Response(
                    {'error': 'Download temporarily unavailable, contact support.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            presigned_url = get_book_download_url(target_book.pdf_key, expiration_seconds=600)
            if not presigned_url:
                return Response(
                    {'error': 'Download temporarily unavailable, contact support.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            BookOrderEntitlement.objects.filter(id=ent.id).update(download_count=models.F('download_count') + 1)
            ent.refresh_from_db(fields=['download_count'])
            downloads_remaining = max(0, ent.max_downloads - ent.download_count)
        else:
            if order.download_count >= order.max_downloads:
                return Response({
                    'error': f'Maximum download limit ({order.max_downloads} downloads) exceeded for this purchase.'
                }, status=status.HTTP_429_TOO_MANY_REQUESTS)

            # Check if book has pdf_key
            if not getattr(order.product, 'pdf_key', None):
                logger.error(
                    "Book download failed: BookProduct %s ('%s') has no pdf_key configured. Order public_id=%s",
                    order.product.id,
                    order.product.title,
                    order.public_id,
                )
                return Response(
                    {'error': 'Download temporarily unavailable, contact support.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            # Generate temporary 10-minute presigned URL
            presigned_url = get_book_download_url(order.product.pdf_key, expiration_seconds=600)
            if not presigned_url:
                logger.error(
                    "Book download failed: R2 storage provider is not configured or presigned URL generation failed for pdf_key='%s'. Order public_id=%s",
                    order.product.pdf_key,
                    order.public_id,
                )
                return Response(
                    {'error': 'Download temporarily unavailable, contact support.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            # Increment download count atomically with F() only after URL generation succeeds
            BookOrder.objects.filter(id=order.id).update(download_count=models.F('download_count') + 1)
            order.refresh_from_db(fields=['download_count'])
            downloads_remaining = max(0, order.max_downloads - order.download_count)

        # Check if caller wants JSON (e.g. frontend fetch) or direct redirect
        if request.query_params.get('format') == 'json' or 'application/json' in request.headers.get('Accept', ''):
            return Response({
                'download_url': presigned_url,
                'downloads_remaining': downloads_remaining,
                'expires_in_seconds': 600,
            })

        return HttpResponseRedirect(presigned_url)


class BookOrderStatusView(generics.RetrieveAPIView):
    """
    GET /api/books/orders/<public_id>/
    Public guest status/receipt endpoint.
    Returns masked buyer details, fulfillment status, and active download link.
    """
    permission_classes = [permissions.AllowAny]
    serializer_class = BookOrderPublicSerializer
    queryset = BookOrder.objects.all().select_related('product', 'package').prefetch_related('entitlements__book')
    lookup_field = 'public_id'


# ==============================================================================
# ADMIN MANAGEMENT ENDPOINTS (IsAdminRole)
# ==============================================================================

class BookProductAdminViewSet(viewsets.ModelViewSet):
    """
    Admin CRUD for institute publication catalog.
    Supports cover image upload and private PDF upload.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    serializer_class = BookProductAdminSerializer
    queryset = BookProduct.objects.prefetch_related('academic_classes').all().order_by('display_order', 'created_at')
    pagination_class = None

    def destroy(self, request, *args, **kwargs):
        product = self.get_object()
        order_count = product.orders.count()
        if order_count > 0:
            return Response(
                {
                    'detail': f"This book has {order_count} order(s). Unpublish it instead.",
                    'action': 'unpublish',
                    'order_count': order_count,
                    'book_id': str(product.id),
                },
                status=status.HTTP_409_CONFLICT
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='upload-cover')
    def upload_cover(self, request, pk=None):
        """Uploads and compresses cover image to WebP in R2."""
        product = self.get_object()
        file_obj = request.FILES.get('cover') or request.FILES.get('image')
        if not file_obj:
            return Response({'error': 'No image file uploaded.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image_url, object_key = process_and_upload_book_cover(file_obj, filename_hint=product.slug)
        except (DjangoValidationError, DRFValidationError) as exc:
            msg = exc.message if hasattr(exc, 'message') else str(exc)
            return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)
        except R2StorageNotConfiguredError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception as exc:
            logger.exception("Failed to upload book cover: %s", exc)
            return Response({'error': 'Failed to process cover image.'}, status=status.HTTP_400_BAD_REQUEST)

        product.cover_image = image_url
        product.save(update_fields=['cover_image'])

        return Response({
            'message': 'Cover uploaded successfully.',
            'cover_image': image_url,
            'object_key': object_key,
            'has_cover': True,
            'has_pdf': bool(product.pdf_key),
        })

    @action(detail=True, methods=['post'], url_path='upload-pdf')
    def upload_pdf(self, request, pk=None):
        """Uploads private PDF to R2 and optionally generates WebP cover from page 1."""
        product = self.get_object()
        file_obj = request.FILES.get('pdf') or request.FILES.get('file')
        if not file_obj:
            return Response({'error': 'No PDF file uploaded.'}, status=status.HTTP_400_BAD_REQUEST)

        if not str(file_obj.name).lower().endswith('.pdf'):
            return Response({'error': 'Uploaded file must be a PDF document.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            pdf_key = upload_book_pdf_private(file_obj, filename=file_obj.name)
        except (DjangoValidationError, DRFValidationError) as exc:
            msg = exc.message if hasattr(exc, 'message') else str(exc)
            return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)
        except R2StorageNotConfiguredError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception as exc:
            logger.exception("Failed to upload book PDF: %s", exc)
            return Response({'error': 'Failed to upload PDF.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if not pdf_key:
            return Response({'error': 'Failed to upload PDF.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        product.pdf_key = pdf_key

        # generate a cover from page 1 ONLY when:
        # (auto_cover is explicitly true AND the book has no cover) OR replace_cover is explicitly true.
        # Default = never touch the cover.
        auto_cover = request.data.get('auto_cover') in ('true', '1', True)
        replace_cover = request.data.get('replace_cover') in ('true', '1', True)

        if (auto_cover and not product.cover_image) or replace_cover:
            try:
                cover_url, _ = generate_cover_from_pdf(file_obj)
                if cover_url:
                    product.cover_image = cover_url
            except Exception as e:
                logger.warning(f"Could not generate cover from PDF: {e}")

        product.save()

        return Response({
            'message': 'PDF uploaded successfully.',
            'has_pdf': True,
            'has_cover': bool(product.cover_image),
            'cover_image': product.cover_image or '',
            'pdf_key': product.pdf_key,
        })

    @action(detail=True, methods=['delete'], url_path='remove-cover')
    def remove_cover(self, request, pk=None):
        """Removes cover image and cleans up R2 if not used by another book."""
        product = self.get_object()
        old_cover = product.cover_image
        product.cover_image = ''
        product.save(update_fields=['cover_image'])

        if old_cover:
            other_uses = BookProduct.objects.filter(cover_image=old_cover).exclude(id=product.id).exists()
            if not other_uses and 'images/books/' in old_cover:
                key = 'images/books/' + old_cover.split('images/books/')[-1]
                try:
                    from storage.service import storage_service
                    storage_service.provider.delete_object(key, bucket=getattr(settings, 'R2_PUBLIC_BUCKET_NAME', None))
                except Exception as exc:
                    logger.warning("Failed to delete unused cover object from R2: %s", exc)

        return Response({
            'message': 'Cover removed successfully.',
            'has_cover': False,
            'cover_image': '',
        })

    @action(detail=True, methods=['delete'], url_path='remove-pdf')
    def remove_pdf(self, request, pk=None):
        """Removes PDF key and cleans up R2 if not used by another book."""
        product = self.get_object()
        old_pdf_key = product.pdf_key
        product.pdf_key = ''
        product.save(update_fields=['pdf_key'])

        if old_pdf_key:
            other_uses = BookProduct.objects.filter(pdf_key=old_pdf_key).exclude(id=product.id).exists()
            if not other_uses:
                try:
                    from storage.service import storage_service
                    storage_service.provider.delete_object(old_pdf_key)
                except Exception as exc:
                    logger.warning("Failed to delete unused PDF object from R2: %s", exc)

        return Response({
            'message': 'PDF removed successfully.',
            'has_pdf': False,
        })


class BookOrderAdminViewSet(viewsets.ModelViewSet):
    """
    Admin management viewset for inspecting and fulfilling book orders.
    Supports filtering, search, CSV export, shipping updates, and email resends.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    serializer_class = BookOrderAdminSerializer
    pagination_class = AdminPagination

    def get_queryset(self):
        qs = BookOrder.objects.all().select_related('product', 'package', 'user').order_by('-created_at')

        # Filters
        order_status = self.request.query_params.get('status')
        if order_status:
            qs = qs.filter(status=order_status.upper())

        shipping_status = self.request.query_params.get('shipping_status')
        if shipping_status:
            qs = qs.filter(shipping_status=shipping_status.upper())

        order_format = self.request.query_params.get('format')
        if order_format:
            qs = qs.filter(format=order_format.upper())

        date_from = self.request.query_params.get('date_from')
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)

        date_to = self.request.query_params.get('date_to')
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        search = self.request.query_params.get('search')
        if search:
            search = search.strip()
            qs = qs.filter(
                models.Q(buyer_name__icontains=search) |
                models.Q(buyer_email__icontains=search) |
                models.Q(buyer_phone__icontains=search) |
                models.Q(tracking_id__icontains=search) |
                models.Q(invoice_number__icontains=search) |
                models.Q(razorpay_order_id__icontains=search) |
                models.Q(razorpay_payment_id__icontains=search) |
                models.Q(product__title__icontains=search) |
                models.Q(package__title__icontains=search)
            )

        return qs

    @action(detail=True, methods=['post'], url_path='update-shipping')
    def update_shipping(self, request, pk=None):
        """Updates shipping status, tracking ID, and courier partner."""
        order = self.get_object()
        serializer = BookOrderUpdateShippingSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        prev_status = order.shipping_status
        new_status = serializer.validated_data['shipping_status']

        order.shipping_status = new_status
        if 'tracking_id' in serializer.validated_data:
            order.tracking_id = serializer.validated_data['tracking_id'].strip()
        if 'courier' in serializer.validated_data:
            order.courier = serializer.validated_data['courier'].strip()
        if 'admin_note' in serializer.validated_data:
            order.admin_note = serializer.validated_data['admin_note'].strip()

        order.save()

        # If transitioned to SHIPPED, dispatch email to student
        if new_status == BookOrder.ShippingStatus.SHIPPED and prev_status != BookOrder.ShippingStatus.SHIPPED:
            send_shipping_update_email(order)

        return Response({
            'message': 'Shipping details updated successfully.',
            'shipping_status': order.shipping_status,
            'tracking_id': order.tracking_id,
            'courier': order.courier,
        })

    @action(detail=True, methods=['post'], url_path='resend-email')
    def resend_email(self, request, pk=None):
        """Manually re-sends order confirmation / receipt email to student."""
        order = self.get_object()
        success = send_order_confirmation_email(order)
        if success:
            return Response({'message': f"Order receipt successfully resent to {order.buyer_email}."})
        return Response({'error': 'Failed to send email. Check SMTP settings.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'], url_path='mark-refunded')
    def mark_refunded(self, request, pk=None):
        """Marks the order as REFUNDED and revokes download access."""
        order = self.get_object()
        order.status = BookOrder.Status.REFUNDED
        order.download_expires_at = timezone.now()  # Instantly expire downloads
        order.save(update_fields=['status', 'download_expires_at'])
        return Response({'message': f"Order #{order.public_id} marked as REFUNDED."})

    @action(detail=False, methods=['get'], url_path='export-csv')
    def export_csv(self, request):
        """
        Exports filtered orders as a downloadable CSV spreadsheet.
        Neutralizes formula injection by escaping any leading [=, +, -, @].
        """
        qs = self.get_queryset()

        response = HttpResponse(content_type='text/csv; charset=utf-8')
        filename = f"book_orders_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'

        def sanitize_cell(value):
            if value is None:
                return ''
            s = str(value)
            if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
                return f"'{s}"
            return s

        writer = csv.writer(response)
        writer.writerow([
            'Order Public ID',
            'Invoice No',
            'Date (UTC)',
            'Book Title',
            'Format',
            'Amount (INR)',
            'Status',
            'Buyer Name',
            'Buyer Email',
            'Buyer Phone',
            'Shipping Address',
            'City',
            'State',
            'Pincode',
            'Shipping Status',
            'Courier',
            'Tracking ID',
            'Razorpay Order ID',
            'Razorpay Payment ID',
            'Download Count',
            'Admin Note',
        ])

        for o in qs:
            writer.writerow([
                sanitize_cell(str(o.public_id)),
                sanitize_cell(o.invoice_number or ''),
                sanitize_cell(o.created_at.strftime('%Y-%m-%d %H:%M:%S')),
                sanitize_cell(o.package.title if o.package_id else (o.product.title if o.product_id else '')),
                sanitize_cell(o.format),
                sanitize_cell(f"{o.total_amount_paise / 100:.2f}"),
                sanitize_cell(o.status),
                sanitize_cell(o.buyer_name),
                sanitize_cell(o.buyer_email),
                sanitize_cell(o.buyer_phone),
                sanitize_cell(o.shipping_address.replace('\n', ', ')),
                sanitize_cell(o.city),
                sanitize_cell(o.state),
                sanitize_cell(o.pincode),
                sanitize_cell(o.shipping_status),
                sanitize_cell(o.courier),
                sanitize_cell(o.tracking_id),
                sanitize_cell(o.razorpay_order_id),
                sanitize_cell(o.razorpay_payment_id or ''),
                sanitize_cell(o.download_count),
                sanitize_cell(o.admin_note),
            ])

        return response

    @action(detail=False, methods=['get'], url_path='buyers-preview')
    def buyers_preview(self, request):
        from .buyer_export import (
            BOOK_BUYER_EXPORT_COLUMNS,
            build_buyer_preview_row,
            get_filtered_book_orders_queryset,
        )

        qs = get_filtered_book_orders_queryset(request.query_params)
        page = self.paginate_queryset(qs)
        items = page if page is not None else list(qs[:20])
        columns = [{'key': k, 'label': lbl, 'kind': kind} for k, lbl, kind in BOOK_BUYER_EXPORT_COLUMNS]
        rows = [build_buyer_preview_row(o) for o in items]
        if page is not None:
            resp = self.get_paginated_response(rows)
            resp.data['columns'] = columns
            return resp
        return Response({'columns': columns, 'results': rows, 'count': len(rows)})

    @action(detail=False, methods=['get'], url_path='buyers-export')
    def buyers_export(self, request):
        from django.http import StreamingHttpResponse
        from .buyer_export import (
            generate_buyers_xlsx_bytes,
            get_filtered_book_orders_queryset,
            iter_buyers_csv_chunks,
        )

        fmt = (request.query_params.get('file_format') or request.query_params.get('fmt') or 'xlsx').strip().lower()
        qs = get_filtered_book_orders_queryset(request.query_params)
        stamp = timezone.now().strftime('%Y%m%d_%H%M%S')

        if fmt == 'csv':
            response = StreamingHttpResponse(
                iter_buyers_csv_chunks(qs),
                content_type='text/csv; charset=utf-8',
            )
            response['Content-Disposition'] = f'attachment; filename="book_buyers_{stamp}.csv"'
            return response

        xlsx_bytes = generate_buyers_xlsx_bytes(qs)
        response = HttpResponse(
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="book_buyers_{stamp}.xlsx"'
        return response

    @action(detail=False, methods=['get'], url_path='unified-buyers')
    def unified_buyers(self, request):
        from .buyer_export import build_unified_buyers, get_filtered_book_orders_queryset

        qs = get_filtered_book_orders_queryset(request.query_params)
        results = build_unified_buyers(qs)
        return Response({'count': len(results), 'results': results})


class BookPackageAdminViewSet(viewsets.ModelViewSet):
    """
    Admin CRUD for BookPackage bundles.
    Supports cover upload, presigned R2 uploads for covers/PDFs, and inline book creation.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]
    serializer_class = BookPackageAdminSerializer
    queryset = BookPackage.objects.prefetch_related('items__book').all().order_by('display_order', 'created_at')
    pagination_class = None

    def destroy(self, request, *args, **kwargs):
        package = self.get_object()
        order_count = package.orders.count()
        if order_count > 0:
            return Response(
                {
                    'detail': f"This package has {order_count} order(s). Unpublish it instead.",
                    'action': 'unpublish',
                    'order_count': order_count,
                    'package_id': str(package.id),
                },
                status=status.HTTP_409_CONFLICT,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='upload-cover')
    def upload_cover(self, request, pk=None):
        """Uploads and compresses package cover image to WebP in R2."""
        package = self.get_object()
        file_obj = request.FILES.get('cover') or request.FILES.get('image')
        if not file_obj:
            return Response({'error': 'No image file uploaded.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            image_url, object_key = process_and_upload_book_cover(file_obj, filename_hint=package.slug)
        except (DjangoValidationError, DRFValidationError) as exc:
            msg = exc.message if hasattr(exc, 'message') else str(exc)
            return Response({'error': msg}, status=status.HTTP_400_BAD_REQUEST)
        except R2StorageNotConfiguredError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except Exception as exc:
            logger.exception("Failed to upload package cover: %s", exc)
            return Response({'error': 'Failed to process cover image.'}, status=status.HTTP_400_BAD_REQUEST)

        package.cover_key = image_url
        package.save(update_fields=['cover_key'])

        return Response({
            'message': 'Cover uploaded successfully.',
            'cover_key': package.cover_key,
            'cover_image': image_url,
            'object_key': object_key,
            'has_cover': True,
        })

    @action(detail=True, methods=['delete'], url_path='remove-cover')
    def remove_cover(self, request, pk=None):
        """Removes package cover image."""
        package = self.get_object()
        package.cover_key = ''
        package.save(update_fields=['cover_key'])
        return Response({
            'message': 'Cover removed successfully.',
            'has_cover': False,
            'cover_image': '',
        })

    @action(detail=False, methods=['post'], url_path='presign-upload')
    def presign_upload(self, request):
        """
        Generates a short-lived R2 presigned PUT URL for book/package covers or private book PDFs.
        Validates file kind, MIME type, extension, and size limits before issuing URL.
        """
        from django.utils.text import slugify
        from storage.service import storage_service

        kind = str(request.data.get('kind') or '').upper().strip()
        filename = str(request.data.get('filename') or '').strip()
        content_type = str(request.data.get('content_type') or '').lower().strip()
        try:
            size_bytes = int(request.data.get('size_bytes') or 0)
        except (TypeError, ValueError):
            return Response({'error': 'Invalid size_bytes.'}, status=status.HTTP_400_BAD_REQUEST)

        if kind not in ('IMAGE', 'PDF'):
            return Response({'error': "kind must be 'IMAGE' or 'PDF'."}, status=status.HTTP_400_BAD_REQUEST)
        if not filename or '.' not in filename:
            return Response({'error': 'Valid filename with extension is required.'}, status=status.HTTP_400_BAD_REQUEST)
        if size_bytes <= 0:
            return Response({'error': 'File cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)

        ext = filename.rsplit('.', 1)[-1].lower()
        if kind == 'IMAGE':
            if content_type not in {'image/jpeg', 'image/jpg', 'image/png', 'image/webp'} or ext not in {'jpg', 'jpeg', 'png', 'webp'}:
                return Response(
                    {'error': 'Unsupported image format. Allowed: jpg, jpeg, png, webp.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if size_bytes > 5 * 1024 * 1024:
                return Response({'error': 'Image exceeds maximum size of 5 MB.'}, status=status.HTTP_400_BAD_REQUEST)
            clean_name = slugify(filename.rsplit('.', 1)[0]) or 'book-cover'
            key = f"images/books/{uuid.uuid4().hex}_{clean_name}.{ext}"
            target_bucket = (
                getattr(settings, 'R2_PUBLIC_BUCKET_NAME', '')
                or storage_service.provider.public_bucket_name
                or storage_service.provider.bucket_name
            )
        else:
            if content_type != 'application/pdf' or ext != 'pdf':
                return Response({'error': 'Only PDF files are allowed.'}, status=status.HTTP_400_BAD_REQUEST)
            if size_bytes > 100 * 1024 * 1024:
                return Response({'error': 'PDF exceeds maximum size of 100 MB.'}, status=status.HTTP_400_BAD_REQUEST)
            clean_name = slugify(filename.rsplit('.', 1)[0]) or 'book-pdf'
            key = f"books/pdfs/{uuid.uuid4().hex}_{clean_name}.pdf"
            target_bucket = getattr(settings, 'R2_BUCKET_NAME', '') or storage_service.provider.bucket_name

        upload_url = storage_service.provider.generate_presigned_url(
            key,
            expiration=900,
            client_method='put_object',
            bucket=target_bucket,
            content_type=content_type,
        )
        if not upload_url:
            return Response(
                {'error': 'File storage (R2) is not configured on the server.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        payload = {
            'key': key,
            'kind': kind,
            'upload_url': upload_url,
        }
        if kind == 'IMAGE':
            payload['public_url'] = storage_service.normalize_public_url(key)
        return Response(payload, status=status.HTTP_200_OK)


class LandingShowcasePublicView(APIView):
    """
    GET /api/books/landing-showcase/
    Returns landing section settings and visible featured BookPackages in admin-configured 1..n order.
    Auto-hides any package that is unpublished or contains any deleted/unpublished book.
    """
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from django.core.cache import cache

        cached = cache.get(PUBLIC_LANDING_SHOWCASE_CACHE_KEY)
        if cached is not None:
            return Response(cached)

        settings_obj = LandingShowcaseSettings.get_solo()
        visible_packages = []
        if settings_obj.is_enabled:
            items = (
                LandingShowcaseItem.objects
                .select_related('package')
                .prefetch_related('package__items__book__academic_classes')
                .order_by('position', 'id')
            )
            for item in items:
                is_visible, _ = evaluate_package_visibility(item.package)
                if is_visible:
                    visible_packages.append(item.package)

        payload = {
            'is_enabled': settings_obj.is_enabled,
            'badge': settings_obj.badge,
            'heading': settings_obj.heading,
            'description': settings_obj.description,
            'cta_label': settings_obj.cta_label,
            'cta_url': settings_obj.cta_url,
            'packages': BookPackagePublicSerializer(visible_packages, many=True).data,
        }
        cache.set(PUBLIC_LANDING_SHOWCASE_CACHE_KEY, payload, timeout=300)
        return Response(payload)


def _serialize_admin_showcase_items():
    items = (
        LandingShowcaseItem.objects
        .select_related('package')
        .prefetch_related('package__items__book')
        .order_by('position', 'id')
    )
    return LandingShowcaseItemAdminSerializer(items, many=True).data


class LandingShowcaseAdminSettingsView(APIView):
    """
    GET / PUT / PATCH /api/admin/books/landing-showcase/settings/
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        settings_obj = LandingShowcaseSettings.get_solo()
        return Response(LandingShowcaseSettingsSerializer(settings_obj).data)

    def put(self, request):
        settings_obj = LandingShowcaseSettings.get_solo()
        serializer = LandingShowcaseSettingsSerializer(settings_obj, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        invalidate_landing_showcase_cache()
        return Response(serializer.data)

    def patch(self, request):
        settings_obj = LandingShowcaseSettings.get_solo()
        serializer = LandingShowcaseSettingsSerializer(settings_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        invalidate_landing_showcase_cache()
        return Response(serializer.data)


class LandingShowcaseAdminItemsView(APIView):
    """
    GET /api/admin/books/landing-showcase/items/
      Returns current featured items (with auto-hide status/reasons) + available published packages.
    POST /api/admin/books/landing-showcase/items/
      Adds a published package at position n.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def get(self, request):
        featured_items = _serialize_admin_showcase_items()
        featured_pkg_ids = {str(it['package_id']) for it in featured_items}
        available_qs = (
            BookPackage.objects
            .filter(is_published=True)
            .prefetch_related('items__book')
            .order_by('display_order', 'created_at')
        )
        available_packages = [
            pkg for pkg in available_qs if str(pkg.id) not in featured_pkg_ids
        ]
        return Response({
            'items': featured_items,
            'available_packages': BookPackageAdminSerializer(available_packages, many=True).data,
        })

    def post(self, request):
        package_id = request.data.get('package_id')
        if not package_id:
            return Response({'error': 'package_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        package = generics.get_object_or_404(BookPackage, id=package_id)
        item = add_showcase_package(package)
        item = (
            LandingShowcaseItem.objects
            .select_related('package')
            .prefetch_related('package__items__book')
            .get(pk=item.pk)
        )
        return Response({
            'item': LandingShowcaseItemAdminSerializer(item).data,
            'items': _serialize_admin_showcase_items(),
        }, status=status.HTTP_201_CREATED)


class LandingShowcaseAdminItemDetailView(APIView):
    """
    DELETE /api/admin/books/landing-showcase/items/<item_id>/
    Removes a featured package and renumbers remaining items 1..n.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def delete(self, request, item_id):
        remove_showcase_item(item_id)
        return Response({'items': _serialize_admin_showcase_items()}, status=status.HTTP_200_OK)


class LandingShowcaseAdminItemMoveView(APIView):
    """
    POST /api/admin/books/landing-showcase/items/<item_id>/move/
    Moves a single showcase item to position p in 1..n inside one transaction.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request, item_id):
        raw_pos = request.data.get('position')
        try:
            target_pos = int(raw_pos)
        except (TypeError, ValueError):
            return Response({'error': 'position must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)

        move_showcase_item(item_id, target_pos)
        return Response({'items': _serialize_admin_showcase_items()}, status=status.HTTP_200_OK)


class LandingShowcaseAdminReorderView(APIView):
    """
    POST /api/admin/books/landing-showcase/items/reorder/
    Saves a bulk ordered list of showcase item IDs in one select_for_update transaction.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def post(self, request):
        ordered_ids = request.data.get('ordered_ids')
        reorder_showcase_items(ordered_ids)
        return Response({'items': _serialize_admin_showcase_items()}, status=status.HTTP_200_OK)
