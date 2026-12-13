'use client';

import React, { useEffect, useRef, useState, useCallback, useMemo } from 'react';
import Hls from 'hls.js';
import {
  Play,
  Pause,
  Volume2,
  VolumeX,
  Maximize,
  Minimize,
  RotateCcw,
  RotateCw,
  Settings,
  Check,
  Loader2,
  AlertTriangle,
  RefreshCw,
} from 'lucide-react';
import { apiClient } from '@/lib/api-client';
import {
  classifyHlsError,
  classifyNativeVideoError,
  createBoundedRetryScheduler,
  VideoErrorDetails,
} from './video-error-utils';

export interface HlsPlayerProps {
  videoId?: string;
  lectureId?: string;
  title: string;
  manifestUrl?: string;
  youtubeVideoId?: string;
  posterUrl?: string;
  vttUrl?: string;
  initialPositionSeconds?: number;
  durationSeconds?: number;
  isFreePreview?: boolean;
  watermarkText?: string;
  onEnded?: () => void;
  onProgressUpdate?: (watchedSeconds: number, lastPosition: number, percent: number) => void;
}

interface QualityLevel {
  index: number; // -1 for Auto
  label: string;
  height: number;
  bitrate: number;
}

interface CueThumbnail {
  start: number;
  end: number;
  url: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function HlsVideoPlayer({
  videoId,
  lectureId,
  title,
  manifestUrl,
  youtubeVideoId,
  posterUrl,
  vttUrl,
  initialPositionSeconds = 0,
  durationSeconds = 0,
  watermarkText,
  onEnded,
  onProgressUpdate,
}: HlsPlayerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<Hls | null>(null);

  // Anti-leak dynamic moving watermark state
  const [watermarkPos, setWatermarkPos] = useState({ top: 15, left: 15 });

  useEffect(() => {
    const timer = setInterval(() => {
      const top = Math.floor(Math.random() * 65) + 10;
      const left = Math.floor(Math.random() * 60) + 10;
      setWatermarkPos({ top, left });
    }, 10000);
    return () => clearInterval(timer);
  }, []);

  // Playback state
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(durationSeconds || 0);
  const [volume, setVolume] = useState(1);
  const [isMuted, setIsMuted] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [playbackSpeed, setPlaybackSpeed] = useState(1);
  const [isLoading, setIsLoading] = useState(true);
  const [isBuffering, setIsBuffering] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [errorDetails, setErrorDetails] = useState<VideoErrorDetails | null>(null);
  const reportedErrorVideosRef = useRef<Set<string>>(new Set());

  // Quality levels
  const [qualityLevels, setQualityLevels] = useState<QualityLevel[]>([]);
  const [selectedQuality, setSelectedQuality] = useState<number>(-1); // -1 = Auto

  const reportFinalErrorOnce = useCallback(
    (details: VideoErrorDetails, message: string) => {
      if (!videoId || reportedErrorVideosRef.current.has(videoId)) return;
      reportedErrorVideosRef.current.add(videoId);
      apiClient
        .post(`/content/videos/${videoId}/stats/`, {
          rebuffer_count: rebufferCountRef.current,
          total_rebuffer_duration_ms: totalRebufferMsRef.current,
          selected_quality:
            selectedQuality === -1
              ? 'Auto'
              : `${qualityLevels.find((q) => q.index === selectedQuality)?.height}p`,
          device_info: {
            userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
            screen: typeof window !== 'undefined' ? `${window.innerWidth}x${window.innerHeight}` : '',
            error: {
              kind: details.kind,
              code: details.code,
              httpStatus: details.httpStatus,
              urlHost: details.urlHost,
              urlExt: details.urlExt,
              message,
            },
          },
        })
        .catch(() => {});
    },
    [videoId, selectedQuality, qualityLevels]
  );

  // UI menu popovers
  const [isSpeedMenuOpen, setIsSpeedMenuOpen] = useState(false);
  const [isQualityMenuOpen, setIsQualityMenuOpen] = useState(false);
  const [showControls, setShowControls] = useState(true);
  const controlsTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  // Thumbnail WebVTT cues for seek hover
  const [thumbnails, setThumbnails] = useState<CueThumbnail[]>([]);
  const [hoverTime, setHoverTime] = useState<number | null>(null);
  const [hoverPositionPx, setHoverPositionPx] = useState<number>(0);
  const progressBarRef = useRef<HTMLDivElement>(null);

  // QoE telemetry tracking
  const loadStartTimeRef = useRef<number>(Date.now());
  const firstFrameReportedRef = useRef<boolean>(false);
  const rebufferCountRef = useRef<number>(0);
  const rebufferStartRef = useRef<number | null>(null);
  const totalRebufferMsRef = useRef<number>(0);
  const resumeInitializedRef = useRef<boolean>(false);

  // 1. Report QoE Stats to backend
  const reportQoEStat = useCallback(
    (timeToFirstFrameMs?: number) => {
      if (!videoId) return;
      try {
        apiClient.post(`/content/videos/${videoId}/stats/`, {
          time_to_first_frame_ms: timeToFirstFrameMs,
          rebuffer_count: rebufferCountRef.current,
          total_rebuffer_duration_ms: totalRebufferMsRef.current,
          selected_quality: selectedQuality === -1 ? 'Auto' : `${qualityLevels.find((q) => q.index === selectedQuality)?.height}p`,
          device_info: {
            userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
            screen: typeof window !== 'undefined' ? `${window.innerWidth}x${window.innerHeight}` : '',
          },
        }).catch(() => {});
      } catch {}
    },
    [videoId, selectedQuality, qualityLevels]
  );

  // 2. Report Progress to backend (keep mutable props in refs so reportProgress identity stays stable)
  const onProgressUpdateRef = useRef(onProgressUpdate);
  const durationRef = useRef(duration);
  const videoIdRef = useRef(videoId);
  const lectureIdRef = useRef(lectureId);

  useEffect(() => {
    onProgressUpdateRef.current = onProgressUpdate;
    durationRef.current = duration;
    videoIdRef.current = videoId;
    lectureIdRef.current = lectureId;
  }, [onProgressUpdate, duration, videoId, lectureId]);

  const reportProgress = useCallback(
    (_forceKeepalive = false) => {
      const vid = videoRef.current;
      if (!vid) return;

      const pos = Math.floor(vid.currentTime);
      const totalDur = Math.floor(vid.duration || durationRef.current || 1);
      const pct = Math.min(100, (pos / totalDur) * 100);

      onProgressUpdateRef.current?.(pos, pos, pct);

      const payload = {
        video_id: videoIdRef.current,
        lecture_id: lectureIdRef.current,
        last_position_seconds: pos,
        watched_seconds: pos,
        completion_percent: Math.round(pct * 10) / 10,
        completed: pct >= 90.0,
      };

      apiClient.post('/progress/video/', payload).catch(() => {});
    },
    []
  );

  // 3. Periodic Progress Saver (every 30s while playing - cuts DB write load by 50% while preserving accuracy via pause/seek/visibility handlers)
  useEffect(() => {
    if (!isPlaying) return;
    const interval = setInterval(() => {
      reportProgress();
    }, 30000);
    return () => clearInterval(interval);
  }, [isPlaying, reportProgress]);

  // 4. Save on Tab Hide & Component Unmount
  useEffect(() => {
    const handleVisibilityChange = () => {
      if (document.visibilityState === 'hidden') {
        reportProgress(true);
      }
    };

    window.addEventListener('visibilitychange', handleVisibilityChange);
    return () => {
      window.removeEventListener('visibilitychange', handleVisibilityChange);
      reportProgress(true);
    };
  }, [reportProgress]);

  // 5. Load and Parse WebVTT seek previews
  useEffect(() => {
    if (!vttUrl) return;

    fetch(vttUrl)
      .then((res) => res.text())
      .then((text) => {
        const lines = text.split('\n');
        const cues: CueThumbnail[] = [];
        let currentStart = 0;
        let currentEnd = 0;

        for (const line of lines) {
          const trimmed = line.trim();
          if (trimmed.includes('-->')) {
            const [s, e] = trimmed.split('-->').map((t) => {
              const parts = t.trim().split(':');
              if (parts.length === 3) {
                return parseFloat(parts[0]) * 3600 + parseFloat(parts[1]) * 60 + parseFloat(parts[2]);
              }
              return parseFloat(parts[0]) * 60 + parseFloat(parts[1]);
            });
            currentStart = s || 0;
            currentEnd = e || 0;
          } else if (trimmed.includes('#xywh=')) {
            const [urlPart, xywh] = trimmed.split('#xywh=');
            if (xywh) {
              const [x, y, w, h] = xywh.split(',').map((n) => parseInt(n, 10));
              // Construct absolute image URL based on vttUrl
              const imgUrl = vttUrl.replace(/[^/]+$/, urlPart);
              cues.push({ start: currentStart, end: currentEnd, url: imgUrl, x, y, w, h });
            }
          }
        }
        setThumbnails(cues);
      })
      .catch(() => {});
  }, [vttUrl]);

  const [activeManifestUrl, setActiveManifestUrl] = useState<string | undefined>(manifestUrl);
  const autoRetriedRef = useRef(false);

  useEffect(() => {
    setActiveManifestUrl(manifestUrl);
    autoRetriedRef.current = false;
  }, [manifestUrl]);

  // 6. Initialize HLS.js or Native Video
  const initPlayer = useCallback(() => {
    const video = videoRef.current;
    if (!video || !activeManifestUrl) return () => {};

    const controller = new AbortController();
    const { signal } = controller;
    const retryScheduler = createBoundedRetryScheduler();
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    setIsLoading(true);
    setErrorMsg(null);
    setErrorDetails(null);
    loadStartTimeRef.current = Date.now();
    firstFrameReportedRef.current = false;

    // Destroy existing instance
    if (hlsRef.current) {
      hlsRef.current.destroy();
      hlsRef.current = null;
    }

    const isHlsStream = activeManifestUrl.includes('.m3u8');

    const attachNativeVideo = (urlToPlay: string) => {
      video.src = urlToPlay;
      video.load();
      video.addEventListener(
        'loadedmetadata',
        () => {
          if (signal.aborted) return;
          setIsLoading(false);
          if (!resumeInitializedRef.current && initialPositionSeconds > 0) {
            video.currentTime = initialPositionSeconds;
            resumeInitializedRef.current = true;
          }
        },
        { once: true, signal }
      );
      video.addEventListener(
        'error',
        async () => {
          if (signal.aborted || !video.getAttribute('src')) return;
          if (lectureId && !autoRetriedRef.current) {
            autoRetriedRef.current = true;
            try {
              const refreshed = await apiClient.get<{
                manifest_url?: string;
                fallback_url?: string;
                status?: string;
                playback_state?: string;
              }>(`/content/lectures/${lectureId}/playback/`);
              const isPendingProcessing =
                refreshed.playback_state === 'processing' ||
                refreshed.status === 'QUEUED' ||
                refreshed.status === 'UPLOADED' ||
                refreshed.status === 'PROCESSING';
              const freshUrl =
                refreshed.manifest_url || (!isPendingProcessing ? refreshed.fallback_url : undefined);
              if (freshUrl && freshUrl !== urlToPlay && !signal.aborted) {
                setActiveManifestUrl(freshUrl);
                return;
              }
            } catch {}
          }
          if (signal.aborted) return;
          const classified = classifyNativeVideoError(video.error?.code, urlToPlay, null);
          setErrorMsg(classified.message);
          setErrorDetails(classified.details);
          reportFinalErrorOnce(classified.details, classified.message);
          setIsLoading(false);
        },
        { once: true, signal }
      );
    };

    if (isHlsStream && Hls.isSupported()) {
      const hls = new Hls({
        capLevelToPlayerSize: true, // Auto-cap bitrate to container size
        maxBufferLength: 20,       // 20s target buffer
        maxMaxBufferLength: 40,
        startLevel: 0,             // Fast start at lowest level
        enableWorker: true,
        lowLatencyMode: false,
      });

      hlsRef.current = hls;
      hls.loadSource(activeManifestUrl);
      hls.attachMedia(video);

      hls.on(Hls.Events.MANIFEST_PARSED, (_, data) => {
        setIsLoading(false);
        const levels: QualityLevel[] = [
          { index: -1, label: 'Auto (ABR)', height: 0, bitrate: 0 },
          ...data.levels.map((lvl, idx) => ({
            index: idx,
            label: `${lvl.height}p`,
            height: lvl.height,
            bitrate: lvl.bitrate,
          })),
        ];
        setQualityLevels(levels);

        // Resume from initial position
        if (!resumeInitializedRef.current && initialPositionSeconds > 0) {
          video.currentTime = initialPositionSeconds;
          resumeInitializedRef.current = true;
        }
      });

      hls.on(Hls.Events.LEVEL_SWITCHED, () => {
        // Updated active level
      });

      hls.on(Hls.Events.ERROR, (_, data) => {
        if (!data.fatal || signal.aborted) return;
        const httpStatus = (data.response as { code?: number } | undefined)?.code ?? null;
        const errUrl = (data as { url?: string; context?: { url?: string } }).url || data.context?.url || activeManifestUrl;
        const classified = classifyHlsError(data.type, data.details, httpStatus, errUrl);

        if (data.type === Hls.ErrorTypes.NETWORK_ERROR && httpStatus !== 403 && httpStatus !== 404) {
          const delayMs = retryScheduler.nextDelayMs();
          if (delayMs !== null) {
            retryTimer = setTimeout(() => {
              if (!signal.aborted && hlsRef.current === hls) {
                hls.startLoad();
              }
            }, delayMs);
            return;
          }
        }

        if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          const delayMs = retryScheduler.nextDelayMs();
          if (delayMs !== null) {
            hls.recoverMediaError();
            return;
          }
        }

        hls.destroy();
        hlsRef.current = null;
        setErrorMsg(classified.message);
        setErrorDetails(classified.details);
        reportFinalErrorOnce(classified.details, classified.message);
        setIsLoading(false);
      });
    } else if (!isHlsStream || video.canPlayType('application/vnd.apple.mpegurl')) {
      // Direct MP4/WebM presigned playback OR native Safari iOS HLS playback
      attachNativeVideo(activeManifestUrl);
    } else {
      const classified = classifyNativeVideoError(4, activeManifestUrl, null);
      setErrorMsg('Your browser does not support HLS video streaming.');
      setErrorDetails(classified.details);
      reportFinalErrorOnce(classified.details, 'Your browser does not support HLS video streaming.');
      setIsLoading(false);
    }

    return () => {
      controller.abort();
      if (retryTimer) clearTimeout(retryTimer);
      if (hlsRef.current) {
        hlsRef.current.destroy();
        hlsRef.current = null;
      }
      video.removeAttribute('src');
    };
  }, [activeManifestUrl, initialPositionSeconds, lectureId, reportFinalErrorOnce]);

  const handleRetry = useCallback(async () => {
    setErrorMsg(null);
    autoRetriedRef.current = false;
    if (lectureId) {
      try {
        const data = await apiClient.get<{
          manifest_url?: string;
          fallback_url?: string;
          status?: string;
          playback_state?: string;
        }>(`/content/lectures/${lectureId}/playback/`);
        const isPendingProcessing =
          data.playback_state === 'processing' ||
          data.status === 'QUEUED' ||
          data.status === 'UPLOADED' ||
          data.status === 'PROCESSING';
        const freshUrl = data.manifest_url || (!isPendingProcessing ? data.fallback_url : undefined);
        if (freshUrl) {
          if (freshUrl.includes('.m3u8') && hlsRef.current) {
            hlsRef.current.loadSource(freshUrl);
            hlsRef.current.startLoad();
            return;
          }
          if (freshUrl !== activeManifestUrl) {
            setActiveManifestUrl(freshUrl);
            return;
          }
        }
      } catch {}
    }
    initPlayer();
  }, [lectureId, activeManifestUrl, initPlayer]);

  useEffect(() => {
    const cleanup = initPlayer();
    return cleanup;
  }, [initPlayer]);

  // 7. Video DOM Event Listeners
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;

    const onTimeUpdate = () => {
      setCurrentTime(video.currentTime);
      if (!firstFrameReportedRef.current && video.currentTime > 0) {
        firstFrameReportedRef.current = true;
        const ttff = Date.now() - loadStartTimeRef.current;
        reportQoEStat(ttff);
      }
    };

    const onDurationChange = () => setDuration(video.duration);
    const onPlay = () => setIsPlaying(true);
    const onPause = () => {
      setIsPlaying(false);
      reportProgress();
    };
    const onWaiting = () => {
      setIsBuffering(true);
      rebufferCountRef.current += 1;
      rebufferStartRef.current = Date.now();
    };
    const onPlaying = () => {
      setIsBuffering(false);
      if (rebufferStartRef.current) {
        totalRebufferMsRef.current += Date.now() - rebufferStartRef.current;
        rebufferStartRef.current = null;
      }
    };
    const onVideoEnded = () => {
      setIsPlaying(false);
      reportProgress();
      onEnded?.();
    };

    video.addEventListener('timeupdate', onTimeUpdate);
    video.addEventListener('durationchange', onDurationChange);
    video.addEventListener('play', onPlay);
    video.addEventListener('pause', onPause);
    video.addEventListener('waiting', onWaiting);
    video.addEventListener('playing', onPlaying);
    video.addEventListener('ended', onVideoEnded);

    return () => {
      video.removeEventListener('timeupdate', onTimeUpdate);
      video.removeEventListener('durationchange', onDurationChange);
      video.removeEventListener('play', onPlay);
      video.removeEventListener('pause', onPause);
      video.removeEventListener('waiting', onWaiting);
      video.removeEventListener('playing', onPlaying);
      video.removeEventListener('ended', onVideoEnded);
    };
  }, [reportProgress, reportQoEStat, onEnded]);

  // 8. Player Controls Handlers
  const togglePlay = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      video.play().catch(() => {});
    } else {
      video.pause();
    }
  };

  const handleSkip = (seconds: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + seconds));
  };

  const handleVolumeChange = (newVol: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.volume = newVol;
    setVolume(newVol);
    setIsMuted(newVol === 0);
  };

  const toggleMute = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (isMuted) {
      video.muted = false;
      setIsMuted(false);
      video.volume = volume || 0.8;
    } else {
      video.muted = true;
      setIsMuted(true);
    }
  }, [isMuted, volume]);

  const toggleFullscreen = () => {
    const container = containerRef.current;
    const video = videoRef.current;
    if (!container) return;

    if (!document.fullscreenElement) {
      if (container.requestFullscreen) {
        container.requestFullscreen().then(() => {
          setIsFullscreen(true);
          if (typeof screen !== 'undefined' && screen.orientation && 'lock' in screen.orientation) {
            type ScreenOrientationWithLock = ScreenOrientation & {
              lock: (orientation: string) => Promise<void>;
            };
            const orientationWithLock = screen.orientation as unknown as ScreenOrientationWithLock;
            orientationWithLock.lock('landscape').catch(() => {});
          }
        }).catch(() => {
          type VideoWithWebkit = HTMLVideoElement & {
            webkitEnterFullscreen?: () => void;
          };
          const videoWebkit = video as unknown as VideoWithWebkit;
          if (videoWebkit?.webkitEnterFullscreen) {
            videoWebkit.webkitEnterFullscreen();
          }
        });
      } else if (video) {
        type VideoWithWebkit = HTMLVideoElement & {
          webkitEnterFullscreen?: () => void;
        };
        const videoWebkit = video as unknown as VideoWithWebkit;
        if (videoWebkit?.webkitEnterFullscreen) {
          videoWebkit.webkitEnterFullscreen();
        }
      }
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen().then(() => setIsFullscreen(false)).catch(() => {});
      }
    }
  };

  const changeSpeed = (speed: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.playbackRate = speed;
    setPlaybackSpeed(speed);
    setIsSpeedMenuOpen(false);
  };

  const changeQuality = (levelIndex: number) => {
    if (!hlsRef.current) return;
    hlsRef.current.currentLevel = levelIndex;
    setSelectedQuality(levelIndex);
    setIsQualityMenuOpen(false);
  };

  // 9. Keyboard Shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // Skip if user is typing in an input
      if (['INPUT', 'TEXTAREA'].includes((e.target as HTMLElement)?.tagName)) return;

      switch (e.key.toLowerCase()) {
        case ' ':
        case 'k':
          e.preventDefault();
          togglePlay();
          break;
        case 'j':
          e.preventDefault();
          handleSkip(-10);
          break;
        case 'l':
          e.preventDefault();
          handleSkip(10);
          break;
        case 'm':
          e.preventDefault();
          toggleMute();
          break;
        case 'f':
          e.preventDefault();
          toggleFullscreen();
          break;
        case 'arrowup':
          e.preventDefault();
          handleVolumeChange(Math.min(1, volume + 0.1));
          break;
        case 'arrowdown':
          e.preventDefault();
          handleVolumeChange(Math.max(0, volume - 0.1));
          break;
        case 'arrowleft':
          e.preventDefault();
          handleSkip(-5);
          break;
        case 'arrowright':
          e.preventDefault();
          handleSkip(5);
          break;
        default:
          if (/^[0-9]$/.test(e.key)) {
            const video = videoRef.current;
            if (video && video.duration) {
              const fraction = parseInt(e.key, 10) / 10;
              video.currentTime = video.duration * fraction;
            }
          }
          break;
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [volume, isMuted, isPlaying, toggleMute]);

  // 10. Auto-hide controls & Touch toggle
  const handleMouseMove = () => {
    setShowControls(true);
    if (controlsTimeoutRef.current) clearTimeout(controlsTimeoutRef.current);
    controlsTimeoutRef.current = setTimeout(() => {
      if (isPlaying) setShowControls(false);
    }, 3500);
  };

  const handleTouchContainer = () => {
    setShowControls((prev) => !prev);
    if (controlsTimeoutRef.current) clearTimeout(controlsTimeoutRef.current);
    controlsTimeoutRef.current = setTimeout(() => {
      if (isPlaying) setShowControls(false);
    }, 3500);
  };

  // 11. Seekbar Progress & Thumbnail Hover calculation (with Touch Scrubbing)
  const handleSeekMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const bar = progressBarRef.current;
    if (!bar || !duration) return;
    const rect = bar.getBoundingClientRect();
    const pos = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const targetSec = pos * duration;
    setHoverTime(targetSec);
    setHoverPositionPx(e.clientX - rect.left);
  };

  const handleSeekClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const bar = progressBarRef.current;
    const video = videoRef.current;
    if (!bar || !video || !duration) return;
    const rect = bar.getBoundingClientRect();
    const pos = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    video.currentTime = pos * duration;
    reportProgress();
  };

  const handleTouchSeek = (e: React.TouchEvent<HTMLDivElement>) => {
    const bar = progressBarRef.current;
    const video = videoRef.current;
    if (!bar || !video || !duration || !e.touches[0]) return;
    const rect = bar.getBoundingClientRect();
    const touch = e.touches[0];
    const pos = Math.max(0, Math.min(1, (touch.clientX - rect.left) / rect.width));
    video.currentTime = pos * duration;
    setCurrentTime(pos * duration);
    reportProgress();
  };

  // Find thumbnail tile corresponding to hoverTime
  const activeThumbnail = useMemo(() => {
    if (hoverTime === null || thumbnails.length === 0) return null;
    return thumbnails.find((t) => hoverTime >= t.start && hoverTime < t.end) || thumbnails[0];
  }, [hoverTime, thumbnails]);

  const formatTime = (secs: number) => {
    const h = Math.floor(secs / 3600);
    const m = Math.floor((secs % 3600) / 60);
    const s = Math.floor(secs % 60);
    if (h > 0) {
      return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    }
    return `${m}:${String(s).padStart(2, '0')}`;
  };

  // YouTube Fallback
  if (youtubeVideoId && !manifestUrl) {
    const ytId = youtubeVideoId.replace(/.*(v=|youtu\.be\/|embed\/|shorts\/)/, '').split(/[?&/]/)[0];
    return (
      <div
        onContextMenu={(e) => e.preventDefault()}
        className="relative aspect-video w-full rounded-2xl overflow-hidden bg-black border border-slate-800 shadow-2xl select-none"
      >
        <iframe
          src={`https://www.youtube.com/embed/${ytId}?autoplay=1&modestbranding=1&rel=0`}
          title={title}
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
          className="w-full h-full border-0"
        />
        {/* Anti-leak watermark overlay over YouTube embed */}
        {watermarkText && (
          <div
            style={{
              top: `${watermarkPos.top}%`,
              left: `${watermarkPos.left}%`,
            }}
            className="absolute pointer-events-none transition-all duration-1000 z-10 select-none"
          >
            <div className="bg-black/50 backdrop-blur-xs border border-white/10 px-2.5 py-1 rounded-md text-[10px] sm:text-xs text-white/50 font-mono tracking-wider shadow-sm">
              {watermarkText}
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      onMouseMove={handleMouseMove}
      onTouchStart={handleTouchContainer}
      onMouseLeave={() => isPlaying && setShowControls(false)}
      onContextMenu={(e) => e.preventDefault()}
      className="relative aspect-video w-full rounded-2xl overflow-hidden bg-black border border-slate-800 shadow-2xl select-none group font-sans"
    >
      {/* Video Element */}
      <video
        ref={videoRef}
        poster={posterUrl}
        playsInline
        controlsList="nodownload"
        disablePictureInPicture
        onClick={togglePlay}
        className="w-full h-full object-contain cursor-pointer"
      />

      {/* Anti-leak moving watermark overlay */}
      {watermarkText && (
        <div
          style={{
            top: `${watermarkPos.top}%`,
            left: `${watermarkPos.left}%`,
          }}
          className="absolute pointer-events-none transition-all duration-1000 z-10 select-none"
        >
          <div className="bg-black/40 backdrop-blur-xs border border-white/10 px-2.5 py-1 rounded-md text-[10px] sm:text-xs text-white/60 font-mono tracking-wider shadow-sm">
            {watermarkText}
          </div>
        </div>
      )}

      {/* Buffering Spinner */}
      {isBuffering && (
        <div className="absolute inset-0 pointer-events-none flex items-center justify-center bg-black/30 backdrop-blur-xs z-10">
          <Loader2 className="w-12 h-12 text-blue-500 animate-spin" />
        </div>
      )}

      {/* Error Overlay */}
      {errorMsg && (
        <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-950/90 p-6 text-center z-30 space-y-3">
          <AlertTriangle className="w-10 h-10 text-amber-500" />
          <h3 className="text-base font-bold text-white">Playback Interrupted</h3>
          <p className="text-xs text-slate-400 max-w-sm">{errorMsg}</p>
          <button
            type="button"
            onClick={handleRetry}
            className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-blue-600 hover:bg-blue-500 text-white transition-all shadow-md"
          >
            <RefreshCw className="w-4 h-4" />
            Retry Playback
          </button>
          {errorDetails && (
            <details className="text-[11px] text-slate-400 max-w-md pt-1">
              <summary className="cursor-pointer hover:text-slate-200 select-none">
                Technical details
              </summary>
              <div className="mt-1.5 px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 font-mono text-[10px] text-slate-300 select-all break-all">
                kind={errorDetails.kind} | code={String(errorDetails.code)} | status={errorDetails.httpStatus ?? 'none'} | host={errorDetails.urlHost ?? 'none'} | ext={errorDetails.urlExt ?? 'none'} | videoId={videoId ?? 'none'}
              </div>
            </details>
          )}
        </div>
      )}

      {/* Center Big Play Button (when paused) */}
      {!isPlaying && !isLoading && !errorMsg && (
        <div
          onClick={togglePlay}
          className="absolute inset-0 flex items-center justify-center cursor-pointer bg-black/20 group-hover:bg-black/30 transition-all z-10"
        >
          <div className="w-16 h-16 rounded-full bg-blue-600/90 text-white flex items-center justify-center pl-1 shadow-xl hover:scale-110 transition-all">
            <Play className="w-8 h-8 fill-current" />
          </div>
        </div>
      )}

      {/* Bottom Gradient Overlay for Controls */}
      <div
        className={`absolute inset-x-0 bottom-0 pt-16 pb-3 px-4 bg-gradient-to-t from-black/90 via-black/50 to-transparent transition-opacity duration-300 z-20 ${
          showControls || !isPlaying ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none'
        }`}
      >
        {/* Seekbar & Thumbnail Preview */}
        <div
          ref={progressBarRef}
          onMouseMove={handleSeekMouseMove}
          onMouseLeave={() => setHoverTime(null)}
          onClick={handleSeekClick}
          onTouchStart={handleTouchSeek}
          onTouchMove={handleTouchSeek}
          className="relative w-full h-3 bg-slate-700/60 rounded-full cursor-pointer mb-3 transition-all py-1 -my-1"
        >
          {/* Buffered Progress */}
          <div
            style={{ width: `${Math.min(100, (currentTime / (duration || 1)) * 100)}%` }}
            className="absolute left-0 top-0 bottom-0 bg-blue-500 rounded-full transition-all"
          />

          {/* Hover Time & Thumbnail Preview Tooltip */}
          {hoverTime !== null && (
            <div
              style={{ left: `${hoverPositionPx}px` }}
              className="absolute bottom-4 -translate-x-1/2 flex flex-col items-center pointer-events-none z-30"
            >
              {activeThumbnail && (
                <div
                  style={{
                    width: '160px',
                    height: '90px',
                    backgroundImage: `url(${activeThumbnail.url})`,
                    backgroundPosition: `-${activeThumbnail.x}px -${activeThumbnail.y}px`,
                    backgroundSize: 'auto',
                  }}
                  className="rounded-lg border border-slate-700 shadow-xl overflow-hidden mb-1 bg-black"
                />
              )}
              <span className="px-2 py-0.5 rounded bg-slate-900/90 border border-slate-800 text-[10px] font-mono font-bold text-white shadow-md">
                {formatTime(hoverTime)}
              </span>
            </div>
          )}
        </div>

        {/* Controls Row */}
        <div className="flex items-center justify-between text-white text-xs font-semibold">
          {/* Left: Play/Pause, Skips, Time */}
          <div className="flex items-center gap-1 sm:gap-2">
            <button
              type="button"
              onClick={togglePlay}
              className="w-10 h-10 sm:w-11 sm:h-11 flex items-center justify-center rounded-xl hover:text-blue-400 hover:bg-white/10 transition-colors"
              title={isPlaying ? 'Pause (Space)' : 'Play (Space)'}
              aria-label={isPlaying ? 'Pause' : 'Play'}
            >
              {isPlaying ? <Pause className="w-5 h-5" /> : <Play className="w-5 h-5 fill-current" />}
            </button>

            <button
              type="button"
              onClick={() => handleSkip(-10)}
              className="w-10 h-10 sm:w-11 sm:h-11 flex items-center justify-center rounded-xl hover:text-blue-400 hover:bg-white/10 transition-colors text-slate-300"
              title="Skip back 10s (J)"
              aria-label="Skip back 10s"
            >
              <RotateCcw className="w-4 h-4" />
            </button>

            <button
              type="button"
              onClick={() => handleSkip(10)}
              className="w-10 h-10 sm:w-11 sm:h-11 flex items-center justify-center rounded-xl hover:text-blue-400 hover:bg-white/10 transition-colors text-slate-300"
              title="Skip forward 10s (L)"
              aria-label="Skip forward 10s"
            >
              <RotateCw className="w-4 h-4" />
            </button>

            {/* Volume control */}
            <div className="hidden sm:flex items-center gap-1.5 group/vol">
              <button type="button" onClick={toggleMute} aria-label={isMuted ? 'Unmute' : 'Mute'} className="w-10 h-10 flex items-center justify-center rounded-xl hover:text-blue-400">
                {isMuted || volume === 0 ? <VolumeX className="w-4 h-4 text-red-400" /> : <Volume2 className="w-4 h-4" />}
              </button>
              <input
                type="range"
                min="0"
                max="1"
                step="0.05"
                value={isMuted ? 0 : volume}
                onChange={(e) => handleVolumeChange(parseFloat(e.target.value))}
                className="w-16 h-1 bg-slate-700 rounded-lg accent-blue-500 cursor-pointer opacity-70 group-hover/vol:opacity-100 transition-opacity"
              />
            </div>

            {/* Timestamps */}
            <span className="font-mono text-[11px] text-slate-300 ml-1">
              {formatTime(currentTime)} / {formatTime(duration)}
            </span>
          </div>

          {/* Right: Quality, Speed, Fullscreen */}
          <div className="flex items-center gap-1 sm:gap-2 relative">
            {/* Speed Selector */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setIsSpeedMenuOpen(!isSpeedMenuOpen);
                  setIsQualityMenuOpen(false);
                }}
                className="min-h-[40px] px-2.5 py-1.5 rounded-xl bg-slate-800/80 hover:bg-slate-700 text-xs font-bold text-slate-200 transition-colors flex items-center justify-center"
                aria-label="Playback speed"
              >
                {playbackSpeed}x
              </button>

              {isSpeedMenuOpen && (
                <div className="absolute bottom-11 right-0 w-28 bg-slate-900 border border-slate-800 rounded-xl shadow-2xl p-1.5 z-30 space-y-0.5">
                  {[0.5, 0.75, 1, 1.25, 1.5, 1.75, 2].map((sp) => (
                    <button
                      key={sp}
                      type="button"
                      onClick={() => changeSpeed(sp)}
                      className={`w-full flex items-center justify-between px-2.5 py-2 rounded text-xs font-semibold transition-colors min-h-[36px] ${
                        playbackSpeed === sp ? 'bg-blue-600 text-white' : 'text-slate-300 hover:bg-slate-800'
                      }`}
                    >
                      <span>{sp}x</span>
                      {playbackSpeed === sp && <Check className="w-3.5 h-3.5" />}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Quality Selector */}
            {qualityLevels.length > 0 && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() => {
                    setIsQualityMenuOpen(!isQualityMenuOpen);
                    setIsSpeedMenuOpen(false);
                  }}
                  className="min-h-[40px] flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-slate-800/80 hover:bg-slate-700 text-xs font-bold text-slate-200 transition-colors"
                  aria-label="Video quality"
                >
                  <Settings className="w-3.5 h-3.5 text-slate-400" />
                  <span>
                    {selectedQuality === -1
                      ? 'Auto'
                      : qualityLevels.find((q) => q.index === selectedQuality)?.label || 'Quality'}
                  </span>
                </button>

                {isQualityMenuOpen && (
                  <div className="absolute bottom-11 right-0 w-36 bg-slate-900 border border-slate-800 rounded-xl shadow-2xl p-1.5 z-30 space-y-0.5">
                    {qualityLevels.map((lvl) => (
                      <button
                        key={lvl.index}
                        type="button"
                        onClick={() => changeQuality(lvl.index)}
                        className={`w-full flex items-center justify-between px-2.5 py-2 rounded text-xs font-semibold transition-colors min-h-[36px] ${
                          selectedQuality === lvl.index ? 'bg-blue-600 text-white' : 'text-slate-300 hover:bg-slate-800'
                        }`}
                      >
                        <span>{lvl.label}</span>
                        {selectedQuality === lvl.index && <Check className="w-3.5 h-3.5" />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Fullscreen Button */}
            <button
              type="button"
              onClick={toggleFullscreen}
              className="w-10 h-10 sm:w-11 sm:h-11 flex items-center justify-center rounded-xl hover:text-blue-400 hover:bg-white/10 transition-colors text-slate-300"
              title="Fullscreen (F)"
              aria-label="Fullscreen"
            >
              {isFullscreen ? <Minimize className="w-5 h-5" /> : <Maximize className="w-5 h-5" />}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
