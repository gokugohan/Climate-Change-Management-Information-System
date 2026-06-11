from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CCMISUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "ministry_unit", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = UserAdmin.fieldsets + (
        ("CCMIS role", {"fields": ("role", "ministry_unit")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("CCMIS role", {"fields": ("role", "ministry_unit")}),
    )
