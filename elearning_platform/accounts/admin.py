from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.db.models import Count, Q
from django.utils import timezone
from django.contrib import messages

from .models import User, StudentProfile, Organization, PaymentProof, CoursePeriod, TeacherCourse, TeacherAssignment

# Check if enhanced models exist
try:
    from .models import StudentCourseAssignment
    HAS_COURSE_ASSIGNMENT = True
except ImportError:
    HAS_COURSE_ASSIGNMENT = False

try:
    from .models import CourseApproval
    HAS_COURSE_APPROVAL = True
except ImportError:
    HAS_COURSE_APPROVAL = False


@admin.register(TeacherCourse)
class TeacherCourseAdmin(admin.ModelAdmin):
    list_display = ('teacher', 'course', 'created_at')
    list_filter = ('teacher', 'course')
    search_fields = ('teacher__username', 'teacher__email', 'course__title')
    date_hierarchy = 'created_at'


@admin.register(PaymentProof)
class PaymentProofAdmin(admin.ModelAdmin):
    list_display = ['user', 'course', 'status', 'submitted_at']
    list_filter = ['status', 'submitted_at', 'course']
    search_fields = ['user__username', 'user__email', 'course__title']
    actions = ['approve_payments', 'reject_payments']
    
    def approve_payments(self, request, queryset):
        updated = queryset.update(status='approved')
        messages.success(request, f"Approved {updated} payment proofs.")
    approve_payments.short_description = "Approve selected payments"
    
    def reject_payments(self, request, queryset):
        updated = queryset.update(status='rejected')
        messages.success(request, f"Rejected {updated} payment proofs.")
    reject_payments.short_description = "Reject selected payments"


@admin.register(CoursePeriod)
class CoursePeriodAdmin(admin.ModelAdmin):
    list_display = ['student', 'course', 'start_date', 'end_date']
    list_filter = ['course', 'start_date', 'end_date']
    search_fields = ['student__username', 'student__email', 'course__title']


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ['name', 'contact_person', 'contact_email', 'is_active', 'created_at']
    list_filter = ['is_active', 'created_at']
    
    # Only add date filters if the fields exist
    if hasattr(Organization, 'start_date'):
        list_filter.extend(['start_date', 'end_date'])
    
    search_fields = ['name', 'contact_person', 'contact_email']
    readonly_fields = ['created_at', 'updated_at']
    
    def get_fieldsets(self, request, obj=None):
        basic_fieldset = (
            ('Organization Information', {
                'fields': ('name', 'contact_person', 'contact_email', 'contact_phone', 'contact_position')
            }),
        )
        
        # Add subscription fieldset only if fields exist
        if hasattr(Organization, 'start_date'):
            subscription_fieldset = (
                ('Subscription Details', {
                    'fields': ('start_date', 'end_date', 'is_active')
                }),
            )
        else:
            subscription_fieldset = (
                ('Status', {
                    'fields': ('is_active',)
                }),
            )
        
        system_fieldset = (
            ('System Information', {
                'fields': ('created_at', 'updated_at'),
                'classes': ('collapse',)
            }),
        )
        
        return basic_fieldset + subscription_fieldset + system_fieldset
    
    actions = ['activate_organizations', 'deactivate_organizations']

    def activate_organizations(self, request, queryset):
        updated = queryset.update(is_active=True)
        messages.success(request, f"Activated {updated} organizations.")
    activate_organizations.short_description = "Activate selected organizations"

    def deactivate_organizations(self, request, queryset):
        updated = queryset.update(is_active=False)
        messages.success(request, f"Deactivated {updated} organizations.")
    deactivate_organizations.short_description = "Deactivate selected organizations"


# Only add inline if StudentCourseAssignment exists
if HAS_COURSE_ASSIGNMENT:
    class StudentCourseAssignmentInline(admin.TabularInline):
        model = StudentCourseAssignment
        extra = 0
        fields = ['course', 'assigned_by', 'assigned_date', 'is_active']
        readonly_fields = ['assigned_date']


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    # Base fields that always exist
    list_display = ['user_name', 'student_id', 'proficiency_level']
    list_filter = ['proficiency_level']
    search_fields = ['user__first_name', 'user__last_name', 'user__email', 'student_id']
    
    # Add organization to display and filter if it exists
    if hasattr(StudentProfile, 'organization'):
        list_display.insert(2, 'organization_link')
        list_filter.append('organization')
        search_fields.append('organization__name')
    
    # Add enhanced fields if they exist
    if hasattr(StudentProfile, 'has_free_access'):
        list_display.append('has_free_access')
        list_filter.append('has_free_access')
    
    if hasattr(StudentProfile, 'is_active'):
        list_display.append('is_active')
        list_filter.append('is_active')
    
    if hasattr(StudentProfile, 'enrollment_date'):
        list_display.append('enrollment_date')
        list_filter.append('enrollment_date')
    
    # Dynamic fieldsets based on available fields
    def get_fieldsets(self, request, obj=None):
        basic_fieldset = (
            ('Student Information', {
                'fields': ('user', 'student_id', 'proficiency_level')
            }),
        )
        
        # Organization & Teacher fieldset
        org_teacher_fields = []
        if hasattr(StudentProfile, 'organization'):
            org_teacher_fields.insert(0, 'organization')
        
        org_teacher_fieldset = (
            ('Organization & Teacher', {
                'fields': tuple(org_teacher_fields)
            }),
        )
        
        fieldsets = [basic_fieldset, org_teacher_fieldset]
        
        # Add access & status fieldset if enhanced fields exist
        access_fields = []
        if hasattr(StudentProfile, 'has_free_access'):
            access_fields.append('has_free_access')
        if hasattr(StudentProfile, 'is_active'):
            access_fields.append('is_active')
        if hasattr(StudentProfile, 'enrollment_date'):
            access_fields.append('enrollment_date')
        
        if access_fields:
            access_fieldset = (
                ('Access & Status', {
                    'fields': tuple(access_fields)
                }),
            )
            fieldsets.append(access_fieldset)
        
        return fieldsets
    
    # Dynamic actions based on available fields
    def get_actions(self, request):
        actions = super().get_actions(request)
        
        if hasattr(StudentProfile, 'has_free_access'):
            actions['grant_free_access'] = (self.grant_free_access, 'grant_free_access', "Grant free access")
            actions['revoke_free_access'] = (self.revoke_free_access, 'revoke_free_access', "Revoke free access")
        
        if hasattr(StudentProfile, 'is_active'):
            actions['activate_students'] = (self.activate_students, 'activate_students', "Activate selected students")
            actions['deactivate_students'] = (self.deactivate_students, 'deactivate_students', "Deactivate selected students")
        
        return actions
    
    # Dynamic inlines
    def get_inlines(self, request, obj):
        if HAS_COURSE_ASSIGNMENT:
            return [StudentCourseAssignmentInline]
        return []

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related('user')
        if hasattr(StudentProfile, 'organization'):
            queryset = queryset.select_related('organization')
        return queryset

    def user_name(self, obj):
        return obj.user.get_full_name() or obj.user.username
    user_name.short_description = 'Name'
    user_name.admin_order_field = 'user__first_name'

    def organization_link(self, obj):
        if hasattr(obj, 'organization') and obj.organization:
            url = reverse('admin:accounts_organization_change', args=[obj.organization.id])
            return format_html('<a href="{}">{}</a>', url, obj.organization.name)
        return '-'
    organization_link.short_description = 'Organization'
    
    # Enhanced actions (only defined if fields exist)
    if hasattr(StudentProfile, 'has_free_access'):
        def grant_free_access(self, request, queryset):
            updated = queryset.update(has_free_access=True)
            messages.success(request, f"Granted free access to {updated} students.")
        
        def revoke_free_access(self, request, queryset):
            updated = queryset.update(has_free_access=False)
            messages.success(request, f"Revoked free access from {updated} students.")
    
    if hasattr(StudentProfile, 'is_active'):
        def activate_students(self, request, queryset):
            updated = queryset.update(is_active=True)
            messages.success(request, f"Activated {updated} students.")
        
        def deactivate_students(self, request, queryset):
            updated = queryset.update(is_active=False)
            messages.success(request, f"Deactivated {updated} students.")


# Register enhanced models only if they exist
if HAS_COURSE_ASSIGNMENT:
    @admin.register(StudentCourseAssignment)
    class StudentCourseAssignmentAdmin(admin.ModelAdmin):
        list_display = ['student_name', 'course', 'organization', 'assigned_by', 'assigned_date', 'is_active']
        list_filter = ['is_active', 'assigned_date', 'organization', 'course', 'assigned_by']
        search_fields = ['student__first_name', 'student__last_name', 'student__email', 'course__title', 'organization__name']
        readonly_fields = ['assigned_date']
        date_hierarchy = 'assigned_date'
        actions = ['activate_assignments', 'deactivate_assignments']

        def get_queryset(self, request):
            return super().get_queryset(request).select_related('student', 'course', 'organization', 'assigned_by')

        def student_name(self, obj):
            return obj.student.get_full_name() or obj.student.username
        student_name.short_description = 'Student'

        def activate_assignments(self, request, queryset):
            updated = queryset.update(is_active=True)
            messages.success(request, f"Activated {updated} course assignments.")
        activate_assignments.short_description = "Activate selected assignments"

        def deactivate_assignments(self, request, queryset):
            updated = queryset.update(is_active=False)
            messages.success(request, f"Deactivated {updated} course assignments.")
        deactivate_assignments.short_description = "Deactivate selected assignments"


if HAS_COURSE_APPROVAL:
    @admin.register(CourseApproval)
    class CourseApprovalAdmin(admin.ModelAdmin):
        list_display = ['student_name', 'course_or_placement', 'is_placement_test_paid', 'payment_amount', 'approved_by', 'approval_date']
        list_filter = ['is_placement_test_paid', 'approval_date', 'course', 'approved_by']
        
        # Add enhanced field if it exists
        if hasattr(CourseApproval, 'is_organization_student'):
            list_display.insert(3, 'is_organization_student')
            list_filter.insert(1, 'is_organization_student')
        
        search_fields = ['student__first_name', 'student__last_name', 'student__email', 'course__title', 'payment_reference']
        readonly_fields = ['approval_date']
        date_hierarchy = 'approval_date'
        actions = ['approve_payments']

        def get_queryset(self, request):
            return super().get_queryset(request).select_related('student', 'course', 'approved_by')

        def student_name(self, obj):
            return obj.student.get_full_name() or obj.student.username
        student_name.short_description = 'Student'

        def course_or_placement(self, obj):
            if obj.course:
                return obj.course.title
            return "Placement Test"
        course_or_placement.short_description = 'Course/Test'

        def approve_payments(self, request, queryset):
            updated = queryset.update(is_placement_test_paid=True)
            messages.success(request, f"Approved {updated} payment records.")
        approve_payments.short_description = "Approve selected payments"


# User admin with safe organization handling
class StudentProfileInline(admin.StackedInline):
    model = StudentProfile
    can_delete = False
    verbose_name_plural = 'Student Profile'
    
    def get_fields(self, request, obj=None):
        fields = ['student_id', 'proficiency_level']
        
        if hasattr(StudentProfile, 'organization'):
            fields.insert(2, 'organization')
        if hasattr(StudentProfile, 'has_free_access'):
            fields.append('has_free_access')
        if hasattr(StudentProfile, 'is_active'):
            fields.append('is_active')
        
        return fields


class SafeUserAdmin(admin.ModelAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'user_type', 'is_active', 'date_joined']
    
    # Only add organization_name if the field exists
    if hasattr(StudentProfile, 'organization'):
        list_display.append('organization_name')
    
    list_filter = ['user_type', 'is_active', 'date_joined']
    search_fields = ['username', 'email', 'first_name', 'last_name']

    def get_inlines(self, request, obj):
        if obj and obj.user_type == 'student':
            return [StudentProfileInline]
        return []

    def organization_name(self, obj):
        if (obj.user_type == 'student' and hasattr(obj, 'student_profile') and 
            hasattr(obj.student_profile, 'organization') and obj.student_profile.organization):
            return obj.student_profile.organization.name
        return '-'
    organization_name.short_description = 'Organization'

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if hasattr(StudentProfile, 'organization'):
            queryset = queryset.select_related('student_profile__organization')
        return queryset


# Safe user registration
try:
    if User in admin.site._registry:
        admin.site.unregister(User)
    admin.site.register(User, SafeUserAdmin)
except Exception:
    pass  # If there's any error, skip user admin registration

from .models import OrganizationEnrollment  # noqa: E402


@admin.register(OrganizationEnrollment)
class OrganizationEnrollmentAdmin(admin.ModelAdmin):
    list_display = ('organization_name', 'course', 'number_of_employees', 'price_per_employee',
                    'total_price', 'status', 'created_at')
    list_filter = ('status', 'course')
    search_fields = ('organization_name', 'contact_person', 'contact_email')
    raw_id_fields = ('organization',)
    readonly_fields = ('created_at', 'reviewed_at', 'reviewed_by')


@admin.register(TeacherAssignment)
class TeacherAssignmentAdmin(admin.ModelAdmin):
    list_display = ['student', 'course', 'teacher', 'assigned_by', 'assigned_at']
    list_filter = ['teacher', 'course']
    search_fields = ['student__first_name', 'student__last_name', 'student__email',
                     'teacher__first_name', 'teacher__last_name']
    raw_id_fields = ['student']
