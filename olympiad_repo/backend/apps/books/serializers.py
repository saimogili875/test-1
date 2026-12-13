import re
import hmac
import hashlib
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from rest_framework import serializers
from apps.academics.models import AcademicClass
from .models import (
    BookProduct,
    BookPackage,
    BookPackageItem,
    BookOrder,
    BookOrderEntitlement,
    LandingShowcaseSettings,
    LandingShowcaseItem,
)
from .showcase_services import evaluate_package_visibility
from .services import normalize_indian_phone


class BookAcademicClassSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcademicClass
        fields = ['id', 'name', 'slug', 'order']
        read_only_fields = fields


class BookProductPublicSerializer(serializers.ModelSerializer):
    """
    Public student/guest-facing serializer for books catalog.
    Strictly excludes pdf_key to prevent direct unauthorized access.
    """
    has_cover = serializers.SerializerMethodField()
    has_pdf = serializers.SerializerMethodField()
    academic_classes = BookAcademicClassSerializer(many=True, read_only=True)

    class Meta:
        model = BookProduct
        fields = [
            'id',
            'slug',
            'title',
            'subtitle',
            'description',
            'cover_image',
            'class_label',
            'academic_classes',
            'book_type',
            'exam_board',
            'pages',
            'has_solutions',
            'sample_images',
            'digital_price',
            'hardcopy_price',
            'original_price',
            'gst_percent',
            'is_published',
            'display_order',
            'stock_hardcopy',
            'highlights',
            'badge',
            'has_cover',
            'has_pdf',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_has_cover(self, obj):
        return bool(obj.cover_image)

    def get_has_pdf(self, obj):
        return bool(obj.pdf_key)

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        from storage.service import storage_service
        if ret.get('cover_image'):
            ret['cover_image'] = storage_service.normalize_public_url(ret['cover_image'])
        ret['has_cover'] = bool(instance.cover_image)
        ret['has_pdf'] = bool(instance.pdf_key)
        return ret


class BookProductAdminSerializer(serializers.ModelSerializer):
    """
    Full admin serializer for BookProduct CRUD management.
    Includes pdf_key and internal stock controls.
    """
    has_cover = serializers.SerializerMethodField()
    has_pdf = serializers.SerializerMethodField()
    academic_classes = serializers.PrimaryKeyRelatedField(
        many=True, queryset=AcademicClass.objects.all(), required=False
    )

    def get_has_cover(self, obj):
        return bool(obj.cover_image)

    def get_has_pdf(self, obj):
        return bool(obj.pdf_key)

    class Meta:
        model = BookProduct
        fields = [
            'id',
            'slug',
            'title',
            'subtitle',
            'description',
            'cover_image',
            'has_cover',
            'class_label',
            'academic_classes',
            'book_type',
            'exam_board',
            'pages',
            'has_solutions',
            'sample_images',
            'digital_price',
            'hardcopy_price',
            'original_price',
            'gst_percent',
            'pdf_key',
            'has_pdf',
            'is_published',
            'display_order',
            'stock_hardcopy',
            'highlights',
            'badge',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'has_cover', 'has_pdf', 'created_at', 'updated_at']

    def get_has_cover(self, obj):
        return bool(obj.cover_image)

    def get_has_pdf(self, obj):
        return bool(obj.pdf_key)

    def create(self, validated_data):
        has_explicit_classes = 'academic_classes' in validated_data
        academic_classes = validated_data.pop('academic_classes', None)
        instance = BookProduct(**validated_data)
        if has_explicit_classes:
            instance._skip_auto_class_link = True
        instance.save()
        if academic_classes is not None:
            instance.academic_classes.set(academic_classes)
        return instance

    def update(self, instance, validated_data):
        if 'academic_classes' in validated_data:
            instance._skip_auto_class_link = True
        return super().update(instance, validated_data)

    def validate(self, attrs):
        data = super().validate(attrs)
        # Digital safety check: if publishing as digital-only (no hardcopy) without a PDF attached, reject
        is_published = data.get('is_published', getattr(self.instance, 'is_published', False) if self.instance else False)
        pdf_key = data.get('pdf_key', getattr(self.instance, 'pdf_key', '') if self.instance else '')
        digital_price = data.get('digital_price', getattr(self.instance, 'digital_price', 0) if self.instance else 0)
        hardcopy_price = data.get('hardcopy_price', getattr(self.instance, 'hardcopy_price', 0) if self.instance else 0)

        has_hardcopy = hardcopy_price and float(hardcopy_price) > 0
        has_digital = digital_price and float(digital_price) > 0

        if is_published and has_digital and not has_hardcopy and not pdf_key:
            raise serializers.ValidationError({
                'pdf_key': "Cannot publish digital-only book without attaching a PDF file."
            })
        return data

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        from storage.service import storage_service
        if ret.get('cover_image'):
            ret['cover_image'] = storage_service.normalize_public_url(ret['cover_image'])
        ret['has_cover'] = bool(instance.cover_image)
        ret['has_pdf'] = bool(instance.pdf_key)
        return ret


class BookOrderCreateSerializer(serializers.Serializer):
    """
    Validates guest checkout order initiation request for either a single book or a book package.
    Server calculates financial amounts directly from the database product/package.
    """
    product_slug = serializers.CharField(max_length=150, required=False, allow_blank=True)
    package_slug = serializers.CharField(max_length=150, required=False, allow_blank=True)
    academic_class_id = serializers.CharField(max_length=100, required=True)
    visitor_id = serializers.CharField(max_length=64, required=False, allow_blank=True, default='')
    format = serializers.ChoiceField(choices=BookOrder.Format.choices, default=BookOrder.Format.DIGITAL)
    buyer_name = serializers.CharField(max_length=150, min_length=2)
    buyer_phone = serializers.CharField(max_length=25)
    buyer_email = serializers.EmailField()

    # Required for physical hardcopy delivery
    shipping_address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    state = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pincode = serializers.CharField(max_length=10, required=False, allow_blank=True)

    def validate_buyer_phone(self, value):
        return normalize_indian_phone(value)

    def validate_buyer_email(self, value):
        return (value or '').strip().lower()

    def validate_academic_class_id(self, value):
        raw = (value or '').strip()
        if not raw:
            raise serializers.ValidationError('Student class is required.')
        import uuid as _uuid
        cls = None
        try:
            _uuid.UUID(raw)
            cls = AcademicClass.objects.filter(id=raw).first()
        except (ValueError, TypeError):
            cls = AcademicClass.objects.filter(slug=raw).first()
        if not cls:
            raise serializers.ValidationError('Please select a valid student class.')
        return cls

    def validate(self, attrs):
        attrs['academic_class'] = attrs['academic_class_id']
        product_slug = (attrs.get('product_slug') or '').strip()
        package_slug = (attrs.get('package_slug') or '').strip()
        if bool(product_slug) == bool(package_slug):
            raise serializers.ValidationError('Provide either product_slug or package_slug, not both.')
        attrs['product_slug'] = product_slug
        attrs['package_slug'] = package_slug

        order_format = attrs.get('format')
        if package_slug and order_format == BookOrder.Format.HARDCOPY:
            raise serializers.ValidationError({'format': 'Book packages are available in Digital PDF format only.'})

        if order_format == BookOrder.Format.HARDCOPY:
            address = (attrs.get('shipping_address') or '').strip()
            city = (attrs.get('city') or '').strip()
            state = (attrs.get('state') or '').strip()
            pincode = (attrs.get('pincode') or '').strip()

            if not address or len(address) < 5:
                raise serializers.ValidationError({'shipping_address': 'Complete street address is required for physical book delivery.'})
            if not city:
                raise serializers.ValidationError({'city': 'City is required.'})
            if not state:
                raise serializers.ValidationError({'state': 'State is required.'})
            if not pincode or not re.match(r'^\d{6}$', pincode):
                raise serializers.ValidationError({'pincode': 'Valid 6-digit Indian PIN code is required.'})

        return attrs


class BookOrderPublicSerializer(serializers.ModelSerializer):
    """
    Public receipt serializer for guests viewing their order confirmation or tracking status.
    Partially masks phone and email for guest privacy.
    Provides download link(s) if order is paid and format is digital.
    """
    product_title = serializers.SerializerMethodField()
    product_slug = serializers.SerializerMethodField()
    product_cover_image = serializers.SerializerMethodField()
    is_package = serializers.SerializerMethodField()
    package_slug = serializers.CharField(source='package.slug', read_only=True, default=None)
    entitlements = serializers.SerializerMethodField()
    masked_email = serializers.SerializerMethodField()
    masked_phone = serializers.SerializerMethodField()
    can_download = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = BookOrder
        fields = [
            'public_id',
            'is_package',
            'package_slug',
            'package_price_snapshot',
            'package_books_snapshot',
            'entitlements',
            'product_title',
            'product_slug',
            'product_cover_image',
            'format',
            'buyer_name',
            'buyer_class',
            'academic_class',
            'masked_email',
            'masked_phone',
            'shipping_address',
            'city',
            'state',
            'pincode',
            'base_amount',
            'gst_amount',
            'total_amount_paise',
            'status',
            'shipping_status',
            'tracking_id',
            'courier',
            'paid_at',
            'invoice_number',
            'download_expires_at',
            'download_count',
            'max_downloads',
            'can_download',
            'download_url',
            'created_at',
        ]
        read_only_fields = fields

    def get_is_package(self, obj):
        return bool(obj.package_id)

    def get_product_title(self, obj):
        if obj.package_id:
            return obj.package.title
        return obj.product.title if obj.product_id else ''

    def get_product_slug(self, obj):
        if obj.package_id:
            return obj.package.slug
        return obj.product.slug if obj.product_id else ''

    def get_product_cover_image(self, obj):
        from storage.service import storage_service
        raw = obj.package.cover_key if obj.package_id else (obj.product.cover_image if obj.product_id else '')
        return storage_service.normalize_public_url(raw) if raw else ''

    def get_entitlements(self, obj):
        if not obj.package_id:
            return []
        from django.utils import timezone
        request = self.context.get('request')
        token = request.query_params.get('token') if request else None
        token_valid = False
        if token and obj.status == BookOrder.Status.PAID and obj.download_token:
            if not obj.download_expires_at or timezone.now() <= obj.download_expires_at:
                incoming_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
                token_valid = hmac.compare_digest(obj.download_token or '', incoming_hash)

        rows = []
        for ent in obj.entitlements.select_related('book').all():
            can_dl = token_valid and ent.download_count < ent.max_downloads
            rows.append({
                'book_id': str(ent.book_id),
                'book_slug': ent.book_slug_snapshot,
                'book_title': ent.book_title_snapshot,
                'download_count': ent.download_count,
                'max_downloads': ent.max_downloads,
                'can_download': can_dl,
                'download_url': (
                    f"/api/books/orders/{obj.public_id}/download/?token={token}&book={ent.book_slug_snapshot}"
                    if can_dl else None
                ),
            })
        return rows

    def get_masked_email(self, obj):
        email = obj.buyer_email or ''
        if '@' in email:
            parts = email.split('@')
            user_part = parts[0]
            masked_user = user_part[:2] + '***' if len(user_part) > 2 else user_part + '***'
            return f"{masked_user}@{parts[1]}"
        return email

    def get_masked_phone(self, obj):
        phone = obj.buyer_phone or ''
        if len(phone) >= 10:
            return f"{phone[:3]}****{phone[-3:]}"
        return phone

    def get_can_download(self, obj):
        from django.utils import timezone
        if obj.format != BookOrder.Format.DIGITAL or obj.status != BookOrder.Status.PAID:
            return False
        if not obj.download_token:
            return False
        if obj.download_expires_at and timezone.now() > obj.download_expires_at:
            return False
        if obj.download_count >= obj.max_downloads:
            return False
        return True

    def get_download_url(self, obj):
        if not self.get_can_download(obj):
            return None
        request = self.context.get('request')
        if not request:
            return None
        token = request.query_params.get('token')
        if not token:
            return None
        incoming_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
        if not hmac.compare_digest(obj.download_token or '', incoming_hash):
            return None
        return f"/api/books/orders/{obj.public_id}/download/?token={token}"


class BookOrderAdminSerializer(serializers.ModelSerializer):
    """
    Comprehensive admin serializer for inspecting, searching, and managing student book orders.
    """
    product_title = serializers.SerializerMethodField()
    product_slug = serializers.SerializerMethodField()
    is_package = serializers.SerializerMethodField()
    total_inr = serializers.SerializerMethodField()

    class Meta:
        model = BookOrder
        fields = [
            'id',
            'public_id',
            'is_package',
            'product',
            'package',
            'package_price_snapshot',
            'package_books_snapshot',
            'product_title',
            'product_slug',
            'format',
            'buyer_name',
            'buyer_class',
            'academic_class',
            'buyer_phone',
            'buyer_email',
            'shipping_address',
            'city',
            'state',
            'pincode',
            'base_amount',
            'gst_amount',
            'total_amount_paise',
            'total_inr',
            'razorpay_order_id',
            'razorpay_payment_id',
            'status',
            'shipping_status',
            'tracking_id',
            'courier',
            'admin_note',
            'download_token',
            'download_expires_at',
            'download_count',
            'max_downloads',
            'invoice_number',
            'paid_at',
            'ip_address',
            'user',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id', 'public_id', 'razorpay_order_id', 'razorpay_payment_id',
            'base_amount', 'gst_amount', 'total_amount_paise', 'paid_at',
            'created_at', 'updated_at'
        ]

    def get_total_inr(self, obj):
        return round(obj.total_amount_paise / 100, 2)

    def get_is_package(self, obj):
        return bool(obj.package_id)

    def get_product_title(self, obj):
        if obj.package_id:
            return obj.package.title
        return obj.product.title if obj.product_id else ''

    def get_product_slug(self, obj):
        if obj.package_id:
            return obj.package.slug
        return obj.product.slug if obj.product_id else ''


def compute_package_pricing(package, published_only=True):
    """
    Computes live original_total, savings_amount, and savings_percent from current book prices.
    """
    items = list(package.items.all())
    if published_only:
        items = [item for item in items if item.book and item.book.is_published]
    original_total = sum(
        (Decimal(str(item.book.digital_price or '0.00')) for item in items),
        Decimal('0.00'),
    ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    pkg_price = Decimal(str(package.package_price or '0.00')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    savings_amount = max(Decimal('0.00'), original_total - pkg_price).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if original_total > Decimal('0.00') and savings_amount > Decimal('0.00'):
        savings_percent = int(
            ((savings_amount / original_total) * Decimal('100')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        )
    else:
        savings_percent = 0
    return items, original_total, savings_amount, savings_percent


class BookPackagePublicSerializer(serializers.ModelSerializer):
    """
    Public serializer for BookPackage list and detail endpoints.
    Strictly excludes private pdf_key values.
    """
    cover_image = serializers.SerializerMethodField()
    original_total = serializers.SerializerMethodField()
    savings_amount = serializers.SerializerMethodField()
    savings_percent = serializers.SerializerMethodField()
    book_count = serializers.SerializerMethodField()
    books = serializers.SerializerMethodField()

    class Meta:
        model = BookPackage
        fields = [
            'id',
            'slug',
            'title',
            'description',
            'cover_image',
            'package_price',
            'gst_percent',
            'display_order',
            'includes',
            'original_total',
            'savings_amount',
            'savings_percent',
            'book_count',
            'books',
            'created_at',
            'updated_at',
        ]

    def _pricing(self, obj):
        cache_attr = '_cached_public_pricing'
        if not hasattr(obj, cache_attr):
            setattr(obj, cache_attr, compute_package_pricing(obj, published_only=True))
        return getattr(obj, cache_attr)

    def get_cover_image(self, obj):
        from storage.service import storage_service
        return storage_service.normalize_public_url(obj.cover_key) if obj.cover_key else ''

    def get_original_total(self, obj):
        _, original_total, _, _ = self._pricing(obj)
        return str(original_total)

    def get_savings_amount(self, obj):
        _, _, savings_amount, _ = self._pricing(obj)
        return str(savings_amount)

    def get_savings_percent(self, obj):
        _, _, _, savings_percent = self._pricing(obj)
        return savings_percent

    def get_book_count(self, obj):
        items, _, _, _ = self._pricing(obj)
        return len(items)

    def get_books(self, obj):
        items, _, _, _ = self._pricing(obj)
        return BookProductPublicSerializer([item.book for item in items], many=True).data


class BookPackageInlineBookCreateSerializer(serializers.Serializer):
    """
    Allows creating a new BookProduct inline inside the BookPackage admin form.
    Auto-links to its AcademicClass via the existing BookProduct post_save signal.
    """
    slug = serializers.SlugField(max_length=150)
    title = serializers.CharField(max_length=255)
    subtitle = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    description = serializers.CharField(required=False, allow_blank=True, default='')
    class_label = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    book_type = serializers.ChoiceField(choices=BookProduct.BookType.choices, default=BookProduct.BookType.QUESTION_BANK)
    exam_board = serializers.ChoiceField(choices=BookProduct.ExamBoard.choices, default=BookProduct.ExamBoard.CBSE)
    digital_price = serializers.DecimalField(max_digits=10, decimal_places=2, default=Decimal('299.00'))
    hardcopy_price = serializers.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    original_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    cover_image = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')
    pdf_key = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    is_published = serializers.BooleanField(default=True)
    highlights = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    badge = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')

    def validate_slug(self, value):
        if BookProduct.objects.filter(slug=value).exists():
            raise serializers.ValidationError(f"A book with slug '{value}' already exists.")
        return value


class BookPackageAdminSerializer(serializers.ModelSerializer):
    """
    Admin CRUD serializer for BookPackage, supporting ordered book_ids and inline new_books.
    """
    cover_image = serializers.SerializerMethodField()
    has_cover = serializers.SerializerMethodField()
    book_ids = serializers.ListField(
        child=serializers.UUIDField(),
        write_only=True,
        required=False,
    )
    new_books = BookPackageInlineBookCreateSerializer(many=True, write_only=True, required=False)
    books = serializers.SerializerMethodField()
    original_total = serializers.SerializerMethodField()
    savings_amount = serializers.SerializerMethodField()
    savings_percent = serializers.SerializerMethodField()

    class Meta:
        model = BookPackage
        fields = [
            'id',
            'slug',
            'title',
            'description',
            'cover_key',
            'cover_image',
            'has_cover',
            'package_price',
            'gst_percent',
            'is_published',
            'display_order',
            'includes',
            'book_ids',
            'new_books',
            'books',
            'original_total',
            'savings_amount',
            'savings_percent',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'cover_image', 'has_cover', 'created_at', 'updated_at']

    def get_cover_image(self, obj):
        from storage.service import storage_service
        return storage_service.normalize_public_url(obj.cover_key) if obj.cover_key else ''

    def get_has_cover(self, obj):
        return bool(obj.cover_key)

    def _pricing(self, obj):
        if not hasattr(obj, '_cached_admin_pricing'):
            obj._cached_admin_pricing = compute_package_pricing(obj, published_only=False)
        return obj._cached_admin_pricing

    def get_original_total(self, obj):
        _, original_total, _, _ = self._pricing(obj)
        return str(original_total)

    def get_savings_amount(self, obj):
        _, _, savings_amount, _ = self._pricing(obj)
        return str(savings_amount)

    def get_savings_percent(self, obj):
        _, _, _, savings_percent = self._pricing(obj)
        return savings_percent

    def get_books(self, obj):
        from storage.service import storage_service
        items, _, _, _ = self._pricing(obj)
        return [
            {
                'id': item.book_id,
                'slug': item.book.slug,
                'title': item.book.title,
                'class_label': item.book.class_label,
                'cover_image': storage_service.normalize_public_url(item.book.cover_image) if item.book.cover_image else '',
                'digital_price': str(item.book.digital_price),
                'is_published': item.book.is_published,
                'has_pdf': bool(item.book.pdf_key),
                'position': item.position,
            }
            for item in items
        ]

    def validate_package_price(self, value):
        if value is None or value < Decimal('0.00'):
            raise serializers.ValidationError('Package price cannot be negative.')
        return value

    def validate_includes(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError('Includes must be a list of strings.')
        return [str(v).strip() for v in value if str(v).strip()]

    def validate(self, attrs):
        data = super().validate(attrs)
        book_ids = data.get('book_ids')
        new_books = data.get('new_books', [])

        if book_ids is not None:
            existing_ids = set(BookProduct.objects.filter(id__in=book_ids).values_list('id', flat=True))
            missing = [bid for bid in book_ids if bid not in existing_ids]
            if missing:
                raise serializers.ValidationError({'book_ids': f"Unknown book IDs: {missing}"})

        is_published = data.get('is_published', self.instance.is_published if self.instance else True)
        if is_published:
            resulting_count = 0
            if book_ids is not None:
                resulting_count = len(set(book_ids)) + len(new_books)
            elif self.instance is not None:
                resulting_count = self.instance.items.count() + len(new_books)
            else:
                resulting_count = len(new_books)
            if resulting_count == 0:
                raise serializers.ValidationError({'book_ids': 'A published package must include at least one book.'})

        return data

    def _sync_items(self, package, book_ids, new_books):
        created_books = []
        for nb_data in new_books or []:
            nb = BookProduct.objects.create(**nb_data)
            created_books.append(nb)

        if book_ids is None and not created_books:
            return

        if book_ids is None:
            ordered_ids = list(package.items.order_by('position', 'id').values_list('book_id', flat=True))
        else:
            ordered_ids = list(dict.fromkeys(book_ids))

        for nb in created_books:
            if nb.id not in ordered_ids:
                ordered_ids.append(nb.id)

        BookPackageItem.objects.filter(package=package).delete()
        BookPackageItem.objects.bulk_create([
            BookPackageItem(package=package, book_id=bid, position=idx)
            for idx, bid in enumerate(ordered_ids)
        ])

    @transaction.atomic
    def create(self, validated_data):
        book_ids = validated_data.pop('book_ids', [])
        new_books = validated_data.pop('new_books', [])
        package = BookPackage.objects.create(**validated_data)
        self._sync_items(package, book_ids, new_books)
        return package

    @transaction.atomic
    def update(self, instance, validated_data):
        book_ids = validated_data.pop('book_ids', None)
        new_books = validated_data.pop('new_books', [])
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        instance.save()
        self._sync_items(instance, book_ids, new_books)
        return instance


class BookOrderUpdateShippingSerializer(serializers.Serializer):
    """
    Validates shipping status and tracking updates by institute admins.
    """
    shipping_status = serializers.ChoiceField(choices=BookOrder.ShippingStatus.choices)
    tracking_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    courier = serializers.CharField(max_length=100, required=False, allow_blank=True)
    admin_note = serializers.CharField(required=False, allow_blank=True)


class LandingShowcaseSettingsSerializer(serializers.ModelSerializer):
    """
    Serializer for the LandingShowcaseSettings singleton.
    """
    class Meta:
        model = LandingShowcaseSettings
        fields = [
            'badge',
            'heading',
            'description',
            'cta_label',
            'cta_url',
            'is_enabled',
            'updated_at',
        ]
        read_only_fields = ['updated_at']


class LandingShowcaseItemAdminSerializer(serializers.ModelSerializer):
    """
    Admin serializer for a featured landing package item, including live visibility status.
    """
    package = BookPackageAdminSerializer(read_only=True)
    is_visible = serializers.SerializerMethodField()
    hidden_reason = serializers.SerializerMethodField()

    class Meta:
        model = LandingShowcaseItem
        fields = [
            'id',
            'package_id',
            'position',
            'is_visible',
            'hidden_reason',
            'package',
        ]

    def _visibility(self, obj):
        if not hasattr(obj, '_cached_visibility'):
            obj._cached_visibility = evaluate_package_visibility(obj.package)
        return obj._cached_visibility

    def get_is_visible(self, obj):
        visible, _ = self._visibility(obj)
        return visible

    def get_hidden_reason(self, obj):
        _, reason = self._visibility(obj)
        return reason
