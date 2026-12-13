# Admin Guide: Where to Upload What

This guide outlines all media, document, and asset upload workflows across the AdeptEduverse / ANKIT JEE platform. It covers supported formats, size limits, destination storage buckets, security gating, and troubleshooting.

---

## Quick Reference Table

| Content Type | Admin Location | Student Surface | Accepted Formats | Max Size | Storage & Processing |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Hero Slide Banners** | `/admin/home` | `/` (Homepage Carousel) | JPG, PNG, WebP | 5 MB | Cloudflare R2 Public CDN (`images/banners/`). Auto-converted to WebP (max 1600px width, Lanczos filter). |
| **Course Thumbnails** | `/admin/courses` | `/courses`, `/dashboard` | JPG, PNG, WebP | 5 MB | Cloudflare R2 Public CDN (`images/courses/`). Auto-converted to WebP (max 1200px width). |
| **Course Content PDFs** | `/admin/course-content` | `/study/view/[id]` | PDF (`.pdf`) | 100 MB | Cloudflare R2 Protected Storage (`assets/pdf/`). SHA-256 deduplicated, served via secure ephemeral signed URLs. |
| **Solution PDFs** | `/admin/course-content` | `/study/view/[id]` | PDF (`.pdf`) | 100 MB | Cloudflare R2 Protected Storage (`assets/pdf/`). Separate solution document link. |
| **Device Lecture Videos** | `/admin/course-content` or `/admin/videos` | `/study/view/[id]` | MP4, MOV, WebM | 2 GB | Cloudflare R2 Multipart Chunked Upload (`videos/uploads/`). Queued for background transcoding. |
| **Study Materials** | `/admin/materials` | `/study` | PDF (`.pdf`) | 100 MB | Cloudflare R2 Protected Storage (`assets/pdf/`). SHA-256 deduplicated formula sheets & revision notes. |
| **Question Bank Images** | Question Modal (`/admin/questions`) | `/tests/[id]/attempt`, `/tests/[id]/result` | JPG, PNG, WebP | 5 MB | Cloudflare R2 Public CDN (`images/questions/`). Supports inline KaTeX math formulas `$..$` and `$$..$$`. |
| **Student Results (Toppers)** | `/admin/results` | `/` (Homepage Toppers) | JPG, PNG, WebP | 5 MB | Cloudflare R2 Public CDN (`images/results/`). Requires parental/student consent on file before publishing. |
| **Book Covers** | `/admin/books` | `/books`, `/books/[slug]` | JPG, PNG, WebP | 5 MB | Cloudflare R2 Public CDN (`images/books/`). Auto-converted to WebP. |
| **Book Private PDFs** | `/admin/books` | Paid order download | PDF (`.pdf`) | 100 MB | Cloudflare R2 Protected Storage (`books/pdfs/`). Download gated by payment verification. |
| **Student Doubts** | Student: `/doubt-solver` | `/admin/doubts` | JPG, PNG, WebP | 5 MB | Cloudflare R2 Public CDN (`images/doubts/{user_id}/`). Isolated per user, throttled at 10/min. |

---

## Detailed Section Guides

### 1. Course Hero Slides & Promotional Banners
- **Where:** Open `/admin/home`. Under the **Hero Carousel Slides** section, click **Add Slide** or click **Edit** on an existing slide.
- **Upload Flow:** Drag and drop an image or click to browse using the interactive `ImageUploader`.
- **Validation:** Only valid JPG, PNG, or WebP images up to 5 MB are accepted. Files are checked on the client and verified on the server using magic bytes (`\xff\xd8\xff`, `\x89PNG`, `RIFF...WEBP`).
- **Processing:** The server strips EXIF metadata, resizes the banner to a maximum width of 1600px using high-quality Lanczos resampling, converts to modern WebP format, and uploads to the R2 public CDN.

### 2. Course Thumbnails
- **Where:** Open `/admin/courses`. Click **Create Course** or **Edit** on an existing course card.
- **Upload Flow:** The thumbnail dropzone in the modal allows uploading directly to Cloudflare R2 or entering an external image URL.
- **Preview:** Shows a live preview card with a **Clear** button.

### 3. Course Content: PDFs & Solution Documents
- **Where:** Open `/admin/course-content`. In any Section (Modules, Practice, Short Notes, Test Series, Advanced Test Series), create or edit an Item.
- **Upload Flow:** Use the `FileUploader` component under **Primary PDF Document** and **Solution PDF Document**.
- **Instant Deduplication:** Computes client-side SHA-256 before uploading. If the identical document already exists in the asset library, it is reused instantly without re-uploading bytes.
- **Security:** PDF documents are stored in Cloudflare R2 private storage and never exposed via public URLs. Students view them via the secure signed streaming viewer.

### 4. Course Content: Videos from Device
- **Where:** Open `/admin/course-content`. In the Item modal, under **Video Source**, select **Upload from device**.
- **Upload Flow:** Select any video file (MP4, MOV, WebP up to 2 GB). An upload progress bar displays real-time uploaded bytes, percentage, and current chunk number. You can pause or cancel at any time.
- **Auto-Attachment:** Once the upload finishes, the newly created Video record is automatically attached to the content item.

### 5. Question Bank Images & Mathematical Typesetting
- **Where:** Open `/admin/questions` and click **Add Question** or edit an existing question.
- **Formula Typesetting:** Write standard LaTeX math using `$...$` for inline math and `$$...$$` for block display equations. Both the admin preview and student exam interfaces render these using high-performance KaTeX.
- **Image Attachments:** Use the file pickers to attach optional diagrams to the Question Text, Option A–D, and the Detailed Solution.

### 6. Student Results & Exam Toppers
- **Where:** Open `/admin/results`.
- **Fields:** Enter Student Name, Exam (e.g. JEE Advanced, JEE Main), Rank (e.g. AIR 45), Batch Year, and Display Order.
- **Consent Compliance:** Toggle **Parental/Student Consent on file** to certify that written permission has been obtained. Results without consent remain in draft status and will not appear on public pages.
- **Photo Upload:** Upload student passport photos via the built-in photo uploader.

---

## Safe Maintenance: Cleaning Up Unused Assets

Over time, draft items or abandoned uploads may leave unreferenced files in storage. A dedicated management command safely identifies and purges these orphans:

```bash
# 1. Preview orphaned files without deleting anything (dry-run mode by default):
python manage.py cleanup_unused_assets

# 2. Check for files older than 14 days:
python manage.py cleanup_unused_assets --days 14

# 3. Permanently delete unreferenced files from storage and database:
python manage.py cleanup_unused_assets --execute
```

- **Safety Guarantee:** The command only targets unreferenced assets that are older than the specified retention window (default 7 days). Files attached to any Course, Content Item, Study Material, Question, Hero Slide, Book, or Student Result are protected and never touched.

---

## Troubleshooting Upload Failures

| Error Message | Cause | Resolution |
| :--- | :--- | :--- |
| `Cloudflare R2 storage is not configured...` | Missing R2 environment variables. | Ensure `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_ENDPOINT`, and `R2_PUBLIC_BUCKET_NAME` are set in the backend environment. |
| `The uploaded file appears corrupted or has invalid magic bytes...` | File is corrupted or extension was spoofed (e.g. `.exe` renamed to `.jpg`). | Save the image/PDF again from your editor or re-export as a clean JPEG/PNG/PDF. |
| `File size exceeds maximum allowed limit...` | File is larger than the allowed ceiling (5 MB for images, 100 MB for PDFs, 2 GB for videos). | Compress the file or reduce resolution before uploading. |
| `Too many upload attempts...` | Student doubt upload rate limit exceeded (10 uploads per minute). | Wait 60 seconds before submitting the next doubt. |
