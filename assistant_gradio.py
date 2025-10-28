import os
import chromadb
import PyPDF2
import ollama
import gradio as gr
from typing import List
import logging
import subprocess
import time
import docx
import textract
from pathlib import Path

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class LocalVectorDB:
    def __init__(self, persist_directory="./vector_db"):
        self.persist_directory = persist_directory
        try:
            self.client = chromadb.PersistentClient(path=persist_directory)
            logger.info("ChromaDB клиент успешно инициализирован")
        except Exception as e:
            logger.error(f"Ошибка при инициализации ChromaDB: {e}")
            raise
    
    def extract_text_from_pdf(self, file_path: str) -> str:
        """Извлекает текст из PDF файла"""
        text = ""
        try:
            with open(file_path, 'rb') as file:
                reader = PyPDF2.PdfReader(file)
                if reader.is_encrypted:
                    try:
                        reader.decrypt('')
                    except:
                        logger.warning(f"PDF файл {file_path} зашифрован и не может быть прочитан")
                        return ""
                
                for page in reader.pages:
                    try:
                        page_text = page.extract_text()
                        if page_text:
                            text += page_text + "\n"
                    except Exception as e:
                        logger.warning(f"Ошибка при извлечении текста со страницы: {e}")
                        continue
        except Exception as e:
            logger.error(f"Ошибка при чтении {file_path}: {e}")
        return text
    
    def extract_text_from_docx(self, file_path: str) -> str:
        """Извлекает текст из DOCX файла"""
        try:
            doc = docx.Document(file_path)
            text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
            return text
        except Exception as e:
            logger.error(f"Ошибка при чтении DOCX файла {file_path}: {e}")
            return ""
    
    def extract_text_from_doc(self, file_path: str) -> str:
        """Извлекает текст из DOC файла (старый формат)"""
        try:
            text = textract.process(file_path).decode('utf-8')
            return text
        except Exception as e:
            logger.error(f"Ошибка при чтении DOC файла {file_path}: {e}")
            return ""
    
    def extract_text(self, file_path: str) -> str:
        """Извлекает текст из файла в зависимости от его типа"""
        file_ext = Path(file_path).suffix.lower()
        
        if file_ext == '.pdf':
            return self.extract_text_from_pdf(file_path)
        elif file_ext == '.docx':
            return self.extract_text_from_docx(file_path)
        elif file_ext == '.doc':
            return self.extract_text_from_doc(file_path)
        else:
            logger.warning(f"Неподдерживаемый формат файла: {file_ext}")
            return ""
    
    def chunk_text(self, text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
        """Разбивает текст на чанки"""
        chunks = []
        start = 0
        text_length = len(text)
        
        while start < text_length:
            end = min(start + chunk_size, text_length)
            chunk = text[start:end]
            if chunk.strip():
                chunks.append(chunk)
            start = end - overlap
            if start <= 0 or start >= text_length:
                break
        return chunks
    
    def process_documents(self, data_path: str = "./data"):
        """Обрабатывает все документы в указанной папке"""
        try:
            collection = self.client.get_or_create_collection(name="documents")
            
            documents = []
            metadatas = []
            ids = []
            
            if not os.path.exists(data_path):
                logger.error(f"Папка {data_path} не существует!")
                return False
            
            processed_files = 0
            supported_files = []
            
            # Поддерживаемые форматы
            supported_extensions = ['.pdf', '.docx', '.doc']
            
            for root, _, files in os.walk(data_path):
                for file in files:
                    file_ext = Path(file).suffix.lower()
                    if file_ext in supported_extensions:
                        supported_files.append(os.path.join(root, file))
            
            if not supported_files:
                logger.warning(f"Документы не найдены в папке data. Поддерживаемые форматы: {', '.join(supported_extensions)}")
                return False
            
            for file_path in supported_files:
                logger.info(f"Обработка {file_path}...")
                
                text = self.extract_text(file_path)
                if not text.strip():
                    logger.warning(f"Не удалось извлечь текст из {file_path}")
                    continue
                
                chunks = self.chunk_text(text)
                
                for i, chunk in enumerate(chunks):
                    doc_id = f"{os.path.basename(file_path)}_{i}_{hash(chunk) % 10000}"
                    documents.append(chunk)
                    metadatas.append({"source": file_path, "chunk": i})
                    ids.append(doc_id)
                
                processed_files += 1
            
            if documents:
                batch_size = 100
                for i in range(0, len(documents), batch_size):
                    end_idx = min(i + batch_size, len(documents))
                    
                    collection.add(
                        documents=documents[i:end_idx],
                        metadatas=metadatas[i:end_idx],
                        ids=ids[i:end_idx]
                    )
                    logger.info(f"Добавлено {end_idx} из {len(documents)} чанков")
                
                logger.info(f"Обработано {processed_files} файлов, добавлено {len(documents)} чанков в коллекцию.")
                return True
            return False
        except Exception as e:
            logger.error(f"Ошибка при обработке документов: {e}")
            return False
    
    def search(self, query: str, n_results: int = 3):
        """Ищет в базе документов, релевантных запросу"""
        try:
            collection = self.client.get_collection("documents")
            results = collection.query(
                query_texts=[query],
                n_results=n_results
            )
            return results
        except Exception as e:
            logger.error(f"Ошибка при поиске: {e}")
            return {'documents': [], 'metadatas': []}

class SimpleAIAssistant:
    def __init__(self):
        self.vector_db = LocalVectorDB()
        self.prompt_template = """
        Ты - полезный ассистент, который отвечает на вопросы на основе предоставленного контекста.
        Отвечай четко и информативно, используя только информацию из контекста.
        Если ответа нет в контексте, вежливо скажи, что не знаешь ответа.
        
        Контекст: {context}
        
        Вопрос: {question}
        
        Ответ:
        """
    
    def ask(self, question: str):
        try:
            results = self.vector_db.search(question)
            
            if not results['documents'] or not results['documents'][0]:
                return "В моих документах нет информации по этому вопросу."
            
            context_parts = []
            for i, (doc, meta) in enumerate(zip(results['documents'][0], results['metadatas'][0])):
                source_name = os.path.basename(meta['source']) if 'source' in meta else "неизвестный источник"
                context_parts.append(f"[Из {source_name}, фрагмент {i+1}]: {doc}")
            
            context = "\n\n".join(context_parts)
            
            prompt = self.prompt_template.format(context=context, question=question)
            
            response = ollama.chat(model='qwen3:14b', messages=[
                {'role': 'user', 'content': prompt}
            ])
            return response['message']['content']
        except Exception as e:
            logger.error(f"Ошибка при обработке запроса: {e}")
            return f"Произошла ошибка при обработке запроса: {str(e)}"
    
    def initialize_db(self):
        """Инициализирует базу данных с документами"""
        return self.vector_db.process_documents()

# Создаем экземпляр ассистента
assistant = SimpleAIAssistant()

# Функции для интерфейса Gradio
def initialize_database():
    """Инициализирует базу данных"""
    try:
        if not os.path.exists("./data"):
            os.makedirs("./data")
            return "Создана папка 'data'. Поместите в неё документы (PDF, DOC, DOCX) и нажмите 'Обновить базу документов' снова."
        
        success = assistant.initialize_db()
        if success:
            return "База данных успешно обновлена!"
        else:
            return "Не удалось найти или обработать документы в папке 'data'."
    except Exception as e:
        return f"Произошла ошибка: {str(e)}"

def ask_question(question):
    """Задает вопрос ассистенту"""
    if not question:
        return "Пожалуйста, введите вопрос."
    
    try:
        return assistant.ask(question)
    except Exception as e:
        return f"Произошла ошибка при обработке запроса: {str(e)}"

# Проверяем и запускаем Ollama
def start_ollama():
    """Пытается запустить Ollama, если он не запущен"""
    try:
        # Проверяем, работает ли Ollama
        ollama.list()
        logger.info("Ollama уже запущен")
        return True
    except:
        logger.warning("Ollama не запущен, пытаемся запустить...")
        try:
            # Пытаемся запустить Ollama
            if os.name == 'nt':  # Windows
                subprocess.Popen(["ollama", "serve"], creationflags=subprocess.CREATE_NO_WINDOW)
            else:  # Linux/Mac
                subprocess.Popen(["ollama", "serve"], start_new_session=True)
            
            # Ждем несколько секунд для запуска
            time.sleep(5)
            
            # Проверяем снова
            ollama.list()
            logger.info("Ollama успешно запущен")
            return True
        except Exception as e:
            logger.error(f"Не удалось запустить Ollama: {e}")
            return False

# Проверяем доступность модели Ollama
def check_ollama():
    """Проверяет доступность Ollama и нужной модели"""
    try:
        # Пытаемся запустить Ollama если не запущен
        if not start_ollama():
            return False
        
        # Проверяем доступные модели
        models = ollama.list()
        model_names = [model['name'] for model in models.get('models', [])]
        
        if 'qwen3:14b' not in model_names:
            logger.warning("Модель qwen3:14b не найдена")
            # Пытаемся скачать модель
            try:
                logger.info("Пытаемся скачать модель qwen3:14b...")
                ollama.pull('qwen3:14b')
                logger.info("Модель qwen3:14b успешно скачана")
                return True
            except Exception as e:
                logger.error(f"Не удалось скачать модель: {e}")
                return False
        
        return True
    except Exception as e:
        logger.error(f"Ошибка при проверке Ollama: {e}")
        return False

# Создаем интерфейс Gradio
def create_gradio_interface():
    # Создаем простое описание
    description = """
    # ИИ-ассистент для работы с документами
    
    Этот ассистент использует модель Qwen3:14b для ответов на вопросы на основе ваших документов.
    
    Поддерживаемые форматы: PDF, DOC, DOCX
    """
    
    # Создаем простой интерфейс без изображений
    with gr.Blocks(title="ИИ-ассистент", theme=gr.themes.Soft()) as demo:
        gr.Markdown(description)
        
        with gr.Row():
            with gr.Column(scale=1):
                gr.Markdown("### Управление базой данных")
                init_btn = gr.Button("Обновить базу документов")
                init_output = gr.Textbox(label="Статус", interactive=False)
            
            with gr.Column(scale=2):
                gr.Markdown("### Задайте вопрос")
                question_input = gr.Textbox(label="Ваш вопрос", placeholder="Введите ваш вопрос здесь...")
                ask_btn = gr.Button("Задать вопрос")
                answer_output = gr.Textbox(label="Ответ ассистента", interactive=False, lines=10)
        
        # Обработчики событий
        init_btn.click(fn=initialize_database, outputs=init_output)
        ask_btn.click(fn=ask_question, inputs=question_input, outputs=answer_output)
        question_input.submit(fn=ask_question, inputs=question_input, outputs=answer_output)
    
    return demo

if __name__ == "__main__":
    # Проверяем доступность Ollama
    if not check_ollama():
        print("""
        Не удалось подключиться к Ollama. Убедитесь, что:
        1. Ollama установлен (https://ollama.ai/)
        2. Модель qwen3:14b загружена (выполните: ollama pull qwen3:14b)
        3. Ollama запущен (выполните: ollama serve)
        """)
        exit(1)
    
    # Создаем и запускаем интерфейс
    demo = create_gradio_interface()
    demo.launch(server_name="0.0.0.0", server_port=7865, share=False)