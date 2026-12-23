from hashlib import sha256
from uuid import uuid4
from django.db import models
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.core.validators import MinValueValidator, MaxValueValidator, RegexValidator
from django.utils import timezone


def identifier():
    return uuid4().hex


def growth_post_id(code, day):
    """Deterministic id of the public post created by publishing a growth report."""
    return "g" + sha256(f"{code}:{day.isoformat()}".encode()).hexdigest()


class UserManager(BaseUserManager):
    def create_user(self, code, password=None, **fields):
        user = self.model(code=code, **fields)
        user.set_password(password)
        user.full_clean(exclude=["last_login"])
        user.save(using=self._db)
        return user

    def create_superuser(self, code, password, **fields):
        fields["is_admin"] = True
        return self.create_user(code, password, **fields)


class User(AbstractBaseUser):
    password = models.CharField("هش رمز عبور", max_length=256)
    code = models.CharField("کد گروهی", max_length=40, primary_key=True,
                            validators=[RegexValidator(r"^[0-9]+$")])
    name = models.CharField("نام", max_length=120)
    ring = models.CharField("حلقه", max_length=120, blank=True)
    team = models.CharField("کارگروه", max_length=120, blank=True)
    is_coach = models.BooleanField("مربی", default=False)
    is_admin = models.BooleanField("ادمین", default=False)
    is_ring_leader = models.BooleanField("مسئول حلقه", default=False)
    is_workgroup_manager = models.BooleanField("مسئول کارگروه", default=False)
    is_concerned_member = models.BooleanField("عضو دغدغه‌مند", default=False)
    is_active = models.BooleanField("فعال", default=True)
    suspended_until = models.DateTimeField("پایان تعلیق", null=True, blank=True)
    bale_id = models.CharField("شناسه بله", max_length=100, blank=True)
    objects = UserManager()
    USERNAME_FIELD = "code"
    REQUIRED_FIELDS = ["name"]

    @property
    def suspended(self):
        return bool(self.suspended_until and self.suspended_until > timezone.now())

    class Meta:
        db_table = "ok_accounts"
        ordering = ["name", "code"]
        verbose_name = "کاربر"
        verbose_name_plural = "کاربران"
        constraints = [
            # Empty bale_id stays free-form; only real chat ids must be unique.
            models.UniqueConstraint(
                fields=["bale_id"],
                condition=~models.Q(bale_id=""),
                name="one_user_per_bale_id",
            ),
        ]


class Growth(models.Model):
    pk = models.CompositePrimaryKey("actor_id", "day")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="عضو")
    day = models.DateField("تاریخ")
    sport = models.FloatField("ساعت ورزش", validators=[MinValueValidator(0), MaxValueValidator(24)])
    study = models.FloatField("ساعت درس", default=0, validators=[MinValueValidator(0), MaxValueValidator(24)])
    reading = models.IntegerField("صفحه مطالعه", validators=[MinValueValidator(0), MaxValueValidator(10000)])
    payload = models.JSONField("جزئیات گزارش", default=dict)
    class Meta:
        db_table = "ok_growth"
        ordering = ["-day", "actor_id"]
        verbose_name = "گزارش رشد"
        indexes = [models.Index(fields=["day", "actor"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(sport__gte=0, sport__lte=24), name="growth_sport_range"),
            models.CheckConstraint(condition=models.Q(study__gte=0, study__lte=24), name="growth_study_range"),
            models.CheckConstraint(condition=models.Q(reading__gte=0, reading__lte=10000), name="growth_reading_range"),
        ]


class Post(models.Model):
    id = models.CharField("شناسه", max_length=65, primary_key=True, default=identifier)
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.PROTECT, verbose_name="نویسنده")
    created = models.DateTimeField("زمان ثبت", default=timezone.now)
    payload = models.JSONField("محتوا", default=dict)
    class Meta:
        db_table = "ok_posts"
        ordering = ["-created", "-id"]
        verbose_name = "پست"


class Vote(models.Model):
    pk = models.CompositePrimaryKey("post_id", "actor_id", "kind")
    post = models.ForeignKey(Post, db_column="post", on_delete=models.CASCADE, verbose_name="پست")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="عضو")
    kind = models.CharField("نوع", max_length=12, choices=[("like", "پسند"), ("recommend", "پیشنهاد به مربی"), ("bookmark", "ذخیره")])
    class Meta:
        db_table = "ok_votes"
        verbose_name = "واکنش"
        ordering = ["post_id", "actor_id", "kind"]


class PostView(models.Model):
    """Unique view of a post by one member; the composite key prevents double counting."""

    pk = models.CompositePrimaryKey("post_id", "actor_id")
    post = models.ForeignKey(Post, db_column="post", on_delete=models.CASCADE, verbose_name="پست")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="بیننده")
    created = models.DateTimeField("زمان بازدید", default=timezone.now)
    class Meta:
        db_table = "ok_post_views"
        verbose_name = "بازدید پست"
        ordering = ["post_id", "actor_id"]


class Comment(models.Model):
    id = models.CharField("شناسه", max_length=65, primary_key=True, default=identifier)
    post = models.ForeignKey(Post, db_column="post", on_delete=models.CASCADE, verbose_name="پست")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.PROTECT, verbose_name="نویسنده")
    parent = models.ForeignKey("self", db_column="parent", null=True, blank=True, on_delete=models.CASCADE, verbose_name="پاسخ به")
    body = models.TextField("متن")
    created = models.DateTimeField("زمان ثبت", default=timezone.now)
    class Meta:
        db_table = "ok_comments"
        ordering = ["created", "id"]
        verbose_name = "دیدگاه"


class CommentLike(models.Model):
    pk = models.CompositePrimaryKey("comment_id", "actor_id")
    comment = models.ForeignKey(Comment, db_column="id", on_delete=models.CASCADE, verbose_name="دیدگاه")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="عضو")
    class Meta:
        db_table = "ok_comment_likes"
        verbose_name = "پسند دیدگاه"


class Message(models.Model):
    id = models.CharField("شناسه", max_length=65, primary_key=True, default=identifier)
    sender = models.ForeignKey(User, db_column="sender", on_delete=models.PROTECT, verbose_name="فرستنده")
    label = models.CharField("مخاطبان", max_length=200)
    body = models.TextField("متن")
    created = models.DateTimeField("زمان ارسال", default=timezone.now)
    class Meta:
        db_table = "ok_messages"
        ordering = ["-created", "-id"]
        verbose_name = "پیام مربی"


class Inbox(models.Model):
    pk = models.CompositePrimaryKey("message_id", "actor_id")
    message = models.ForeignKey(Message, db_column="message", on_delete=models.CASCADE, verbose_name="پیام")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="گیرنده")
    seen = models.BooleanField("خوانده‌شده", default=False)
    class Meta:
        db_table = "ok_inbox"
        verbose_name = "صندوق پیام"


class Grade(models.Model):
    pk = models.CompositePrimaryKey("kind", "target")
    kind = models.CharField("نوع", max_length=12, choices=[("ring", "حلقه"), ("group", "کارگروه")])
    target = models.CharField("نام", max_length=120)
    score = models.FloatField("امتیاز", validators=[MinValueValidator(0)])
    coach = models.ForeignKey(User, db_column="coach", on_delete=models.PROTECT, verbose_name="مربی")
    class Meta:
        db_table = "ok_grades"
        verbose_name = "امتیاز مربی"


class Preference(models.Model):
    pk = models.CompositePrimaryKey("actor_id", "name")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="عضو")
    name = models.CharField("تنظیم", max_length=100)
    value = models.JSONField("مقدار", default=dict)
    class Meta:
        db_table = "ok_preferences"
        verbose_name = "تنظیم کاربر"


class File(models.Model):
    id = models.CharField("شناسه", max_length=65, primary_key=True, default=identifier)
    owner = models.ForeignKey(User, db_column="owner", on_delete=models.PROTECT, verbose_name="مالک")
    purpose = models.CharField("کاربرد", max_length=12, choices=[
        ("avatar", "آواتار"),
        ("proof", "مستند رشد"),
        ("post", "پیوست پست"),
        ("landing", "محتوای لندینگ"),
    ])
    name = models.CharField("نام فایل", max_length=255)
    mime = models.CharField("نوع محتوا", max_length=100)
    uploaded_at = models.DateTimeField("زمان بارگذاری", default=timezone.now, db_index=True)
    size_bytes = models.BigIntegerField("حجم واقعی فایل", default=0)
    quota_bytes = models.BigIntegerField("حجم محاسبه‌شده در سهمیه", default=0)
    class Meta:
        db_table = "ok_files"
        verbose_name = "فایل"


class UploadUsage(models.Model):
    actor = models.OneToOneField(User, db_column="actor", primary_key=True, on_delete=models.CASCADE, verbose_name="عضو")
    used = models.BigIntegerField("حجم مصرفی", default=0)
    class Meta:
        db_table = "ok_upload_usage"
        verbose_name = "مصرف فضای فایل"


class Notice(models.Model):
    id = models.CharField("شناسه", max_length=100, primary_key=True, default=identifier)
    recipient = models.ForeignKey(User, db_column="recipient", on_delete=models.CASCADE, verbose_name="گیرنده")
    kind = models.CharField("نوع اعلان", max_length=20)
    created = models.DateTimeField("زمان", default=timezone.now)
    seen = models.BooleanField("خوانده‌شده", default=False)
    class Meta:
        db_table = "ok_notices"
        ordering = ["-created"]
        verbose_name = "اعلان"


class Follow(models.Model):
    pk = models.CompositePrimaryKey("actor_id", "target_id")
    actor = models.ForeignKey(User, db_column="actor", related_name="following", on_delete=models.CASCADE, verbose_name="دنبال‌کننده")
    target = models.ForeignKey(User, db_column="target", related_name="followers", on_delete=models.CASCADE, verbose_name="دنبال‌شونده")
    class Meta:
        db_table = "ok_follows"
        verbose_name = "دنبال‌کردن"
        constraints = [models.CheckConstraint(condition=~models.Q(actor=models.F("target")), name="no_self_follow")]


class RemovedPost(models.Model):
    post = models.OneToOneField(Post, db_column="post", primary_key=True, on_delete=models.CASCADE, verbose_name="پست")
    moderator = models.ForeignKey(User, db_column="moderator", on_delete=models.PROTECT, verbose_name="ادمین")
    removed_at = models.DateTimeField("زمان حذف", default=timezone.now)
    media = models.CharField("فایل", max_length=150, blank=True)
    class Meta:
        db_table = "ok_removed_posts"
        verbose_name = "حذف مدیریتی"


class Revision(models.Model):
    id = models.IntegerField(primary_key=True)
    rev = models.CharField("نسخه داده", max_length=32, default=identifier)
    class Meta:
        db_table = "ok_revision"
        verbose_name = "نسخه داده"


# ---------------------------------------------------------------------------
# Legacy LandingContent kept for migration compatibility; new code uses LandingCard
# ---------------------------------------------------------------------------
class LandingContent(models.Model):
    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    author = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="مسئول")
    team = models.CharField("کارگروه", max_length=120)
    title = models.CharField("عنوان", max_length=200)
    body = models.TextField("توضیح")
    created = models.DateTimeField("زمان", default=timezone.now)
    class Meta:
        db_table = "ok_landing"
        ordering = ["-created"]
        verbose_name = "محتوای کارگروه (قدیمی)"


class CustomForm(models.Model):
    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    author = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="سازنده")
    team = models.CharField("کارگروه", max_length=120)
    title = models.CharField("عنوان", max_length=200)
    questions = models.JSONField("پرسش‌ها", default=list)
    class Meta:
        db_table = "ok_forms"
        verbose_name = "فرم کارگروه"


class FormResponse(models.Model):
    form = models.ForeignKey(CustomForm, on_delete=models.CASCADE, verbose_name="فرم")
    actor = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="عضو")
    answers = models.JSONField("پاسخ‌ها", default=list)
    class Meta:
        db_table = "ok_form_responses"
        verbose_name = "پاسخ فرم"
        constraints = [models.UniqueConstraint(fields=["form", "actor"], name="one_form_response")]


class AuditEvent(models.Model):
    actor = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, verbose_name="عامل")
    action = models.CharField("عملیات", max_length=40)
    target = models.CharField("هدف", max_length=100, blank=True)
    created = models.DateTimeField("زمان", default=timezone.now)
    class Meta:
        db_table = "ok_audit"
        ordering = ["-created"]
        verbose_name = "رویداد امنیتی"
        indexes = [models.Index(fields=["action", "created"])]


class BaleReminder(models.Model):
    """One delivery record per member, slot and day; the key itself blocks duplicates."""

    SLOTS = [
        ("inactive_20", "یادآوری غیرفعالی ۲۰:۰۰"),
        ("inactive_22", "یادآوری غیرفعالی ۲۲:۰۰"),
        ("growth_post_10", "یادآوری انتشار پست رشد ۱۰:۰۰"),
        ("growth_post_12", "یادآوری انتشار پست رشد ۱۲:۰۰"),
    ]
    STATUSES = [
        ("pending", "در انتظار"),
        ("sending", "در حال ارسال"),
        ("sent", "ارسال شد"),
        ("failed", "ناموفق"),
        ("blocked", "ربات بسته شده"),
        ("skipped", "رد شد"),
    ]

    pk = models.CompositePrimaryKey("actor_id", "slot", "day")
    actor = models.ForeignKey(User, db_column="actor", on_delete=models.CASCADE, verbose_name="عضو")
    slot = models.CharField("نوبت", max_length=20, choices=SLOTS)
    day = models.DateField("تاریخ")
    status = models.CharField("وضعیت", max_length=12, choices=STATUSES, default="pending")
    attempts = models.PositiveSmallIntegerField("تلاش‌ها", default=0)
    message_id = models.CharField("شناسهٔ پیام بله", max_length=40, blank=True)
    error = models.CharField("خطا", max_length=200, blank=True)
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    updated = models.DateTimeField("آخرین تغییر", default=timezone.now)
    class Meta:
        db_table = "ok_bale_reminders"
        ordering = ["-day", "slot", "actor_id"]
        verbose_name = "ارسال یادآوری بله"
        indexes = [models.Index(fields=["day", "status"])]


class BaleReminderRun(models.Model):
    """Observability record for one execution of a reminder slot."""

    slot = models.CharField("نوبت", max_length=20, choices=BaleReminder.SLOTS)
    day = models.DateField("تاریخ")
    started = models.DateTimeField("شروع", default=timezone.now)
    finished = models.DateTimeField("پایان", null=True, blank=True)
    dry_run = models.BooleanField("اجرای آزمایشی", default=False)
    eligible = models.PositiveIntegerField("واجد شرایط", default=0)
    sent = models.PositiveIntegerField("موفق", default=0)
    failed = models.PositiveIntegerField("ناموفق", default=0)
    skipped = models.PositiveIntegerField("رد شده", default=0)
    blocked = models.PositiveIntegerField("ربات بسته", default=0)
    note = models.CharField("یادداشت", max_length=200, blank=True)
    class Meta:
        db_table = "ok_bale_runs"
        ordering = ["-started"]
        verbose_name = "اجرای یادآوری بله"
        indexes = [models.Index(fields=["slot", "day"])]


# ---------------------------------------------------------------------------
# New Landing system
# ---------------------------------------------------------------------------

KNOWN_TEAMS = [
    "مالی",
    "هدایت و برنامه ریزی",
    "آموزش",
    "خدمات",
    "علوم اسلامی",
    "فرهنگی",
    "سازماندهی",
    "پذیرش",
    "تربیت بدنی",
    "تدارکات",
]


class LandingCard(models.Model):
    """One active card per workgroup on the public landing page."""

    CARD_TYPES = [
        ("announcement", "اطلاعیه"),
        ("meeting", "جلسه"),
        ("image", "تصویر"),
        ("html", "HTML"),
        ("debtors", "بدهکاران"),
        ("wanted", "وانتد"),
        ("offenders", "متخلفین"),
        ("gym_offenders", "متخلفین باشگاه"),
    ]

    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    team = models.CharField("کارگروه", max_length=120)
    author = models.ForeignKey(User, on_delete=models.PROTECT, verbose_name="مسئول")
    card_type = models.CharField("نوع کارت", max_length=20, choices=CARD_TYPES)
    title = models.CharField("عنوان", max_length=200, default="اطلاعیه")
    body = models.TextField("متن", blank=True)
    meeting_at = models.DateTimeField("زمان جلسه", null=True, blank=True)
    image = models.ForeignKey(
        File, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="تصویر"
    )
    html_file = models.ForeignKey(
        File, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="فایل HTML"
    )
    is_active = models.BooleanField("فعال", default=True)
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    updated = models.DateTimeField("زمان ویرایش", auto_now=True)

    class Meta:
        db_table = "ok_landing_cards"
        ordering = ["team"]
        verbose_name = "کارت لندینگ"
        constraints = [
            models.UniqueConstraint(
                fields=["team"],
                condition=models.Q(is_active=True),
                name="one_active_landing_card_per_team",
            )
        ]


class MemberTitle(models.Model):
    """Historical record of titles given to members (debtor, wanted, offender...)."""

    KINDS = [
        ("debtor", "بدهکار"),
        ("wanted", "وانتد"),
        ("offender", "متخلف"),
        ("gym_offender", "متخلف باشگاه"),
    ]

    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    actor = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="titles", verbose_name="عضو"
    )
    kind = models.CharField("نوع عنوان", max_length=20, choices=KINDS)
    team = models.CharField("کارگروه ثبت‌کننده", max_length=120)
    registered_by = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="+", verbose_name="ثبت‌کننده"
    )
    week_start = models.DateField("شروع هفته")
    wanted_poster = models.ForeignKey(
        File, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="پوستر وانتد"
    )
    created = models.DateTimeField("زمان ثبت", default=timezone.now)

    class Meta:
        db_table = "ok_member_titles"
        ordering = ["-created"]
        verbose_name = "عنوان عضو"
        indexes = [
            models.Index(fields=["kind", "week_start"], name="ok_member_t_kind_week_idx"),
            models.Index(fields=["actor", "kind"], name="ok_member_t_actor_kind_idx"),
            models.Index(fields=["team", "kind", "week_start"], name="ok_member_t_team_kind_week_idx"),
        ]


class BaleLinkToken(models.Model):
    """Single-use proof that the owner controls a private Bale chat.

    Only the SHA-256 hash of the raw token is stored; the raw value exists
    solely inside the deep link handed to the requesting browser.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="bale_link_tokens", verbose_name="کاربر")
    token_hash = models.CharField("هش توکن", max_length=64, unique=True)
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    expires_at = models.DateTimeField("انقضا")
    used_at = models.DateTimeField("مصرف‌شده", null=True, blank=True)

    class Meta:
        db_table = "ok_bale_link_tokens"
        ordering = ["-created"]
        verbose_name = "توکن اتصال بله"
        verbose_name_plural = "توکن‌های اتصال بله"
        indexes = [
            models.Index(fields=["user", "used_at", "expires_at"], name="ok_bale_link_user_idx"),
        ]


# ---------------------------------------------------------------------------
# Role-based reporting (Phase 2)
# ---------------------------------------------------------------------------
# One reporting responsibility applies to one group; a group is the existing
# User.ring value, so the codes 27-114/27-214/27-118 are ring values.
REPORT_RESPONSIBILITIES = [
    ("sport", "تربیت بدنی"),
    ("reading", "برنامهٔ مطالعه"),
    ("education", "آموزش"),
]


class ReportManager(models.Model):
    """Assigns the member responsible for one (responsibility, group) report.

    Authorization for every report request is derived from this table only, so
    a manager can never read a group they are not explicitly assigned to.
    """

    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    responsibility = models.CharField("مسئولیت", max_length=20, choices=REPORT_RESPONSIBILITIES)
    group = models.CharField("گروه (حلقه)", max_length=120)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="report_roles", verbose_name="مسئول")
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)

    class Meta:
        db_table = "ok_report_managers"
        ordering = ["responsibility", "group"]
        verbose_name = "مسئول گزارش"
        verbose_name_plural = "مسئولان گزارش"
        constraints = [
            models.UniqueConstraint(fields=["responsibility", "group"], name="one_report_manager_per_group"),
        ]


GROWTH_TRACKING_PARAMETERS = [
    ("study", "درس"),
    ("sport", "ورزش"),
    ("reading", "مطالعه"),
    ("skill", "مهارت"),
    ("responsibility", "مسئولیت‌پذیری"),
    ("leisure", "اوقات فراغت"),
]


class CoachStudentAssignment(models.Model):
    """Admin-granted authority for one coach to manage one student."""

    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    coach = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="tracking_students", verbose_name="مربی"
    )
    student = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="tracking_coaches", verbose_name="عضو"
    )
    assigned_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name="+", verbose_name="ثبت‌کننده"
    )
    active = models.BooleanField("فعال", default=True)
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    updated = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        db_table = "ok_coach_students"
        ordering = ["student__name", "student_id"]
        verbose_name = "دسترسی مربی به عضو"
        constraints = [
            models.UniqueConstraint(fields=["student"], name="one_tracking_coach_per_student"),
        ]
        indexes = [models.Index(fields=["coach", "active"], name="ok_coach_students_idx")]


class StudentTrackingConfig(models.Model):
    """Validated, per-student selection of existing Daily Growth parameters."""

    assignment = models.OneToOneField(
        CoachStudentAssignment, on_delete=models.CASCADE, related_name="tracking_config",
        verbose_name="دسترسی مربی"
    )
    parameters = models.JSONField("شاخص‌های پیگیری", default=list)
    active = models.BooleanField("پیگیری فعال", default=True)
    updated_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name="+", verbose_name="آخرین ویرایشگر"
    )
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    updated = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        db_table = "ok_student_tracking"
        verbose_name = "تنظیم پیگیری عضو"


class CoachSheetDestination(models.Model):
    """One private Google spreadsheet destination per coach."""

    coach = models.OneToOneField(
        User, on_delete=models.CASCADE, primary_key=True, related_name="tracking_sheet",
        verbose_name="مربی"
    )
    spreadsheet_id = models.CharField("شناسهٔ صفحه‌گسترده", max_length=200)
    updated_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name="+", verbose_name="آخرین ویرایشگر"
    )
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    updated = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        db_table = "ok_coach_sheet_destinations"
        verbose_name = "گزارش Google Sheets مربی"
        constraints = [
            models.UniqueConstraint(fields=["spreadsheet_id"], name="one_coach_per_tracking_sheet"),
        ]


class GrowthSheetSync(models.Model):
    """Transactional outbox row; Google Sheets never becomes the source of truth."""

    STATUS = [
        ("pending", "در انتظار"),
        ("processing", "در حال ارسال"),
        ("retry", "نیازمند تلاش دوباره"),
        ("synced", "همگام‌شده"),
        ("failed", "ناموفق"),
    ]
    id = models.CharField("شناسه", max_length=32, primary_key=True, default=identifier)
    coach = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="coached_growth_sheet_syncs", verbose_name="مربی"
    )
    student = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="student_growth_sheet_syncs", verbose_name="عضو"
    )
    day = models.DateField("تاریخ گزارش")
    spreadsheet_id = models.CharField("شناسهٔ صفحه‌گسترده", max_length=200, blank=True)
    payload = models.JSONField("اطلاعات گزارش", default=dict)
    parameters = models.JSONField("شاخص‌های پیگیری", default=list)
    status = models.CharField("وضعیت", max_length=12, choices=STATUS, default="pending")
    attempts = models.PositiveSmallIntegerField("تعداد تلاش", default=0)
    next_attempt_at = models.DateTimeField("تلاش بعدی", default=timezone.now)
    last_error = models.CharField("کد خطا", max_length=80, blank=True)
    created = models.DateTimeField("زمان ایجاد", default=timezone.now)
    updated = models.DateTimeField("آخرین تغییر", auto_now=True)
    synced_at = models.DateTimeField("زمان همگام‌سازی", null=True, blank=True)

    class Meta:
        db_table = "ok_growth_sheet_syncs"
        ordering = ["created"]
        verbose_name = "صف همگام‌سازی رشد"
        constraints = [
            models.UniqueConstraint(
                fields=["coach", "student", "day"], name="one_growth_sheet_sync_per_day"
            ),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="ok_growth_sync_due_idx"),
            models.Index(fields=["coach", "student", "-day"], name="ok_growth_sync_student_idx"),
        ]
