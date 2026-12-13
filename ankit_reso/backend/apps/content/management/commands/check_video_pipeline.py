import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.academics.models import Lecture
from apps.accounts.models import User
from apps.content.models import Video
from apps.content.streaming import build_playback_urls
from apps.content.views import _user_can_access_lecture
from storage.service import storage_service

BROWSER_PLAYABLE_EXTS = {'.mp4', '.webm', '.m4v'}
UNRELIABLE_EXTS = {'.mkv', '.mov', '.avi', '.wmv', '.flv'}


def _secret_fingerprint(secret_value: str) -> dict:
    if not secret_value:
        return {'is_set': False, 'fingerprint': None, 'length': 0}
    digest = hashlib.sha256(secret_value.encode('utf-8')).hexdigest()[:6]
    return {'is_set': True, 'fingerprint': digest, 'length': len(secret_value)}


def _mask_url(url: str) -> dict:
    if not url:
        return {'is_set': False, 'host': None, 'ext': None, 'masked_url': None}
    parsed = urlparse(url)
    path = parsed.path or ''
    # Mask HMAC playback token segment like /<expires>_<user>_<sig>/videos/...
    masked_path = re.sub(r'^/\d+_[^/]+_[0-9a-fA-F]+/', '/<token>/', path)
    ext = os.path.splitext(path)[1].lower() or None
    return {
        'is_set': True,
        'host': parsed.netloc,
        'ext': ext,
        'masked_url': f"{parsed.scheme}://{parsed.netloc}{masked_path}" if parsed.scheme else masked_path,
    }


def _read_wrangler_bucket() -> str | None:
    candidates = [
        os.path.join(settings.BASE_DIR, '..', 'cloudflare-worker', 'wrangler.toml'),
        os.path.join(settings.BASE_DIR, 'cloudflare-worker', 'wrangler.toml'),
    ]
    for path in candidates:
        norm = os.path.normpath(path)
        if os.path.isfile(norm):
            try:
                with open(norm, 'r', encoding='utf-8') as f:
                    content = f.read()
                m = re.search(r'bucket_name\s*=\s*"([^"]+)"', content)
                if m:
                    return m.group(1)
            except Exception:
                return None
    return None


def _check_celery_broker() -> dict:
    broker_url = getattr(settings, 'CELERY_BROKER_URL', '') or ''
    if not broker_url:
        return {'reachable': False, 'detail': 'CELERY_BROKER_URL not configured'}
    parsed = urlparse(broker_url)
    host = parsed.hostname
    port = parsed.port or (6379 if parsed.scheme.startswith('redis') else 5672)
    if not host:
        return {'reachable': False, 'detail': 'Invalid broker URL'}
    try:
        with socket.create_connection((host, port), timeout=5):
            return {'reachable': True, 'detail': f'{host}:{port} reachable'}
    except Exception as exc:
        return {'reachable': False, 'detail': f'{host}:{port} unreachable ({type(exc).__name__})'}


def _is_allowed_outbound_host(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.netloc or '').lower()
    if not host or parsed.scheme not in ('http', 'https'):
        return False
    allowed = set()
    domain = (getattr(settings, 'VIDEO_STREAMING_DOMAIN', '') or '').strip().lower()
    domain = domain.replace('https://', '').replace('http://', '').strip('/')
    if domain:
        allowed.add(domain)
    r2_ep = urlparse(getattr(storage_service.provider, 'endpoint_url', '') or '').netloc.lower()
    if r2_ep:
        allowed.add(r2_ep)
    bucket = (getattr(storage_service.provider, 'bucket_name', '') or '').lower()
    if bucket and r2_ep:
        allowed.add(f'{bucket}.{r2_ep}')
    return host in allowed or any(host.endswith(f'.{h}') for h in allowed)


def run_video_pipeline_diagnostics(lecture_id=None, video_id=None, user_id=None) -> dict:
    checks = []
    lecture = None
    video = None
    user = None

    if user_id:
        user = User.objects.filter(id=user_id).first()

    # 1. DB resolution
    try:
        if lecture_id:
            lecture = Lecture.objects.select_related(
                'course', 'video', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
            ).filter(id=lecture_id).first()
            if lecture:
                video = lecture.effective_video
        elif video_id:
            video = Video.objects.filter(id=video_id).first()
            if video:
                lecture = Lecture.objects.select_related(
                    'course', 'video', 'chapter__subject__academic_class', 'chapter__category__subject__academic_class'
                ).filter(video=video).first()

        if not video:
            checks.append({
                'name': '1. DB',
                'ok': False,
                'detail': {'error': 'Lecture or Video not found in DB.'},
            })
            return _finalize_report(checks, first_fail='1. DB', evidence='Video record missing', action='Verify the lecture/video UUID and ensure a video is linked to the lecture.')

        orig_key = video.original_key or ''
        orig_ext = os.path.splitext(orig_key)[1].lower() or None
        checks.append({
            'name': '1. DB',
            'ok': True,
            'detail': {
                'lecture_id': str(lecture.id) if lecture else None,
                'video_id': str(video.id),
                'video_source_type': video.video_source_type,
                'status': video.status,
                'error_message': video.error_message,
                'processing_progress': video.processing_progress,
                'duration_seconds': video.duration_seconds,
                'original_key': video.original_key,
                'original_ext': orig_ext,
                'r2_object_key': video.r2_object_key,
                'hls_manifest_key': video.hls_manifest_key,
                'poster_key': video.poster_key,
                'vtt_key': video.vtt_key,
            },
        })
    except Exception as exc:
        checks.append({'name': '1. DB', 'ok': False, 'detail': {'error': str(exc)}})
        return _finalize_report(checks, first_fail='1. DB', evidence=str(exc), action='Check database connectivity and UUID format.')

    # 2. Settings snapshot
    streaming_domain = (getattr(settings, 'VIDEO_STREAMING_DOMAIN', '') or '').strip()
    streaming_secret = getattr(settings, 'VIDEO_STREAMING_SECRET', '') or ''
    secret_info = _secret_fingerprint(streaming_secret)
    r2_ep_host = urlparse(getattr(storage_service.provider, 'endpoint_url', '') or '').netloc or None
    private_bucket = storage_service.provider.bucket_name
    public_bucket = storage_service.provider.public_bucket_name
    broker_info = _check_celery_broker()
    settings_ok = bool(r2_ep_host and private_bucket)
    checks.append({
        'name': '2. Settings',
        'ok': settings_ok,
        'detail': {
            'r2_private_bucket': private_bucket,
            'r2_public_bucket': public_bucket or None,
            'r2_endpoint_host': r2_ep_host,
            'r2_public_url_set': bool(storage_service.provider.public_url),
            'video_streaming_domain': streaming_domain or None,
            'video_streaming_secret': secret_info,
            'debug': bool(getattr(settings, 'DEBUG', False)),
            'celery_broker': broker_info,
        },
    })

    # 3. R2 Objects
    orig_target = video.original_key or video.r2_object_key or ''
    hls_target = video.hls_manifest_key or ''
    orig_head = None
    hls_head = None
    hls_keys_sample = []
    r2_ok = True
    r2_detail = {'bucket': private_bucket}
    try:
        if orig_target:
            h = storage_service.provider.head_object(orig_target)
            orig_head = {
                'key': orig_target,
                'exists': bool(h),
                'content_length': h.get('ContentLength') if h else None,
                'content_type': h.get('ContentType') if h else None,
            }
            if not h:
                r2_ok = False
        if hls_target:
            h2 = storage_service.provider.head_object(hls_target)
            hls_head = {
                'key': hls_target,
                'exists': bool(h2),
                'content_length': h2.get('ContentLength') if h2 else None,
                'content_type': h2.get('ContentType') if h2 else None,
            }
            if h2:
                client = storage_service.provider._get_client()
                if client:
                    listed = client.list_objects_v2(
                        Bucket=private_bucket, Prefix=f'videos/{video.id}/', MaxKeys=5
                    )
                    hls_keys_sample = [obj.get('Key') for obj in listed.get('Contents', [])[:5]]
        if not orig_target and not hls_target and video.video_source_type == Video.VideoSourceType.CLOUD:
            r2_ok = False
        r2_detail['original'] = orig_head
        r2_detail['hls_manifest'] = hls_head
        r2_detail['hls_sample_keys'] = hls_keys_sample
        checks.append({'name': '3. R2 Objects', 'ok': r2_ok, 'detail': r2_detail})
    except Exception as exc:
        checks.append({'name': '3. R2 Objects', 'ok': False, 'detail': {'error': str(exc)}})

    # 4. build_playback_urls
    pb_user = user or User(id='00000000-0000-0000-0000-000000000000', email='diag@local')
    stream_data = {}
    fallback_raw_url = None
    try:
        stream_data = build_playback_urls(video, pb_user)
        if not stream_data.get('manifest_url') and not video.youtube_video_id and video.status != Video.Status.FAILED:
            media_key = video.r2_object_key or video.original_key or ''
            if media_key:
                fallback_raw_url = storage_service.get_secure_video_url(media_key)
        pb_detail = {
            'playback_state': stream_data.get('playback_state'),
            'manifest_url': _mask_url(stream_data.get('manifest_url') or ''),
            'fallback_url': _mask_url(fallback_raw_url or ''),
            'vtt_url': _mask_url(stream_data.get('vtt_url') or ''),
            'poster_url': _mask_url(stream_data.get('poster_url') or ''),
        }
        pb_ok = bool(stream_data.get('manifest_url') or fallback_raw_url or video.youtube_video_id)
        checks.append({'name': '4. Playback URLs', 'ok': pb_ok, 'detail': pb_detail})
    except Exception as exc:
        checks.append({'name': '4. Playback URLs', 'ok': False, 'detail': {'error': str(exc)}})

    # 5. Worker End-to-End (only if VIDEO_STREAMING_DOMAIN is set and HLS manifest exists)
    manifest_raw = stream_data.get('manifest_url')
    wrangler_bucket = _read_wrangler_bucket()
    if streaming_domain and hls_target and manifest_raw:
        worker_detail = {'wrangler_bucket': wrangler_bucket, 'django_bucket': private_bucket}
        worker_ok = False
        try:
            if not _is_allowed_outbound_host(manifest_raw):
                raise ValueError('Manifest URL host is not an allowed streaming domain')
            r_master = requests.get(manifest_raw, timeout=10)
            body_lines = (r_master.text or '').splitlines()[:5]
            worker_detail['master'] = {
                'status': r_master.status_code,
                'content_type': r_master.headers.get('Content-Type'),
                'cors_header': r_master.headers.get('Access-Control-Allow-Origin'),
                'body_preview': body_lines,
            }
            if r_master.status_code in (200, 206):
                variant_line = next((ln.strip() for ln in (r_master.text or '').splitlines() if ln.strip() and not ln.startswith('#')), None)
                if variant_line:
                    base = manifest_raw.rsplit('/', 1)[0]
                    variant_url = variant_line if variant_line.startswith('http') else f'{base}/{variant_line}'
                    if _is_allowed_outbound_host(variant_url):
                        r_var = requests.get(variant_url, timeout=10)
                        worker_detail['variant'] = {'status': r_var.status_code}
                        seg_line = next((ln.strip() for ln in (r_var.text or '').splitlines() if ln.strip() and not ln.startswith('#')), None)
                        if seg_line and r_var.status_code in (200, 206):
                            var_base = variant_url.rsplit('/', 1)[0]
                            seg_url = seg_line if seg_line.startswith('http') else f'{var_base}/{seg_line}'
                            if _is_allowed_outbound_host(seg_url):
                                r_seg = requests.head(seg_url, headers={'Range': 'bytes=0-1'}, timeout=10)
                                worker_detail['segment'] = {'status': r_seg.status_code}
                                worker_ok = r_seg.status_code in (200, 206)
                        else:
                            worker_ok = r_var.status_code in (200, 206)
                else:
                    worker_ok = True
            elif r_master.status_code == 403:
                worker_detail['interpretation'] = (
                    f"403 token/secret mismatch (Django VIDEO_STREAMING_SECRET fingerprint={secret_info['fingerprint']}, "
                    f"len={secret_info['length']}). Run `wrangler secret put VIDEO_STREAMING_SECRET`."
                )
            elif r_master.status_code == 404:
                mismatch = wrangler_bucket and wrangler_bucket != private_bucket
                worker_detail['interpretation'] = (
                    f"404 object not found in Worker bucket. wrangler.toml binds '{wrangler_bucket}' vs Django bucket '{private_bucket}'"
                    + (' (MISMATCH!)' if mismatch else '')
                )
            elif r_master.status_code == 400:
                worker_detail['interpretation'] = '400 bad request path sent to Worker.'
            checks.append({'name': '5. Worker E2E', 'ok': worker_ok, 'detail': worker_detail})
        except Exception as exc:
            worker_detail['error'] = str(exc)
            checks.append({'name': '5. Worker E2E', 'ok': False, 'detail': worker_detail})
    else:
        checks.append({
            'name': '5. Worker E2E',
            'ok': True,
            'detail': {'skipped': 'VIDEO_STREAMING_DOMAIN or hls_manifest_key not set'},
        })

    # 6. Presigned Original Fallback
    media_key = video.r2_object_key or video.original_key or ''
    if media_key:
        orig_ext = os.path.splitext(media_key)[1].lower()
        playable_ext = orig_ext in BROWSER_PLAYABLE_EXTS
        ext_warning = None if playable_ext else (
            'not reliably playable in Safari/Chrome; must be transcoded'
            if orig_ext in UNRELIABLE_EXTS else f'unrecognized extension {orig_ext}'
        )
        presigned = fallback_raw_url or storage_service.get_secure_video_url(media_key)
        fb_detail = {
            'ext': orig_ext,
            'browser_playable_ext': playable_ext,
            'ext_warning': ext_warning,
        }
        fb_ok = False
        if presigned and _is_allowed_outbound_host(presigned):
            try:
                resp = requests.head(presigned, timeout=10)
                if resp.status_code in (403, 405):
                    resp = requests.get(presigned, headers={'Range': 'bytes=0-1'}, timeout=10)
                fb_detail.update({
                    'status': resp.status_code,
                    'content_type': resp.headers.get('Content-Type'),
                    'content_length': resp.headers.get('Content-Length'),
                    'accept_ranges': resp.headers.get('Accept-Ranges'),
                })
                fb_ok = resp.status_code in (200, 206) and playable_ext
            except Exception as exc:
                fb_detail['error'] = str(exc)
        else:
            fb_detail['error'] = 'Presigned URL not generated or host disallowed'
        checks.append({'name': '6. Presigned Fallback', 'ok': fb_ok, 'detail': fb_detail})

        # 7. FFprobe
        ffprobe_bin = shutil.which('ffprobe')
        if ffprobe_bin and presigned and _is_allowed_outbound_host(presigned):
            try:
                proc = subprocess.run(
                    [
                        ffprobe_bin, '-v', 'quiet', '-print_format', 'json',
                        '-show_format', '-show_streams',
                        '-probesize', '2000000', '-analyzeduration', '2000000',
                        presigned,
                    ],
                    capture_output=True, text=True, timeout=10,
                )
                probe = json.loads(proc.stdout or '{}')
                streams = probe.get('streams', [])
                v_stream = next((s for s in streams if s.get('codec_type') == 'video'), {})
                a_stream = next((s for s in streams if s.get('codec_type') == 'audio'), {})
                v_codec = v_stream.get('codec_name')
                a_codec = a_stream.get('codec_name')
                container = (probe.get('format') or {}).get('format_name')
                safari_ok = (v_codec == 'h264') and (not a_codec or a_codec == 'aac') and ('mp4' in (container or ''))
                checks.append({
                    'name': '7. FFprobe',
                    'ok': safari_ok,
                    'detail': {
                        'container': container,
                        'video_codec': v_codec,
                        'audio_codec': a_codec,
                        'pix_fmt': v_stream.get('pix_fmt'),
                        'resolution': f"{v_stream.get('width')}x{v_stream.get('height')}" if v_stream.get('width') else None,
                        'safari_warning': None if safari_ok else 'may not play in Safari',
                    },
                })
            except Exception as exc:
                checks.append({'name': '7. FFprobe', 'ok': False, 'detail': {'error': str(exc)}})
        else:
            checks.append({
                'name': '7. FFprobe',
                'ok': True,
                'detail': {'skipped': 'ffprobe binary not installed' if not ffprobe_bin else 'no presigned URL'},
            })
    else:
        checks.append({'name': '6. Presigned Fallback', 'ok': True, 'detail': {'skipped': 'no original_key or r2_object_key'}})
        checks.append({'name': '7. FFprobe', 'ok': True, 'detail': {'skipped': 'no media key'}})

    # 8. Auth/Enrollment
    if user:
        allowed, err_resp = _user_can_access_lecture(user, lecture, video)
        reason = 'allowed' if allowed else (err_resp.data.get('error') if err_resp else 'denied')
        checks.append({
            'name': '8. Auth/Enrollment',
            'ok': allowed,
            'detail': {'user_id': str(user.id), 'allowed': allowed, 'reason': reason},
        })
    else:
        checks.append({'name': '8. Auth/Enrollment', 'ok': True, 'detail': {'skipped': 'no --user provided'}})

    # 9. Summary
    first_failing = next((c for c in checks if not c['ok']), None)
    if not first_failing:
        return _finalize_report(checks, first_fail=None, evidence='All pipeline checks passed', action='No action required.')

    name = first_failing['name']
    det = first_failing['detail']
    evidence = json.dumps(det, default=str)[:240]
    action = _recommend_action(name, det)
    return _finalize_report(checks, first_fail=name, evidence=evidence, action=action)


def _recommend_action(hop_name: str, detail: dict) -> str:
    if hop_name == '5. Worker E2E':
        if detail.get('interpretation'):
            return detail['interpretation']
        return 'Check Cloudflare Worker deployment and VIDEO_STREAMING_DOMAIN DNS.'
    if hop_name == '3. R2 Objects':
        return f"Ensure the video file exists in R2 bucket '{detail.get('bucket')}' and R2 credentials match."
    if hop_name == '6. Presigned Fallback':
        if detail.get('ext_warning'):
            return f"Original file {detail.get('ext')} {detail.get('ext_warning')}. Ensure Celery video worker + ffmpeg are running."
        return f"Presigned R2 URL returned HTTP {detail.get('status')}; verify R2 credentials and bucket."
    if hop_name == '7. FFprobe':
        return 'Video codecs are not H.264 + AAC in MP4; transcode to HLS with the Celery video worker.'
    if hop_name == '8. Auth/Enrollment':
        return f"User access denied: {detail.get('reason')}."
    return 'Inspect the failing hop details above.'


def _finalize_report(checks: list, first_fail: str | None, evidence: str, action: str) -> dict:
    summary_text = f'FIRST FAILING HOP: {first_fail}' if first_fail else 'ALL HOPS OK'
    checks.append({
        'name': '9. Summary',
        'ok': first_fail is None,
        'detail': {
            'result': summary_text,
            'first_failing_hop': first_fail,
            'evidence': evidence,
            'recommended_action': action,
        },
    })
    return {
        'status': summary_text,
        'first_failing_hop': first_fail,
        'recommended_action': action,
        'checks': checks,
    }


class Command(BaseCommand):
    help = 'Diagnose the end-to-end video playback pipeline for a lecture or video.'

    def add_arguments(self, parser):
        parser.add_argument('--lecture', type=str, help='Lecture UUID')
        parser.add_argument('--video', type=str, help='Video UUID')
        parser.add_argument('--user', type=str, help='Optional User UUID for enrollment check')
        parser.add_argument('--json', action='store_true', dest='as_json', help='Output raw JSON')

    def handle(self, *args, **options):
        lecture_id = options.get('lecture')
        video_id = options.get('video')
        user_id = options.get('user')
        if not lecture_id and not video_id:
            self.stderr.write('Provide --lecture <uuid> or --video <uuid>.')
            return

        report = run_video_pipeline_diagnostics(
            lecture_id=lecture_id, video_id=video_id, user_id=user_id
        )
        if options.get('as_json'):
            self.stdout.write(json.dumps(report, indent=2, default=str))
            return

        self.stdout.write(f"{'HOP':<22} | {'OK':<5} | DETAIL")
        self.stdout.write('-' * 90)
        for chk in report['checks']:
            ok_str = 'PASS' if chk['ok'] else 'FAIL'
            detail_str = json.dumps(chk['detail'], default=str)
            self.stdout.write(f"{chk['name']:<22} | {ok_str:<5} | {detail_str}")
        self.stdout.write('-' * 90)
        self.stdout.write(f"Recommended action: {report['recommended_action']}")
        self.stdout.write(report['status'])
