import uuid
from django.db import models
from django.conf import settings
from apps.core.models import TimeStampedModel


class InvoiceSequence(models.Model):
    """
    Daily sequential invoice counter for book orders: INV-BK-YYYYMMDD-XXXX
    Guarantees monotonic sequence per calendar date using row-level select_for_update locking.
    """
    date_str = models.CharField(max_length=8, unique=True, db_index=True)
    last_seq = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Invoice Sequence'
        verbose_name_plural = 'Invoice Sequences'

    def __str__(self):
        return f"{self.date_str}: {self.last_seq}"


class BookProduct(TimeStampedModel):
    """
    Official study book, problem bank, or publication published by the institute.
    """
    class BookType(models.TextChoices):
        QUESTION_BANK = 'QUESTION_BANK', 'Question Bank'
        PYQ = 'PYQ', 'Previous Years Questions (PYQ)'
        TEXTBOOK = 'TEXTBOOK', 'Complete Textbook'
        REASONING = 'REASONING', 'Mental Ability & Reasoning'
        OTHER = 'OTHER', 'Study Material'

    class ExamBoard(models.TextChoices):
        CBSE = 'CBSE', 'CBSE'
        ICSE = 'ICSE', 'ICSE'
        JEE = 'JEE', 'JEE Main & Advanced'
        OLYMPIAD = 'OLYMPIAD', 'Olympiad / NTSE'
        ALL_BOARDS = 'ALL_BOARDS', 'All Boards'

    slug = models.SlugField(max_length=150, unique=True, db_index=True)
    title = models.CharField(max_length=255)
    subtitle = models.CharField(max_length=500, blank=True)
    description = models.TextField(blank=True)
    cover_image = models.CharField(max_length=1000, blank=True, help_text="Cover image URL (R2 or public WebP)")
    class_label = models.CharField(max_length=100, blank=True, default='Class 10th', help_text="e.g. Class 10th, JEE Foundation")
    academic_classes = models.ManyToManyField('academics.AcademicClass', blank=True, related_name='books')
    book_type = models.CharField(max_length=50, choices=BookType.choices, default=BookType.QUESTION_BANK)
    exam_board = models.CharField(max_length=50, choices=ExamBoard.choices, default=ExamBoard.CBSE)
    pages = models.PositiveIntegerField(default=0, help_text="Total printed page count")
    has_solutions = models.BooleanField(default=True, help_text="Includes step-by-step verified solutions")
    sample_images = models.JSONField(default=list, blank=True, help_text="List of sample page image URLs")
    digital_price = models.DecimalField(max_digits=10, decimal_places=2, default=299.00)
    hardcopy_price = models.DecimalField(max_digits=10, decimal_places=2, default=399.00)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="Original printed MRP / strikethrough price")
    gst_percent = models.DecimalField(max_digits=4, decimal_places=2, default=18.00)
    pdf_key = models.CharField(max_length=500, blank=True, help_text="Private Cloudflare R2 object key")
    is_published = models.BooleanField(default=True, db_index=True)
    display_order = models.IntegerField(default=0)
    stock_hardcopy = models.IntegerField(null=True, blank=True, help_text="Null for unlimited / print-on-demand")
    highlights = models.JSONField(default=list, blank=True)
    badge = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['display_order', 'created_at']
        verbose_name = 'Book Product'
        verbose_name_plural = 'Book Products'

    def __str__(self):
        return f"{self.title} (Digital: ₹{self.digital_price}, Hardcopy: ₹{self.hardcopy_price})"


class BookPackage(TimeStampedModel):
    """
    Bundle of multiple digital books sold together at a package price.
    """
    slug = models.SlugField(max_length=150, unique=True, db_index=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    cover_key = models.CharField(max_length=500, blank=True, help_text="R2 cover object key or URL")
    package_price = models.DecimalField(max_digits=10, decimal_places=2)
    gst_percent = models.DecimalField(max_digits=4, decimal_places=2, default=18.00)
    is_published = models.BooleanField(default=True, db_index=True)
    display_order = models.IntegerField(default=0)
    includes = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['display_order', 'created_at']
        verbose_name = 'Book Package'
        verbose_name_plural = 'Book Packages'
        indexes = [
            models.Index(fields=['is_published', 'display_order']),
        ]

    def __str__(self):
        return f"{self.title} (₹{self.package_price})"


class BookPackageItem(TimeStampedModel):
    """
    Ordered link between a BookPackage and an included BookProduct.
    """
    package = models.ForeignKey(BookPackage, on_delete=models.CASCADE, related_name='items')
    book = models.ForeignKey(BookProduct, on_delete=models.PROTECT, related_name='package_items')
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['position', 'id']
        constraints = [
            models.UniqueConstraint(fields=['package', 'book'], name='uniq_book_package_item'),
        ]

    def __str__(self):
        return f"{self.package.title} -> {self.book.title} (#{self.position})"


class BookOrder(TimeStampedModel):
    """
    Purchase transaction for a physical or digital book (or digital book package).
    Supports guest checkout (no user account required).
    """
    class Format(models.TextChoices):
        DIGITAL = 'DIGITAL', 'Digital PDF'
        HARDCOPY = 'HARDCOPY', 'Physical Hard Copy'

    class Status(models.TextChoices):
        CREATED = 'CREATED', 'Created'
        PAID = 'PAID', 'Paid'
        FAILED = 'FAILED', 'Failed'
        REFUNDED = 'REFUNDED', 'Refunded'

    class ShippingStatus(models.TextChoices):
        NA = 'NA', 'Not Applicable (Digital)'
        PENDING = 'PENDING', 'Pending Dispatch'
        PACKED = 'PACKED', 'Packed'
        SHIPPED = 'SHIPPED', 'Shipped'
        DELIVERED = 'DELIVERED', 'Delivered'
        CANCELLED = 'CANCELLED', 'Cancelled'

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, db_index=True, editable=False)
    product = models.ForeignKey(BookProduct, on_delete=models.PROTECT, null=True, blank=True, related_name='orders')
    package = models.ForeignKey(BookPackage, on_delete=models.PROTECT, null=True, blank=True, related_name='orders')
    package_price_snapshot = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    package_books_snapshot = models.JSONField(default=list, blank=True)
    format = models.CharField(max_length=20, choices=Format.choices, default=Format.DIGITAL)
    
    # Guest / Buyer contact information
    buyer_name = models.CharField(max_length=150)
    buyer_phone = models.CharField(max_length=20, db_index=True)
    buyer_email = models.EmailField(db_index=True)
    buyer_class = models.CharField(max_length=100, blank=True, default='')
    academic_class = models.ForeignKey(
        'academics.AcademicClass',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='book_orders',
    )
    visitor_id = models.CharField(max_length=64, blank=True, default='', db_index=True)

    # Shipping details (strictly validated for physical books)
    shipping_address = models.TextField(blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=100, blank=True)
    pincode = models.CharField(max_length=10, blank=True)

    # Server-verified financial breakdown
    base_amount = models.DecimalField(max_digits=10, decimal_places=2)
    gst_amount = models.DecimalField(max_digits=10, decimal_places=2)
    total_amount_paise = models.BigIntegerField(help_text="Total charged in paise")

    # Payment tracking
    razorpay_order_id = models.CharField(max_length=100, unique=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=100, unique=True, null=True, blank=True, db_index=True)
    razorpay_signature = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CREATED, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    # Physical fulfillment tracking
    shipping_status = models.CharField(
        max_length=20,
        choices=ShippingStatus.choices,
        default=ShippingStatus.NA,
        db_index=True
    )
    tracking_id = models.CharField(max_length=100, blank=True)
    courier = models.CharField(max_length=100, blank=True)
    admin_note = models.TextField(blank=True)

    # Secure digital delivery
    download_token = models.CharField(max_length=128, blank=True, db_index=True)
    download_expires_at = models.DateTimeField(null=True, blank=True)
    download_count = models.IntegerField(default=0)
    max_downloads = models.IntegerField(default=5)
    invoice_number = models.CharField(max_length=60, unique=True, null=True, blank=True, db_index=True)

    # Security & Audit metadata
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='books_book_orders'
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['public_id', 'status']),
            models.Index(fields=['buyer_email', 'status']),
            models.Index(fields=['buyer_phone', 'status']),
            models.Index(fields=['academic_class', 'status', 'created_at']),
        ]

    def __str__(self):
        item_title = self.package.title if self.package_id else (self.product.title if self.product_id else 'Unknown')
        return f"Order #{self.public_id} - {item_title} [{self.format}] (₹{self.total_amount_paise / 100}) - {self.status}"


class BookOrderEntitlement(TimeStampedModel):
    """
    Per-book digital download entitlement granted when a BookPackage order is paid.
    """
    order = models.ForeignKey(BookOrder, on_delete=models.CASCADE, related_name='entitlements')
    book = models.ForeignKey(BookProduct, on_delete=models.PROTECT, related_name='order_entitlements')
    book_title_snapshot = models.CharField(max_length=255)
    book_slug_snapshot = models.SlugField(max_length=150)
    download_count = models.IntegerField(default=0)
    max_downloads = models.IntegerField(default=5)

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['order', 'book'], name='uniq_book_order_entitlement'),
        ]

    def __str__(self):
        return f"Entitlement #{self.order.public_id} -> {self.book_title_snapshot}"


class LandingShowcaseSettings(TimeStampedModel):
    """
    Singleton settings for the landing page 'Official Publications' showcase section.
    """
    badge = models.CharField(max_length=120, default='Official Publications', blank=True)
    heading = models.CharField(max_length=255, default='Study Books & Problem Banks by Ankit Sir', blank=True)
    description = models.TextField(
        default='Authored by Ankit Kumar Sir (B.Tech, IIT Kharagpur, 2019). Choose instant Digital PDF access or curated study packages. No login required.',
        blank=True,
    )
    cta_label = models.CharField(max_length=255, default='View All Official Publications & Study Packages', blank=True)
    cta_url = models.CharField(max_length=500, default='/books', blank=True)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Landing Showcase Settings'
        verbose_name_plural = 'Landing Showcase Settings'

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by('created_at').first()
        if obj is None:
            obj = cls.objects.create()
        return obj

    def __str__(self):
        return f"Landing Showcase Settings (enabled={self.is_enabled})"


class LandingShowcaseItem(TimeStampedModel):
    """
    Featured BookPackage on the landing page, ordered 1..n without gaps or duplicates.
    """
    package = models.OneToOneField(
        BookPackage,
        on_delete=models.CASCADE,
        related_name='landing_showcase_item',
    )
    position = models.PositiveIntegerField(default=1, db_index=True)

    class Meta:
        ordering = ['position', 'id']
        verbose_name = 'Landing Showcase Item'
        verbose_name_plural = 'Landing Showcase Items'

    def __str__(self):
        return f"#{self.position}: {self.package.title}"
