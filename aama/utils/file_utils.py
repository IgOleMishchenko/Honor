"""
File utilities for AAMA (Atomic Accreditation Monitor Assistant)
"""

import os
import tempfile
from pathlib import Path
from typing import Optional, BinaryIO
import PyPDF2
from docx import Document as DocxDocument
from PIL import Image
import pandas as pd

def extract_text_from_pdf(file_path: str) -> str:
    """
    Extract text from a PDF file
    """
    text = ""
    try:
        with open(file_path, 'rb') as file:
            reader = PyPDF2.PdfReader(file)
            for page in reader.pages:
                text += page.extract_text() + "\n"
    except Exception as e:
        print(f"Error extracting text from PDF {file_path}: {str(e)}")
    
    return text

def extract_text_from_docx(file_path: str) -> str:
    """
    Extract text from a DOCX file
    """
    try:
        doc = DocxDocument(file_path)
        paragraphs = [p.text for p in doc.paragraphs]
        tables_text = []
        
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text for cell in row.cells]
                tables_text.append("\t".join(row_text))
        
        return "\n".join(paragraphs + tables_text)
    except Exception as e:
        print(f"Error extracting text from DOCX {file_path}: {str(e)}")
        return ""

def extract_text_from_image(file_path: str) -> str:
    """
    Extract text from an image using OCR
    """
    try:
        from pytesseract import image_to_string
        image = Image.open(file_path)
        text = image_to_string(image)
        return text
    except ImportError:
        print("pytesseract not installed, skipping OCR")
        return ""
    except Exception as e:
        print(f"Error extracting text from image {file_path}: {str(e)}")
        return ""

def extract_text_from_xlsx(file_path: str) -> str:
    """
    Extract text from an XLSX file
    """
    try:
        # Read all sheets in the Excel file
        excel_file = pd.ExcelFile(file_path)
        all_text = []
        
        for sheet_name in excel_file.sheet_names:
            df = pd.read_excel(file_path, sheet_name=sheet_name)
            # Convert dataframe to string representation
            text = df.to_string()
            all_text.append(f"Sheet: {sheet_name}\n{text}\n")
        
        return "\n".join(all_text)
    except Exception as e:
        print(f"Error extracting text from XLSX {file_path}: {str(e)}")
        return ""

def extract_text_from_txt(file_path: str) -> str:
    """
    Extract text from a TXT file
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            return file.read()
    except UnicodeDecodeError:
        # Try with different encoding
        try:
            with open(file_path, 'r', encoding='cp1251') as file:
                return file.read()
        except UnicodeDecodeError:
            # If all encodings fail, read as binary and decode with error handling
            with open(file_path, 'rb') as file:
                content = file.read()
                return content.decode('utf-8', errors='ignore')

def get_file_text_content(file_path: str) -> str:
    """
    Extract text content from various file types
    """
    file_extension = Path(file_path).suffix.lower()
    
    if file_extension == '.pdf':
        return extract_text_from_pdf(file_path)
    elif file_extension in ['.docx', '.doc']:
        return extract_text_from_docx(file_path)
    elif file_extension in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff']:
        return extract_text_from_image(file_path)
    elif file_extension in ['.xlsx', '.xls']:
        return extract_text_from_xlsx(file_path)
    elif file_extension == '.txt':
        return extract_text_from_txt(file_path)
    else:
        # For unknown file types, try to read as text
        return extract_text_from_txt(file_path)

def validate_file_type(file_path: str, allowed_extensions: set) -> bool:
    """
    Validate if the file type is allowed
    """
    file_extension = Path(file_path).suffix[1:].lower()  # Remove the dot
    return file_extension in allowed_extensions

def validate_file_size(file_path: str, max_size: int) -> bool:
    """
    Validate if the file size is within the allowed limit
    """
    file_size = Path(file_path).stat().st_size
    return file_size <= max_size

def create_temp_file(content: bytes, prefix: str = "temp_", suffix: str = "") -> str:
    """
    Create a temporary file with the given content
    """
    temp_file = tempfile.NamedTemporaryFile(delete=False, prefix=prefix, suffix=suffix)
    temp_file.write(content)
    temp_file.close()
    return temp_file.name