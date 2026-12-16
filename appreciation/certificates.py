from io import BytesIO
import textwrap

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def generate_certificate_pdf(certificate, verification_url):
    """Generate a downloadable PDF certificate with THUNAIVAN branding and QR verification."""
    buffer = BytesIO()
    width, height = landscape(A4)
    pdf = canvas.Canvas(buffer, pagesize=landscape(A4))
    pdf.setTitle(f'THUNAIVAN Certificate - {certificate.certificate_id}')

    # Colors matching THUNAIVAN brand palette
    teal_dark = colors.HexColor('#0a4244')
    teal = colors.HexColor('#0f5c5e')
    gold = colors.HexColor('#d97706')
    cream = colors.HexColor('#fffbeb')
    slate = colors.HexColor('#1e293b')
    muted = colors.HexColor('#64748b')

    # Background & Double Ornamental Border
    pdf.setFillColor(colors.white)
    pdf.rect(0, 0, width, height, fill=1, stroke=0)

    pdf.setFillColor(cream)
    pdf.rect(14 * mm, 14 * mm, width - 28 * mm, height - 28 * mm, fill=1, stroke=0)

    pdf.setStrokeColor(teal_dark)
    pdf.setLineWidth(3)
    pdf.rect(12 * mm, 12 * mm, width - 24 * mm, height - 24 * mm, fill=0, stroke=1)

    pdf.setStrokeColor(gold)
    pdf.setLineWidth(1.5)
    pdf.rect(16 * mm, 16 * mm, width - 32 * mm, height - 32 * mm, fill=0, stroke=1)

    # Top Emblem / Logo Circle
    center_x = width / 2
    pdf.setFillColor(teal)
    pdf.circle(center_x, height - 34 * mm, 11 * mm, fill=1, stroke=0)
    pdf.setFillColor(colors.HexColor('#fde68a'))
    pdf.setFont('Helvetica-Bold', 16)
    pdf.drawCentredString(center_x, height - 36.5 * mm, 'T★')

    # Brand Header
    pdf.setFillColor(teal_dark)
    pdf.setFont('Helvetica-Bold', 22)
    pdf.drawCentredString(center_x, height - 52 * mm, 'THUNAIVAN')

    pdf.setFillColor(gold)
    pdf.setFont('Helvetica-Bold', 12)
    pdf.drawCentredString(
        center_x,
        height - 59 * mm,
        'THUNAIVAN STAR - COMMUNITY APPRECIATION AWARD',
    )

    # Subtitle
    pdf.setFillColor(muted)
    pdf.setFont('Helvetica', 11)
    pdf.drawCentredString(
        center_x,
        height - 69 * mm,
        'Presented in proud recognition of kindness, dedication, and community service to',
    )

    # Recipient Name
    pdf.setFillColor(slate)
    pdf.setFont('Helvetica-Bold', 28)
    pdf.drawCentredString(center_x, height - 83 * mm, certificate.recipient_name)

    # Underline under name
    pdf.setStrokeColor(gold)
    pdf.setLineWidth(1)
    pdf.line(center_x - 75 * mm, height - 87 * mm, center_x + 75 * mm, height - 87 * mm)

    # Achievement Level & Title
    pdf.setFillColor(teal)
    pdf.setFont('Helvetica-Bold', 16)
    pdf.drawCentredString(
        center_x,
        height - 98 * mm,
        f'Level {certificate.level.level_number}: {certificate.level.title}',
    )

    # Contribution Breakdown Box
    pdf.setFillColor(colors.white)
    pdf.setStrokeColor(teal)
    pdf.setLineWidth(0.8)
    box_w = 180 * mm
    box_h = 18 * mm
    pdf.roundRect(center_x - box_w / 2, height - 122 * mm, box_w, box_h, 4 * mm, fill=1, stroke=1)

    pdf.setFillColor(slate)
    pdf.setFont('Helvetica-Bold', 11)
    pdf.drawCentredString(
        center_x,
        height - 115 * mm,
        f'Total Verified Contributions: {certificate.total_contributions}   |   '
        f'Free Help: {certificate.free_contributions}   |   '
        f'Paid Help: {certificate.paid_contributions}',
    )

    # Appreciation Message (wrapped)
    pdf.setFillColor(muted)
    pdf.setFont('Helvetica-Oblique', 10.5)
    raw_msg = (
        'Every Help Matters. Every Helper Deserves Appreciation. '
        'Whether Free or Paid, every helping hand strengthens our global community.'
    )
    wrapped = textwrap.wrap(raw_msg, width=85)
    y_text = height - 134 * mm
    for line in wrapped[:3]:
        pdf.drawCentredString(center_x, y_text, line)
        y_text -= 5.5 * mm

    # Footer Metadata (Left)
    left_x = 26 * mm
    pdf.setFillColor(slate)
    pdf.setFont('Helvetica-Bold', 10)
    pdf.drawString(
        left_x,
        36 * mm,
        f'Date of Achievement: {certificate.issued_at.strftime("%B %d, %Y")}',
    )
    pdf.drawString(left_x, 30 * mm, f'Certificate ID: {certificate.certificate_id}')
    pdf.setFont('Helvetica', 8.5)
    pdf.setFillColor(muted)
    pdf.drawString(left_x, 24 * mm, f'Verify authenticity: {verification_url}')

    # QR Code (Right)
    qr = qrcode.QRCode(box_size=4, border=1)
    qr.add_data(verification_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color='#0a4244', back_color='white')
    qr_buffer = BytesIO()
    qr_img.save(qr_buffer, format='PNG')
    qr_buffer.seek(0)

    qr_size = 28 * mm
    pdf.drawImage(
        ImageReader(qr_buffer),
        width - 26 * mm - qr_size,
        22 * mm,
        width=qr_size,
        height=qr_size,
    )

    pdf.showPage()
    pdf.save()
    buffer.seek(0)
    return buffer
