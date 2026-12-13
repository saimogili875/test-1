from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .chapter_order_views import (
    AdminChapterOrderingOverviewView,
    AdminCleanupApplyView,
    AdminCleanupBackupView,
    AdminCleanupProposeView,
    AdminCleanupReportView,
    AdminCleanupUndoView,
    AdminMoveChapterContentView,
    AdminMoveChapterView,
    AdminReorderChapterContentView,
    AdminReorderChaptersView,
)
from apps.academics.home_courses_views import (
    AdminHomeClassAddView,
    AdminHomeClassDetailView,
    AdminHomeClassMoveView,
    AdminHomeClassReorderView,
    AdminHomeCourseMoveView,
    AdminHomeCourseReorderView,
    AdminHomeCourseToggleView,
    AdminHomeCoursesOverviewView,
    AdminHomeCoursesReportView,
    AdminHomeCoursesSettingsView,
)
from apps.academics.pricing_views import (
    CourseOrderingOverviewView,
    MoveCategoryOrderingView,
    MoveCourseOrderingView,
    ReorderCoursesAndCategoriesView,
)
from .views import (
    OverviewView,
    OverviewTrendsView,
    OptionsView,
    ExamViewSet,
    HeroSlideViewSet,
    QuickAccessViewSet,
    AdminStudentResultViewSet,
    SubjectViewSet,
    CategoryViewSet,
    TopicViewSet,
    CourseViewSet,
    AcademicClassViewSet,
    QuestionViewSet,
    ChapterViewSet,
    LectureViewSet,
    VideoViewSet,
    DPPViewSet,
    TestSeriesAdminViewSet,
    TestViewSet,
    StudyMaterialViewSet,
    AnnouncementViewSet,
    DoubtViewSet,
    StudentViewSet,
    ScheduleEventViewSet,
    NotificationViewSet,
    TestAnalyticsViewSet,
    RankPredictorViewSet,
    SettingsViewSet,
    AdminUserViewSet,
    LandingBannerViewSet,
    LandingBannerSettingsView,
    StorageStatusView,
    AssetUploadInitView,
    AssetUploadCompleteView,
    AssetUploadAbortView,
    AssetViewSet,
)
from apps.academics.pricing_views import (
    CourseCategoryAdminViewSet,
    CourseFeatureAdminViewSet,
    CourseAddonAdminViewSet,
    PricingCardAdminViewSet,
)
from .activity_views import (
    AdminActivityStudentsView,
    AdminActivityShortcutsView,
    AdminStudentTimelineView,
)
from .lead_views import (
    AdminVisitorLeadDetailView,
    AdminVisitorLeadExportView,
    AdminVisitorLeadListView,
    AdminVisitorLeadPurgeView,
    AdminVisitorLeadSettingsView,
)

router = DefaultRouter()
router.register('course-categories', CourseCategoryAdminViewSet, basename='admin-course-categories')
router.register('course-features', CourseFeatureAdminViewSet, basename='admin-course-features')
router.register('course-addons', CourseAddonAdminViewSet, basename='admin-course-addons')

# Legacy route aliases
router.register('pricing-cards', PricingCardAdminViewSet, basename='admin-pricing-cards')
router.register('landing-banners', LandingBannerViewSet, basename='admin-landing-banners')
router.register('hero-slides', HeroSlideViewSet, basename='admin-hero-slides')
router.register('quick-access', QuickAccessViewSet, basename='admin-quick-access')
router.register('results', AdminStudentResultViewSet, basename='admin-results')
router.register('student-results', AdminStudentResultViewSet, basename='admin-student-results')
router.register('exams', ExamViewSet, basename='admin-exams')
router.register('classes', AcademicClassViewSet, basename='admin-classes')
router.register('subjects', SubjectViewSet, basename='admin-subjects')
router.register('categories', CategoryViewSet, basename='admin-categories')
router.register('topics', TopicViewSet, basename='admin-topics')
router.register('courses', CourseViewSet, basename='admin-courses')
router.register('questions', QuestionViewSet, basename='admin-questions')
router.register('chapters', ChapterViewSet, basename='admin-chapters')
router.register('lectures', LectureViewSet, basename='admin-lectures')
router.register('videos', VideoViewSet, basename='admin-videos')
router.register('dpps', DPPViewSet, basename='admin-dpps')
router.register('test-series', TestSeriesAdminViewSet, basename='admin-test-series')
router.register('tests', TestViewSet, basename='admin-tests')
router.register('test-analytics', TestAnalyticsViewSet, basename='admin-test-analytics')
router.register('rank-predictor', RankPredictorViewSet, basename='admin-rank-predictor')
router.register('materials', StudyMaterialViewSet, basename='admin-materials')
router.register('announcements', AnnouncementViewSet, basename='admin-announcements')
router.register('doubts', DoubtViewSet, basename='admin-doubts')
router.register('students', StudentViewSet, basename='admin-students')
router.register('schedule', ScheduleEventViewSet, basename='admin-schedule-events')
router.register('notifications', NotificationViewSet, basename='admin-notifications')
router.register('settings', SettingsViewSet, basename='admin-settings')
router.register('admins', AdminUserViewSet, basename='admin-users')
router.register('assets', AssetViewSet, basename='admin-assets')

urlpatterns = [
    path('assets/init/', AssetUploadInitView.as_view(), name='admin-assets-init'),
    path('assets/complete/', AssetUploadCompleteView.as_view(), name='admin-assets-complete'),
    path('assets/abort/', AssetUploadAbortView.as_view(), name='admin-assets-abort'),
    path('storage-status/', StorageStatusView.as_view(), name='admin-storage-status'),
    path('landing-banner-settings/', LandingBannerSettingsView.as_view(), name='admin-landing-banner-settings'),
    path('course-ordering/', CourseOrderingOverviewView.as_view(), name='admin-course-ordering'),
    path('course-ordering/move-category/', MoveCategoryOrderingView.as_view(), name='admin-course-ordering-move-category'),
    path('course-ordering/move-course/', MoveCourseOrderingView.as_view(), name='admin-course-ordering-move-course'),
    path('course-ordering/reorder/', ReorderCoursesAndCategoriesView.as_view(), name='admin-course-ordering-reorder'),
    path('overview/trends/', OverviewTrendsView.as_view(), name='admin-overview-trends'),
    path('overview/', OverviewView.as_view(), name='admin-overview'),
    path('options/', OptionsView.as_view(), name='admin-options'),
    path('chapter-ordering/move-chapter/', AdminMoveChapterView.as_view(), name='admin-chapter-move'),
    path('chapter-ordering/reorder-chapters/', AdminReorderChaptersView.as_view(), name='admin-chapter-reorder'),
    path('chapter-ordering/move-content/', AdminMoveChapterContentView.as_view(), name='admin-chapter-content-move'),
    path('chapter-ordering/reorder-content/', AdminReorderChapterContentView.as_view(), name='admin-chapter-content-reorder'),
    path('chapter-ordering/cleanup/report/', AdminCleanupReportView.as_view(), name='admin-chapter-cleanup-report'),
    path('chapter-ordering/cleanup/backup/', AdminCleanupBackupView.as_view(), name='admin-chapter-cleanup-backup'),
    path('chapter-ordering/cleanup/propose/', AdminCleanupProposeView.as_view(), name='admin-chapter-cleanup-propose'),
    path('chapter-ordering/cleanup/apply/', AdminCleanupApplyView.as_view(), name='admin-chapter-cleanup-apply'),
    path('chapter-ordering/cleanup/undo/', AdminCleanupUndoView.as_view(), name='admin-chapter-cleanup-undo'),
    path('chapter-ordering/', AdminChapterOrderingOverviewView.as_view(), name='admin-chapter-ordering'),
    path('home-courses/settings/', AdminHomeCoursesSettingsView.as_view(), name='admin-home-courses-settings'),
    path('home-courses/classes/add/', AdminHomeClassAddView.as_view(), name='admin-home-class-add'),
    path('home-courses/classes/move/', AdminHomeClassMoveView.as_view(), name='admin-home-class-move'),
    path('home-courses/classes/reorder/', AdminHomeClassReorderView.as_view(), name='admin-home-class-reorder'),
    path('home-courses/classes/<str:home_class_id>/', AdminHomeClassDetailView.as_view(), name='admin-home-class-detail'),
    path('home-courses/courses/toggle/', AdminHomeCourseToggleView.as_view(), name='admin-home-course-toggle'),
    path('home-courses/courses/move/', AdminHomeCourseMoveView.as_view(), name='admin-home-course-move'),
    path('home-courses/courses/reorder/', AdminHomeCourseReorderView.as_view(), name='admin-home-course-reorder'),
    path('home-courses/report/', AdminHomeCoursesReportView.as_view(), name='admin-home-courses-report'),
    path('home-courses/', AdminHomeCoursesOverviewView.as_view(), name='admin-home-courses-overview'),
    path('activity/students/', AdminActivityStudentsView.as_view(), name='admin-activity-students'),
    path('activity/shortcuts/', AdminActivityShortcutsView.as_view(), name='admin-activity-shortcuts'),
    path('activity/students/<uuid:user_id>/timeline/', AdminStudentTimelineView.as_view(), name='admin-activity-timeline'),
    path('leads/settings/', AdminVisitorLeadSettingsView.as_view(), name='admin-leads-settings'),
    path('leads/purge-expired/', AdminVisitorLeadPurgeView.as_view(), name='admin-leads-purge'),
    path('leads/export/', AdminVisitorLeadExportView.as_view(), name='admin-leads-export'),
    path('leads/<uuid:lead_id>/', AdminVisitorLeadDetailView.as_view(), name='admin-leads-detail'),
    path('leads/', AdminVisitorLeadListView.as_view(), name='admin-leads-list'),
    path('', include(router.urls)),
]
