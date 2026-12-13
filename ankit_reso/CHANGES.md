# AdeptEduverse / ANKIT JEE — Full-Stack Platform Update

## Cross-Exam Content Reuse Without Hierarchy Merging

### Problem Solved
- Academic content (Chapters, Lectures, Videos, Study Materials, and Course Content items) could not be reused across exam curricula (e.g. JEE Main -> NEET) without duplicating media files or merging the academic hierarchy.
- Merging hierarchies broke strict single-parent ownership (`Exam -> Class -> Subject -> Chapter`) and caused name collisions (e.g. two "physics" slugs in different exams) and ambiguous progress labels ("Physics • Kinematics" without Exam or Class).
- Media deletion risked breaking active courses when an asset or video was referenced in multiple places.

### Implemented Fixes
1. **Academic Provenance & Sharing Schema (`backend/apps/academics/models.py`, `backend/apps/coursecontent/models.py`)**:
   - Strictly preserved `Exam -> Class -> Subject -> Chapter` hierarchy with one parent each.
   - Added provenance tracking fields:
     - `Chapter`: `source_chapter` (`ForeignKey('self')`), `share_mode` (`LINK` or `COPY`).
     - `Lecture`: `source_lecture` (`ForeignKey('self')`), `video` (`ForeignKey('content.Video')`), `share_mode` (`LINK` or `COPY`), and dynamic `effective_video` property.
     - `CourseSection`: `source_section` (`ForeignKey('self')`), `share_mode` (`LINK` or `COPY`).
     - `ContentItem`: `source_item` (`ForeignKey('self')`), `share_mode` (`LINK` or `COPY`), and dynamic `effective_video`, `effective_pdf_asset`, `effective_solution_pdf_asset` properties.
2. **"Share to..." Action on Chapter (`backend/apps/adminpanel/views.py`)**:
   - `POST /api/admin-panel/chapters/<id>/share/`:
     - Accepts target Subject IDs (`target_subject_ids`) and mode (`LINK` or `COPY`).
     - **LINK Mode**: Target chapter points to source chapter; lectures point to source lectures with `effective_video` resolving dynamically (*"Fix once, updated everywhere"*).
     - **COPY Mode**: Creates independent editable clone of chapter and lectures with cloned `Video` records attached.
     - **Zero Re-uploading**: Both modes reuse the exact same Video source (YouTube URL or R2 object key) and Asset (PDF).
   - `GET /api/admin-panel/chapters/academic-tree/`: Returns structured `Exam > Class > Subject` hierarchy with immutable IDs for tree selection.
3. **Course Content Sharing (`backend/apps/coursecontent/views.py`)**:
   - Updated `ShareContentToCoursesView` to set `share_mode` (`LINK`/`COPY`), reuse existing `Asset` records directly without duplicate asset creations, and clone `Video` entities in COPY mode referencing existing video sources.
4. **Usage Tracking & Deletion Conflict Protection (`HTTP 409 Conflict`)**:
   - `get_video_used_in(video)` and `get_asset_used_in(asset)` in `apps/adminpanel/serializers.py`:
     - Dynamically computes usages across Course Content items (including shared copies) and Lectures/Study Materials (including linked copies).
     - Exposes `used_in`, `used_in_courses_count`, and `used_in_courses_label` on `AdminVideoSerializer` and `AdminAssetSerializer`.
   - Strictly blocks deletion with `409 Conflict` in:
     - `VideoViewSet.destroy` (`/api/admin-panel/videos/<id>/`)
     - `VideoDetailDeleteView.delete` (`/api/content/videos/<id>/delete/`)
     - `AssetViewSet.destroy` (`/api/admin-panel/assets/<id>/`)
5. **Independent Student Progress (`backend/apps/progress/views.py`)**:
   - `VideoProgressUpdateView`: Prioritizes lecture-scoped tracking (`lookup = {'user': user, 'lecture': lecture}`).
   - Even when lectures in JEE and NEET share the same underlying video in LINK mode, student progress stays strictly per course/lecture and never leaks.
6. **Disambiguated Lookups & Labels (`backend/apps/academics/views.py`, `backend/apps/progress/views.py`)**:
   - `SubjectChaptersView`: Looks up Subject by ID first; if using slug, strictly scopes by `class`, `exam`, `course`, or student active enrollment to prevent cross-exam collisions between identical slugs (e.g. `physics`).
   - `RecentActivityView`: Generates fully prefixed labels: `f"{exam_name} • {class_name} • {subject_name} • {chapter_name}"`.
7. **Frontend Admin UI**:
   - Created `ChapterShareModal` (`frontend/components/admin/ChapterShareModal.tsx`) with interactive `Exam > Class > Subject` checkbox tree and `LINK` vs `COPY` mode selector.
   - Added "Share to..." button on Chapter cards in `/admin/modules` (`frontend/app/admin/(panel)/modules/page.tsx`).
   - Added "Share" buttons on Section headers and Content item rows in `/admin/course-content` (`frontend/app/admin/(panel)/course-content/page.tsx`).
   - Displayed "Used in N courses" badges on videos (`/admin/videos`) and attached PDF assets (`FileUploader.tsx`).
8. **Automated Verification & Unit Tests (`backend/apps/academics/tests/test_content_sharing.py`)**:
   - `test_share_chapter_link_mode_and_edit_video_once`: Shares Kinematics from JEE Class 11 to NEET Class 11 in LINK mode, edits the video once, and asserts both JEE and NEET resolve the updated video.
   - `test_used_in_courses_count_and_deletion_protection`: Verifies used in N courses badge calculation and 409 Conflict blocking on video and asset deletion while in use.
   - `test_student_progress_stays_strictly_per_course`: Asserts progress on JEE lecture does not mark NEET lecture as watched.
   - `test_subject_lookup_by_id_and_scoped_slug`: Asserts correct resolution when two exams have subjects with the same slug (`physics`).
   - Ran complete suite: all 244 Django tests passed (`OK`), TypeScript typecheck passed (0 errors), ESLint passed (0 errors), Next.js build succeeded (62/62 static routes).

---

## Step 7 — Consistency and Safety for Every Uploader & Orphan Cleanup Command

### Problem Solved
- File uploaders across the platform had divergent validation, error reporting, and retry logic. In particular:
  - If Cloudflare R2 storage credentials were not configured or failed to initialize, users received raw opaque 503 or generic Axios errors rather than an explicit, actionable explanation.
  - Image and document uploaders lacked unified progress percentage reporting, cancelation handlers, and one-click retry mechanisms.
  - Abandoned or test uploads over time accumulated in the database and object storage with no automated mechanism to identify and purge unreferenced files.
  - Administrative staff lacked a consolidated reference guide outlining where to upload which media type, file formats, size boundaries, and security rules.

### Implemented Fixes
1. **Shared File Validation & Error Formatting Utilities (`frontend/lib/upload-utils.ts`)**:
   - `validateUploadFile(file, rules)`: Standardizes client-side validation across all kinds (`PDF`, `IMAGE`, `VIDEO`, `ANY`), enforcing size limits (100 MB for PDF, 5 MB for images, 2 GB for videos) and MIME/extension matching before network transfer begins.
   - `formatUploadErrorMessage(error)`: Translates raw HTTP and network exceptions into clear messages:
     - Detects R2 storage misconfigurations and 503 errors -> *"Cloudflare R2 storage is not configured on the server. Please check the backend R2_* environment variables or contact the system administrator."*
     - Detects magic byte or image corruption failures -> *"The uploaded file appears corrupted or has an invalid file signature (magic bytes). Please re-save or re-export the original file and try again."*
     - Handles 413 file size limits, 429 rate throttling, 401/403 authorization timeouts, network connection drops, and explicit cancelations.
2. **Reusable Upload Hook (`frontend/hooks/use-file-upload.ts`)**:
   - Supports live progress reporting (`0-100%`), XMLHttpRequest `AbortController` cancelation, one-click `retry()` of the last uploaded file, and automated error translation.
3. **Enhanced Admin & Student Uploaders**:
   - **`ImageUploader` (`frontend/components/admin/ImageUploader.tsx`)**: Upgraded with live progress bar percentage, cancel button during in-flight uploads, retry button on error, clear status messages, and URL fallback.
   - **`FileUploader` (`frontend/components/admin/FileUploader.tsx`)**: Integrated client-side size limits, enhanced error message translation for R2 storage failures, and interactive retry button.
   - **`DoubtSolver` (`frontend/app/doubt-solver/page.tsx`)**: Integrated standardized file validation and error formatting.
4. **Orphan Cleanup Management Command (`backend/apps/coursecontent/management/commands/cleanup_unused_assets.py`)**:
   - Identifies orphaned `Asset` objects and uploaded files not referenced by any database record across `ContentItem`, `StudyMaterial`, `Course`, `HeroSlide`, `Question`, `QuestionOption`, `StudentResult`, `Doubt`, and `BookProduct`.
   - Protects active and recently uploaded files: enforces `--days` cutoff (default 7 days) so in-progress uploads are never prematurely deleted.
   - **Dry-run by default**: executing `python manage.py cleanup_unused_assets` lists orphaned files, file sizes, creation timestamps, and recoverable megabytes without modifying any records.
   - Live deletion requires explicit flag: `python manage.py cleanup_unused_assets --execute`.
5. **Comprehensive Automated Unit Tests (`backend/apps/coursecontent/tests.py`)**:
   - `test_dry_run_lists_orphans_without_deleting`: Verifies dry-run identifies orphaned assets older than 7 days, preserves referenced assets and recent assets, and executes zero deletions.
   - `test_execute_deletes_only_old_orphaned_assets`: Verifies live execution safely purges unreferenced assets older than 7 days while preserving active referenced assets and recent files.
6. **Admin Upload Guide (`docs/ADMIN_UPLOAD_GUIDE.md`)**:
   - Authored comprehensive quick-reference matrix and detailed section guide covering all platform uploads: Hero Slides, Course Thumbnails, Course Content PDFs & Videos, Study Materials, Question Bank images & KaTeX math, Student Results & consent requirements, Book covers & private PDFs, and Student Doubts.
7. **Verification**:
   - Backend tests: All 236 tests in the complete Django test suite passed with zero errors (`OK`).
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), `npm run build` succeeded generating all 62/62 static routes.

---

## Step 6 — Student Doubt Solver: Attach Image with Secure Student-Scoped Upload & Throttling

### Problem Solved
- In `frontend/app/doubt-solver/page.tsx`, the doubt submission form only had a plain text input asking students to paste an image URL (`"Image URL (optional)"`). Students had no way to upload photos of handwritten notes, question papers, diagrams, or textbook problems from their mobile phone or computer.
- There was no authenticated, rate-limited, student-scoped endpoint for uploading doubt attachments.
- Security requirement: Students must not be able to list, overwrite, or access other students' files. The endpoint required rate-limiting (to prevent storage denial-of-service), magic byte checking, 5 MB file size limit, and per-user directory isolation.

### Implemented Fixes
1. **Backend Student-Scoped Doubt Image Upload API (`backend/apps/content/views.py`)**:
   - Created `StudentDoubtUploadThrottle` (`SimpleRateThrottle`, scope `'doubt_upload'`, limit `10/minute` per authenticated student).
   - Configured `'doubt_upload': '10/minute'` in `REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']` (`backend/config/settings/base.py`).
   - Created `StudentDoubtImageUploadView`:
     - Requires authentication (`IsAuthenticated`).
     - Applies rate limit (`StudentDoubtUploadThrottle`).
     - Validates max file size 5 MB (5 * 1024 * 1024 bytes).
     - Validates genuine magic bytes (`\xff\xd8\xff` for JPEG, `\x89PNG` for PNG, `RIFF...WEBP` for WebP).
     - Validates image integrity using Pillow (`Image.open().verify()`).
     - Normalizes images (strips EXIF metadata, resizes max dimension 1920px with Lanczos filter, converts to WebP).
     - Uploads to R2 public bucket under a per-user prefix: `images/doubts/{request.user.id}/{uuid}.webp`, ensuring students cannot overwrite or collide with other students' files.
     - Returns `{ "image_url": "...", "filename": "...", "size": ... }`.
   - Wired routes in `backend/apps/content/urls.py` (`/api/content/doubts/upload-image/`) and `backend/config/urls.py` (`/api/doubts/upload-image/`).
2. **Frontend Interactive Image Picker (`frontend/app/doubt-solver/page.tsx`)**:
   - Replaced raw text input with full drag-and-drop file picker.
   - Client-side size check (5 MB limit) and MIME type validation (`image/jpeg`, `image/png`, `image/webp`).
   - Displays animated uploading progress spinner with disabled state while processing.
   - Shows attached image preview card with thumbnail, link to full-resolution image in new tab, and one-click Remove button.
   - Integrated image thumbnail previews into the doubt history list cards so students can immediately see the attached image for past doubts.
3. **Automated Unit Tests (`backend/apps/content/tests/test_doubt_upload.py`)**:
   - `test_anonymous_upload_denied`: Asserts anonymous upload is rejected with 401.
   - `test_upload_no_file_rejected`: Asserts 400 when no file is provided.
   - `test_upload_invalid_magic_bytes_rejected`: Asserts fake images (e.g. text/exe renamed to .jpg) are rejected.
   - `test_upload_oversized_file_rejected`: Asserts files exceeding 5 MB are rejected.
   - `test_student_upload_success_isolated_prefix`: Verifies upload succeeds, converts to WebP, and saves under `images/doubts/{user.id}/`.
   - `test_student_upload_throttled`: Verifies rate limiting triggers 429 when exceeding 10 uploads in a minute.
   - `test_doubt_creation_with_uploaded_image_url`: Verifies end-to-end doubt creation referencing the uploaded image.
4. **Verification**:
   - Backend tests: All 19 tests in `apps.content` passed cleanly.
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), `npm run build` completed successfully (62/62 static pages generated).

---

## Step 5 — Student Results (Toppers) Admin Page & Management API

### Problem Solved
- While the platform had a public endpoint (`/api/content/results/`) and seed script for displaying student results and exam ranks, there was no admin interface or admin API to manage, create, edit, toggle visibility, order, or upload student photos for `StudentResult`.
- Admins could only manage results via Django admin or manual database scripts.
- Minor privacy and consent verification required internal tracking to prevent unauthorized display of students' names, exam ranks, and photos without parental consent on file.

### Implemented Fixes
1. **Backend Admin ViewSet & Serializer (`backend/apps/adminpanel/`)**:
   - Created `AdminStudentResultSerializer` in `apps/adminpanel/serializers.py` serializing all `StudentResult` fields (`id`, `name`, `exam`, `rank`, `year`, `photo`, `consent_flag`, `is_published`, `display_order`, `notes`, timestamps).
   - Created `AdminStudentResultViewSet` in `apps/adminpanel/views.py` with `permission_classes = [IsAdminRole]`, supporting full CRUD, search, and ordering.
   - Added photo upload endpoints with max 5 MB size limit and magic-byte validation (`\xff\xd8\xff`, `\x89PNG`, `RIFF...WEBP`):
     - `POST /api/admin-panel/results/upload-photo/` (collection/staging upload for new entries)
     - `POST /api/admin-panel/results/<id>/upload-photo/` (detail upload, updating model `photo` directly)
     - Aliased with `upload-image` paths for consistency across admin uploaders.
   - Registered routes in `backend/apps/adminpanel/urls.py` (`/api/admin-panel/results/` and alias `/api/admin-panel/student-results/`).
   - Verified that the public student-facing endpoint (`GET /api/content/results/`) remains unchanged, strictly returning only entries where `is_published=True` and `consent_flag=True`.
2. **Frontend Admin Results Page (`frontend/app/admin/(panel)/results/page.tsx`)**:
   - Created complete admin dashboard for student results and toppers (`/admin/results`).
   - Summary metric badges: Total Entries, Live on Website, and Needs Consent on File.
   - Real-time search by name, exam, rank, or internal verification notes, plus exam filter and status filter (All, Published, Draft, No Consent).
   - Result cards displaying student photo avatar, name, rank badge, exam, batch year, consent status, display order, and verification notes.
   - Quick one-click visibility toggle (`is_published`) via inline API patch.
   - Full Create / Edit modal integrating:
     - Name, Exam, Rank, Year, and Display Order.
     - Reusable `ImageUploader` for student photo upload directly to R2 public CDN with drag-and-drop and live preview.
     - Explicit Parental/Student Consent on file toggle with safety warning for minors.
     - Public visibility toggle and internal notes textarea.
   - Delete confirmation with optimistic state updates.
3. **Admin Navigation (`frontend/components/admin/admin-nav.ts`)**:
   - Added `Results` (`/admin/results`) to `adminNavGroups` under `Students` with the `Award` icon.
4. **Automated Unit Tests**:
   - Added `test_admin_student_results_crud_and_security` in `backend/apps/adminpanel/tests.py`:
     - Asserts student user is forbidden (403).
     - Tests full Admin CRUD (create, list, patch `is_published` and `display_order`, delete).
     - Asserts draft entries are hidden from public `/api/content/results/` until published.
   - Added `test_admin_student_results_photo_upload` in `backend/apps/adminpanel/tests.py`:
     - Verifies rejection of invalid magic bytes.
     - Verifies valid staging photo upload.
     - Verifies detail photo upload updates record `photo` URL.
5. **Verification**:
   - Backend tests: All 42 tests in `apps.adminpanel` passed cleanly.
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), `npm run build` completed successfully (62/62 static pages generated).

---

## Step 4 — Home & Slides: Hero Slide Image Uploading & Shared ImageUploader

### Problem Solved
- In `frontend/app/admin/(panel)/home/page.tsx`, the Hero Slide creation modal forced a hardcoded local fallback image (`image_url: '/images/hero/slide-1.jpg'`).
- The admin modal lacked an image upload component or preview to upload custom promotional banners.
- Slide cards in the admin list lacked visual image previews.
- In backend `HeroSlideViewSet` (`backend/apps/adminpanel/views.py`), image upload was only available as a detail action (`/api/admin-panel/hero-slides/<id>/upload-image/`), leaving no staging endpoint for slides that were not yet created.

### Implemented Fixes
1. **Generic Reusable `ImageUploader` Component (`frontend/components/admin/ImageUploader.tsx`)**:
   - Extracted and generalized image upload flow into a modular React component.
   - Validates client-side MIME types (`image/jpeg`, `image/png`, `image/webp`) and enforces max 5 MB size limit.
   - Provides drag-and-drop file zone, visual upload spinner with state feedback, error messages, and success alerts.
   - Displays real-time preview card with fallback handling, image URL badge, and Clear button.
   - Includes manual URL input fallback for pre-existing assets or external CDN links.
   - Refactored `CourseImageUploader.tsx` to wrap `ImageUploader`, eliminating code duplication while preserving full backwards compatibility.
2. **Integrated into Admin Home Page (`frontend/app/admin/(panel)/home/page.tsx`)**:
   - Removed hardcoded default image (`/images/hero/slide-1.jpg`) when creating a new slide.
   - Wired `ImageUploader` to `/admin-panel/hero-slides/${editingSlide.id}/upload-image/` when editing an existing slide, and `/admin-panel/hero-slides/upload-image/` for staging new slides.
   - Added banner thumbnail previews with fallback support directly inside the hero slide cards in the admin list.
3. **Backend Hero Slide Upload Endpoints (`backend/apps/adminpanel/views.py`)**:
   - Added collection-level staging action `@action(detail=False, methods=['post'], url_path='upload-image')` on `HeroSlideViewSet`.
   - Updated detail action `@action(detail=True, methods=['post'], url_path='upload-image')` on `HeroSlideViewSet`.
   - Validates genuine magic bytes (`\xff\xd8\xff`, `\x89PNG`, `RIFF...WEBP`) and max 5 MB size.
   - Auto-resizes banners to max 1600px width with Lanczos resampling, strips EXIF metadata, converts to WebP, and uploads to R2 public bucket under `images/banners/`.
4. **Automated Unit Tests**:
   - Added `test_hero_slide_upload_image_standalone` in `backend/apps/adminpanel/tests.py`: verifies magic-byte rejection, missing image rejection, and successful staging upload returning `image_url`.
   - Added `test_hero_slide_upload_image_detail` in `backend/apps/adminpanel/tests.py`: verifies magic-byte rejection and successful slide `image_url` update on database record.
5. **Verification**:
   - Backend tests: 40 tests in `apps.adminpanel` and 12 tests in `apps.content` passed (52/52 passed).
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), `npm run build` completed successfully (61/61 static pages generated).

---

## Step 3 — Question Images and KaTeX Math Rendering

### Problem Solved
- Questions, options, and solutions previously only supported plain text strings without inline/block mathematical notation or image attachments.
- Math equations like `$x^2 - 4 = 0$` or `$$\implies x = \pm 2$$` were rendered as raw ASCII strings rather than properly formatted mathematical typesetting.
- Neither admin previews nor student exam/result screens supported rich math rendering or attached diagrams/curves.

### Implemented Fixes
1. **KaTeX Integration & Safe MathText Component (`frontend/components/ui/math-text.tsx`)**:
   - Installed `katex` and `@types/katex` in `frontend/`.
   - Imported `katex/dist/katex.min.css` in root `app/layout.tsx`.
   - Created safe `MathText` component that parses `$$...$$` (display math) and `$...$` (inline math) via `katex.renderToString({ displayMode, throwOnError: false })`.
   - Renders non-math text as pure React text nodes (preventing raw HTML/XSS injection).
   - Renders associated images within responsive bounds (`max-h-72 max-w-full object-contain rounded-lg border border-border/50`).
2. **Backend Models & Storage (`backend/apps/questions/models.py`)**:
   - Added `question_image`, `question_image_url`, `solution_image`, `solution_image_url` to `Question`.
   - Added `option_image`, `image_url` to `QuestionOption`.
   - Added model properties `effective_question_image_url`, `effective_solution_image_url`, and `effective_image_url` resolving to R2 public CDN URLs.
   - Generated and ran migration `0005_question_question_image_question_question_image_url_and_more.py`.
3. **Backend Image Upload Endpoint & Magic-Byte Validation (`backend/apps/adminpanel/views.py`)**:
   - Added `@action(detail=False, methods=['post'], url_path='upload-image')` to `QuestionViewSet`.
   - Validates file size (max 5 MB) and magic bytes (JPEG `\xff\xd8\xff`, PNG `\x89PNG`, WebP `RIFF...WEBP`).
   - Converts uploaded image to optimized WebP format via Pillow and uploads to Cloudflare R2 public bucket.
4. **Serializers & Student Views (`backend/apps/questions/`, `apps/adminpanel/`, `apps/tests/`)**:
   - Updated `AdminQuestionSerializer` and `AdminQuestionOptionSerializer` in `apps/adminpanel/serializers.py` to accept and serialize images and Asset FKs.
   - Updated `QuestionSerializer` and `QuestionOptionSerializer` in `apps/questions/serializers.py`.
   - Updated `CBTQuestionSerializer`, `CBTQuestionOptionSerializer`, and `QuestionReviewSerializer` in `apps/tests/serializers.py` to expose `question_image_url`, `solution_image_url`, and option `image_url`.
   - Updated `TestStartView` and `TestQuestionsReviewView` in `apps/tests/views.py`.
5. **Frontend Admin & Student Interfaces**:
   - Added image attachment pickers to Problem Statement, Options A-D, and Solution in `frontend/components/admin/questions/QuestionFormModal.tsx`.
   - Added live KaTeX Math & Image Preview tab in `QuestionFormModal.tsx`.
   - Rendered question text, options, and solutions with `MathText` in `QuestionList.tsx`.
   - Rendered student test questions and options with `MathText` in `frontend/app/tests/[id]/attempt/page.tsx`.
   - Rendered student test questions, options, and verified solutions with `MathText` in `frontend/app/tests/[id]/result/page.tsx`.
6. **Automated Unit Tests**:
   - Added `test_admin_question_creation_with_image_and_maths` and `test_admin_question_upload_image_magic_bytes` in `backend/apps/adminpanel/tests.py`.
   - Added `test_student_attempt_and_result_screen_shows_maths_and_solution_image` in `backend/apps/tests/tests/test_cbt_submit_c4.py`.
7. **Verification**:
   - Backend tests: 3 unit tests passed (`apps.adminpanel` and `apps.tests`).
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), `npm run build` completed successfully (61/61 static pages generated).

---

## Step 2 — Course Content Device Video Upload & Shared useVideoUpload Hook

### Problem Solved
- Course Content item editor (`frontend/app/admin/(panel)/course-content/page.tsx`) previously only offered a text input for manually pasting YouTube URLs or pre-existing R2 Video IDs. Admins could not upload lecture or solution video files directly from their device inside the content item modal.
- Multipart R2 video upload logic was duplicated/embedded in the standalone videos page (`videos/page.tsx`).

### Implemented Fixes
1. **Shared `useVideoUpload` Hook (`frontend/hooks/use-video-upload.ts`)**:
   - Extracted complete multipart Cloudflare R2 upload flow into a reusable, type-safe React hook:
     - Step 1: `/content/videos/upload/initiate/` allocates the R2 multipart session, generating unique keys and creating the backend `Video` model in `UPLOADED` state.
     - Step 2: Sequential chunked streaming (10 MB chunks) using presigned PUT URLs via `/content/videos/upload/part-url/` with automatic exponential retry and ETag capture.
     - Step 3: `/content/videos/upload/complete/` finalizes the R2 multipart upload and enqueues Celery HLS transcoding.
     - Abort & Error Cleanup: Automatic `/content/videos/upload/abort/` on error or cancellation, with `AbortController` cancellation support.
     - Provides clean state tracking: `progressPercent`, `uploadedBytes`, `totalBytes`, `currentPart`, `totalParts`, `statusText`, and error reporting.
2. **Integrated into Item Form (`frontend/app/admin/(panel)/course-content/page.tsx`)**:
   - Added an **"Upload from device"** button next to the YouTube URL / R2 Video ID input.
   - Wired to file selector (`video/mp4`, `video/quicktime`, `video/webm`, `video/mkv`).
   - Displays real-time upload progress with animated gradient bar, percentage, chunk counter (e.g., `Chunk 2 of 5 (10 MB chunks)`), and byte size counter.
   - Includes a **"Cancel"** button during upload.
   - If an upload fails or is canceled, all other item fields (`title`, `description`, `pdf_asset`, `is_published`, etc.) are completely preserved without form data loss.
   - On completion, attaches the new `Video` ID to `editingItem.video_input` and displays a confirmation badge.
3. **Backend Support (`backend/apps/coursecontent/serializers.py`)**:
   - Enhanced `_handle_video_input` in `ContentItemAdminSerializer` to resolve videos by UUID `id`, `r2_object_key`, or `original_key`, ensuring seamless linking whether a UUID or R2 key is provided.
4. **Automated Unit Tests**:
   - Added `CourseContentItemVideoTestCase` in `backend/apps/coursecontent/tests.py`:
     - `test_attach_video_via_uuid_string`: Verifies attaching an uploaded video to a course content item via UUID string.
     - `test_attach_video_via_r2_key_string`: Verifies attaching an uploaded video to a course content item via R2 object key.
5. **Verification**:
   - Backend tests: 32 tests passed (`apps.coursecontent` and `apps.content`).
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), `npm run build` completed successfully (61/61 static pages generated).

---

## Step 1 — Courses Page Reliability & Backend Query Optimization

### Problem Solved
1. **Generic Failure Handling**: On `frontend/app/courses/page.tsx`, every fetch failure was masked behind `"Failed to load courses from database"`, without real HTTP status mapping, retry capability, or error reporting. On error, existing courses were wiped from the screen.
2. **Silent Truncation**: `CourseListView` paginated to `PAGE_SIZE = 20`, while `asList()` only extracted the first 20 results, discarding subsequent pages.
3. **Auth Race Condition & Skeletons**: Courses fetch began before Clerk/Django auth resolution was complete, and loading only displayed a simple spinner rather than responsive course card skeletons.
4. **N+1 Database Queries**: `CourseSerializer` executed individual queries for `addons`, `course_features`, and `is_enrolled` (checking `Enrollment.objects.filter(...)` per course).
5. **Uptime Monitoring**: Lacked a standard `/api/health/` probe checking database connectivity returning 200/503.

### Implemented Fixes
1. **Frontend (`app/courses/page.tsx` & `lib/api-utils.ts`)**:
   - Added `fetchAllPages<T>()` in `frontend/lib/api-utils.ts` to follow `next` pagination links automatically, requesting `page_size=100` and ensuring no course is truncated.
   - Enhanced `courses/page.tsx` with specific error mapping (401: "Please sign in again...", 403: "No permission...", 429: "Too many requests...", 5xx: "Server problem...", network/timeout: "Cannot reach the server...").
   - Added a **Retry** button in error feedback and preserved previously loaded courses on screen if a refresh fails.
   - Logged endpoint and status to `console.error` and captured errors via `@sentry/nextjs`.
   - Integrated `useAuth()` to await auth readiness before fetching; added responsive 4-card animated skeleton loading placeholders.
2. **Backend (`apps/academics` & `apps/core`)**:
   - In `CourseListView` (`apps/academics/views.py`), added `select_related('exam', 'category', 'academic_class')` and `prefetch_related` with `Prefetch` for `classes`, `subjects__academic_class`, published `course_features`, category features, and published `addons`.
   - In `CourseListView.get_serializer_context()`, prefetched the authenticated student's active enrolled course IDs once into `enrolled_course_ids` set.
   - In `CourseSerializer` (`apps/academics/serializers.py`), resolved `is_enrolled`, `addons`, and `features_list` from prefetched caches, completely eliminating per-course queries.
   - Configured `CoursePagination` supporting `page_size_query_param = 'page_size'` up to `max_page_size = 100`.
   - Added `GET /api/health/` in `apps/core/views.py` (`health_check`) pinging the primary database with `SELECT 1` (returns `{"status": "ok"}` on success, `503` if DB fails).
3. **Automated Unit Tests**:
   - Added `test_course_list_view_query_count_and_pagination` in `apps/academics/tests/test_academics.py`:
     - Creates 25 courses with features and addons; verifies retrieval with `assertNumQueries(7)` (constant query count).
     - Verifies default page size of 20 and second page reachability via `next`.
     - Verifies `is_enrolled` accuracy across all courses without extra queries.
   - Added `test_health_check_endpoint` in `apps/core/tests/test_connections.py` verifying `/api/health/` DB ping and `{"status": "ok"}` response.
4. **Verification**:
   - Backend tests: all passed cleanly (`apps.academics.tests.test_academics` and `apps.core.tests.test_connections`).
   - Frontend: `npx tsc --noEmit` passed (0 errors), `npm run lint` passed (0 errors), Next.js `npm run build` completed successfully (61/61 static routes generated).

---

## CI Fix — Course Views Authentication & Queryset Ordering

### Problem Solved
- CI test failure in `apps.accounts.tests.test_auth_loop.test_anonymous_get_protected_returns_401_with_session_header` (`AssertionError: 200 != 401`).
- Root cause: `AllowAny` was previously placed on `CourseListView`, `CourseDetailView`, and `CourseClassesView` in `backend/apps/academics/views.py`, allowing anonymous requests to `/api/courses/` and `/api/academics/courses/` when the platform requires authentication for those endpoints.
- Additionally, `CourseListView` triggered an `UnorderedObjectListWarning` due to missing deterministic ordering.

### Implemented Fix
1. **Reverted `AllowAny` in Academics Views**:
   - Removed `permission_classes = [permissions.AllowAny]` from `CourseListView`, `CourseDetailView`, and `CourseClassesView` in `backend/apps/academics/views.py`.
   - Removed unused `permissions` import from DRF.
   - Preserved draft course filtering (admins see all courses, non-admins see only published courses).
2. **Added Stable Ordering**:
   - Added `.order_by('display_order', 'title')` to `CourseListView` and `CourseDetailView` querysets to guarantee deterministic pagination without warnings.
3. **Updated Academic Tests**:
   - In `backend/apps/academics/tests/test_academics.py` (`test_draft_course_hidden_from_students`), updated the anonymous detail endpoint assertion to expect `401 Unauthorized` instead of `404 Not Found`. Preserved `404 Not Found` for student and `200 OK` for admin.
   - Kept `apps.accounts.tests.test_auth_loop.py` completely untouched.
4. **Verification**:
   - Full backend test suite (`python manage.py test`): all **216/216 passed** (`Ran 216 tests in 140.961s, OK`).
   - Frontend: ESLint passed (0 errors), TypeScript typecheck passed (0 errors), Next.js production build succeeded (61/61 static routes generated).

---

## Step B — Question Bank "Add Class" Fix & Code Auto-Generation

### Problem Solved
- In `frontend/components/admin/questions/QuestionTree.tsx`, adding a class dispatched a POST request to `/admin-panel/academic-classes/` which 404ed because the registered DRF endpoint is `/admin-panel/classes/`.
- In `AdminAcademicClassSerializer`, the `code` field was required with no fallback, causing failures if the frontend did not provide it.
- Inline errors on creation failure were generic.

### Implemented Fixes
1. **Frontend (`QuestionTree.tsx`)**:
   - Corrected POST endpoint from `/admin-panel/academic-classes/` to `/admin-panel/classes/`.
   - Sends an auto-derived code along with `name` and `slug`.
   - Parses structured DRF validation error payloads (field-level and non-field errors) into human-readable messages in `inlineError`.
2. **Backend (`AdminAcademicClassSerializer`)**:
   - Made `code` optional (`required=False, allow_blank=True`).
   - If `code` is omitted, automatically derives a clean unique code from `name` (e.g. `class9foundation`), collision-checking against existing classes within the exam and appending numeric suffixes (`-2`, `-3`, etc.) when needed.
3. **Automated Unit Tests**:
   - Added `test_admin_create_academic_class_auto_generates_code` in `backend/apps/adminpanel/tests.py`:
     - Verifies creation with only `{exam, name}` succeeds and auto-generates slug and code.
     - Verifies explicit duplicate code validation.
     - Verifies case-insensitive name uniqueness within the same exam.
     - Verifies automatic disambiguation when multiple classes share similar code prefixes.
4. **Verification**:
   - Backend tests: `apps.adminpanel` (36/36 passed).
   - Frontend: `npx tsc --noEmit` passed with 0 errors, `npm run build` compiled successfully (61/61 static routes generated).

---

## Step A — Study Materials Uploaded via Asset Visibility to Students

### Problem Solved
- Study Materials linked to a modern `coursecontent.Asset` rather than a legacy direct `r2_object_key` were invisible / un-downloadable for students because `StudyMaterialSerializer` computed `download_url` exclusively from `obj.r2_object_key`.
- In addition, the internal storage key `r2_object_key` was directly leaked to students in the public API response.

### Implemented Fixes
1. **Student `StudyMaterialSerializer`**:
   - Updated `download_url` computation in `backend/apps/materials/serializers.py` to resolve via `obj.effective_r2_key` (which checks `self.asset.r2_key` first, falling back to legacy `self.r2_object_key`).
   - Returns empty string `""` only if both `asset` and `r2_object_key` are empty.
   - Removed `r2_object_key` from student serializer `fields` to prevent exposing raw storage paths, keeping it exclusively in `AdminStudyMaterialSerializer`.
2. **Automated Unit Tests**:
   - Added test suite in `backend/apps/materials/tests.py`:
     - `test_asset_only_material_returns_non_empty_download_url`: verifies asset-backed materials generate signed download URLs and `r2_object_key` is omitted.
     - `test_legacy_key_material_still_works`: verifies backwards compatibility for materials using legacy keys.
     - `test_empty_material_returns_empty_download_url`: verifies materials without any key return `""`.
3. **Verification**:
   - Backend tests: `apps.materials` (3/3 passed), `apps.adminpanel` (35/35 passed).
   - Frontend: `npx tsc --noEmit` and Next.js `npm run build` passed with zero errors.

---

## Bug Fix — Book Cover Image R2 & Custom Upload Display

### Problem Solved
- Books with uploaded covers from Admin > Books Catalog (stored as R2 permanent URLs like `https://pub-xxx.r2.dev/images/books/...` or `https://cdn.adepteduverse.com/images/books/...`) displayed properly in the Admin panel but defaulted to hardcoded local images (such as `/images/books/cbse-10-pyq-mathematics.jpg` or `/images/books/cbse-10-advanced-question-bank.jpg`) on student-facing pages (`/books`, `/books/[slug]`, landing page books section).
- Root cause: `getBookCoverImage()` in `frontend/components/books/BookPurchaseModal.tsx` strictly required `rawCover.startsWith('/images/books/')` and overrode covers based on title keywords. As a result, any valid `https://` R2 upload was discarded.

### Implemented Fix
1. **Preserve Valid Cover URLs in `getBookCoverImage()`**:
   - Updated `getBookCoverImage()` to return `rawCover` unchanged whenever it is non-empty, starts with `'https://'` or `'/'`, and does not contain `'/images/ankit'`.
   - Keyword-based fallback mappings now only run when `cover_image` is missing/empty (or contains legacy headshot paths).
2. **Audited Call Sites & Data Precedence**:
   - Verified `/books` (`app/books/page.tsx`), `/books/[slug]` (`app/books/[slug]/page.tsx`), and the landing page books section (`components/landing/books-section.tsx`). Live API cover data is prioritized.
3. **Verified Remote Image Configuration**:
   - Verified that `frontend/next.config.ts` has `remotePatterns` configured for `**.r2.dev`, `**.r2.cloudflarestorage.com`, `**.adepteduverse.com`, and `adepteduverse.com`, correctly supporting all R2 public URL domains configured in Django backend settings (`R2_PUBLIC_URL`).
4. **Build & Quality Checks**:
   - `npx tsc --noEmit`: Typecheck passed with 0 errors.
   - `npm run lint`: ESLint passed with 0 errors.
   - `npm run build`: Production build succeeded generating all 61 static pages.

---

## Step 1.0 — Course Creation & Image Upload Workflow

### Problem Solved
1. Creating courses in Admin > Courses failed with `"Classes: Invalid pk "None" - object does not exist."` due to numeric casting (`Number(id)`) of UUID strings in `frontend/app/admin/(panel)/courses/page.tsx`.
2. The Course modal lacked visual controls for choosing classes and subjects (defaulting to all without an editable selector).
3. Course image creation only allowed entering external image URLs without direct device upload for new courses.

### Implemented Fixes
1. **Frontend (Course Management UI)**:
   - Updated `frontend/app/admin/(panel)/courses/page.tsx` to handle `classes` and `subjects` as `string[]` UUIDs consistently.
   - Added class and subject multi-selection chip groups with Select All / Clear controls, item count badges, and empty-state guidance.
   - Integrated `CourseImageUploader` (`frontend/components/admin/CourseImageUploader.tsx`) supporting drag-and-drop file upload, file type/size validation, live progress/preview, and fallback URL input.
2. **Backend (Course ViewSet Standalone Upload)**:
   - Added `@action(detail=False, methods=['post'], url_path='upload-image')` (`upload_image_standalone`) to `CourseViewSet` in `backend/apps/adminpanel/views.py`.
   - Allows authenticated admins to upload images directly before course creation using Cloudflare R2 (`process_and_upload_course_image`).
3. **Automated Tests**:
   - Added `test_course_image_upload_standalone` in `backend/apps/adminpanel/tests.py` testing auth validation, student permissions, missing file payload, and successful image upload with mock storage.
   - All 35 backend tests passed.
   - Next.js production build (`npm run build`) passed with zero errors.

---

## Phase 1 Fixes — FIX 1 (CRITICAL): Academic Hierarchy Data Migration & Verification

### Problem Solved
Previously, migration `0011_academic_hierarchy_data.py` called `run_hierarchy_migration()` which imported the current `Chapter` model. In current models, `Chapter.academic_class` is a property derived from `chapter.subject` (which was `None` during migration), meaning `getattr(chap, 'academic_class', None)` never returned the legacy class foreign key. Consequently, subjects were never split across classes, all chapters collapsed into the first class, and migration `0012` subsequently dropped the legacy `Chapter.academic_class` column, permanently destroying the per-class hierarchy.

### Required Fixes Implemented
1. **Historical Models via `apps.get_model`**:
   - Refactored `run_hierarchy_migration(stdout=None, dry_run=False, get_model=None)` in `apps/academics/management/commands/migrate_academic_hierarchy.py`.
   - Updated `apps/academics/migrations/0011_academic_hierarchy_data.py` to pass `apps.get_model` into `run_hierarchy_migration`.
   - In 0010/0011 state, `Chapter` accesses the actual legacy `academic_class_id` column.
   - Declared migration dependencies on `questions`, `materials`, `content`, and `coursecontent` to ensure reliable topological execution order.
2. **Subject Splitting & Repointing**:
   - First valid class group reuses the original `Subject` row (stable primary key).
   - Subsequent class groups receive a cloned `Subject` scoped to that class.
   - Automatically repoints `Category`, `Chapter`, `Question`, `StudyMaterial`, `ScheduleEvent`, and `ContentItem` to the class-specific subject.
   - Enrolls cloned subjects into `Course.subjects` for any courses teaching that class.
   - Assigns subjects with no chapters to the primary default class.
3. **Rigorous Verification & Rollback Guards**:
   - Asserts every chapter with a legacy class matches `chapter.subject.academic_class_id`.
   - Asserts zero orphaned classes, subjects, or chapters.
   - Asserts zero duplicate `(academic_class, lower(name))` subjects.
   - Asserts zero row-count drift for `Question`, `StudyMaterial`, `ScheduleEvent`, `ContentItem`, and `Chapter`.
4. **Read-Only Verification Command (`migrate_academic_hierarchy`)**:
   - Transformed `migrate_academic_hierarchy` into a read-only audit and reporting command.
   - Prints hierarchical breakdown per class (subjects, chapters, questions, materials, events, content items).
   - Flags anomalies (orphans, duplicates, chapter/question subject mismatches).
5. **Permanent Regression Test**:
   - Added `backend/apps/academics/tests/test_hierarchy_data_migration.py` using `MigrationExecutor` in a `TransactionTestCase`.
   - Migrates backwards to `0009_check_duplicate_course_titles`, seeds legacy multi-class data (Class 11 & Class 12 with shared Physics subject, questions, study materials, schedule events, content items, and courses), migrates forward to `0012_academic_hierarchy_constraints`, asserts clean separation, and confirms idempotency.

### Safe Production Migration Procedure
To run the hierarchy migration safely on production:
1. **(a) Take a full production backup**:
   ```bash
   pg_dump -Fc --no-acl --no-owner -h <db_host> -U <db_user> -d <db_name> > prod_backup_$(date +%Y%m%d_%H%M%S).dump
   ```
2. **(b) Restore into an isolated scratch/staging database**:
   ```bash
   createdb scratch_db
   pg_restore -d scratch_db prod_backup_*.dump
   ```
3. **(c) Run migrations in scratch environment**:
   ```bash
   DATABASE_URL="postgresql://.../scratch_db" python manage.py migrate
   ```
4. **(d) Run the read-only verification command**:
   ```bash
   DATABASE_URL="postgresql://.../scratch_db" python manage.py migrate_academic_hierarchy
   ```
   *Verify that all checks pass with exit code 0 and zero anomalies.*
5. **(e) Apply on production**:
   Only after step (d) passes cleanly, execute `python manage.py migrate` on production.

---

## Phase 1 Fixes — FIX 2 (HIGH): Course Creation & UUID ID Handling

### Problem Solved
1. **Invalid PK "None" Error**:
   - Creating a course in Admin > Courses failed with `Classes: Invalid pk "None" - object does not exist. | Subjects: Invalid pk "None" - object does not exist.`.
   - Cause: All models in the backend inherit from `TimeStampedModel` with `id = UUIDField(...)`. Frontend code in `courses/page.tsx` was doing `classesList.map(c => Number(c.id))` and `subjectsList.map(s => Number(s.id))`. Converting a UUID string to `Number()` results in `NaN`, which serializes to `null` in JSON, triggering DRF's `Invalid pk "None"` validation error.
   - The same issue affected `AcademicPicker` (which was converting class/subject IDs via `Number()`), `course-content/page.tsx`, `modules/page.tsx`, `materials/page.tsx`, `schedule/page.tsx`, and `exams/page.tsx`.

### Required Fixes Implemented
1. **Backend Validation & Friendly Errors (`apps/adminpanel/serializers.py`)**:
   - Explicitly configured `classes` and `subjects` fields on `AdminCourseSerializer` as `PrimaryKeyRelatedField(many=True, queryset=...)`.
   - Added user-friendly validation error messages:
     - `does_not_exist`: `"Please select valid academic classes (one or more chosen classes do not exist)."`
     - `incorrect_type`: `"Classes must be a list of valid class IDs."`
   - Added unit test in `apps/adminpanel/tests.py`: `test_course_creation_with_uuid_classes_and_subjects` verifying 201 Created on valid UUID lists and 400 Bad Request on invalid UUIDs.
2. **Frontend Admin Courses (`frontend/app/admin/(panel)/courses/page.tsx`)**:
   - Updated `CourseItem` interface: `classes?: string[]`, `subjects?: string[]`.
   - Updated `OptionItem` interface: `id: string`, `academic_class_id?: string`.
   - Updated `formData` state: `classes: string[]`, `subjects: string[]`.
   - Eliminated all `Number(c.id)` conversions in `openCreateModal`, `openEditModal`, and payload preparation.
   - Refactored subject pruning and class-chip selector to compare UUID strings directly.
   - Added user-friendly DRF field error mappings to display clear inline messages under fields instead of raw DRF error payloads.
3. **Comprehensive Admin Panel UUID Audit & Alignment**:
   - **`AcademicPicker.tsx`**: Updated `id: string`, `academic_class_id?: string`, `classId?: string`, `subjectId?: string`. Removed `Number()` casts from `handleClassChange`, `handleSubjectChange`, and `handleChapterChange`.
   - **`CoursePicker.tsx`**: Updated `classes?: string[]`, `subjects?: string[]`.
   - **`course-content/page.tsx`**: Updated `ContentItem.subject` and `chapter` to `string | null`, aligned `AcademicPicker` props.
   - **`exams/page.tsx`**: Updated `AcademicClassItem.id`, `SubjectItem.id`, `SubjectItem.academic_class`, `selectedClassId`, and `fetchSubjects(classId: string | number)`.
   - **`materials/page.tsx`**: Removed `Number()` cast from `subject` payload.
   - **`modules/page.tsx`**: Aligned `SubjectOption`, `CategoryOption`, `ClassOption`, and `ChapterItem` IDs to `string`. Fixed lens mode matching (`course.subjects.includes(sub.id)`).
   - **`schedule/page.tsx`**: Removed `Number()` cast from `subject` payload.
   - **`questions/types.ts` & `QuestionFormModal.tsx`**: Aligned `subjectId` and tree selection to `string`.
4. **Verification**:
   - Full backend test suite: 70/70 tests passed.
   - Frontend Next.js production build: 61/61 pages compiled cleanly with 0 type errors or lint failures.

---

## Phase 1 — Step 1.7: Student-Side Experience, Modules & Notes, Test Series, and Navigation

### Summary of Major Deliverables
1. **Modules & Notes Hub (`/study` & `/study/view/[itemId]`)**:
   - Built student-facing course modules and study notes page (`frontend/app/study/page.tsx`) with dynamic section tabs (`ALL`, `MODULES`, `PRACTICE`, `SHORT_NOTES`, `TEST_SERIES`, `ADVANCED_TEST_SERIES`).
   - Grouping by chapter, group label, and year with item search filter.
   - Lock states with unlock release countdowns (`releases_at` and `solution_release_at`) and free preview badges.
   - Built secure document viewer page (`frontend/app/study/view/[itemId]/page.tsx`) wrapping `<SecureDocumentViewer />` with solution toggle and page watermarking.
   - Action modals for video streaming (HLS/YouTube) and deep links to exams and quizzes.

2. **Test Series Experience & Access Gating (`/exams`)**:
   - Added tab switcher between "All Examinations" and "Test Series" on `/exams`.
   - Test Series tab:
     - Unlocked series expand to display full test cards with server-computed card states (`Start`, `Resume`, `View Result`, `Starts in`, `Expired`).
     - Locked series render pricing information, test count badges, and a "Buy Add-on" button integrated with Razorpay checkout (`processRazorpayPayment()`).
   - Backend `TestSeriesListView` (`apps/tests/views.py`):
     - Gated tests list for non-enrolled/non-entitled students returning `is_locked: True` and `tests: []` (preventing zero test metadata leakage).
     - Entitled students receive full test details and attempt status.

3. **Course-Aware Academics & Navigation Sync**:
   - Updated `/learn` and `/practice` to fetch subjects scoped to the active course (`/academics/subjects/?course=${activeCourse.id}`).
   - Grouped subjects by academic class with unambiguous labels (`"Physics · Class 11"`, `"Physics · Class 12"`).
   - Removed deprecated global class filters from learn and practice flows.
   - Added `Modules & Notes` (Study, `Layers` icon) to the student sidebar, mobile bottom navigation bar (`isMoreRoute`), and more-sheet modal.

4. **Course Content Security & Prefetching (`apps/coursecontent`)**:
   - Added `ContentItemStudentSerializer` with syllabus context (`section_type`, `chapter_id`, `chapter_name`, `subject_id`, `subject_name`, `academic_class_name`).
   - Gated draft course sections, unpublished content items, and future scheduled releases.
   - Integrated `resolve_pdf_key()` with asset fallback resolution.
   - Optimized `StudentCourseContentView` with prefetching to eliminate N+1 queries.

5. **Automated Verification**:
   - Added `StudentSidePagesAndSecurityTests` in `backend/apps/coursecontent/tests.py` covering course access gating, draft isolation, lock reasons, and secure viewer access.
   - All 95 backend tests passed in 45.1s.
   - Next.js production build compiled 61/61 static/dynamic pages with 0 errors.

---

## Phase 1 — Step 1.6: Question Bank Redesign with Syllabus Tree and Type Tabs

### Summary of Major Deliverables
1. **Backend Validation & Bound Fields (`apps/adminpanel/serializers.py`)**:
   - Added `numerical_lower_bound` and `numerical_upper_bound` to `AdminQuestionSerializer`.
   - Strict type-specific answer validation:
     - `SINGLE`: exactly 1 option must be marked correct.
     - `MULTIPLE`: at least 1 option must be marked correct.
     - `NUMERICAL`: `numerical_answer` required; validated `lower_bound <= upper_bound` when provided.
   - Validated that `subject` matches `chapter.subject` to maintain syllabus integrity.

2. **Hierarchical Tree & Aggregated Counts Endpoints (`apps/adminpanel/views.py`)**:
   - Implemented `GET /api/admin-panel/questions/counts/`: returns `{total, by_type: {SINGLE, MULTIPLE, NUMERICAL}, by_difficulty: {EASY, MEDIUM, HARD}, pyq}` using SQL conditional aggregation scoped to syllabus filters.
   - Implemented `GET /api/admin-panel/questions/tree/`: builds the complete Exam → AcademicClass → Subject → Chapter tree with question counts per node.
   - Added unified filtering logic (`apply_filters`) for `question_type`, `difficulty`, `exam`, `class`, `subject`, `chapter`, `pyq`, and search query `q`.

3. **Modular Frontend Question Bank Architecture (`frontend/components/admin/questions/`)**:
   - Deconstructed monolithic 1,121-line page into clean, reusable modular components:
     - `QuestionTree.tsx`: Left collapsible syllabus explorer with question count badges and inline `+ Add` shortcuts at every tier.
     - `QuestionTypeTabs.tsx`: Top sticky tab bar (`ALL`, `SINGLE`, `MULTIPLE`, `NUMERICAL`, `PYQ`) with live count badges.
     - `QuestionFormModal.tsx`: Modal form with type-specific answer inputs (single radio, multiple checkboxes, numerical answers with precision tolerance bounds), integrated `<AcademicPicker />`, and PYQ tags.
     - `QuestionList.tsx`: Question cards with bulk selection, export (JSON/CSV), expandable solutions, and pagination.
   - Refactored `frontend/app/admin/(panel)/questions/page.tsx` down to 450 lines utilizing the modular component suite.

4. **Automated Verification**:
   - Added `backend/apps/questions/tests/test_question_bank_redesign.py` with 11 test cases covering RBAC, type validation, bound validation, syllabus tree generation, counts aggregation, and multi-tier filtering.
   - All 86 backend tests in test suite passed in 41.5s.
   - Next.js production build compiled 60/60 static pages with 0 errors.

---

## Phase 1 — Step 1.5: Schedule, Live Classes, Recordings, and Student Timetable

### Summary of Major Deliverables
1. **ScheduleEvent Model & Migrations (`apps/content`)**:
   - Extended `ScheduleEvent.EventType` with `LIVE_CLASS` ("Live Class").
   - Added `live_platform` choices (`YOUTUBE_LIVE`, `ZOOM`, `MEET`, `OTHER`) defaulting to `OTHER`.
   - Added `recording_video` foreign key to `content.Video` (`on_delete=SET_NULL`, nullable).
   - Added model validation in `clean()`:
     - `LIVE_CLASS` requires `start_time`.
     - `end_time` defaults to `start_time + 60 min` if omitted; rejects `end_time <= start_time`.
     - Requires valid `https://` link; strictly rejects `http://`, `javascript:`, and `data:` schemes.
   - Generated and applied migration `0010_scheduleevent_live_platform_and_more.py`.

2. **Backend Serializers & Student Access Controls (`apps/content` & `apps/adminpanel`)**:
   - `AdminScheduleEventSerializer`: added `live_platform`, `recording_video`, `recording_video_title`, and `recording_video_details`. Enforces full validation on `LIVE_CLASS` items.
   - `ScheduleEventViewSet`: added `attach_recording` action (`POST /api/admin-panel/schedule/{id}/attach-recording/`) supporting attaching or detaching lecture recordings.
   - Student `ScheduleEventSerializer`:
     - Added `is_live_now` flag indicating active session in real-time.
     - Secured `join_url`: visible ONLY to students actively enrolled in the course, and strictly within the time window (from 15 minutes before `start_time` until `end_time`).
     - Overrode `link` representation for `LIVE_CLASS` so meeting credentials never leak to unenrolled users or outside the allowed window.
     - Added `recording` payload (`{video_id, title}`) displayed only after the live session concludes.
   - `ScheduleTodayView`: computes `live_now` active session for the enrolled student.

3. **Chatbot Prompt Normalization (`apps/content/chatbot_service.py`)**:
   - Removed hardcoded timetable timings ("Monday through Saturday, 6:30 PM to 8:30 PM", etc.).
   - Updated Swecha assistant instructions to direct students to check their personalized Schedule dashboard (`/schedule`) for batch-specific lecture timings and meet links.

4. **Admin UI Timetable Console (`frontend/app/admin/(panel)/schedule/page.tsx`)**:
   - Integrated `LIVE_CLASS` event type with live pulse badge and platform selector (`Zoom`, `YouTube Live`, `Google Meet`, `Other`).
   - Secure meeting link validation (`https://` required).
   - Direct "Attach Recording" modal: search and choose from Video library, enter YouTube URL/ID to auto-create and link, or detach recordings.
   - Course-scoped lens and course picker integration preserved.

5. **Student Schedule & Today Widget (`frontend/app/schedule/page.tsx` & `frontend/components/home/today-schedule-widget.tsx`)**:
   - Added `LIVE_CLASS` support with pulsing "Live Now" badges and countdown timers ("Starts in ...").
   - Added "Join Live" button opening `join_url` securely in a new tab (`target="_blank" rel="noopener noreferrer"`).
   - Added "Watch Recording" button linking to `/learn?video={id}` once recording is attached.
   - `TodayScheduleWidget`: displays a prominent `🔴 LIVE CLASS IN PROGRESS` card when a class is currently active.

6. **Automated Verification**:
   - Added test suite `backend/apps/content/tests/test_live_classes.py` verifying model validation, serializer validation, join URL security and window timing, post-class recording retrieval, and cross-course isolation.
   - All 100 backend tests across all apps passed in 51.95s.
   - Next.js production build compiled 60/60 static pages with 0 errors.

---

## Phase 1 — Step 1.4: Assets, Presigned Deduplicated Uploads, Conflict Safeguards, and Cross-Course Sharing

### Summary of Major Deliverables
1. **Asset Model & Deduplication (`coursecontent.Asset`)**:
   - Added `Asset` model with UUID primary key, `kind` (`PDF` | `IMAGE`), `r2_key`, `original_filename`, `size_bytes`, `content_type`, indexed `sha256`, and `uploaded_by`.
   - Unique index on `['kind', 'sha256']`.
   - Updated `ContentItem`: added `pdf_asset` (FK to `Asset`, `on_delete=SET_NULL`), `solution_pdf_asset` (FK to `Asset`, `on_delete=SET_NULL`), and `source_item` (self-referential FK for provenance tracking and sharing idempotency). Preserved legacy `pdf` and `solution_pdf` string keys.
   - Added helper `resolve_pdf_key(item, solution=False) -> str` resolving from `Asset` FK first, falling back to legacy string keys.
   - Updated `SecureItemPagesMetaView` and `SecurePageImageView` to call `resolve_pdf_key()` without modifying any watermark or cryptographic rendering logic.
   - Updated `StudyMaterial`: added `asset` (FK to `Asset`, `on_delete=SET_NULL`), relaxed `r2_object_key` to optional, and added property `effective_r2_key`.
   - Generated and verified database migrations:
     - `coursecontent/0003_contentitem_source_item_asset_contentitem_pdf_asset_and_more.py`
     - `materials/0003_studymaterial_asset_and_more.py`
   - Created idempotent management command `backfill_assets` supporting `--dry-run` to populate initial `Asset` records from existing legacy keys.

2. **Asset Upload Endpoints & Safeguards (`apps/adminpanel`)**:
   - `POST /api/admin-panel/assets/init/`: Validates file size (PDF <= 100 MB, Image <= 10 MB) and MIME types. Checks SHA-256 for instant deduplication: if identical asset exists, returns `reused: true` with existing `Asset` data. Otherwise, generates a presigned PUT URL directly to Cloudflare R2 (`assets/{kind.lower()}/{uuid}_{slug}.{ext}`).
   - `POST /api/admin-panel/assets/complete/`: Registers the completed asset record in the database.
   - `POST /api/admin-panel/assets/abort/`: Purges uncommitted R2 objects if the client aborts upload.
   - `AssetViewSet` with conflict safeguard on deletion: checks `used_in` references in `ContentItem` and `StudyMaterial`. Returns `409 Conflict` if the asset is in use. Only purges the underlying R2 object if no other asset or item references it.
   - Updated `VideoViewSet.destroy()` & `TestViewSet.destroy()`: checks `used_in` references in `ContentItem` and `TestSeries`. Returns `409 Conflict` with the list of referencing courses when deletion is attempted on active content.

3. **Cross-Course Sharing Engine (`apps/coursecontent`)**:
   - `GET /api/course-content/admin/share-preview/?course=<id>`: Returns curriculum tree (sections -> items, test series -> tests) for source course.
   - `POST /api/course-content/admin/share/`:
     - Multi-course targeting (excludes source).
     - Atomic per target course.
     - Mode `link`: reuses exact same `Video`, `Asset`, and `Test` references in the target course's content items.
     - Mode `copy`: creates new `Asset` records referencing the same R2 key (without re-uploading) and deep-clones `Test` (along with sections and questions, without copying student attempts).
     - Idempotency: checks if an item was already shared from the same `source_item` and skips duplicates cleanly.

4. **Frontend `<FileUploader />` & `<ShareModal />` Components**:
   - Built `<FileUploader />`: Computes client-side SHA-256 using Web Crypto API. Direct presigned PUT upload to Cloudflare R2 with live progress bar and cancel support. Displays deduplication badge and legacy key support.
   - Built `<ShareModal />`: Multi-course checklist, radio toggle between `link` and `copy` mode with clear explanations, hierarchical section/item selection tree with "Select All" support, and summary toasts.
   - Integrated into `/admin/course-content`: Content items form now uses `<FileUploader />` for PDF and Solution PDF, `<AcademicPicker />` for syllabus mapping, legacy key accordion, and "Share Content" button in header.
   - Integrated into `/admin/materials`: Study materials modal now uses `<AcademicPicker />` and `<FileUploader />`.
   - Updated `/admin/videos` & `/admin/tests`: Displays "Used in N courses" badge and handles `409 Conflict` gracefully with descriptive alerts naming the referencing courses.

---

## Phase 1 — Step 1.3: Course-First Admin Pages & Scoped Library Lens

### Summary of Major Deliverables
1. **Course Picker & State Synchronization (`useAdminCourse`)**:
   - Built reusable `useAdminCourse()` hook in `frontend/components/admin/CoursePicker.tsx` that manages active course selection across admin pages.
   - Preserves active selection in URL query parameter (`?course=<id>`) and remembers the last selected course in `localStorage` under key `admin:lastCourse`.
   - Built `<CoursePicker />`: Responsive grid of course cards with live search (filtering by title, exam, classes, or status), cover thumbnail, exam badges, class chips, student count, and draft/published indicators.
   - Built `<CourseHeader />`: Unified persistent header across all course-scoped workspaces showing active course name, exam badge, status badge, class list, student enrollment count, and an "All courses" back button.

2. **Course Content Workspace (`/admin/course-content`)**:
   - Integrated `useAdminCourse()`. When no course is selected, renders `<CoursePicker />`.
   - When a course is selected, loads the workspace exclusively for that course, keeping `?course=` in the URL.
   - Section-type tabs with live counts: `ALL`, `MODULES`, `PRACTICE`, `SHORT_NOTES`, `TEST_SERIES`, `ADVANCED_TEST_SERIES`.
   - Section CRUD and Item CRUD automatically associate newly created sections and content items with the selected course.

3. **Curriculum Modules Library Lens (`/admin/modules`)**:
   - Integrated `useAdminCourse()`. When a course is active, renders `<CourseHeader />` with a persistent lens toggle: `"This course only / Whole library"` (defaults to "This course only").
   - Course Lens Mode (`COURSE`):
     - Scopes chapter, lecture, and DPP requests via `?course=<id>`.
     - Dynamically restricts available subjects in the chapter creation modal to subjects belonging to the course's classes and subjects.
     - Enforces backend validation preventing chapter creation under an out-of-scope subject.
   - Whole Library Mode (`ALL`):
     - Displays full shared catalog across all exams, classes, and subjects.

4. **Schedule Timetable Management (`/admin/schedule`)**:
   - Added horizontal course filter chips with an "All courses" chip and pills for each course.
   - Integrated `useAdminCourse()` and deep-linking with `?course=<id>`.
   - Automatically pre-fills selected course in the Create Event modal.
   - Required course selection validation preventing orphan schedule events without a course.

5. **Courses Management Deep-Links (`/admin/courses`)**:
   - Added quick links on each course card deep-linking directly with `?course=<id>`:
     - `Content` &rarr; `/admin/course-content?course=${course.id}`
     - `Schedule` &rarr; `/admin/schedule?course=${course.id}`
     - `Test series` &rarr; `/admin/course-content?course=${course.id}&tab=TEST_SERIES`
     - `Students` &rarr; opens enrolled students modal for the course

6. **Backend Course Filtering & Safeguards**:
   - `ChapterViewSet.get_queryset()`: accepts `?course=<id>` and filters by course classes and subjects.
   - `ChapterViewSet.perform_create()` and `perform_update()`: validates that inside course lens, chapter's subject belongs to the course.
   - `LectureViewSet.get_queryset()`: accepts `?course=<id>` and filters by course chapters.
   - `DPPViewSet.get_queryset()`: accepts `?course=<id>` and filters by course chapters.
   - `ScheduleEventViewSet.get_queryset()`: accepts `?course=<id>` and filters by course.
   - `AdminScheduleEventSerializer.validate()`: enforces that `course` is strictly required.
   - Added automated tests in `backend/apps/adminpanel/tests.py` verifying course scoping and validation.

---

## Phase 1 — Step 1.2: Exam > Class > Subject Hierarchy Refinements & Course Feature/Addon Differential Sync

### Summary of Major Deliverables
1. **Model & Question Association Safeguards**:
   - `Question.clean()` & `Question.save()`: Model-level enforcement ensuring `subject = chapter.subject` when chapter is set. Serializer validation rejects any mismatch between a question's subject and its chapter's subject.
   - Preserved `topics` JSONField for legacy support while strictly binding subjects to their parent `academic_class`.

2. **Course Differential Addon & Feature Updates**:
   - Refactored `CourseViewSet.sync_features`: Identifies existing rows by ID and performs in-place differential updates (`feat.text`, `feat.order`) rather than destructive `delete()`-and-recreate cycles. Creates new records and prunes only omitted IDs.
   - Refactored `CourseViewSet.sync_addons`: Updates existing addon records in place by ID, creates newly added addons, and deletes only omitted records.
   - Replaced enrollment deletion in `CourseViewSet.unenroll_student` and `StudentViewSet.unenroll_course` with non-destructive status updates (`status='INACTIVE'`).

3. **Complete Contextual Scoping on Admin & Student Serializers**:
   - Added complete hierarchical metadata across `AdminSubjectSerializer`, `AdminChapterSerializer`, `AdminLectureSerializer`, `AdminDPPSerializer`, `AdminQuestionSerializer`, and `AdminStudyMaterialSerializer`: `exam_id`, `exam_name`, `class_id`, `class_name`, `subject_id`, `subject_name`, and formatted `subject_label` (`"Class 11 · Physics"`).
   - Added `academic_class_id`, `academic_class_name`, `class_id`, `class_name`, `exam_id`, `exam_name`, and `subject_label` to public `SubjectSerializer`.

4. **Student Subject Listing Scoped to Active Course Enrollment**:
   - `SubjectListView`: Supports `?course=<id>`. Requires active enrollment (`Enrollment.status == 'ACTIVE'`) for students (returning 403 Forbidden for non-enrolled students and 401 Unauthorized for unauthenticated visitors) while permitting staff/admins. Returns only the subjects associated with the course.

5. **Chatbot Service & Demo Data Refinements**:
   - Made live class schedule copy in `apps.content.chatbot_service` generic, directing students to their dynamic student Schedule dashboard.
   - Maintained `seed_course_data.py` and `seed_pricing.py` as optional, non-automatic DEMO seeds properly adhering to `Exam -> AcademicClass -> Subject`.

---

## Phase 1 — Step 1.1: Quick Fixes (Test Types, Books Cover/PDF Independence & Draft Gating)

### Summary of Major Deliverables
1. **Test Type Normalization & Mapping**:
   - Resolved mismatch where frontend passed legacy `FULL` or `SUBJECT` while backend enum required `MOCK`, `PYQ`, `CHAPTER`, `SECTIONAL`.
   - Updated `AdminTestSerializer` with `to_internal_value()` mapping `FULL` -> `MOCK` and `SUBJECT` -> `SECTIONAL` case-insensitively, and custom `validate_test_type()` returning descriptive allowed choices.
   - Updated frontend TypeScript interface (`Test.test_type: 'MOCK' | 'PYQ' | 'CHAPTER' | 'SECTIONAL'`) and admin test modal dropdown with human-friendly labels.
   - Enhanced `handleSaveTest` in admin tests console to catch and render structured DRF validation error payloads.
   - Renamed admin navigation item from `"Add Exam"` to `"Add Test"` with hint `"Create a timed test"`.

2. **Books Cover & PDF Independence**:
   - Decoupled cover image and PDF document uploads so either can exist or be updated without the other.
   - Updated `BookProductAdminSerializer` and `BookProductPublicSerializer` with computed boolean indicators `has_cover` and `has_pdf`. Kept `pdf_key` strictly admin-only.
   - Enforced validation rule in `BookProductAdminSerializer` disallowing publishing of books with `digital_price > 0` unless a valid PDF document is attached.
   - Guarded digital guest checkout (`BookOrderCreateView`): returns 400 Bad Request if digital copy is purchased for a book without an attached PDF.
   - Updated `upload_pdf` in `books/views.py`: default behavior preserves existing cover images; page-1 cover extraction is only performed when explicitly requested via `auto_cover=True` (and no cover is set) or `replace_cover=True`.
   - Added dedicated admin endpoints `@action(detail=True, methods=['delete'])` for `/remove-cover/` and `/remove-pdf/`.
   - Admin Books UI updated with:
     - Clear status chips in catalog table: `Cover set` / `No cover`, `PDF attached` / `No PDF` / `PDF not needed`.
     - Labelled action buttons for `Cover` and `PDF`.
     - Independent Cover Image (preview, upload, remove) and Book PDF (status, upload, remove, optional page-1 cover checkbox) sections in Create/Edit modal.
     - Student storefront guards: digital purchase disabled with clear badges if digital edition lacks an attached PDF.

3. **Draft Course Gating**:
   - `CourseDetailView.get_queryset()`: returns unpublished courses strictly for staff/admins; returns 404 for non-admin students and unauthenticated visitors.
   - `CourseClassesView.get()`: non-admins receive 404 for draft courses.
   - `EnrollView.post()`: rejects student self-enrollment into unpublished courses with 404.

---

## Admin-Driven Academic Hierarchy (Phase 1 - Phase 5)

### Summary of Major Deliverables
1. **Dynamic Academic Hierarchy Architecture**:
   - Replaced fixed, global academic structures with an admin-driven tree:
     `Exam -> AcademicClass -> Subject -> Chapter -> (Topic, Lecture->Video, DPP, Question)`
   - Decoupled all components from hardcoded "Class 11", "Class 12", "JEE Main", or "JEE Advanced" assumptions.
   - Enforced strict scoped ownership:
     - `Exam`: unique `(name, slug)` globally.
     - `AcademicClass`: scoped uniquely to `(exam, slug)`, `(exam, code)`, `(exam, Lower('name'))`.
     - `Subject`: belongs to exactly one `AcademicClass`. Scoped uniquely to `(academic_class, slug)` and `(academic_class, Lower('name'))`. Subjects across classes (e.g. "Physics" in Class 11 and "Physics" in Class 12) are completely isolated database rows with no cross-talk.
     - `Category`: optional grouping scoped to `(subject, slug)`.
     - `Chapter`: scoped uniquely to `(subject, slug)` and `(subject, name)`.
     - `DPP`: scoped uniquely to `(chapter, dpp_number)`.
   - Data-preserving migrations (`academics/0010`, `0011`, `0012`, `questions/0004`) and idempotent backfill management command (`migrate_academic_hierarchy.py`).

2. **Admin Panel Management API & Cascade Safeguards (Phase 2)**:
   - Full CRUD endpoints for `Exam`, `AcademicClass`, `Subject`, `Category`, `Topic`, `Chapter`.
   - Built downstream cascade analysis endpoint (`GET /api/admin-panel/<model>/<id>/cascade_info/`).
   - Guarded destructive deletions: requires `?confirm=true` if downstream entities (classes, subjects, chapters, questions, DPPs) exist.
   - Cascading options tree in `OptionsView` (`GET /api/admin-panel/options/`).

3. **Admin Frontend Hierarchy Tools (Phase 3)**:
   - Dedicated 3-column management console at `/admin/exams` for managing Exams, Classes, and Subjects.
   - Reusable `<AcademicPicker />` component with cascading dropdowns (`Exam -> Class -> Subject -> Chapter`).
   - Integrated cascading scope filter bar in `/admin/modules`.
   - Dynamic exam/class/subject chip multi-selectors in `/admin/courses`.
   - Clear contextual labels (`"Class 11 · Physics"`) in Questions, Materials, Videos, and Schedule.

4. **Student Experience Decoupling (Phase 4)**:
   - Dynamic class and subject discovery in `/learn` and `/practice` scoped to the student's enrolled course.
   - Test results (`/tests/[id]/result`) and student analytics keyed and filtered by Subject ID instead of global string names.

5. **Verification & Testing (Phase 5)**:
   - Full test suite: 42 backend test cases across `academics` and `adminpanel` passing cleanly in 21s.
   - Integration test suite (`AcademicHierarchyIntegrationTestCase`) covering cross-parent composite uniqueness, data isolation, student endpoints, and cascade deletion guards.
   - Zero-error Next.js production build (`60/60 static pages generated`).


## Step 1.0: Course Creation UUID Fix, Direct Device Image Upload & Class/Subject Selectors

### Summary of Changes:
1. **Course Creation "Invalid pk None" Bug Fix**:
   - Fixed Course creation in Admin > Courses (`frontend/app/admin/(panel)/courses/page.tsx`).
   - Replaced incorrect `classes: classesList.map(c => Number(c.id))` and `subjects: subjectsList.map(s => Number(s.id))` with UUID strings.
   - Updated TypeScript interfaces (`CourseItem`, `formData`, `OptionItem`, and API payload) to strictly type UUID primary keys as `string[]`.
   - Audited all admin pages for `Number(id)` / `parseInt(id)` on UUID models and fixed them:
     - `frontend/app/admin/(panel)/schedule/page.tsx`: Fixed `Number(eventFormData.subject)` to `eventFormData.subject || null`.
     - `frontend/app/admin/(panel)/materials/page.tsx`: Fixed `Number(formData.subject)` to `formData.subject`.
     - `frontend/app/admin/(panel)/modules/page.tsx`: Fixed `Number(chapterCategory)` and `Number(chapterClass)` to string/null.
     - `frontend/app/admin/(panel)/questions/page.tsx`: Fixed `Number(formSubject)` to string.
   - Added user-friendly DRF field error mapping in `courses/page.tsx` displaying clean field-level error feedback.

2. **Real Class and Subject Selectors in Course Modal**:
   - Added multi-select chip groups for Classes and Subjects with "Select All" and "Clear" controls, item badges, and selected counters.
   - Displays subject names and their associated class labels where available.
   - Defaults to all classes and subjects selected on new course creation, while allowing admins to deselect or clear.
   - Added empty-state messages with direct navigation links to `/admin/modules` when no classes or subjects exist.

3. **Course Image Upload from Device (New and Existing Courses)**:
   - **Backend**:
     - Added standalone list-level action `POST /api/admin-panel/courses/upload-image/` (`detail=False`, `MultiPartParser`, `FormParser`, admin-only, throttled via `AdminUploadThrottle` 30/min).
     - Processes files via `process_and_upload_course_image(uploaded_file)`: validates JPG/PNG/WebP, enforces <= 5 MB, strips EXIF, converts to WebP, resizes to max 1200px width, and uploads to Cloudflare R2 public bucket.
     - Handles errors cleanly without 500s: `DjangoValidationError` & `DRFValidationError` -> 400; `R2StorageNotConfiguredError` -> 503; missing file -> 400.
     - Enhanced `AdminCourseSerializer`: validates `thumbnail_url` against safe schemes (`/images/`, `https://`, or `settings.R2_PUBLIC_URL`), rejecting `javascript:`, `data:`, `http://`, or strings > 500 characters. Automatically synchronizes `image` with `thumbnail_url`.
     - Maintained existing detail route `POST /api/admin-panel/courses/<pk>/upload-image/` without breaking changes.
   - **Frontend**:
     - Created reusable component `frontend/components/admin/CourseImageUploader.tsx` with drag-and-drop zone, local instant preview, client-side type/size (<= 5 MB) checks, upload spinner, cancel/retry, replace/remove buttons, 16:9 aspect ratio preview, and collapsible manual URL entry.
     - Integrated `CourseImageUploader` into `courses/page.tsx` for both creation and editing flows.
     - Disables save/submit buttons while image upload is actively in progress.
     - Added course thumbnail display on course cards in the admin courses list.

4. **Price Input Polish**:
   - Refactored Offer Price and Original Price inputs to store raw string representations while typing, preventing "01" leading zero bugs and permitting field clearance.
   - Added validation alert when Offer Price exceeds Original Price.

---

## Phase 1 & Phase 2: Course Architecture, Test Series Bundles, Exams Section, Gated Rank Board & Multi-Course Scoping (Feature Release)

### Summary of Major Deliverables
1. **Course Slug Generation & Validation (Phase 1)**:
   - Added automatic unique slug generation on `AdminCourseSerializer` using `slugify(title)` with collision suffix resolution (`-2`, `-3`, etc.).
   - Implemented `validate_title`: trimmed whitespace and case-insensitive uniqueness check (`Course.objects.filter(title__iexact=trimmed)`), excluding `self` on updates.
   - Updated frontend admin course save handler to extract and format real DRF field validation errors (e.g., `Title: A course with this title already exists.`) directly into user feedback banners.
   - Ensured atomic course deletion in `CourseViewSet.destroy()` with actionable error handling for related objects and constraint violations.

2. **Test Series in Courses & Addon Linkage (Phase 2A)**:
   - Created `TestSeries` model (`backend/apps/tests/models.py`) with fields `title`, `description`, `course`, `order`, `is_published`, `price`, and `course_addon` linkage.
   - Linked `Test` to `TestSeries` via `test_series` ForeignKey, and added `priority`, `rank_board_enabled`, and `rank_publish_time`.
   - Created admin `TestSeriesAdminViewSet` (`/api/admin-panel/test-series/`) and added an interactive "Test Series" tab to the Course modal in the admin panel.
   - Built student access gating in `TestSeriesListView` (`GET /api/tests/series/?course=<id>`): students can view a series only if they hold an active course enrollment or an active `Entitlement` for the linked `CourseAddon`.
   - Added reversible, data-safe migration `backend/apps/academics/migrations/0009_check_duplicate_course_titles.py` that verifies and reports any duplicate course titles without failing migrations or destroying data.

3. **Exams Section (`/exams`) & Navigation (Phase 2B)**:
   - Added "Exams" to desktop sidebar navigation (`frontend/components/layout/sidebar.tsx`) and mobile bottom navigation (`frontend/components/layout/bottom-nav.tsx`).
   - Built `/exams` page (`frontend/app/exams/page.tsx`) with two-column responsive layout (desktop: 2 columns, mobile: 2 stacked rows).
   - Implemented server-side classification in `ExamsListView` (`GET /api/tests/exams/?course=<id>`) sorting by newest start time, priority, and creation time with zero N+1 queries.
   - Implemented rectangular exam cards displaying title, test type, duration, marks, IST start/end dates, and state buttons (`Start`, `Resume`, `View Result`, `Starts in`, `Expired`).
   - Added collapsed "Completed & Past Exams" section displaying historical submissions and scores.

4. **Student Analytics & Gated Rank Board (Phase 2C)**:
   - Added backend gating in `TestRankBoardView` (`GET /api/tests/<pk>/rank-board/`): returns 403 Forbidden with clear reason codes if the student has not submitted, if `rank_board_enabled=False`, or if `rank_publish_time` has not elapsed.
   - Built Rank Board & Leaderboard modal in `frontend/app/tests/[id]/result/page.tsx` displaying own rank (`#X of Y`), percentile, topper score, batch average, and privacy-masked standings table.
   - Built `StudentAnalyticsView` (`GET /api/tests/student-analytics/?course=<id>`) exposing student-only DPP accuracy, score trends, and subject strength without exposing cohort-wide administrative analytics.

5. **Multi-Course Enrollment & Course Switcher (Phase 2D)**:
   - Validated backend course selection in `SelectCourseView` (`POST /api/auth/select-course/`): validates active enrollment and automatically falls back to the student's first active enrolled course if the requested course was revoked.
   - Integrated `useActiveCourse` and `CourseSwitcher` across `/learn`, `/practice`, `/exams`, `/schedule`, and `/analysis`.
   - Handled 0 courses (displays informational enrollment prompt banner) and 1 course (hides course switcher).

---

## 1. Overview
This update completes end-to-end security hardening, role-based backend authorization, dual-portal authentication, idempotent user seeding, Next.js Edge route protection, full Admin Panel CMS control over all platform content, and complete elimination of mock/demo data in favor of live Django REST Framework database APIs.

---

## 2. Completed Milestones

### PART 1: LOGIN REQUIRED EVERYWHERE & RBAC
- **Next.js Edge Middleware (`frontend/middleware.ts`)**:
  - Automatically redirects all unauthenticated requests to `/login`.
  - Whitelists only public authentication pages (`/login`, `/register`, `/forgot-password`, `/reset-password`, `/admin/login`, `/admin/forgot-password`, `/admin/reset-password`) and static/`_next` bundles.
  - Automatically redirects `/admin/login` alias to `/login?role=admin`.
  - Enforces `ADMIN` role on `/admin/*`: Students attempting to access any `/admin/*` route are immediately redirected to `/`.
  - Authenticated users attempting to visit `/login` or `/register` are routed to their appropriate home page (`/admin` for Admins, `/` for Students).
- **Backend Permissions (`backend/config/settings/base.py`)**:
  - Configured `DEFAULT_PERMISSION_CLASSES` to `rest_framework.permissions.IsAuthenticated`.
  - Only `/api/auth/csrf/`, `/api/auth/login/`, `/api/auth/register/`, `/api/auth/logout/`, and `/api/health/` remain `AllowAny`.
  - `apps.adminpanel` endpoints are strictly guarded by `IsAdminRole` (`401` for anonymous, `403` for students).
- **Session Management & API Client (`frontend/lib/api-client.ts`)**:
  - Intercepts `401 Unauthorized`: clears session cookies and redirects client to `/login`.
  - Intercepts `403 Forbidden` on `/admin`: redirects students back to `/`.
  - Exposes dedicated `apiClient.logout()` which flushes the backend session and deletes client cookies (`auth_session`, `user_role`, `sessionid`).
- **User Seeding (`python manage.py seed_users`)**:
  - Idempotent Django management command reading credentials securely from `.env`:
    - **Student**: `SEED_STUDENT_EMAIL` / `SEED_STUDENT_PASSWORD` (`role=STUDENT`, `is_verified=True`, with attached `StudentProfile`).
    - **Admin**: `ADMIN_EMAIL` / `ADMIN_PASSWORD` (`role=ADMIN`, `is_staff=True`, `is_superuser=True`, `is_verified=True`).
  - Strict portal validation: Admin cannot sign in on Student tab (`"Use Admin login"`), and Student cannot sign in on Admin tab (`"Invalid credentials. Please check your username and password."`).

---

### PART 2: REMOVE ALL FAKE / DEMO DATA
- **Deleted `frontend/lib/demo-data.ts`** and all mock data objects (`DEMO_SUBJECTS`, `MAIN_COURSE`, sample video URLs).
- **Learn (`frontend/app/learn/page.tsx`)**:
  - Fetches real subjects from `/api/academics/subjects/`.
  - Fetches real chapters from `/api/academics/subjects/<id>/chapters/?class=<class>`.
  - Fetches real lectures from `/api/academics/chapters/<id>/lectures/`.
  - Streams real video URLs from `/api/content/lectures/<id>/video/`.
  - Displays authentic empty states (`"No lectures added yet"`, `"No chapters added yet"`) when tables are empty.
- **Practice (`frontend/app/practice/page.tsx`)**:
  - Fetches real DPP sets from `/api/questions/dpps/?chapter=<id>`.
  - Fetches interactive questions from `/api/questions/dpps/<id>/questions/`.
  - Submits student attempts to `/api/questions/dpps/<id>/submit/` and persists real `DPPAttempt` records.
- **Home Components**:
  - `HeroCarousel`: Fetches live slides from `/api/content/hero-slides/`; zero hardcoded slides.
  - `QuickAccess`: Fetches active portals from `/api/content/quick-access/`.
  - `JEESubjects`: Fetches real subjects from `/api/academics/subjects/`.
  - `ContinueLearning`: Fetches real activity from `/api/progress/recent/`.
  - `Header`: Displays real user name, role, target exam, and live announcements bell.

---

### PART 3: ADMIN CONTROLS EVERYTHING (`/api/admin-panel/`)
Full CRUD admin panel pages and DRF ViewSets controlling every piece of student-facing content:
1. **Home Hero Slides (`/admin/home`)**:
   - Manage title, highlight, subtitle, badge, features list, prices, discount badge, CTA text/href, image, order, and active toggle.
2. **Quick Access & Subjects (`/admin/home`)**:
   - Manage Quick Access cards (title, description, icon, URL, badge, order, visibility).
   - Manage Subjects (name, description, topics chips, order, visibility).
3. **Curriculum & Modules (`/admin/modules`)**:
   - Manage Chapters, Lectures, and DPPs with cascading validation.
4. **Question Bank (`/admin/questions`)**:
   - Manage Single Choice, Multiple Choice, and Numerical questions with options, positive/negative marks, and LaTeX solutions.
5. **Videos & Media (`/admin/videos`)**:
   - Attach YouTube video IDs or Cloud R2 keys to curriculum lectures.
6. **CBT Mock Tests (`/admin/tests`)**:
   - Create Full-Length, Chapter-wise, and Subject-wise CBT papers.
   - Interactive question picker, positive/negative marks configuration, duration, and publish toggle.
7. **Study Materials (`/admin/materials`)**:
   - Upload PDF lecture notes, formula sheets, and revision handouts to R2 with subject and chapter tagging.
8. **Doubt Solver Support Desk (`/admin/doubts`)**:
   - Filter Open vs. Resolved student doubts.
   - Detail modal with problem text, student identity, and attached screenshot.
   - Direct faculty reply form (`POST /api/admin-panel/doubts/<id>/reply/`) marking doubts as resolved.
9. **Broadcast Announcements (`/admin/announcements`)**:
   - Post info, important, and alert notices with action links visible on student notification bells.
10. **Students Directory (`/admin/students`)**:
    - Complete student table with real activity metrics (test attempts, DPP attempts, completed videos, overall accuracy).
    - Toggle account status (activate/disable).
    - Reset student password modal.
    - Course enrollment management (enroll and unenroll).
    - Student analytics modal showing all past mock test scores, DPP scores, and video watch history.
11. **Admin Overview (`/admin`)**:
    - Live database counters for Students, Chapters, Lectures, Videos, Questions, DPPs, Tests, Materials, Open Doubts, and Announcements.

---

### PART 4: REAL STUDENT DATA (SAVED PER STUDENT IN DB ONLY)
- **Header & Profile**:
  - Displays authenticated user's name, email, role, and target exam.
  - Interactive profile edit form in `frontend/app/profile/page.tsx` saving `first_name`, `last_name`, `phone_number`, `target_exam`, `target_year`, and `bio` via `PATCH /api/auth/me/`.
- **Course Enrollment**:
  - Pure database persistence via `/api/academics/enrollment/my-courses/` and `/api/academics/enrollment/enroll/`; `localStorage` fallback eliminated.
- **Learn Watch Progress**:
  - Automatically records video progress and lecture completion to the database via `POST /api/progress/video/`.
- **CBT Test Runner & Review (`frontend/app/tests/page.tsx`)**:
  - Full-screen CBT examination modal with live countdown timer and interactive question palette.
  - Submits answers to `/api/tests/<id>/submit/` and computes score, accuracy, rank, and total participants.
  - Interactive Answer Review modal loading `/api/tests/attempts/<id>/` showing question-by-question breakdown with faculty solutions.
- **Doubt Solver (`frontend/app/doubt-solver/page.tsx`)**:
  - Students submit questions with subject tags and image links via `POST /api/doubts/`.
  - Student views history of submitted queries and faculty solutions from `GET /api/doubts/my/`.
- **Progress & Analytics (`frontend/app/progress/page.tsx`)**:
  - Live calculation of daily streak, overall accuracy, syllabus covered, and subject-wise accuracy from database attempt tables.

---

### PART 5: COURSE DETAILS & ENROLLMENT ARCHITECTURE
- **Backend Models (`backend/apps/academics/models.py`)**:
  - Enhanced `Course` model with `thumbnail_url`, `exam_type` (`JEE_MAIN` | `JEE_ADVANCED` | `BOTH`), `features` (JSON list), `price`, `original_price`, `discount_badge`, `start_date`, `end_date`, `status` (`DRAFT` | `PUBLISHED`), `is_published`, and `allow_self_enrollment` (boolean).
  - Enforced `allow_self_enrollment` in `EnrollView`: If a course is restricted to admin-only enrollment, student self-enrollment attempts return `403 Forbidden` (`"Self-enrollment is not permitted for this course. Please contact administration."`).
- **Student Course Catalog (`frontend/app/courses/page.tsx`)**:
  - Displays published courses from `GET /api/courses/` with thumbnail, exam badges, feature checklist, live pricing, and dates.
  - One-click enrollment modal (`components/home/enrollment-modal.tsx`) with instant DB persistence and dynamic status badges (`"Enrolled ✓"`, `"Enroll in Course"`, `"Admin Only"`).
- **Admin Course & Batch Management (`frontend/app/admin/(panel)/courses/page.tsx`)**:
  - Full CRUD for courses with exam type, features list builder, prices, start/end dates, draft/published status toggle, and self-enrollment toggle.
  - Enrolled Students Modal: Lists enrolled students per course with direct Enroll Student and Unenroll Student actions (`/api/admin-panel/courses/<id>/enroll_student/`, `/unenroll_student/`).

---

### PART 6: SCHEDULE & TIMETABLE ARCHITECTURE
- **Backend Models (`backend/apps/content/models.py`)**:
  - `ScheduleEvent`: course, event_type (`EXAM` | `PRACTICE_DEADLINE` | `RECORDED_CLASS` | `OTHER`), title, description, subject, chapter, start_time, end_time, link, auto-linking to test/dpp/lecture, is_published.
  - `Notification`: user (null for broadcast), title, message, notification_type, link_url, is_read, created_at.
- **Strict Course-Enrolled Isolation**:
  - `GET /api/schedule/` automatically checks the student's active enrollments in the database.
  - Unenrolled students receive `enrolled_courses_count: 0` and empty schedule lists, rendering an authentic call-to-action to browse courses without mock data.
  - Enrolled students receive only events belonging to their enrolled courses grouped into Today, Upcoming (next 30 days), and Past sessions.
- **Student Schedule Page (`frontend/app/schedule/page.tsx`)**:
  - "Schedule" added to student left sidebar and mobile bottom navigation.
  - **Today Tab**: Real-time list of today's lectures, tests, and DPP submissions.
  - **Upcoming Tab**: Next 30 days grouped by date with a full Month Calendar view switcher.
  - **Past Tab**: Completed sessions with attendance/completion history (`Attended ✓` / `Completed` / `Finished`) and links to watch recordings or take tests.
- **Home Integration**:
  - `TodayScheduleWidget` (`frontend/components/home/today-schedule-widget.tsx`):
    - "Today's Schedule" section: Lists today's upcoming lectures and deadlines with direct navigation to test, DPP, or lecture portals.
- **Admin Schedule Management (`frontend/app/admin/(panel)/schedule/page.tsx`)**:
  - Timetable events management for course batches.
  - Schedule Event Creator: Auto-links exams to `/tests`, DPPs to `/practice`, and recorded lectures to `/learn`.

---

### PART 7: NOTIFICATIONS & HEADER BELL INTEGRATION
- **Backend Endpoints**:
  - `GET /api/notifications/`: Fetches student notifications and live unread counter.
  - `POST /api/notifications/mark-all-read/`: Marks all notifications as read in the database.
  - `POST /api/notifications/<id>/read/`: Marks an individual notification as read.
- **Frontend Header Bell (`frontend/components/layout/header.tsx`)**:
  - Dynamic unread count badge on the bell icon (`unread_count > 0`).
  - Dropdown tabs for "Notifications" and "Announcements / Notices".
  - One-click "Mark all read" action.
  - Clicking any notification marks it as read in the database and routes to the relevant session or announcement link.

---

## 3. API Endpoints Reference

| Method | Path | Permissions | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/csrf/` | `AllowAny` | Returns CSRF token |
| `POST` | `/api/auth/login/` | `AllowAny` (Throttled) | Dual-portal sign-in (`portal="student"` / `"admin"`) via email/phone |
| `POST` | `/api/auth/register/` | `AllowAny` (Throttled) | User sign-up enforcing 8+ char Django passwords |
| `POST` | `/api/auth/logout/` | `AllowAny` | Flushes session and clears auth cookies |
| `GET` / `PATCH` | `/api/auth/me/` | `IsAuthenticated` | Retrieve or update user profile and target exam |
| `GET` | `/api/courses/` | `IsAuthenticated` | List published courses with dynamic `is_enrolled` status |
| `GET` | `/api/courses/<id>/` | `IsAuthenticated` | Course detail view |
| `POST` | `/api/enrollment/enroll/` | `IsAuthenticated` | Enroll student (enforcing `allow_self_enrollment`) |
| `GET` | `/api/schedule/` | `IsAuthenticated` | Enrolled student schedule (Today, Upcoming, Past) |
| `GET` | `/api/schedule/today/` | `IsAuthenticated` | Today's schedule events |
| `GET` | `/api/notifications/` | `IsAuthenticated` | Student notifications with unread count |
| `POST` | `/api/notifications/mark-all-read/` | `IsAuthenticated` | Mark all student notifications as read |
| `POST` | `/api/notifications/<id>/read/` | `IsAuthenticated` | Mark single notification as read |
| `GET` | `/api/content/hero-slides/` | `IsAuthenticated` | Active homepage hero carousel slides |
| `GET` | `/api/content/quick-access/` | `IsAuthenticated` | Visible quick access cards |
| `GET` | `/api/announcements/` | `IsAuthenticated` | Live platform broadcast announcements |
| `GET` / `POST` | `/api/doubts/` | `IsAuthenticated` | List / Submit academic doubts |
| `GET` | `/api/doubts/my/` | `IsAuthenticated` | Current student's doubt queries and faculty replies |
| `GET` | `/api/academics/subjects/` | `IsAuthenticated` | List academic subjects |
| `GET` | `/api/academics/subjects/<id>/chapters/` | `IsAuthenticated` | Subject chapters, filterable by `?class=` |
| `GET` | `/api/academics/chapters/<id>/lectures/` | `IsAuthenticated` | Published video lectures |
| `GET` | `/api/content/lectures/<id>/video/` | `IsAuthenticated` | Resolves video playback stream |
| `POST` | `/api/progress/video/` | `IsAuthenticated` | Update video watch progress & lecture completion |
| `GET` | `/api/questions/dpps/` | `IsAuthenticated` | List practice DPP sets |
| `GET` | `/api/questions/dpps/<id>/questions/` | `IsAuthenticated` | Retrieve DPP questions |
| `POST` | `/api/questions/dpps/<id>/submit/` | `IsAuthenticated` | Submit DPP practice attempt |
| `GET` | `/api/tests/` | `IsAuthenticated` | List CBT mock tests (Upcoming, Available, Attempted) |
| `POST` | `/api/tests/<id>/start/` | `IsAuthenticated` | Start/Resume CBT exam runner (sanitized, zero answer leakage) |
| `POST` | `/api/tests/attempts/<id>/event/` | `IsAuthenticated` | Real-time question interaction logging (view, select, clear, mark) |
| `POST` | `/api/tests/attempts/<id>/submit/` | `IsAuthenticated` | Submit attempt, compute score, generate snapshot, recompute test ranks |
| `GET` | `/api/tests/attempts/<id>/result/` | `IsAuthenticated` | 9-Tab comprehensive analysis snapshot (results lock enforced if active window) |
| `GET` | `/api/tests/attempts/<id>/questions/` | `IsAuthenticated` | Post-exam question review with solutions & class statistics |
| `POST` | `/api/tests/attempts/<id>/tag-question/` | `IsAuthenticated` | Tag question error reason (`CONCEPT_GAP`, `SILLY`, etc.) & bookmark |
| `GET` | `/api/analytics/overview/` | `IsAuthenticated` | Platform-wide analytics summary & accuracy |
| `GET` | `/api/analytics/trends/` | `IsAuthenticated` | Longitudinal score & accuracy progression across tests |
| `GET` | `/api/analytics/chapters/` | `IsAuthenticated` | Chapter strength map (Strong, Average, Weak) across tests & DPPs |
| `GET` | `/api/analytics/notebook/` | `IsAuthenticated` | Wrong-Answer Notebook & bookmarks with filtering |
| `POST` | `/api/analytics/notebook/<id>/revise/` | `IsAuthenticated` | Toggle revision status (`is_revised`) for notebook questions |
| `GET` | `/api/analytics/rank-predictor/` | `IsAuthenticated` | Marks-to-rank/percentile forecast based on calibration table |
| `GET` | `/api/materials/` | `IsAuthenticated` | Study notes and formula PDFs |
| `GET` | `/api/progress/` | `IsAuthenticated` | Computed user analytics (streak, accuracy, syllabus) |
| `GET` | `/api/progress/recent/` | `IsAuthenticated` | Recent study activity for the user |
| **Admin Panel** | `/api/admin-panel/...` | `IsAdminRole` | Complete CRUD for courses, live classes, schedule, test analytics, rank predictor calibration, slides, quick access, subjects, classes, chapters, lectures, videos, questions, DPPs, tests, materials, announcements, doubts, and student directory |

---

### PART 5: COMPLETE TEST ANALYSIS ADD-ON (NTA CBT ENGINE + 9-TAB RESULT DASHBOARD + WRONG-ANSWER NOTEBOOK)

#### 1. Data Models & Analytics Engine
- **`TestSection`**: Real NTA section splitting (Physics, Chemistry, Mathematics) with instructions and subject ordering.
- **`TestQuestion`**: Per-question positive/negative marking scheme and section assignment.
- **`QuestionAttemptLog`**: One row per question per attempt capturing:
  - `status`: `CORRECT`, `WRONG`, `SKIPPED`, `NOT_VISITED`, `MARKED_REVIEW`, `ANSWERED_AND_MARKED`.
  - Timing metrics: `time_spent_seconds`, `first_answer_time`, `final_answer_time`, `visit_count`, `answer_change_count`.
  - Student error diagnostic tag: `CONCEPT_GAP`, `CALCULATION`, `SILLY`, `GUESS`, `TIME_PRESSURE`, `DIDNT_KNOW`.
  - State flags: `is_bookmarked`, `is_revised`.
- **`TestAttemptAnalysis`**: Pre-computed JSON snapshot generated upon submission for sub-second result rendering with 8 detailed dimensions.
- **`RankPredictor`**: Admin calibration table mapping marks ranges to predicted JEE Main ranks and percentiles.
- **Dynamic Rank & Percentile Engine**:
  - Rank: Strictly among students who submitted that test.
  - Percentile: `(strictly lower scores / total attempts) * 100`.
  - Displays `"Too few attempts yet"` if total participants $< 2$. Zero fake ranks or arbitrary assumptions.

#### 2. Student NTA CBT Examination Runner (`/tests/[id]/attempt`)
- Countdown timer synchronized with duration and auto-submits on timeout.
- 5-State question palette with standard NTA color legend:
  - Grey: Not Visited
  - Red: Not Answered
  - Green: Answered
  - Purple: Marked for Review
  - Purple with Green Dot: Answered & Marked for Review
- Section switching with separate question counters per subject.
- Real-time interaction event logging (`POST /api/tests/attempts/<id>/event/`) preserving question states across reloads.
- **Zero Answer Leakage**: `CBTQuestionOptionSerializer` strips `is_correct` and `solution_text` during active examination.

#### 3. 9-Tab Comprehensive Result Dashboard (`/tests/[id]/result`)
- **Overview**: Score card, Rank, Percentile, Accuracy, Correct/Wrong/Skipped counters, Negative marks lost, Time taken, Cutoff status, and Topper/Average comparison.
- **Sections**: Per-section breakdown (Physics, Chemistry, Math) with score, accuracy, attempt rate, and time spent.
- **Chapters & Topics**: Weakest-first chapter breakdown tagged `Weak`, `Average`, or `Strong`.
- **Questions**: Full post-exam answer review with correct keys, student choices, LaTeX solution explanations, class accuracy percentage, and interactive "Why I got it wrong" error-reason tag selector and bookmark button.
- **Time Management**: Total time spent vs duration, average time per question, time on correct/wrong/skipped, questions exceeding $2\times$ ideal time, and pacing assessment.
- **Attempt Strategy**: Guess count ($< 10$s answered), unattempted easy questions, questions marked for review, and total answer changes.
- **Marks Analysis**: Actual score vs potential score if no negatives and if easy questions were solved; test efficiency ratio.
- **Compare**: Side-by-side performance comparison against Batch Topper and Batch Average.
- **Recommendations**: Targeted study recommendations mapping weak chapters directly to platform lectures, DPPs, and revision materials.

#### 4. Platform Analytics (`/analysis`) & Wrong-Answer Notebook (`/analysis/notebook`)
- Overall platform analytics synthesizing tests and DPPs.
- Longitudinal score progression graph with test-by-test accuracy and percentile trends.
- Error cause breakdown donut chart visualizing root causes of lost marks.
- Chapter strength matrix sorted by weakness.
- Rank Predictor forecast based on student average score calibrated against admin percentiles.
- **Wrong-Answer Notebook**: Dedicated review workspace filtering unrevised mistakes, revised questions, and bookmarks. Interactive re-attempt mode, solution reveal, and "Mark as Revised" toggle.

#### 5. Admin Test Analytics (`/admin/test-analytics`)
- High-level test analytics directory with attempts count, highest/lowest/avg score, and cutoff pass rates.
- Detailed test inspector with question distractor analysis (percentage of students picking each option A/B/C/D).
- Anomaly detection flagging questions where top-quartile students failed.
- Batch weak chapters aggregator.
- Student roster with score, rank, percentile, and time.
- One-click CSV export (`/api/admin-panel/test-analytics/<id>/export/`).
- Rank Predictor calibration table management modal.

---

## 4. Verification Results
1. `python manage.py check`: Passed with 0 issues.
2. `python manage.py migrate`: All migrations (`tests.0003`, `analytics.0001`) applied cleanly.
3. `python manage.py seed_users`: Idempotently seeds student, admin, full mock test with 3 sections & 8 authentic questions, and 7 rank predictor calibration bands.
4. `npm --prefix frontend run build`: All 38 routes compiled and statically rendered successfully with Edge middleware.
5. **Automated End-to-End Verification (`verify_test_analysis`) — 18/18 Checks Passed**:
   - ✓ Student 1 login via API.
   - ✓ Available tests list fetch.
   - ✓ CBT test start with section mapping.
   - ✓ Answer security verified: Zero leakage of `is_correct` or `solution_text` during active exam.
   - ✓ Real-time interaction event logging (`VIEW_QUESTION`, `SELECT_ANSWER`).
   - ✓ Submission and scoring with negative markings.
   - ✓ Fast snapshot generation (`TestAttemptAnalysis`) with all 8 tabs pre-computed.
   - ✓ Student result view with percentile = `None` when participants $< 2$.
   - ✓ Post-exam questions review with solutions unlocked.
   - ✓ Tagging error reason (`CONCEPT_GAP`) & bookmarking.
   - ✓ Wrong-answer notebook querying with filters.
   - ✓ Toggle revised status (`is_revised`).
   - ✓ Student 2 registers and takes the test with different score.
   - ✓ Dynamic rank & percentile recomputation verified across multiple student attempts: Student 1 = Rank 1 (50.0th percentile), Student 2 = Rank 2 (0.0th percentile).
   - ✓ Overview, trends, and chapters platform-wide analytics working.
   - ✓ Admin test analytics list verified with attempts count and average score.
   - ✓ Admin distractor analysis and anomaly detection verified.
   - ✓ Admin CSV export verified (`Content-Type: text/csv`).
   - ✓ Authorization boundary: `403 Forbidden` when student attempts to access another student's test results.

---

## 4. Verification Results
1. `python manage.py check`: Passed with 0 issues.
2. `python manage.py migrate`: All migrations (`academics.0004`, `content.0004`) applied cleanly.
3. `python manage.py seed_users`: Idempotently seeds student, admin, published courses, and live classes.
4. `npm --prefix frontend run lint`: 0 errors.
5. `npm --prefix frontend run build`: All 36 routes compiled and statically rendered successfully with Edge middleware.
6. **Automated Verification**:
   - Unenrolled student access to `/api/schedule/` → Returns `enrolled_courses_count: 0` with clean empty state prompt.
   - Enrolled student access to `/api/schedule/` → Returns today's active sessions, DPP deadlines, and exams.
   - Student notifications: Bell displays unread badge; `POST /api/notifications/mark-all-read/` resets unread count.
