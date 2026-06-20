"""
Storage Service - S3/MinIO file storage.
"""

import asyncio
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Optional, Tuple
import mimetypes

from app.core.config import settings
from app.utils.datetime_utils import utc_now

logger = logging.getLogger(__name__)

# Thread pool for running sync boto3 operations
_executor = ThreadPoolExecutor(max_workers=4)

# Lazy import boto3
try:
    import boto3
    from botocore.exceptions import ClientError
    from botocore.config import Config
    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False
    logger.warning("boto3 not installed, storage service will be disabled")


class StorageService:
    """Service for S3-compatible object storage."""

    def __init__(self):
        self.bucket = settings.S3_BUCKET
        self.client = None

        if not BOTO3_AVAILABLE:
            logger.warning("Storage service disabled - boto3 not available")
            return

        # Configure S3 client
        s3_config = Config(
            signature_version='s3v4',
            s3={'addressing_style': 'path'}
        )

        client_kwargs = {
            'config': s3_config,
            'region_name': settings.S3_REGION,
        }

        if settings.S3_ENDPOINT:
            client_kwargs['endpoint_url'] = settings.S3_ENDPOINT

        if settings.S3_ACCESS_KEY and settings.S3_SECRET_KEY:
            client_kwargs['aws_access_key_id'] = settings.S3_ACCESS_KEY
            client_kwargs['aws_secret_access_key'] = settings.S3_SECRET_KEY

        self.client = boto3.client('s3', **client_kwargs)

    def _generate_key(self, folder: str, filename: str) -> str:
        """Generate unique storage key."""
        ext = filename.rsplit('.', 1)[-1] if '.' in filename else ''
        unique_id = uuid.uuid4().hex[:12]
        date_prefix = utc_now().strftime('%Y/%m')
        safe_name = f"{unique_id}.{ext}" if ext else unique_id
        return f"{folder}/{date_prefix}/{safe_name}"

    def get_upload_url(
        self,
        folder: str,
        filename: str,
        content_type: Optional[str] = None,
        expires_in: int = 3600
    ) -> Tuple[str, str]:
        """
        Generate presigned URL for upload.

        Returns:
            Tuple of (upload_url, storage_key)
        """
        storage_key = self._generate_key(folder, filename)

        if not content_type:
            content_type, _ = mimetypes.guess_type(filename)
            content_type = content_type or 'application/octet-stream'

        if not self.client:
            raise RuntimeError("Storage service not available")

        try:
            url = self.client.generate_presigned_url(
                'put_object',
                Params={
                    'Bucket': self.bucket,
                    'Key': storage_key,
                    'ContentType': content_type,
                },
                ExpiresIn=expires_in
            )
            return url, storage_key
        except Exception as e:
            logger.error(f"Failed to generate upload URL: {e}")
            raise

    def get_download_url(
        self,
        storage_key: str,
        expires_in: int = 3600,
        filename: Optional[str] = None
    ) -> str:
        """Generate presigned URL for download."""
        # Check if file exists locally first
        from pathlib import Path
        local_path = Path("/tmp/ilm-storage") / storage_key
        if local_path.exists():
            return f"/api/v1/files/{storage_key}"

        if not self.client:
            return f"/api/v1/files/{storage_key}"

        params = {
            'Bucket': self.bucket,
            'Key': storage_key,
        }

        if filename:
            params['ResponseContentDisposition'] = f'attachment; filename="{filename}"'

        try:
            url = self.client.generate_presigned_url(
                'get_object',
                Params=params,
                ExpiresIn=expires_in
            )
            return url
        except Exception as e:
            logger.warning(f"S3 presigned URL failed ({e}), using local path")
            return f"/api/v1/files/{storage_key}"

    async def _save_locally(self, file_content: bytes, storage_key: str) -> str:
        """Save file locally when S3 is not available."""
        from pathlib import Path
        local_dir = Path("/tmp/ilm-storage")
        full_path = local_dir / storage_key
        full_path.parent.mkdir(parents=True, exist_ok=True)
        with open(full_path, "wb") as f:
            f.write(file_content)
        logger.info(f"File saved locally: {full_path}")
        return storage_key

    async def upload_file(
        self,
        file_content: bytes,
        folder: str,
        filename: str,
        content_type: Optional[str] = None
    ) -> str:
        """
        Upload file directly.

        Returns:
            Storage key
        """
        storage_key = self._generate_key(folder, filename)

        if not content_type:
            content_type, _ = mimetypes.guess_type(filename)
            content_type = content_type or 'application/octet-stream'

        if not self.client:
            logger.warning("S3 client not available, saving locally")
            return await self._save_locally(file_content, storage_key)

        def _upload():
            self.client.put_object(
                Bucket=self.bucket,
                Key=storage_key,
                Body=file_content,
                ContentType=content_type
            )
            return storage_key

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(_executor, _upload)
        except Exception as e:
            logger.warning(f"S3 upload failed ({e}), falling back to local storage")
            return await self._save_locally(file_content, storage_key)

    async def delete_file(self, storage_key: str) -> bool:
        """Delete file from storage."""
        if not self.client:
            return False

        def _delete():
            self.client.delete_object(
                Bucket=self.bucket,
                Key=storage_key
            )
            return True

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(_executor, _delete)
        except Exception as e:
            logger.error(f"Failed to delete file: {e}")
            return False

    async def get_file_info(self, storage_key: str) -> Optional[dict]:
        """Get file metadata."""
        if not self.client:
            return None

        def _get_info():
            response = self.client.head_object(
                Bucket=self.bucket,
                Key=storage_key
            )
            return {
                'size': response['ContentLength'],
                'content_type': response.get('ContentType'),
                'last_modified': response.get('LastModified'),
            }

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(_executor, _get_info)
        except Exception as e:
            logger.error(f"Failed to get file info for {storage_key}: {e}")
            return None

    def download_file(self, storage_key: str) -> Optional[bytes]:
        """Download file content from storage (S3 first, then local fallback)."""
        # Try local storage first (fallback path)
        local_path = Path("/tmp/ilm-storage") / storage_key
        if local_path.exists():
            try:
                return local_path.read_bytes()
            except Exception as e:
                logger.error(f"Failed to read local file {local_path}: {e}")

        if not self.client:
            return None
        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=storage_key
            )
            return response['Body'].read()
        except Exception as e:
            logger.error(f"Failed to download file {storage_key}: {e}")
            return None

    def download_file_to_path(self, storage_key: str, local_path: str) -> bool:
        """Download file from storage to local path."""
        if not self.client:
            return False
        try:
            self.client.download_file(
                Bucket=self.bucket,
                Key=storage_key,
                Filename=local_path
            )
            return True
        except Exception as e:
            logger.error(f"Failed to download file {storage_key} to {local_path}: {e}")
            return False

    async def copy_file(self, source_key: str, dest_folder: str, filename: str) -> str:
        """Copy file to new location."""
        if not self.client:
            raise RuntimeError("Storage service not available")

        dest_key = self._generate_key(dest_folder, filename)

        def _copy():
            self.client.copy_object(
                Bucket=self.bucket,
                Key=dest_key,
                CopySource={'Bucket': self.bucket, 'Key': source_key}
            )
            return dest_key

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(_executor, _copy)
        except Exception as e:
            logger.error(f"Failed to copy file: {e}")
            raise

    def ensure_bucket_exists(self) -> bool:
        """Create bucket if it doesn't exist."""
        if not self.client:
            return False
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return True
        except Exception as e:
            if hasattr(e, 'response'):
                error_code = e.response.get('Error', {}).get('Code')
                if error_code == '404':
                    try:
                        self.client.create_bucket(Bucket=self.bucket)
                        logger.info(f"Created bucket: {self.bucket}")
                        return True
                    except Exception as ce:
                        logger.error(f"Failed to create bucket: {ce}")
                        return False
            logger.error(f"Bucket check failed: {e}")
            return False


# Singleton instance
storage_service = StorageService()
