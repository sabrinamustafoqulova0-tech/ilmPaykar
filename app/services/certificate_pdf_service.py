"""
Certificate PDF generation service.
Uses WeasyPrint for HTML to PDF conversion with QR codes.
Supports custom templates with background images.
"""

import io
import logging
from datetime import date
from pathlib import Path
from typing import Optional, Dict, Any
import base64

import qrcode
from jinja2 import Environment, FileSystemLoader, BaseLoader

from app.core.config import settings

logger = logging.getLogger(__name__)

# Template directory
TEMPLATES_DIR = Path(__file__).parent.parent / "templates" / "certificates"

# Jinja2 environment
_jinja_env: Optional[Environment] = None


def get_jinja_env() -> Environment:
    """Get Jinja2 environment for certificate templates."""
    global _jinja_env
    if _jinja_env is None:
        _jinja_env = Environment(
            loader=FileSystemLoader(str(TEMPLATES_DIR)),
        )
    return _jinja_env


def generate_qr_code(data: str, size: int = 10) -> str:
    """
    Generate QR code and return as base64 data URI.

    Args:
        data: Data to encode in QR code
        size: Box size for QR code

    Returns:
        Base64 data URI for the QR code image
    """
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=size,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")

    # Convert to base64
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    img_data = base64.b64encode(buffer.getvalue()).decode("utf-8")

    return f"data:image/png;base64,{img_data}"


def generate_custom_template_html(
    background_url: str,
    orientation: str,
    width_mm: int,
    height_mm: int,
    settings: Optional[Dict[str, Any]],
    certificate_number: str,
    user_name: str,
    course_title: str,
    completion_date: str,
    valid_until: Optional[str],
    verify_url: str,
    qr_code: str,
    issuer_name: str,
) -> str:
    """Generate HTML for custom template with background image."""

    # Default settings
    qr_x = settings.get("qr_x_mm", 15) if settings else 15
    qr_y = settings.get("qr_y_mm", 170) if settings else 170
    qr_size = settings.get("qr_size_mm", 25) if settings else 25
    show_qr = settings.get("show_qr", True) if settings else True

    primary_color = settings.get("primary_color", "#1a365d") if settings else "#1a365d"
    secondary_color = settings.get("secondary_color", "#c6a94a") if settings else "#c6a94a"
    text_color = settings.get("text_color", "#4a5568") if settings else "#4a5568"

    # Text positions from settings
    def get_text_style(key: str, default_y: float, default_size: int = 24) -> dict:
        if settings and key in settings and settings[key]:
            pos = settings[key]
            return {
                "x": pos.get("x_mm", width_mm / 2),
                "y": pos.get("y_mm", default_y),
                "size": pos.get("font_size", default_size),
                "color": pos.get("font_color", text_color),
                "weight": pos.get("font_weight", "normal"),
                "align": pos.get("text_align", "center"),
            }
        return {
            "x": width_mm / 2,
            "y": default_y,
            "size": default_size,
            "color": text_color,
            "weight": "normal",
            "align": "center",
        }

    title_style = get_text_style("title_position", 50, 36)
    recipient_style = get_text_style("recipient_position", 90, 28)
    course_style = get_text_style("course_title_position", 120, 18)
    date_style = get_text_style("date_position", 150, 12)
    cert_num_style = get_text_style("cert_number_position", 165, 10)

    html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Сертификат - {certificate_number}</title>
    <style>
        @page {{
            size: {width_mm}mm {height_mm}mm;
            margin: 0;
        }}

        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        body {{
            font-family: 'DejaVu Sans', 'Arial', sans-serif;
            width: {width_mm}mm;
            height: {height_mm}mm;
            background-image: url('{background_url}');
            background-size: cover;
            background-position: center;
            background-repeat: no-repeat;
            position: relative;
        }}

        .certificate {{
            width: 100%;
            height: 100%;
            position: relative;
        }}

        .title {{
            position: absolute;
            left: {title_style['x']}mm;
            top: {title_style['y']}mm;
            transform: translateX(-50%);
            font-size: {title_style['size']}pt;
            font-weight: {title_style['weight']};
            color: {title_style['color']};
            text-transform: uppercase;
            letter-spacing: 5px;
        }}

        .recipient {{
            position: absolute;
            left: {recipient_style['x']}mm;
            top: {recipient_style['y']}mm;
            transform: translateX(-50%);
            font-size: {recipient_style['size']}pt;
            font-weight: bold;
            color: {recipient_style['color']};
            border-bottom: 2px solid {secondary_color};
            padding-bottom: 3mm;
        }}

        .course-title {{
            position: absolute;
            left: {course_style['x']}mm;
            top: {course_style['y']}mm;
            transform: translateX(-50%);
            font-size: {course_style['size']}pt;
            font-weight: bold;
            color: {course_style['color']};
            text-align: center;
            max-width: 80%;
        }}

        .date {{
            position: absolute;
            left: {date_style['x']}mm;
            top: {date_style['y']}mm;
            transform: translateX(-50%);
            font-size: {date_style['size']}pt;
            color: {date_style['color']};
        }}

        .certificate-number {{
            position: absolute;
            left: {cert_num_style['x']}mm;
            top: {cert_num_style['y']}mm;
            transform: translateX(-50%);
            font-size: {cert_num_style['size']}pt;
            color: {cert_num_style['color']};
        }}

        .qr-section {{
            position: absolute;
            left: {qr_x}mm;
            top: {qr_y}mm;
        }}

        .qr-code {{
            width: {qr_size}mm;
            height: {qr_size}mm;
        }}

        .qr-label {{
            font-size: 8pt;
            color: {text_color};
            margin-top: 2mm;
        }}
    </style>
</head>
<body>
    <div class="certificate">
        <div class="title">Сертификат</div>
        <div class="recipient">{user_name}</div>
        <div class="course-title">{course_title}</div>
        <div class="date">{completion_date}</div>
        <div class="certificate-number">{certificate_number}</div>
        """

    if show_qr:
        html += f"""
        <div class="qr-section">
            <img src="{qr_code}" class="qr-code" alt="QR Code">
            <div class="qr-label">Проверить</div>
        </div>
        """

    if valid_until:
        validity_y = cert_num_style['y'] + 8
        html += f"""
        <div style="position: absolute; left: {width_mm / 2}mm; top: {validity_y}mm; transform: translateX(-50%); font-size: 10pt; color: {text_color};">
            Действителен до: {valid_until}
        </div>
        """

    html += """
    </div>
</body>
</html>"""

    return html


class CertificatePDFService:
    """Service for generating certificate PDFs."""

    def __init__(self):
        self.frontend_url = getattr(settings, "FRONTEND_URL", "https://ilm.paykar.tj")

    def generate_certificate_pdf(
        self,
        certificate_number: str,
        user_name: str,
        course_title: str,
        completion_date: date,
        valid_until: Optional[date] = None,
        verification_code: Optional[str] = None,
        issuer_name: str = "Paykar",
        certificate_type: str = "course",
        background_url: Optional[str] = None,
        template_settings: Optional[Dict[str, Any]] = None,
        orientation: str = "landscape",
        width_mm: int = 297,
        height_mm: int = 210,
    ) -> bytes:
        """
        Generate certificate PDF.

        Args:
            certificate_number: Unique certificate number
            user_name: Recipient's full name
            course_title: Course or program title
            completion_date: Date of completion
            valid_until: Optional expiration date
            verification_code: Verification code for QR
            issuer_name: Name of issuing organization
            certificate_type: Type of certificate (course, learning_path)
            background_url: URL of custom background image
            template_settings: Custom template settings dict
            orientation: Page orientation (landscape/portrait)
            width_mm: Page width in mm
            height_mm: Page height in mm

        Returns:
            PDF file as bytes
        """
        try:
            from weasyprint import HTML
        except ImportError:
            logger.error("WeasyPrint not installed. Install with: pip install weasyprint")
            raise RuntimeError("PDF generation not available")

        # Generate verification URL and QR code
        verify_url = f"{self.frontend_url}/verify/{certificate_number}"
        if verification_code:
            verify_url += f"?code={verification_code}"

        qr_data_uri = generate_qr_code(verify_url)

        # Format dates
        completion_date_str = completion_date.strftime("%d.%m.%Y")
        valid_until_str = valid_until.strftime("%d.%m.%Y") if valid_until else None

        # Use custom template with background if provided
        if background_url:
            html_content = generate_custom_template_html(
                background_url=background_url,
                orientation=orientation,
                width_mm=width_mm,
                height_mm=height_mm,
                settings=template_settings,
                certificate_number=certificate_number,
                user_name=user_name,
                course_title=course_title,
                completion_date=completion_date_str,
                valid_until=valid_until_str,
                verify_url=verify_url,
                qr_code=qr_data_uri,
                issuer_name=issuer_name,
            )
        else:
            # Use file-based template
            template_name = f"certificate_{certificate_type}.html"
            env = get_jinja_env()

            try:
                template = env.get_template(template_name)
            except Exception as e:
                logger.warning(f"Failed to load template {template_name}: {e}, using default")
                template = env.get_template("certificate_default.html")

            # Render HTML
            html_content = template.render(
                certificate_number=certificate_number,
                user_name=user_name,
                course_title=course_title,
                completion_date=completion_date_str,
                valid_until=valid_until_str,
                verify_url=verify_url,
                qr_code=qr_data_uri,
                issuer_name=issuer_name,
                year=date.today().year,
            )

        # Generate PDF
        html = HTML(string=html_content, base_url=str(TEMPLATES_DIR))
        pdf_bytes = html.write_pdf()

        return pdf_bytes

    def preview_template(
        self,
        background_url: Optional[str] = None,
        template_settings: Optional[Dict[str, Any]] = None,
        orientation: str = "landscape",
        width_mm: int = 297,
        height_mm: int = 210,
        user_name: str = "Иванов Иван Иванович",
        course_title: str = "Пример курса обучения",
        completion_date: Optional[date] = None,
        valid_until: Optional[date] = None,
    ) -> bytes:
        """Generate a preview PDF with sample data."""
        if completion_date is None:
            completion_date = date.today()

        return self.generate_certificate_pdf(
            certificate_number="CERT-PREVIEW-SAMPLE",
            user_name=user_name,
            course_title=course_title,
            completion_date=completion_date,
            valid_until=valid_until,
            verification_code="PREVIEW",
            certificate_type="course",
            background_url=background_url,
            template_settings=template_settings,
            orientation=orientation,
            width_mm=width_mm,
            height_mm=height_mm,
        )

    def generate_course_certificate(
        self,
        certificate_number: str,
        user_name: str,
        course_title: str,
        completion_date: date,
        verification_code: Optional[str] = None,
    ) -> bytes:
        """Generate course completion certificate."""
        return self.generate_certificate_pdf(
            certificate_number=certificate_number,
            user_name=user_name,
            course_title=course_title,
            completion_date=completion_date,
            verification_code=verification_code,
            certificate_type="course",
        )

# Global service instance
certificate_pdf_service = CertificatePDFService()
