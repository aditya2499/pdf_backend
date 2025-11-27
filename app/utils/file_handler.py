import os
from urllib.parse import urlparse
import uuid
import requests
from werkzeug.utils import secure_filename
from flask import current_app
from pdf2image import convert_from_path

MAX_FILE_SIZE = 10 * 1024 * 1024

def allowed_file(filename):
    """Check if the file extension is allowed"""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']

def save_file(file, user_id):
    """
    Save file to storage and return file information
    Returns: (saved_filename, original_filename, file_path, file_size)
    """
    if not os.path.exists(current_app.config['UPLOAD_PDF_FOLDER']):
        os.makedirs(current_app.config['UPLOAD_PDF_FOLDER'])
    
    # Secure the filename and add user_id and uuid for uniqueness
    original_filename = secure_filename(file.filename)
    file_extension = original_filename.rsplit('.', 1)[1].lower()
    unique_filename = f"{user_id}_{uuid.uuid4().hex}.{file_extension}"
    
    # Create the full file path
    file_path = os.path.join(current_app.config['UPLOAD_PDF_FOLDER'], unique_filename)
    
    # Save the file
    file.save(file_path)
    
    # Get file size
    file_size = os.path.getsize(file_path)
    
    return unique_filename, original_filename, file_path, file_size 


def generate_pdf_thumbnail(pdf_path: str, pdf_file_name: str, dpi: int = 150):
    # Convert the first page of the PDF to an image
    images = convert_from_path(pdf_path, dpi=dpi, first_page=1, last_page=1)

    if not os.path.exists(current_app.config['UPLOAD_THUMBNAIL_FOLDER']):
        os.makedirs(current_app.config['UPLOAD_THUMBNAIL_FOLDER'])

    thumbnail_path = os.path.join(current_app.config['UPLOAD_THUMBNAIL_FOLDER'], f"{pdf_file_name}.jpg")

    # Save the first page as a thumbnail (JPEG or PNG)
    if images:
        images[0].save(thumbnail_path, 'JPEG')
        print(f"Thumbnail saved to {thumbnail_path}")
    else:
        print("No images found in the PDF.")
    
    return thumbnail_path


def test_generate_pdf_thumbnail():
    pdf_path = "/Users/adityabansal/workspace/0xlearn/learnai_backend/storage/pdfs/1_3a9728871fa54953ada72383041e2f33.pdf"
    thumbnail_path = "/Users/adityabansal/workspace/0xlearn/learnai_backend/storage/pdfs/1_3a9728871fa54953ada72383041e2f33.jpg"
    generate_pdf_thumbnail(pdf_path, thumbnail_path)


def is_valid_pdf_url(url):
    try:
        parsed = urlparse(url)
        if not parsed.scheme.startswith("http"):
            return False, "Invalid URL scheme"
        if not parsed.netloc:
            return False, "Invalid URL"

        # if not parsed.path.lower().endswith(".pdf"):
        #     return False, "URL does not end with .pdf"

        head = requests.head(url, allow_redirects=True, timeout=5)
        if "application/pdf" not in head.headers.get("Content-Type", ""):
            return False, "Not a PDF content-type"

        # content_length = head.headers.get("Content-Length")
        # if content_length and int(content_length) > MAX_FILE_SIZE:
        #     return False, "File size exceeds 10 MB"

        return True, None
    except Exception as e:
        return False, str(e)

def is_real_pdf(file_path):
    try:
        with open(file_path, "rb") as f:
            header = f.read(5)
            return header.startswith(b"%PDF-")
    except:
        return False


# create a seesion table,  whenever user upload a new pdf a new session starts. session will be id to identify the pdf, future features like (chat related to pdf, q&a and many more). 