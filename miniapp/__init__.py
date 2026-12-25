# -*- coding: utf-8 -*-
"""V156 — مینی‌اپ فرعون (Telegram Mini App)
استفاده در bot.py:
    from miniapp import start_miniapp
    start_miniapp()
هرگز خطا بالا نمی‌دهد؛ خرابیِ هر بخش فقط در کنسول لاگ می‌شود و بات کورکورانه ادامه می‌دهد.
"""
from .webapi import start_miniapp

__all__ = ["start_miniapp"]
