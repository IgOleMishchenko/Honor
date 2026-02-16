"""
Document Service for AAMA (Atomic Accreditation Monitor Assistant)
Handles document management, parsing, and storage
"""

import os
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime
from sqlalchemy.orm import Session
from fastapi import UploadFile, HTTPException
from ..models.database import Document, Report, AccreditedPerson
from ..config.settings import settings

class DocumentService:
    def __init__(self, db: Session):
        self.db = db

    async def save_uploaded_file(self, file: UploadFile, upload_dir: str = "uploads") -> str:
        """
        Save an uploaded file to the designated directory
        """
        # Create upload directory if it doesn't exist
        upload_path = Path(upload_dir)
        upload_path.mkdir(parents=True, exist_ok=True)
        
        # Generate unique filename
        file_extension = Path(file.filename).suffix
        unique_filename = f"{uuid.uuid4()}{file_extension}"
        file_path = upload_path / unique_filename
        
        # Save the file
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        return str(file_path)

    def extract_metadata(self, file_path: str, original_filename: str) -> Dict[str, Any]:
        """
        Extract metadata from a document file
        """
        path = Path(file_path)
        
        metadata = {
            "original_filename": original_filename,
            "file_size": path.stat().st_size,
            "mime_type": self._get_mime_type(path.suffix),
            "upload_timestamp": datetime.utcnow().isoformat(),
            "file_extension": path.suffix
        }
        
        # Additional metadata extraction would go here based on file type
        # For example, using libraries like PyPDF2 for PDFs, python-docx for DOCX, etc.
        
        return metadata

    def _get_mime_type(self, extension: str) -> str:
        """
        Get MIME type based on file extension
        """
        mime_types = {
            ".pdf": "application/pdf",
            ".doc": "application/msword",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xls": "application/vnd.ms-excel",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".txt": "text/plain",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg"
        }
        
        return mime_types.get(extension.lower(), "application/octet-stream")

    def create_document_record(
        self, 
        filename: str, 
        original_filename: str, 
        file_path: str, 
        document_type: str, 
        category: str, 
        uploaded_by: int,
        metadata_info: Optional[Dict[str, Any]] = None
    ) -> Document:
        """
        Create a document record in the database
        """
        document = Document(
            filename=filename,
            original_filename=original_filename,
            file_path=file_path,
            file_size=Path(file_path).stat().st_size if Path(file_path).exists() else 0,
            mime_type=self._get_mime_type(Path(file_path).suffix),
            document_type=document_type,
            category=category,
            metadata_info=metadata_info or {},
            uploaded_by=uploaded_by
        )
        
        self.db.add(document)
        self.db.commit()
        self.db.refresh(document)
        
        return document

    def categorize_document(self, filename: str, content_preview: str = "") -> tuple[str, str]:
        """
        Categorize a document based on its name and content
        """
        filename_lower = filename.lower()
        
        # Determine document type
        if any(keyword in filename_lower for keyword in ['report', 'отчет']):
            doc_type = "report"
        elif any(keyword in filename_lower for keyword in ['normative', 'standard', 'gost', 'стандарт', 'норматив']):
            doc_type = "normative"
        elif any(keyword in filename_lower for keyword in ['certificate', 'сертификат']):
            doc_type = "certificate"
        elif any(keyword in filename_lower for keyword in ['license', 'лицензия']):
            doc_type = "license"
        elif any(keyword in filename_lower for keyword in ['protocol', 'протокол']):
            doc_type = "protocol"
        else:
            doc_type = "other"
        
        # Determine category
        if any(keyword in filename_lower for keyword in ['accredit', 'аккредит']):
            category = "accreditation"
        elif any(keyword in filename_lower for keyword in ['certificat', 'сертиф']):
            category = "certification"
        elif any(keyword in filename_lower for keyword in ['normative', 'standard', 'gost', 'стандарт', 'норматив']):
            category = "normative_docs"
        elif any(keyword in filename_lower for keyword in ['safety', 'nuclear', 'atomic', 'безопасн', 'ядерн']):
            category = "nuclear_safety"
        else:
            category = "general"
        
        return doc_type, category

    def process_report_upload(
        self,
        file_path: str,
        original_filename: str,
        accredited_person_id: int,
        report_type: str,
        uploaded_by: int
    ) -> Report:
        """
        Process a report upload and create a report record
        """
        # Extract metadata
        metadata = self.extract_metadata(file_path, original_filename)
        
        # Create report record
        report = Report(
            accredited_person_id=accredited_person_id,
            title=Path(original_filename).stem,
            type=report_type,
            file_path=file_path,
            metadata_info=metadata,
            submission_date=datetime.utcnow()
        )
        
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)
        
        return report

    def get_document_by_id(self, document_id: int) -> Optional[Document]:
        """
        Retrieve a document by its ID
        """
        return self.db.query(Document).filter(Document.id == document_id).first()

    def get_documents_by_category(self, category: str, limit: int = 100) -> List[Document]:
        """
        Retrieve documents by category
        """
        return self.db.query(Document).filter(Document.category == category).limit(limit).all()

    def get_documents_by_type(self, document_type: str, limit: int = 100) -> List[Document]:
        """
        Retrieve documents by type
        """
        return self.db.query(Document).filter(Document.document_type == document_type).limit(limit).all()

    def update_document_index_status(self, document_id: int, indexed: bool):
        """
        Update the vector index status of a document
        """
        document = self.get_document_by_id(document_id)
        if document:
            document.vector_indexed = indexed
            document.indexed_at = datetime.utcnow() if indexed else None
            self.db.commit()