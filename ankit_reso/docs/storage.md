# Cloudflare R2 Storage Configuration

This document describes the required Cloudflare R2 bucket, CORS, lifecycle, and API token configuration for Adept Eduverse.

## Buckets

1. **`adepteduverse-books`** (private bucket): stores lecture videos (`originals/...`), books/PDFs, DPPs, and protected study materials accessed via presigned URLs.
2. **`adepteduverse-public`** (public bucket): stores public images (question/solution images, thumbnails, book covers, banners) served via `R2_PUBLIC_URL`.

## Required Environment Variables

- `R2_ACCOUNT_ID`
- `R2_ACCESS_KEY_ID`
- `R2_SECRET_ACCESS_KEY`
- `R2_BUCKET_NAME` (`adepteduverse-books`)
- `R2_PUBLIC_BUCKET_NAME` (`adepteduverse-public`)
- `R2_PUBLIC_URL` (must be set when `DEBUG=False`)

## CORS Policy (Apply to BOTH `adepteduverse-books` and `adepteduverse-public`)

Direct browser multipart uploads (`PUT` to presigned R2 URLs) require `ETag` in `ExposeHeaders`, otherwise the browser cannot read the `ETag` header and multipart upload completion fails.

```json
[
  {
    "AllowedOrigins": [
      "https://www.adepteduverse.com",
      "https://adepteduverse.com",
      "http://localhost:3000"
    ],
    "AllowedMethods": [
      "GET",
      "PUT",
      "POST",
      "DELETE",
      "HEAD"
    ],
    "AllowedHeaders": [
      "*"
    ],
    "ExposeHeaders": [
      "ETag"
    ],
    "MaxAgeSeconds": 3600
  }
]
```

## Lifecycle Rules

Configure on **`adepteduverse-books`** (and recommended on `adepteduverse-public`):

- **Abort incomplete multipart uploads after 1 day** (`AbortIncompleteMultipartUpload: DaysAfterInitiation = 1`) so abandoned or failed video uploads do not accumulate storage charges.

## API Token Permissions

When creating the R2 API token in Cloudflare Dashboard:

- **Permissions**: **Object Read & Write**
- **Scope**: Apply to both `adepteduverse-books` and `adepteduverse-public` (or account-wide R2 buckets).

## Video pipeline checklist

- **Worker bucket binding == `R2_BUCKET_NAME`**: `cloudflare-worker/wrangler.toml` `bucket_name` (`adepteduverse-books`) must match `R2_BUCKET_NAME` on Render web and workers.
- **`VIDEO_STREAMING_SECRET` identical everywhere**: must be identical on Render web, Render workers, and the Cloudflare Worker (`wrangler secret put VIDEO_STREAMING_SECRET`).
- **`VIDEO_STREAMING_DOMAIN` set**: configured on Render web and pointing to the deployed Cloudflare Worker.
- **Video worker service running**: Render Celery `video` queue worker + `ffmpeg` active for HLS transcoding.
- **Diagnose any lecture end-to-end**: `python manage.py check_video_pipeline --lecture <id>`
