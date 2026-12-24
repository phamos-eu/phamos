# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The PDF of a receipt an employee hands in (phamos/phamos#2298).

Preview, AI reading and DATEV all need a PDF, so a photo becomes a one-page PDF. The content
decides what a file is; its name and the browser's type are not trusted.
"""

import time
from io import BytesIO

from frappe import _
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader

from phamos.accounting.intake import PDF_MAGIC, IntakeError


MAX_MB = 20
MAX_PAGES = 50
IMAGE_FORMATS = ("JPEG", "PNG")
# Checked before the pixels are read: a small file can unpack to gigabytes.
MAX_PIXELS = 100_000_000
# Longest side in the PDF. A4 at 300 dpi is 3508 pixels high.
MAX_SIDE = 3508


def as_receipt_pdf(content):
	"""The content as a PDF. Raises IntakeError with a message for the employee."""
	if not content:
		raise IntakeError(_("The file is empty."))
	if len(content) > MAX_MB * 1024 * 1024:
		raise IntakeError(_("The file is larger than {0} MB.").format(MAX_MB))
	if content[:4] == PDF_MAGIC:
		_check_pdf(content)
		return content
	return _image_to_pdf(content)


def _check_pdf(content):
	try:
		reader = PdfReader(BytesIO(content))
		encrypted = reader.is_encrypted
		pages = 0 if encrypted else len(reader.pages)
	except Exception:
		# pypdf raises many error types on broken files; for the employee they all mean the same
		raise IntakeError(_("The PDF cannot be read. Please save it again and retry.")) from None
	if encrypted:
		raise IntakeError(_("The PDF is protected with a password. Please hand in a copy without one."))
	if pages > MAX_PAGES:
		raise IntakeError(_("The PDF has more than {0} pages.").format(MAX_PAGES))


def _image_to_pdf(content):
	unsupported = _("Please hand in a PDF, JPG or PNG.")
	try:
		image = Image.open(BytesIO(content), formats=IMAGE_FORMATS)
	except (UnidentifiedImageError, Image.DecompressionBombError):
		raise IntakeError(unsupported) from None
	if image.width * image.height > MAX_PIXELS:
		raise IntakeError(_("The picture is too large."))
	try:
		image.thumbnail((MAX_SIDE, MAX_SIDE))  # first: a JPEG is then never unpacked at full size
		image = ImageOps.exif_transpose(image)  # phones store the rotation next to the pixels
		image = image.convert("RGBA")
		page = Image.new("RGB", image.size, "white")
		page.paste(image, mask=image.getchannel("A"))
	except (OSError, ValueError):
		raise IntakeError(_("The picture cannot be read. Please take it again and retry.")) from None
	out = BytesIO()
	# A fixed date: the same photo gives the same PDF, so handing it in twice is noticed.
	page.save(out, "PDF", resolution=300, quality=85, creationDate=time.gmtime(0), modDate=time.gmtime(0))
	return out.getvalue()
