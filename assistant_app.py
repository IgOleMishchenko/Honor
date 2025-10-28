import os
import chromadb
import PyPDF2
import ollama
import gradio as gr
from typing import List
import logging
import requests
from PIL import Image
import io
import tempfile

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# URL тематических изображений Газпрома (можно заменить на локальные пути)
GAZPROM_IMAGES = [
    "https://upload.wikimedia.org/wikipedia/commons/thumb/6/69/Gazprom_logo.svg/800px-Gazprom_logo.svg.png",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/5/5e/Gazprom_Headquarters_1.jpg/800px-Gazprom_Headquarters_1.jpg",
    "https://upload.wikimedia.org/wikipedia/commons/thumb/7/7a/Gazprom_Neft_logo.svg/800px-Gazprom_Neft_logo.svg.png"
]

class LocalVectorDB:
    def __init__(self, persist_directory="./vector_db"):
        self.persist_directory = persist_directory
        try:
            # Новый способ инициализации клиента Chroma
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
                        reader.decrypt('')  # Попробуем пустой пароль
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
    
    def chunk_text(self, text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
        """Разбивает текст на чанки"""
        chunks = []
        start = 0
        text_length = len(text)
        
        while start < text_length:
            end = min(start + chunk_size, text_length)
            chunk = text[start:end]
            if chunk.strip():  # Пропускаем пустые чанки
                chunks.append(chunk)
            start = end - overlap
            if start <= 0 or start >= text_length:  # Защита от бесконечного цикла
                break
        return chunks
    
    def process_documents(self, data_path: str = "./data"):
        """Обрабатывает все PDF-документы в указанной папке"""
        try:
            # Создаем или получаем коллекцию
            collection = self.client.get_or_create_collection(name="documents")
            
            documents = []
            metadatas = []
            ids = []
            
            if not os.path.exists(data_path):
                logger.error(f"Папка {data_path} не существует!")
                return False
            
            processed_files = 0
            pdf_files = []
            
            # Сначала соберем все PDF файлы
            for root, _, files in os.walk(data_path):
                for file in files:
                    if file.lower().endswith(".pdf"):
                        pdf_files.append(os.path.join(root, file))
            
            if not pdf_files:
                logger.warning("PDF файлы не найдены в папке data")
                return False
            
            for file_path in pdf_files:
                logger.info(f"Обработка {file_path}...")
                
                text = self.extract_text_from_pdf(file_path)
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
                # Добавляем документы в коллекцию пакетами (если их много)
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
            
            # Формируем контекст из найденных документов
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

# Загружаем тематические изображения
def load_gazprom_images():
    images = []
    for img_url in GAZPROM_IMAGES:
        try:
            response = requests.get(img_url)
            img = Image.open(io.BytesIO(response.content))
            images.append(img)
        except Exception as e:
            logger.error(f"Ошибка при загрузке изображения {img_url}: {e}")
    return images

# Функции для интерфейса Gradio
def initialize_database():
    """Инициализирует базу данных"""
    try:
        if not os.path.exists("./data"):
            os.makedirs("./data")
            return "Создана папка 'data'. Поместите в неё PDF-файлы и нажмите 'Обновить базу документов' снова."
        
        success = assistant.initialize_db()
        if success:
            return "База данных успешно обновлена!"
        else:
            return "Не удалось найти или обработать PDF-файлы в папке 'data'."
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

# Создаем интерфейс Gradio
def create_gradio_interface():
    # Загружаем изображения
    gazprom_images = load_gazprom_images()
    
    # Создаем описание с HTML для красивого оформления
    description = """
    <div style="text-align: center;">
        <h1>ИИ-ассистент с тематикой Газпрома</h1>
        <p>Этот ассистент использует модель Qwen3:14b для ответов на вопросы на основе ваших документов.</p>
    </div>
    """
    
    # Создаем галерею изображений
    with gr.Blocks(title="ИИ-ассистент Газпром", theme=gr.themes.Soft()) as demo:
        gr.HTML(description)
        
        # Галерея с изображениями Газпрома
        if gazprom_images:
            with gr.Row():
                for img in gazprom_images:
                    # Сохраняем временно изображение для отображения
                    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                        img.save(tmp.name, format="PNG")
                        gr.Image(tmp.name, show_label=False, interactive=False)
        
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

# Проверяем доступность модели Ollama
def check_ollama():
    try:
        models = ollama.list()
        model_names = [model['name'] for model in models['models']]
        if 'qwen3:14b' not in model_names:
            print("Модель qwen3:14b не найдена. Загрузите её с помощью: ollama pull qwen3:14b")
            return False
        return True
    except Exception as e:
        print(f"Ollama не доступен: {e}")
        print("Убедитесь, что Ollama установлен и запущен.")
        return False

if __name__ == "__main__":
    # Проверяем доступность Ollama
    if not check_ollama():
        exit(1)
    
    # Создаем и запускаем интерфейс
    demo = create_gradio_interface()
    demo.launch(server_name="0.0.0.0", server_port=7865, share=False)