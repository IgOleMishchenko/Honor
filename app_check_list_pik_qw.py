import gradio as gr
import os
import tempfile
import requests
from docx import Document
import fitz  # PyMuPDF
import logging
import re
from datetime import datetime

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# Встроенный чек-лист
CHECKLIST = [
    {
        "number": 1,
        "requirement": "Полное и сокращенное наименование юридического лица",
        "standard": "Постановление Правительства РФ №612"
    },
    {
        "number": 2,
        "requirement": "Организационно-правовая форма",
        "standard": "ФЗ-170"
    },
    {
        "number": 3,
        "requirement": "ИНН / КПП / ОГРН",
        "standard": "ФЗ-129"
    },
    {
        "number": 4,
        "requirement": "Адрес места осуществления деятельности",
        "standard": "ФЗ-129"
    },
    {
        "number": 5,
        "requirement": "Контактный телефон и email",
        "standard": "ФЗ-117"
    },
    {
        "number": 6,
        "requirement": "Дата начала инспекционного контроля",
        "standard": "Ежегодный план"
    },
    {
        "number": 7,
        "requirement": "Подпись руководителя или уполномоченного лица",
        "standard": "ФЗ-117"
    },
    {
        "number": 8,
        "requirement": "Печать (если имеется)",
        "standard": "ФЗ-117"
    },
    {
        "number": 9,
        "requirement": "Ссылка на приказ Росатома",
        "standard": "Приказ от 01.11.2017 №1/39-НПА"
    }
]

# Конфигурация
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen3:14b"
ALLOWED_EXTENSIONS = [".pdf", ".doc", ".docx", ".txt"]

def extract_text_from_pdf(file_path):
    """Извлечение текста из PDF с помощью PyMuPDF"""
    try:
        doc = fitz.open(file_path)
        text = ""
        for page in doc:
            text += page.get_text()
        return text
    except Exception as e:
        logging.error(f"Ошибка извлечения из PDF: {e}")
        return ""

def extract_text_from_doc(file_path):
    """Извлечение текста из DOC/DOCX"""
    try:
        doc = Document(file_path)
        return '\n'.join([p.text for p in doc.paragraphs])
    except Exception as e:
        logging.error(f"Ошибка извлечения из DOC: {e}")
        return ""

def extract_text_from_txt(file_path):
    """Извлечение текста из TXT"""
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        logging.error(f"Ошибка извлечения из TXT: {e}")
        return ""

def extract_text_from_file(file_path):
    """Универсальное извлечение текста из файла"""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return extract_text_from_pdf(file_path)
    elif ext in (".doc", ".docx"):
        return extract_text_from_doc(file_path)
    elif ext == ".txt":
        return extract_text_from_txt(file_path)
    else:
        raise ValueError("Формат файла не поддерживается")

def check_claim(document_text, checklist):
    """Проверка наличия требований в документе"""
    results = []
    
    for item in checklist:
        req = item["requirement"]
        found = re.search(re.escape(req), document_text, re.I | re.DOTALL)
        
        results.append({
            "requirement": req,
            "found": bool(found),
            "match": found.group() if found else None
        })
    
    return results

def query_ollama(prompt):
    """Запрос к модели через Ollama"""
    try:
        response = requests.post(
            OLLAMA_API_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "max_tokens": 4000,
                    "top_p": 0.9
                }
            },
            timeout=2500
        )
        return response.json().get("response", "Ошибка: пустой ответ от модели")
    except requests.exceptions.Timeout:
        return "Ошибка: превышено время ожидания"
    except Exception as e:
        logging.error(f"Ошибка запроса к модели: {e}")
        return f"Ошибка: {str(e)}"

def analyze_claim(claim_file, additional_context, progress=gr.Progress()):
    """Анализ заявления по встроенному чек-листу"""
    try:
        if not claim_file:
            return "Ошибка: Заявление обязательно для загрузки!", None

        # Получаем путь к временному файлу
        claim_path = claim_file.name if hasattr(claim_file, 'name') else claim_file
        progress(0.1, desc="Файл загружен")

        # Извлечение текста из заявления
        claim_text = extract_text_from_file(claim_path)
        progress(0.3, desc="Текст извлечен")

        # Проверка по чек-листу
        checklist_results = check_claim(claim_text, CHECKLIST)
        progress(0.5, desc="Чек-лист проверен")

        # Формирование промпта
        prompt = f"""
        Проведи экспертизу заявления на соответствие чек-листу.

        Чек-лист:
        {os.linesep.join([f'{item["number"]}. {item["requirement"]} — {item["standard"]}' for item in CHECKLIST])}

        Текст заявления:
        {claim_text[:5000]}

        Дополнительный контекст:
        {additional_context}

        Ответ должен содержать:
        1. Список найденных требований
        2. Список отсутствующих требований
        3. Обоснование несоответствий
        4. Рекомендации по устранению
        """

        result = query_ollama(prompt)
        progress(0.8, desc="Анализ ИИ завершен")

        # Сохранение результата в файл
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"report_{timestamp}.txt"
        
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8") as tmpfile:
            tmpfile.write(result)
            tmpfile_path = tmpfile.name
        progress(0.95, desc="Отчет сохранен")

        return result, tmpfile_path

    except Exception as e:
        logging.error(f"Ошибка анализа: {e}")
        return f"Критическая ошибка: {str(e)}", None

# Интерфейс Gradio
with gr.Blocks(title="Анализатор заявления на инспекционный контроль") as demo:
    gr.Markdown("# Анализ заявления на инспекционный контроль")
    gr.Markdown("Загрузите заявление и добавьте дополнительный контекст.")
    
    with gr.Row():
        with gr.Column():
            claim_input = gr.File(label="Заявление", file_types=ALLOWED_EXTENSIONS)
            context_input = gr.Textbox(label="Дополнительный контекст", lines=4)
            analyze_button = gr.Button("Запустить анализ", variant="primary")
        with gr.Column():
            result_output = gr.Textbox(label="Результат анализа", lines=25)
            download_button = gr.File(label="Скачать отчет")

    def on_analyze(*args):
        result_text, file_path = analyze_claim(*args)
        return result_text, file_path

    analyze_button.click(
        fn=on_analyze,
        inputs=[claim_input, context_input],
        outputs=[result_output, download_button]
    )

if __name__ == "__main__":
    demo.launch()