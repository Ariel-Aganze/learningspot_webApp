from django.contrib import admin

from .models import Certificate, CertificateProgram, Signature


@admin.register(Certificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("code", "student_name", "course_title", "status", "completed_on", "issued_at")
    list_filter = ("status", "source")
    search_fields = ("code", "student_name", "course_title", "student__username", "student__email")
    readonly_fields = ("code", "issued_at", "issued_by", "revoked_at", "revoked_by", "created_at", "updated_at")
    exclude = ("teacher_signature", "signer_signature")


@admin.register(CertificateProgram)
class CertificateProgramAdmin(admin.ModelAdmin):
    list_display = ("course", "enabled", "rule", "updated_at")


@admin.register(Signature)
class SignatureAdmin(admin.ModelAdmin):
    list_display = ("user", "title", "updated_at")
    exclude = ("image",)
