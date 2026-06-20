"""
Media processing Celery tasks - video thumbnails, duration extraction.
"""

import logging
import os
import tempfile
from typing import Optional, Tuple

from app.core.celery_app import celery_app

logger = logging.getLogger(__name__)

# Lazy imports for ffmpeg
try:
    import ffmpeg
    FFMPEG_AVAILABLE = True
except ImportError:
    FFMPEG_AVAILABLE = False
    logger.warning("ffmpeg-python not installed, video processing will be disabled")

try:
    from PIL import Image
    PILLOW_AVAILABLE = True
except ImportError:
    PILLOW_AVAILABLE = False
    logger.warning("Pillow not installed, image processing will be disabled")


def get_video_duration(video_path: str) -> Optional[int]:
    """
    Extract video duration in seconds using ffprobe.

    Args:
        video_path: Path to video file

    Returns:
        Duration in seconds, or None if extraction fails
    """
    if not FFMPEG_AVAILABLE:
        logger.warning("ffmpeg not available, cannot extract duration")
        return None

    try:
        probe = ffmpeg.probe(video_path)
        duration = float(probe['format']['duration'])
        return int(duration)
    except Exception as e:
        logger.error(f"Failed to extract video duration: {e}")
        return None


def get_video_metadata(video_path: str) -> dict:
    """
    Extract video metadata using ffprobe.

    Returns:
        dict with duration, width, height, codec, fps
    """
    if not FFMPEG_AVAILABLE:
        return {}

    try:
        probe = ffmpeg.probe(video_path)
        format_info = probe.get('format', {})
        video_stream = next(
            (s for s in probe.get('streams', []) if s['codec_type'] == 'video'),
            {}
        )

        # Calculate FPS from avg_frame_rate (e.g., "30/1")
        fps = None
        if 'avg_frame_rate' in video_stream:
            try:
                num, den = video_stream['avg_frame_rate'].split('/')
                if int(den) != 0:
                    fps = round(int(num) / int(den), 2)
            except (ValueError, ZeroDivisionError):
                pass

        return {
            'duration': int(float(format_info.get('duration', 0))),
            'width': video_stream.get('width'),
            'height': video_stream.get('height'),
            'codec': video_stream.get('codec_name'),
            'fps': fps,
            'bitrate': int(format_info.get('bit_rate', 0)),
        }
    except Exception as e:
        logger.error(f"Failed to extract video metadata: {e}")
        return {}


def generate_thumbnail(
    video_path: str,
    output_path: str,
    timestamp_percent: float = 0.1,
    size: Tuple[int, int] = (640, 360)
) -> bool:
    """
    Generate thumbnail from video at specified position.

    Args:
        video_path: Path to video file
        output_path: Path for output thumbnail (jpg)
        timestamp_percent: Position in video (0.0-1.0), default 10%
        size: Thumbnail size (width, height)

    Returns:
        True if successful, False otherwise
    """
    if not FFMPEG_AVAILABLE:
        logger.warning("ffmpeg not available, cannot generate thumbnail")
        return False

    try:
        # Get video duration first
        probe = ffmpeg.probe(video_path)
        duration = float(probe['format']['duration'])
        timestamp = duration * timestamp_percent

        # Generate thumbnail using ffmpeg
        (
            ffmpeg
            .input(video_path, ss=timestamp)
            .filter('scale', size[0], size[1])
            .output(output_path, vframes=1, format='image2', vcodec='mjpeg')
            .overwrite_output()
            .run(capture_stdout=True, capture_stderr=True)
        )

        # Verify file was created
        if os.path.exists(output_path) and os.path.getsize(output_path) > 0:
            return True
        return False

    except Exception as e:
        logger.error(f"Failed to generate thumbnail: {e}")
        return False


@celery_app.task(
    name="app.tasks.media.process_video",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def process_video(
    self,
    content_id: int,
    storage_key: str
):
    """
    Process video file - extract duration and generate thumbnail.

    Args:
        content_id: ContentBankItem ID
        storage_key: S3 storage key for the video
    """
    from app.services.storage_service import storage_service
    from app.core.database import get_sync_session
    from app.models.course import ContentBankItem
    from sqlmodel import select
    import json

    logger.info(f"Processing video content_id={content_id}, storage_key={storage_key}")

    # Create temporary directory for processing
    with tempfile.TemporaryDirectory() as temp_dir:
        video_path = os.path.join(temp_dir, "video.mp4")
        thumbnail_path = os.path.join(temp_dir, "thumbnail.jpg")

        try:
            # Download video from S3
            logger.info(f"Downloading video from S3: {storage_key}")
            success = storage_service.download_file_to_path(storage_key, video_path)

            if not success:
                raise Exception(f"Failed to download video from S3: {storage_key}")

            # Extract video metadata
            logger.info("Extracting video metadata")
            metadata = get_video_metadata(video_path)
            duration = metadata.get('duration')

            # Generate thumbnail
            thumbnail_url = None
            logger.info("Generating thumbnail")
            if generate_thumbnail(video_path, thumbnail_path):
                # Upload thumbnail to S3
                with open(thumbnail_path, 'rb') as f:
                    thumbnail_content = f.read()

                # Generate thumbnail key based on video key
                thumbnail_key = storage_key.rsplit('.', 1)[0] + '_thumb.jpg'
                try:
                    # Use synchronous upload
                    storage_service.client.put_object(
                        Bucket=storage_service.bucket,
                        Key=thumbnail_key,
                        Body=thumbnail_content,
                        ContentType='image/jpeg'
                    )
                    # Generate public URL for thumbnail
                    thumbnail_url = storage_service.get_download_url(thumbnail_key, expires_in=86400 * 365)
                    logger.info(f"Thumbnail uploaded: {thumbnail_key}")
                except Exception as e:
                    logger.error(f"Failed to upload thumbnail: {e}")

            # Update ContentBankItem in database
            with get_sync_session() as session:
                result = session.execute(
                    select(ContentBankItem).where(ContentBankItem.id == content_id)
                )
                item = result.scalar_one_or_none()

                if item:
                    item.duration_seconds = duration
                    if thumbnail_url:
                        item.thumbnail_url = thumbnail_url

                    # Store additional metadata
                    if metadata:
                        existing_meta = json.loads(item.metadata_json) if item.metadata_json else {}
                        existing_meta.update({
                            'video_width': metadata.get('width'),
                            'video_height': metadata.get('height'),
                            'video_codec': metadata.get('codec'),
                            'video_fps': metadata.get('fps'),
                            'video_bitrate': metadata.get('bitrate'),
                        })
                        item.metadata_json = json.dumps(existing_meta)

                    item.status = "ready"
                    session.add(item)
                    session.commit()
                    logger.info(f"Updated ContentBankItem {content_id}: duration={duration}s, thumbnail={bool(thumbnail_url)}")

            return {
                "content_id": content_id,
                "status": "completed",
                "duration_seconds": duration,
                "thumbnail_generated": thumbnail_url is not None,
            }

        except Exception as exc:
            logger.error(f"Video processing failed for content_id={content_id}: {exc}")

            # Update status to error in database
            try:
                with get_sync_session() as session:
                    result = session.execute(
                        select(ContentBankItem).where(ContentBankItem.id == content_id)
                    )
                    item = result.scalar_one_or_none()
                    if item:
                        item.status = "error"
                        item.error_message = str(exc)[:500]
                        session.add(item)
                        session.commit()
            except Exception as db_exc:
                logger.error(f"Failed to update error status: {db_exc}")

            raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.media.extract_video_duration",
    bind=True,
    max_retries=2,
)
def extract_video_duration(self, content_id: int, storage_key: str) -> Optional[int]:
    """
    Simple task to just extract video duration without thumbnail generation.

    Args:
        content_id: ContentBankItem ID
        storage_key: S3 storage key for the video

    Returns:
        Duration in seconds
    """
    from app.services.storage_service import storage_service

    with tempfile.TemporaryDirectory() as temp_dir:
        video_path = os.path.join(temp_dir, "video.mp4")

        try:
            success = storage_service.download_file_to_path(storage_key, video_path)
            if not success:
                raise Exception("Failed to download video")

            duration = get_video_duration(video_path)
            return duration

        except Exception as exc:
            logger.error(f"Duration extraction failed for content_id={content_id}: {exc}")
            raise self.retry(exc=exc)
