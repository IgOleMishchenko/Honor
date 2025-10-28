import gradio as gr
import ollama
import os
import fitz  # PyMuPDF для работы с PDF
from docx import Document
import re
import tempfile
import time
import logging

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Конфигурация чек-листа (статический шаблон)
CHECKLIST_ITEMS = [
    "1. Полное и сокращенное наименование юридического лица, организационно-правовая форма",
    "2. ИНН, адрес (место нахождения)",
    "3. Адрес места (мест) осуществления деятельности",
    "4. Номер телефона, адрес электронной почты",
    "5. Ссылка на пункт 37 Правил аккредитации с датой начала контроля",
    "6. Подпись руководителя/представителя и печать (при наличии) по приказу Росатома"
]

# Глобальная переменная для хранения имени модели по умолчанию
DEFAULT_MODEL = "qwen3:14b"
current_model = DEFAULT_MODEL

def check_ollama_connection():
    """Проверяет подключение к Ollama и доступность моделей"""
    global current_model
    try:
        models = ollama.list()
        model_names = [model['model'] for model in models['models']]
        logger.info(f"Доступные модели: {model_names}")
        
        # Проверяем наличие модели по умолчанию
        if DEFAULT_MODEL in model_names:
            current_model = DEFAULT_MODEL
            return True
        
        # Если модель по умолчанию недоступна, используем первую доступную
        if model_names:
            current_model = model_names[0]
            logger.warning(f"Используется альтернативная модель: {current_model}")
            return True
        
        logger.error("Нет доступных моделей Ollama!")
        return False
    except Exception as e:
        logger.error(f"Ошибка подключения к Ollama: {str(e)}")
        return False

def extract_text_from_pdf(file_path):
    """Извлекает текст из PDF файла с помощью PyMuPDF"""
    try:
        text = ""
        with fitz.open(file_path) as doc:
            for page in doc:
                text += page.get_text() + "\n\n"
        return text.strip()
    except Exception as e:
        logger.error(f"Ошибка чтения PDF: {str(e)}")
        return f"Ошибка чтения PDF: {str(e)}"

def extract_text_from_docx(file_path):
    """Извлекает текст из DOCX файла"""
    try:
        doc = Document(file_path)
        return '\n\n'.join(paragraph.text for paragraph in doc.paragraphs if paragraph.text.strip())
    except Exception as e:
        logger.error(f"Ошибка чтения DOCX: {str(e)}")
        return f"Ошибка чтения DOCX: {str(e)}"

def extract_text_from_file(file_path):
    """Извлекает текст из файла по его типу"""
    if not file_path:
        return "Ошибка: Путь к файлу не указан"
    
    if file_path.lower().endswith('.pdf'):
        return extract_text_from_pdf(file_path)
            
    elif file_path.lower().endswith('.docx'):
        return extract_text_from_docx(file_path)
    
    return "Неподдерживаемый формат файла"

def generate_table_response(statement_text):
    """Генерирует таблицу ответов с помощью ИИ-модели"""
    global current_model
    
    # Создаем четкий и структурированный промпт
    prompt = f"""
Ты - специалист по проверке заявлений. Проанализируй документ и заполни таблицу.

Требования:
1. Верни ТОЛЬКО таблицу в формате markdown без дополнительного текста
2. Используй точный формат таблицы:
| № | Пункт | Статус | Комментарий |
|---|---|---|---|
3. Для каждого пункта чек-листа определи статус:
   - ✅ (если пункт присутствует)
   - ❌ (если пункт отсутствует)
4. В колонке "Комментарий" кратко поясни решение (1 предложение)

Чек-лист:
{'\n'.join(CHECKLIST_ITEMS)}

Текст документа:
{statement_text[:4000]}{'... [текст сокращен]' if len(statement_text) > 4000 else ''}
"""
    
    # Пытаемся получить ответ от модели с повторными попытками
    for attempt in range(3):
        try:
            response = ollama.chat(
                model=current_model,
                messages=[{'role': 'user', 'content': prompt}],
                options={'temperature': 0.1, 'num_ctx': 4096}
            )
            
            result = response['message']['content'].strip()
            
            # Проверяем, что ответ содержит таблицу
            if "|" in result and ("✅" in result or "❌" in result):
                return result
            
            logger.warning(f"Попытка {attempt+1}: Ответ не содержит таблицу. Ответ: {result[:100]}...")
        except Exception as e:
            logger.error(f"Ошибка запроса к модели: {str(e)}")
        
        # Пауза перед повторной попыткой
        time.sleep(1)
    
    # Если все попытки не удались, создаем таблицу вручную
    logger.error("Все попытки получить ответ от модели не удались. Создаем таблицу вручную")
    table = "| № | Пункт | Статус | Комментарий |\n|---|---|---|---|\n"
    for item in CHECKLIST_ITEMS:
        table += f"| {item.split('.')[0]} | {item.split('.')[1].strip()} | ❌ | Ошибка анализа |\n"
    return table

def save_report(result):
    """Сохраняет отчёт во временный файл"""
    try:
        # Создаём временный файл
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.md', encoding='utf-8') as tmp:
            tmp.write(result)
            return tmp.name
    except Exception as e:
        logger.error(f"Ошибка сохранения отчёта: {str(e)}")
        return None

def analyze_statement(file_path):
    """Анализирует заявление с помощью ИИ-модели"""
    try:
        # Проверка подключения к Ollama
        if not check_ollama_connection():
            return "## Ошибка\nНе удалось подключиться к Ollama или нет доступных моделей", None
        
        # Проверка файла
        if not file_path:
            return "## Ошибка\nФайл не загружен", None
        
        # Извлечение текста
        statement_text = extract_text_from_file(file_path)
        
        if "Ошибка" in statement_text:
            return f"## Ошибка обработки файла\n{statement_text}", None
        
        # Генерация ответа
        table_result = generate_table_response(statement_text)
        
        # Создание отчёта
        report_path = save_report(table_result)
        
        return table_result, report_path
        
    except Exception as e:
        logger.exception("Критическая ошибка")
        return f"## Критическая ошибка\n{str(e)}", None

# Создаем интерфейс Gradio
with gr.Blocks(title="Анализатор заявлений", theme=gr.themes.Soft()) as app:
    gr.Markdown("## 🧾 Анализ заявлений на плановый инспекционный контроль")
    
    with gr.Row():
        file_input = gr.File(
            label="Загрузите файл заявления (PDF или DOCX)",
            file_types=[".pdf", ".docx"],
            type="filepath"
        )
    
    with gr.Row():
        submit_btn = gr.Button("Запустить проверку", variant="primary")
    
    with gr.Row():
        result_display = gr.Markdown(
            label="Результаты проверки",
            value="**Загрузите файл и нажмите кнопку для проверки**"
        )
    
    with gr.Row():
        report_download = gr.File(
            label="Скачать отчёт",
            file_types=[".md"],
            visible=False
        )
    
    # Обработчик кнопки
    submit_btn.click(
        fn=analyze_statement,
        inputs=file_input,
        outputs=[result_display, report_download]
    )

# Запускаем приложение
if __name__ == "__main__":
    # Проверяем доступность Ollama
    if not check_ollama_connection():
        print("Убедитесь, что Ollama запущен и есть доступные модели!")
    
    app.launch(server_name="0.0.0.0", server_port=7865)