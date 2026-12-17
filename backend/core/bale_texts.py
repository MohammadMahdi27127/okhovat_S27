"""Texts sent to Bale for each reminder slot.

The module is the single source of truth for wording; every template can be
overridden from the environment (see ``BALE_MESSAGE_TEXTS`` in settings) so the
texts stay editable without touching code. Messages are sent as plain text, so
only ``{name}`` is substituted and no HTML is used.
"""

# Four daily slots. Keys must match ``core.bale_reminders.SLOTS``.
DEFAULT_TEXTS = {
    "inactive_20": (
        "سلام {name} عزیز 🌱\n\n"
        "امروز هنوز در سامانهٔ اخوت فعال نبودی؛ نه سری به سایت زدی و نه گزارش رشد فردی‌ات را ثبت کردی.\n"
        "یک لحظه وقت بگذار و امروزت را ثبت کن؛ همین قدم کوچک، مسیر رشدت را زنده نگه می‌دارد.\n\n"
        "منتظرت هستیم 💚"
    ),
    "inactive_22": (
        "سلام {name} جان 🌙\n\n"
        "نزدیک پایان روز است و هنوز ورود یا گزارش رشد فردی امروزت را ثبت نکرده‌ای.\n"
        "اگر فرصت داری، همین حالا وارد سامانه شو و گزارش امروز را کامل کن؛ فردا از این کار خوشحال می‌شوی.\n\n"
        "اخوت همراهت است."
    ),
    "growth_post_10": (
        "سلام {name} عزیز ☀️\n\n"
        "امروز هنوز پست رشد فردی‌ات را منتشر نکرده‌ای.\n"
        "کافی است گزارش امروزت را در صفحهٔ رشد ثبت کنی و گزینهٔ انتشار را روشن کنی تا دیگران هم از تلاش تو الهام بگیرند.\n\n"
        "روز خوبی داشته باشی 🌿"
    ),
    "growth_post_12": (
        "سلام {name} جان 🌤\n\n"
        "یادآوری مهربانانه: پست رشد فردی امروز هنوز منتشر نشده است.\n"
        "اگر گزارش امروزت را نوشته‌ای، فقط انتشارش را روشن کن؛ همین چند کلیک، اثر کارت را چند برابر می‌کند.\n\n"
        "با انرژی ادامه بده 💪"
    ),
}


def message_for(slot, name=""):
    """Return the final text for ``slot`` with the member name substituted."""
    from django.conf import settings

    overrides = getattr(settings, "BALE_MESSAGE_TEXTS", {}) or {}
    template = (overrides.get(slot) or DEFAULT_TEXTS[slot]).strip()
    safe_name = " ".join(str(name or "").split()) or "دوست عزیز"
    return template.replace("{name}", safe_name)
