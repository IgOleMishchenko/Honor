"""
Main API for AAMA (Atomic Accreditation Monitor Assistant)
"""

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from typing import List, Optional
import os

from ..config.settings import settings
from ..database import get_db
from ..core.security import get_current_active_user, get_current_admin_user
from ..models.database import User, Report, AccreditedPerson, Document
from ..services.document_service import DocumentService
from ..core.llm_orchestrator import LLMOrchestrator
from ..agents.compliance_agent import ComplianceAgent
from ..agents.anomaly_detection_agent import AnomalyDetectionAgent
from ..agents.completeness_agent import CompletenessAgent

# Initialize FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Atomic Accreditation Monitor Assistant - AI-powered system for monitoring accredited persons in nuclear certification",
    debug=settings.DEBUG
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify exact origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize core components
llm_orchestrator = LLMOrchestrator()
compliance_agent = ComplianceAgent(llm_orchestrator)
anomaly_detection_agent = AnomalyDetectionAgent(llm_orchestrator)
completeness_agent = CompletenessAgent(llm_orchestrator)

@app.get("/")
def read_root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "description": "Atomic Accreditation Monitor Assistant API"
    }

@app.get("/health")
def health_check():
    return {"status": "healthy", "model_available": True}

# User endpoints
@app.get("/users/me")
def read_users_me(current_user: User = Depends(get_current_active_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "role": current_user.role
    }

# Document management endpoints
@app.post("/documents/upload/")
async def upload_document(
    file: UploadFile = File(...),
    document_type: str = Form(None),
    category: str = Form(None),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Upload a document to the system
    """
    # Validate file type
    allowed_extensions = settings.ALLOWED_EXTENSIONS
    file_ext = os.path.splitext(file.filename)[1][1:].lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type not allowed. Allowed types: {allowed_extensions}"
        )
    
    # Validate file size
    file.file.seek(0, 2)  # Seek to end of file
    file_size = file.file.tell()
    file.file.seek(0)  # Reset file pointer
    
    if file_size > settings.MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large. Maximum size: {settings.MAX_FILE_SIZE} bytes"
        )
    
    # Initialize document service
    document_service = DocumentService(db)
    
    # Save the uploaded file
    file_path = await document_service.save_uploaded_file(file)
    
    # Auto-categorize if not provided
    if not document_type or not category:
        auto_doc_type, auto_category = document_service.categorize_document(file.filename)
        document_type = document_type or auto_doc_type
        category = category or auto_category
    
    # Extract metadata
    metadata = document_service.extract_metadata(file_path, file.filename)
    
    # Create document record
    document = document_service.create_document_record(
        filename=os.path.basename(file_path),
        original_filename=file.filename,
        file_path=file_path,
        document_type=document_type,
        category=category,
        uploaded_by=current_user.id,
        metadata_info=metadata
    )
    
    # Add document to vector database for RAG
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    # Add to vector store for RAG
    llm_orchestrator.add_document(
        content=content,
        metadata={
            "document_id": document.id,
            "document_type": document_type,
            "category": category,
            "uploaded_by": current_user.id
        },
        doc_id=str(document.id)
    )
    
    return {
        "id": document.id,
        "filename": document.original_filename,
        "file_path": document.file_path,
        "document_type": document.document_type,
        "category": document.category,
        "uploaded_by": document.uploaded_by,
        "upload_date": document.upload_date
    }

# Report management endpoints
@app.post("/reports/upload/")
async def upload_report(
    file: UploadFile = File(...),
    accredited_person_id: int = Form(...),
    report_type: str = Form(...),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Upload a report from an accredited person
    """
    # Validate file type
    allowed_extensions = settings.ALLOWED_EXTENSIONS
    file_ext = os.path.splitext(file.filename)[1][1:].lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type not allowed. Allowed types: {allowed_extensions}"
        )
    
    # Initialize document service
    document_service = DocumentService(db)
    
    # Save the uploaded file
    file_path = await document_service.save_uploaded_file(file)
    
    # Process report upload
    report = document_service.process_report_upload(
        file_path=file_path,
        original_filename=file.filename,
        accredited_person_id=accredited_person_id,
        report_type=report_type,
        uploaded_by=current_user.id
    )
    
    return {
        "id": report.id,
        "title": report.title,
        "type": report.type,
        "accredited_person_id": report.accredited_person_id,
        "file_path": report.file_path,
        "submission_date": report.submission_date
    }

# AI analysis endpoints
@app.post("/analyze/compliance")
async def analyze_compliance(
    report_id: int,
    normative_document_ids: List[int],
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Analyze compliance of a report against normative documents
    """
    # Get the report
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    
    # Get normative documents
    normative_docs = db.query(Document).filter(Document.id.in_(normative_document_ids)).all()
    if not normative_docs:
        raise HTTPException(status_code=404, detail="Normative documents not found")
    
    # Read normative document contents
    normative_contents = []
    for doc in normative_docs:
        if os.path.exists(doc.file_path):
            with open(doc.file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                normative_contents.append(content)
    
    # Perform compliance analysis
    result = compliance_agent.check_compliance(report, normative_contents)
    
    # Update report with analysis results
    report.analysis_results = result
    report.is_compliant = result["compliance_status"] == "compliant"
    db.commit()
    
    return result

@app.post("/analyze/anomalies")
async def analyze_anomalies(
    report_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Detect anomalies in a report compared to historical data
    """
    # Get the current report
    current_report = db.query(Report).filter(Report.id == report_id).first()
    if not current_report:
        raise HTTPException(status_code=404, detail="Report not found")
    
    # Get historical reports for the same accredited person
    historical_reports = db.query(Report).filter(
        Report.accredited_person_id == current_report.accredited_person_id,
        Report.id != current_report.id
    ).all()
    
    # Perform anomaly detection
    result = anomaly_detection_agent.detect_anomalies(current_report, historical_reports)
    
    # Update report with anomaly results
    if report.anomalies_found:
        report.anomalies_found.extend(result["anomaly_details"])
    else:
        report.anomalies_found = [result["anomaly_details"]]
    db.commit()
    
    return result

@app.post("/analyze/completeness")
async def analyze_completeness(
    report_id: int,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Check completeness of a report
    """
    # Get the report
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    
    # Perform completeness check
    result = completeness_agent.check_completeness(report)
    
    return result

# Chat with AI endpoint
@app.post("/chat")
async def chat_with_ai(
    query: str,
    current_user: User = Depends(get_current_active_user)
):
    """
    Chat with the AI assistant using RAG
    """
    if not query:
        raise HTTPException(status_code=400, detail="Query cannot be empty")
    
    # Use RAG to get context and generate response
    response = llm_orchestrator.chat_with_rag(query)
    
    return response

# Dashboard endpoints
@app.get("/dashboard/stats")
async def get_dashboard_stats(current_user: User = Depends(get_current_active_user), db: Session = Depends(get_db)):
    """
    Get dashboard statistics
    """
    total_accredited_persons = db.query(AccreditedPerson).count()
    total_reports = db.query(Report).count()
    total_documents = db.query(Document).count()
    
    # Get recent reports
    recent_reports = db.query(Report).order_by(Report.submission_date.desc()).limit(5).all()
    
    # Get compliance stats
    compliant_reports = db.query(Report).filter(Report.is_compliant == True).count()
    non_compliant_reports = db.query(Report).filter(Report.is_compliant == False).count()
    
    return {
        "total_accredited_persons": total_accredited_persons,
        "total_reports": total_reports,
        "total_documents": total_documents,
        "recent_reports": [
            {
                "id": r.id,
                "title": r.title,
                "type": r.type,
                "accredited_person_id": r.accredited_person_id,
                "submission_date": r.submission_date,
                "is_compliant": r.is_compliant
            } for r in recent_reports
        ],
        "compliance_stats": {
            "compliant": compliant_reports,
            "non_compliant": non_compliant_reports
        }
    }

@app.get("/accredited-persons")
async def get_accredited_persons(db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)):
    """
    Get all accredited persons
    """
    accredited_persons = db.query(AccreditedPerson).all()
    return [
        {
            "id": ap.id,
            "name": ap.name,
            "requisites": ap.requisites,
            "accreditation_expiry": ap.accreditation_expiry,
            "activity_types": ap.activity_types,
            "status": ap.status
        } for ap in accredited_persons
    ]