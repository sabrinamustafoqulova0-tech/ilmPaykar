"""
File storage service using S3/MinIO.
"""

import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

try:
    import boto3
    from botocore.exceptions import ClientError
    BOTO3_AVAILABLE = True
except ImportError:
    boto3 = None
    ClientError = Exception
    BOTO3_AVAILABLE = False
    logger.warning("boto3 not installed, falling back to local storage")


class StorageService:
    """
    S3-compatible storage service for file uploads.
    Works with AWS S3 or MinIO.
    """

    def __init__(self):
        self.endpoint = settings.S3_ENDPOINT
        self.access_key = settings.S3_ACCESS_KEY
        self.secret_key = settings.S3_SECRET_KEY
        self.bucket = settings.S3_BUCKET
        self.region = settings.S3_REGION

        self._client = None

    @property
    def client(self):
        """Lazy-load S3 client."""
        if self._client is None:
            if not BOTO3_AVAILABLE:
                return None

            if not self.access_key or not self.secret_key:
                logger.warning("S3 credentials not configured")
                return None

            self._client = boto3.client(
                "s3",
                endpoint_url=self.endpoint,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
                region_name=self.region,
            )
        return self._client

    async def upload_file(
        self,
        file_content: bytes,
        file_path: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """
        Upload file to storage.

        Args:
            file_content: File bytes
            file_path: Path in bucket (e.g., "messenger/123/file.pdf")
            content_type: MIME type

        Returns:
            Public URL of uploaded file
        """
        if not self.client:
            # Fallback: save locally for development
            return await self._save_locally(file_content, file_path)

        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=file_path,
                Body=file_content,
                ContentType=content_type,
            )

            # Generate URL
            if self.endpoint:
                # MinIO URL
                url = f"{self.endpoint}/{self.bucket}/{file_path}"
            else:
                # AWS S3 URL
                url = f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{file_path}"

            logger.info(f"File uploaded: {file_path}")
            return url

        except ClientError as e:
            logger.warning(f"S3 upload failed ({e}), falling back to local storage")
            return await self._save_locally(file_content, file_path)
        except Exception as e:
            # S3/MinIO unreachable — fall back to local storage
            logger.warning(f"S3 unreachable ({e}), falling back to local storage")
            return await self._save_locally(file_content, file_path)

    async def delete_file(self, file_path: str) -> bool:
        """
        Delete file from storage.

        Args:
            file_path: Path in bucket

        Returns:
            True if deleted
        """
        if not self.client:
            return await self._delete_locally(file_path)

        try:
            self.client.delete_object(
                Bucket=self.bucket,
                Key=file_path,
            )
            logger.info(f"File deleted: {file_path}")
            return True

        except ClientError as e:
            logger.error(f"S3 delete error: {e}")
            return False
        except Exception as e:
            logger.warning(f"S3 unreachable ({e}), trying local delete")
            return await self._delete_locally(file_path)

    async def get_file(self, file_path: str) -> Optional[bytes]:
        """
        Get file from storage.

        Args:
            file_path: Path in bucket

        Returns:
            File bytes or None
        """
        if not self.client:
            return await self._get_locally(file_path)

        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=file_path,
            )
            return response["Body"].read()

        except ClientError as e:
            logger.error(f"S3 get error: {e}")
            return None
        except Exception as e:
            logger.warning(f"S3 unreachable ({e}), trying local file")
            return await self._get_locally(file_path)

    async def get_presigned_url(
        self,
        file_path: str,
        expires_in: int = 3600
    ) -> Optional[str]:
        """
        Generate presigned URL for private file access.

        Args:
            file_path: Path in bucket
            expires_in: URL validity in seconds

        Returns:
            Presigned URL
        """
        if not self.client:
            return None

        try:
            url = self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": file_path},
                ExpiresIn=expires_in,
            )
            return url

        except ClientError as e:
            logger.error(f"S3 presign error: {e}")
            return None

    # Local storage fallback for development

    async def _save_locally(self, file_content: bytes, file_path: str) -> str:
        """Save file locally when S3 is not configured."""
        import os
        from pathlib import Path

        local_dir = Path("/tmp/ilm-storage")
        full_path = local_dir / file_path

        # Create directories
        full_path.parent.mkdir(parents=True, exist_ok=True)

        # Write file
        with open(full_path, "wb") as f:
            f.write(file_content)

        logger.info(f"File saved locally: {full_path}")
        return f"/api/v1/files/{file_path}"

    async def _delete_locally(self, file_path: str) -> bool:
        """Delete local file."""
        import os
        from pathlib import Path

        local_dir = Path("/tmp/ilm-storage")
        full_path = local_dir / file_path

        try:
            if full_path.exists():
                os.remove(full_path)
                return True
        except Exception as e:
            logger.error(f"Local delete error: {e}")

        return False

    async def _get_locally(self, file_path: str) -> Optional[bytes]:
        """Get local file."""
        from pathlib import Path

        local_dir = Path("/tmp/ilm-storage")
        full_path = local_dir / file_path

        try:
            if full_path.exists():
                with open(full_path, "rb") as f:
                    return f.read()
        except Exception as e:
            logger.error(f"Local read error: {e}")

        return None


    # Aliases for backward compatibility
    async def upload_bytes(
        self,
        file_content: bytes,
        file_path: str,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Alias for upload_file."""
        return await self.upload_file(file_content, file_path, content_type)

    async def download_bytes(self, file_path: str) -> Optional[bytes]:
        """Alias for get_file."""
        return await self.get_file(file_path)


# Global storage service instance
storage_service = StorageService()
