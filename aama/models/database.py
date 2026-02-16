"""
Database models for AAMA (Atomic Accreditation Monitor Assistant)
"""

from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, ForeignKey, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime
import enum

Base = declarative_base()

class UserRole(str, enum.Enum):
    ADMIN = "admin"
    EXPERT = "expert"
    MANAGER = "manager"
    ADMINISTRATOR = "administrator"

class AccreditedPerson(Base):
    __tablename__ = "accredited_persons"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    requisites = Column(Text)  # реквизиты
    accreditation_date = Column(DateTime)
    accreditation_expiry = Column(DateTime)  # срок аккредитации
    activity_types = Column(JSON)  # виды деятельности
    status = Column(String(50))  # статус аккредитации
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationship to reports
    reports = relationship("Report", back_populates="accredited_person")


class ReportType(str, enum.Enum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"
    EXTRAORDINARY = "extraordinary"
    INCIDENT = "incident"


class Report(Base):
    __tablename__ = "reports"
    
    id = Column(Integer, primary_key=True, index=True)
    accredited_person_id = Column(Integer, ForeignKey("accredited_persons.id"), nullable=False)
    title = Column(String(255), nullable=False)
    type = Column(String(50), nullable=False)  # тип отчета
    submission_date = Column(DateTime)
    due_date = Column(DateTime)  # срок сдачи
    file_path = Column(String(500))  # путь к файлу
    metadata_info = Column(JSON)  # метаданные документа
    analysis_results = Column(JSON)  # результаты анализа ИИ
    is_compliant = Column(Boolean)  # соответствует ли нормам
    anomalies_found = Column(JSON)  # найденные аномалии
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationship to accredited person
    accredited_person = relationship("AccreditedPerson", back_populates="reports")


class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, index=True, nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False)  # роль пользователя
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime)
    
    # Relationships
    sessions = relationship("Session", back_populates="user")
    ai_interactions = relationship("AIInteraction", back_populates="user")


class Session(Base):
    __tablename__ = "sessions"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    session_token = Column(String(255), unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_active = Column(Boolean, default=True)
    
    # Relationship to user
    user = relationship("User", back_populates="sessions")


class Document(Base):
    __tablename__ = "documents"
    
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size = Column(Integer)
    mime_type = Column(String(100))
    document_type = Column(String(100))  # тип документа (normative, report, etc.)
    category = Column(String(100))  # категория (accreditation, certification, normative_docs)
    metadata_info = Column(JSON)  # метаданные документа
    uploaded_by = Column(Integer, ForeignKey("users.id"))
    upload_date = Column(DateTime, default=datetime.utcnow)
    vector_indexed = Column(Boolean, default=False)  # проиндексирован ли в векторной БД
    indexed_at = Column(DateTime)
    
    # Relationship to user
    user = relationship("User")


class AIInteraction(Base):
    __tablename__ = "ai_interactions"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    query = Column(Text, nullable=False)  # запрос пользователя
    response = Column(Text, nullable=False)  # ответ ИИ
    context_used = Column(JSON)  # используемый контекст из RAG
    model_used = Column(String(100))  # использованная модель
    tokens_used = Column(Integer)  # количество использованных токенов
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship to user
    user = relationship("User", back_populates="ai_interactions")


class GeneratedDocument(Base):
    __tablename__ = "generated_documents"
    
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    document_type = Column(String(100))  # тип генерируемого документа
    content = Column(Text)  # содержимое документа
    template_used = Column(String(255))  # использованный шаблон
    generated_by = Column(Integer, ForeignKey("users.id"))
    generation_context = Column(JSON)  # контекст генерации
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship to user
    user = relationship("User")


class SystemLog(Base):
    __tablename__ = "system_logs"
    
    id = Column(Integer, primary_key=True, index=True)
    level = Column(String(20), nullable=False)  # INFO, WARNING, ERROR, DEBUG
    message = Column(Text, nullable=False)
    module = Column(String(100))  # модуль, в котором произошло событие
    user_id = Column(Integer, ForeignKey("users.id"))  # ID пользователя, если применимо
    ip_address = Column(String(45))  # IP-адрес пользователя
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationship to user
    user = relationship("User")


# Create engine and session
def get_database_url():
    from .config.settings import settings
    return settings.DATABASE_URL


engine = create_engine(get_database_url())
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# Dependency to get DB session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()