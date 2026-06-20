"""
Email service for sending emails via SMTP.
Supports async sending with templates.
"""

import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from typing import Optional

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings

logger = logging.getLogger(__name__)

# Template directory
TEMPLATES_DIR = Path(__file__).parent.parent / "templates" / "email"

# Jinja2 environment for email templates
_jinja_env: Optional[Environment] = None


def get_jinja_env() -> Environment:
    """Get or create Jinja2 environment for email templates."""
    global _jinja_env
    if _jinja_env is None:
        _jinja_env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
            autoescape=select_autoescape(["html", "xml"]),
        )
    return _jinja_env


class EmailService:
    """
    Async email service using SMTP.

    Usage:
        email_service = EmailService()
        await email_service.send_email(
            to="user@example.com",
            subject="Welcome!",
            template="welcome.html",
            context={"name": "John"}
        )
    """

    def __init__(self):
        self.smtp_host = getattr(settings, "SMTP_HOST", "smtp.gmail.com")
        self.smtp_port = getattr(settings, "SMTP_PORT", 587)
        self.smtp_user = getattr(settings, "SMTP_USER", "")
        self.smtp_password = getattr(settings, "SMTP_PASSWORD", "")
        self.smtp_from = getattr(settings, "SMTP_FROM", "noreply@paykar.tj")
        self.smtp_from_name = getattr(settings, "SMTP_FROM_NAME", "Paykar ILM")
        self.smtp_tls = getattr(settings, "SMTP_TLS", True)

    async def send_email(
        self,
        to: str | list[str],
        subject: str,
        template: Optional[str] = None,
        context: Optional[dict] = None,
        html_content: Optional[str] = None,
        text_content: Optional[str] = None,
        attachments: Optional[list[tuple[str, bytes, str]]] = None,
        cc: Optional[list[str]] = None,
        bcc: Optional[list[str]] = None,
    ) -> bool:
        """
        Send an email.

        Args:
            to: Recipient email address(es)
            subject: Email subject
            template: Template filename (e.g., "welcome.html")
            context: Template context variables
            html_content: Raw HTML content (alternative to template)
            text_content: Plain text content
            attachments: List of (filename, content, mimetype) tuples
            cc: CC recipients
            bcc: BCC recipients

        Returns:
            True if sent successfully, False otherwise
        """
        if not self.smtp_user or not self.smtp_password:
            logger.warning("SMTP not configured, skipping email send")
            return False

        try:
            # Build message
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = f"{self.smtp_from_name} <{self.smtp_from}>"

            # Handle recipients
            if isinstance(to, str):
                to = [to]
            msg["To"] = ", ".join(to)

            if cc:
                msg["Cc"] = ", ".join(cc)

            all_recipients = to + (cc or []) + (bcc or [])

            # Render template or use provided content
            if template:
                env = get_jinja_env()
                tmpl = env.get_template(template)
                html_content = tmpl.render(**(context or {}))

            # Add text part
            if text_content:
                msg.attach(MIMEText(text_content, "plain", "utf-8"))

            # Add HTML part
            if html_content:
                msg.attach(MIMEText(html_content, "html", "utf-8"))

            # Add attachments
            if attachments:
                for filename, content, mimetype in attachments:
                    main_type, sub_type = mimetype.split("/", 1)
                    part = MIMEBase(main_type, sub_type)
                    part.set_payload(content)
                    encoders.encode_base64(part)
                    part.add_header(
                        "Content-Disposition",
                        f"attachment; filename={filename}"
                    )
                    msg.attach(part)

            # Send email
            await aiosmtplib.send(
                msg,
                hostname=self.smtp_host,
                port=self.smtp_port,
                username=self.smtp_user,
                password=self.smtp_password,
                start_tls=self.smtp_tls,
                recipients=all_recipients,
            )

            logger.info(f"Email sent successfully to {to}")
            return True

        except Exception as e:
            logger.error(f"Failed to send email to {to}: {e}")
            return False

    async def send_welcome_email(self, to: str, name: str, login_url: str) -> bool:
        """Send welcome email to new user."""
        return await self.send_email(
            to=to,
            subject="Добро пожаловать в Paykar ILM!",
            template="welcome.html",
            context={
                "name": name,
                "login_url": login_url,
                "company_name": "Paykar",
            }
        )

    async def send_password_reset(self, to: str, name: str, reset_url: str) -> bool:
        """Send password reset email."""
        return await self.send_email(
            to=to,
            subject="Сброс пароля - Paykar ILM",
            template="password_reset.html",
            context={
                "name": name,
                "reset_url": reset_url,
                "expires_in": "1 час",
            }
        )

    async def send_course_assigned(
        self,
        to: str,
        name: str,
        course_title: str,
        course_url: str,
        deadline: Optional[str] = None,
    ) -> bool:
        """Send course assignment notification."""
        return await self.send_email(
            to=to,
            subject=f"Вам назначен курс: {course_title}",
            template="course_assigned.html",
            context={
                "name": name,
                "course_title": course_title,
                "course_url": course_url,
                "deadline": deadline,
            }
        )

    async def send_deadline_reminder(
        self,
        to: str,
        name: str,
        course_title: str,
        course_url: str,
        days_left: int,
    ) -> bool:
        """Send deadline reminder email."""
        subject = f"Напоминание: {days_left} дн. до дедлайна - {course_title}"
        if days_left == 1:
            subject = f"Срочно: завтра дедлайн - {course_title}"
        elif days_left == 0:
            subject = f"Сегодня дедлайн - {course_title}"

        return await self.send_email(
            to=to,
            subject=subject,
            template="deadline_reminder.html",
            context={
                "name": name,
                "course_title": course_title,
                "course_url": course_url,
                "days_left": days_left,
            }
        )

    async def send_certificate(
        self,
        to: str,
        name: str,
        course_title: str,
        certificate_pdf: bytes,
        download_url: str,
    ) -> bool:
        """Send certificate email with PDF attachment."""
        return await self.send_email(
            to=to,
            subject=f"Поздравляем! Сертификат: {course_title}",
            template="certificate.html",
            context={
                "name": name,
                "course_title": course_title,
                "download_url": download_url,
            },
            attachments=[
                (f"certificate_{course_title}.pdf", certificate_pdf, "application/pdf")
            ]
        )

    async def send_export_ready(
        self,
        to: str,
        name: str,
        export_type: str,
        download_url: str,
        expires_at: str,
    ) -> bool:
        """Send export ready notification."""
        return await self.send_email(
            to=to,
            subject=f"Экспорт готов: {export_type}",
            template="export_ready.html",
            context={
                "name": name,
                "export_type": export_type,
                "download_url": download_url,
                "expires_at": expires_at,
            }
        )


# Global email service instance
email_service = EmailService()
