"""Replace explicit coach/student assignments with per-student tracking and one shared sheet.

Every coach now tracks any active member, so the assignment table disappears and
the tracking configuration is keyed by the member. Google Sheets reporting
moves from one spreadsheet per coach to a single shared spreadsheet, so the
outbox is unique per member and day instead of per coach, member, and day.
"""
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0011_coachsheetdestination_one_coach_per_tracking_sheet"),
    ]

    operations = [
        migrations.DeleteModel(name="StudentTrackingConfig"),
        migrations.DeleteModel(name="CoachStudentAssignment"),
        migrations.DeleteModel(name="CoachSheetDestination"),
        migrations.AlterField(
            model_name="growthsheetsync",
            name="coach",
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="coached_growth_sheet_syncs", to=settings.AUTH_USER_MODEL,
                verbose_name="مربی",
            ),
        ),
        migrations.RemoveIndex(
            model_name="growthsheetsync", name="ok_growth_sync_student_idx",
        ),
        migrations.RemoveConstraint(
            model_name="growthsheetsync", name="one_growth_sheet_sync_per_day",
        ),
        migrations.CreateModel(
            name="ReportSheetDestination",
            fields=[
                ("key", models.CharField(default="shared", max_length=16, primary_key=True, serialize=False, verbose_name="کلید")),
                ("spreadsheet_id", models.CharField(max_length=200, unique=True, verbose_name="شناسهٔ صفحه‌گسترده")),
                ("created", models.DateTimeField(default=django.utils.timezone.now, verbose_name="زمان ایجاد")),
                ("updated", models.DateTimeField(auto_now=True, verbose_name="آخرین تغییر")),
                ("updated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="آخرین ویرایشگر")),
            ],
            options={
                "verbose_name": "گزارش مشترک Google Sheets",
                "db_table": "ok_report_sheet_destination",
            },
        ),
        migrations.CreateModel(
            name="StudentTrackingConfig",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("parameters", models.JSONField(default=list, verbose_name="شاخص‌های پیگیری")),
                ("active", models.BooleanField(default=True, verbose_name="پیگیری فعال")),
                ("created", models.DateTimeField(default=django.utils.timezone.now, verbose_name="زمان ایجاد")),
                ("updated", models.DateTimeField(auto_now=True, verbose_name="آخرین تغییر")),
                ("student", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="tracking_config", to=settings.AUTH_USER_MODEL, verbose_name="عضو")),
                ("updated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="آخرین ویرایشگر")),
            ],
            options={
                "verbose_name": "تنظیم پیگیری عضو",
                "db_table": "ok_student_tracking",
            },
        ),
        migrations.AddIndex(
            model_name="growthsheetsync",
            index=models.Index(fields=["student", "-day"], name="ok_growth_sync_student_idx"),
        ),
        migrations.AddConstraint(
            model_name="growthsheetsync",
            constraint=models.UniqueConstraint(fields=("student", "day"), name="one_growth_sheet_sync_per_day"),
        ),
    ]
