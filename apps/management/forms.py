from django import forms
from django.utils.translation import gettext_lazy as _
from leaflet.forms.widgets import LeafletWidget

from apps.accounts.models import User
from apps.geo.models import AdministrativeArea, AdminLevel, RiskZone
from apps.projects.models import (
    Budget,
    Document,
    FundingOrganization,
    Project,
    ProjectUpdate,
    StrategicAlignment,
)

# Widget types that must NOT receive Bootstrap text-input classes.
_SKIP_BOOTSTRAP = (LeafletWidget, forms.CheckboxInput, forms.FileInput)


class BootstrapModelForm(forms.ModelForm):
    """ModelForm that auto-applies Bootstrap 5 classes to its fields and
    tags date fields for the global flatpickr initializer (base.html)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, _SKIP_BOOTSTRAP):
                if isinstance(widget, forms.CheckboxInput):
                    widget.attrs.setdefault("class", "form-check-input")
                continue
            css = "form-select" if isinstance(widget, forms.Select) else "form-control"
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css}".strip()
            if isinstance(field, forms.DateField):
                widget.input_type = "text"
                widget.attrs.pop("type", None)
                widget.attrs.update(
                    {
                        "data-datepicker": "true",
                        "placeholder": "YYYY-MM-DD",
                        "autocomplete": "off",
                    }
                )


class ProjectForm(BootstrapModelForm):
    class Meta:
        model = Project
        fields = [
            "title", "description", "budget_total", "start_date", "end_date",
            "status", "municipality", "location",
        ]
        widgets = {
            "location": LeafletWidget(),
            "description": forms.Textarea(attrs={"rows": 3}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only ordinary municipalities / special regions are valid parents.
        self.fields["municipality"].queryset = AdministrativeArea.objects.filter(
            level=AdminLevel.MUNICIPALITY
        ).order_by("name")


class FundingOrgChoiceField(forms.ModelChoiceField):
    """Show organizations as 'Full Name (CODE)' in selects."""

    def label_from_instance(self, obj):
        return f"{obj.name} ({obj.short_name})" if obj.short_name else obj.name


class BudgetForm(BootstrapModelForm):
    organization = FundingOrgChoiceField(
        queryset=FundingOrganization.objects.filter(is_active=True).order_by("name"),
        required=False,
        label=_("funding organization"),
    )

    class Meta:
        model = Budget
        fields = ["fiscal_year", "allocated_amount", "spent_amount", "funding_source", "organization"]

    def _window(self):
        from apps.management.models import SystemSettings

        tol = SystemSettings.load().fiscal_year_tolerance
        return (
            self.project.start_date.year - tol,
            self.project.end_date.year + tol,
        )

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project or getattr(kwargs.get("instance"), "project", None)
        if self.project and self.project.start_date and self.project.end_date:
            lo, hi = self._window()
            self.fields["fiscal_year"].help_text = _(
                "Must fall within the implementation period: %(start)s – %(end)s "
                "(GCF eligible-expenditure rule)."
            ) % {"start": lo, "end": hi}

    def clean_fiscal_year(self):
        fy = self.cleaned_data["fiscal_year"]
        if self.project and self.project.start_date and self.project.end_date:
            lo, hi = self._window()
            if not (lo <= fy <= hi):
                raise forms.ValidationError(
                    _("FY%(fy)s is outside the implementation period (%(lo)s–%(hi)s). "
                      "GCF expenditures must fall within the Funded Activity period.")
                    % {"fy": fy, "lo": lo, "hi": hi}
                )
        return fy


class FundingOrganizationForm(BootstrapModelForm):
    class Meta:
        model = FundingOrganization
        fields = ["name", "short_name", "org_type", "website", "focal_point", "email", "is_active"]


class ProjectUpdateForm(BootstrapModelForm):
    class Meta:
        model = ProjectUpdate
        fields = ["progress_percent", "notes", "update_date", "attachment"]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
            "update_date": forms.DateInput(attrs={"type": "date"}),
        }


class DocumentForm(BootstrapModelForm):
    class Meta:
        model = Document
        fields = ["file", "document_type"]


class StrategicAlignmentForm(BootstrapModelForm):
    class Meta:
        model = StrategicAlignment
        fields = ["framework", "reference"]


class RiskZoneForm(BootstrapModelForm):
    class Meta:
        model = RiskZone
        fields = ["name", "risk_type", "risk_level", "geometry"]
        widgets = {"geometry": LeafletWidget()}


class AdministrativeAreaForm(BootstrapModelForm):
    class Meta:
        model = AdministrativeArea
        fields = ["name", "level", "parent", "is_special_region", "geometry"]
        widgets = {"geometry": LeafletWidget()}


class SystemSettingsForm(BootstrapModelForm):
    # File upload fields — converted to Base64 on save, not stored as files
    logo_upload = forms.ImageField(
        required=False,
        label=_("logo image"),
        help_text=_("Upload PNG/SVG. Leave blank to keep existing logo."),
        widget=forms.FileInput(attrs={"class": "form-control", "accept": "image/*"}),
    )
    favicon_upload = forms.ImageField(
        required=False,
        label=_("favicon image"),
        help_text=_("Upload PNG/ICO (32×32 recommended). Leave blank to keep existing."),
        widget=forms.FileInput(attrs={"class": "form-control", "accept": "image/*,.ico"}),
    )

    class Meta:
        from apps.management.models import SystemSettings

        model = SystemSettings
        fields = [
            "app_name", "app_short_name", "app_emoji",
            "org_name", "org_parent", "country", "currency_symbol",
            "support_email", "support_phone", "website_url",
            "maintenance_mode", "maintenance_message",
            "announcement_active", "announcement_type",
            "announcement_text", "announcement_expires",
            "stalled_after_days", "behind_threshold",
            "fiscal_year_tolerance",
        ]
        widgets = {
            "maintenance_message": forms.Textarea(attrs={"rows": 3}),
            "announcement_text": forms.Textarea(attrs={"rows": 3}),
        }

    def save(self, commit=True):
        import base64
        instance = super().save(commit=False)
        logo = self.files.get("logo_upload")
        if logo:
            instance.logo_data = base64.b64encode(logo.read()).decode("utf-8")
            instance.logo_mime = logo.content_type or "image/png"
        favicon = self.files.get("favicon_upload")
        if favicon:
            instance.favicon_data = base64.b64encode(favicon.read()).decode("utf-8")
            instance.favicon_mime = favicon.content_type or "image/x-icon"
        if commit:
            instance.save()
        return instance


class UserCreateForm(BootstrapModelForm):
    password = forms.CharField(widget=forms.PasswordInput, label=_("password"))

    class Meta:
        model = User
        fields = ["username", "email", "role", "ministry_unit", "is_active"]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user


class UserEditForm(BootstrapModelForm):
    new_password = forms.CharField(
        widget=forms.PasswordInput, required=False, label=_("new password (optional)")
    )

    class Meta:
        model = User
        fields = ["username", "email", "role", "ministry_unit", "is_active"]

    def save(self, commit=True):
        user = super().save(commit=False)
        pwd = self.cleaned_data.get("new_password")
        if pwd:
            user.set_password(pwd)
        if commit:
            user.save()
        return user
