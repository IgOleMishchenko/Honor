import os
from langchain.document_loaders import DirectoryLoader, PyPDFLoader, TextLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.vectorstores import Chroma
from langchain.embeddings import HuggingFaceEmbeddings
import logging
import time

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Конфигурация
DATA_PATH = "./data"  # Папка с вашими документами
PERSIST_DIRECTORY = "./vector_db"  # Папка для векторной БД

# Попробуем несколько моделей на случай проблем с доступностью
EMBEDDING_MODELS = [
    "sentence-transformers/all-MiniLM-L6-v2",  # Самая легкая и быстрая
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "intfloat/multilingual-e5-small"
]

def get_embeddings_model():
    """Пытаемся загрузить модель для эмбеддингов с нескольких попыток"""
    for model_name in EMBEDDING_MODELS:
        try:
            logger.info(f"Попытка загрузить модель: {model_name}")
            embeddings = HuggingFaceEmbeddings(
                model_name=model_name,
                model_kwargs={'device': 'cpu'},
                encode_kwargs={'normalize_embeddings': True}
            )
            # Проверяем, что модель работает
            test_embedding = embeddings.embed_query("тестовый текст")
            if test_embedding is not None and len(test_embedding) > 0:
                logger.info(f"Модель {model_name} успешно загружена")
                return embeddings
        except Exception as e:
            logger.warning(f"Не удалось загрузить модель {model_name}: {str(e)}")
            time.sleep(2)  # Пауза перед следующей попыткой
    
    # Если ни одна модель не загрузилась, используем fallback
    logger.error("Не удалось загрузить ни одну из моделей эмбеддингов")
    return None

def create_vector_db():
    # Загрузка документов
    loaders = [
        DirectoryLoader(DATA_PATH, glob="**/*.pdf", loader_cls=PyPDFLoader),
        DirectoryLoader(DATA_PATH, glob="**/*.txt", loader_cls=TextLoader),
        DirectoryLoader(DATA_PATH, glob="**/*.md", loader_cls=TextLoader),
    ]
    
    documents = []
    for loader in loaders:
        try:
            docs = loader.load()
            documents.extend(docs)
            logger.info(f"Загружено {len(docs)} документов из {loader}")
        except Exception as e:
            logger.warning(f"Ошибка при загрузке документов: {str(e)}")
    
    if not documents:
        logger.error("Не удалось загрузить ни один документ")
        return
    
    # Разделение на чанки
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        length_function=len,
    )
    chunks = text_splitter.split_documents(documents)
    
    logger.info(f"Загружено {len(documents)} документов")
    logger.info(f"Создано {len(chunks)} текстовых фрагментов")
    
    # Создание эмбеддингов и векторной БД
    embeddings = get_embeddings_model()
    if embeddings is None:
        logger.error("Не удалось инициализировать модель эмбеддингов")
        return
    
    # Создание и сохранение векторной БД
    vector_db = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=PERSIST_DIRECTORY
    )
    
    vector_db.persist()
    logger.info(f"Векторная база данных создана в {PERSIST_DIRECTORY}")

if __name__ == "__main__":
    create_vector_db()