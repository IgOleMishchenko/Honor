import gradio as gr
import os
import tempfile
import requests
from PyPDF2 import PdfReader
from docx import Document
import pdf2image
import pytesseract
from PIL import Image
import pandas as pd
import json
import logging
import re

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# Конфигурация
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen3:14b"
ALLOWED_EXTENSIONS = ['.pdf', '.doc', '.docx', '.txt']
REQUIREMENTS_DIR = "Строительные_нормы"
OCR_LANG = 'rus+eng'

# Установка пути к Poppler (Windows)
PDF2IMAGE_PATH = r'C:\poppler-24.02.0\Library\bin'  # Замените на свой путь
# Установка пути к Tesseract
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'  # Замените на свой путь

def extract_text_from_pdf(file_path):
    """Извлечение текста из PDF с возможностью OCR"""
    try:
        reader = PdfReader(file_path)
        text = ""
        for page in reader.pages:
            text += page.extract_text() or ""
        if not text.strip():
            images = pdf2image.convert_from_path(file_path, dpi=200, poppler_path=PDF2IMAGE_PATH)
            for img in images:
                text += pytesseract.image_to_string(img, lang=OCR_LANG)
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

def extract_text_from_file(file_path):
    """Универсальное извлечение текста из файла"""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return extract_text_from_pdf(file_path)
    elif ext in (".doc", ".docx"):
        return extract_text_from_doc(file_path)
    elif ext == ".txt":
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    else:
        raise ValueError("Формат файла не поддерживается")

def load_requirements_from_dir(directory):
    """Загрузка требований из всех поддерживаемых файлов в указанной папке"""
    if not os.path.exists(directory):
        logging.warning(f"Папка '{directory}' не найдена")
        return []

    all_requirements = []
    
    for filename in os.listdir(directory):
        file_path = os.path.join(directory, filename)
        ext = os.path.splitext(filename)[1].lower()
        
        try:
            # Обработка Excel (.xls, .xlsx)
            if ext in (".xls", ".xlsx"):
                df = pd.read_excel(file_path, sheet_name=None)
                for sheet in df.values():
                    for cell in sheet.values.flat:
                        if isinstance(cell, str):
                            matches = re.findall(r'(?:ГОСТ|СНиП|СП|РД|ОКПД2|ОКПД2\.|ОКПД2:|ОКПД2 — |ОКПД2: )?\d{2}\.\d{2}\.\d{2}(?:\.\d{3})?', cell)
                            all_requirements.extend([m.strip(":— .") for m in matches])
            
            # Обработка JSON
            elif ext == ".json":
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    all_requirements.extend(data.get("requirements", []))
            
            # Обработка TXT, DOC, DOCX
            elif ext in (".txt", ".doc", ".docx"):
                text = extract_text_from_file(file_path)
                matches = re.findall(r'(?:ГОСТ|СНиП|СП|РД|ОКПД2|ОКПД2\.|ОКПД2:|ОКПД2 — |ОКПД2: )?\d{2}\.\d{2}\.\d{2}(?:\.\d{3})?', text)
                all_requirements.extend([m.strip(":— .") for m in matches])
            
            else:
                logging.warning(f"Формат файла {file_path} не поддерживается для загрузки требований")
                
        except Exception as e:
            logging.error(f"Ошибка обработки {file_path}: {e}")
            continue
    
    return list(set(all_requirements))

def check_building_requirements(document_text, requirement_list):
    """Проверка наличия строительных требований в документе"""
    results = {
        "found": [],
        "missing": []
    }

    # Извлечение всех стандартов и кодов из документа
    document_requirements = re.findall(r'(?:ГОСТ|СНиП|СП|РД|ОКПД2)?\.?\s*\d{2}\.\d{2}\.\d{2}(?:\.\d{3})?', document_text, re.I)
    document_requirements = [req.strip(" .:") for req in document_requirements]

    # Проверка каждого требования
    for req in requirement_list:
        # Поиск в тексте документа
        if any(re.search(re.escape(req), document_text, re.I | re.DOTALL) for req in requirement_list):
            results["found"].append(req)
        else:
            results["missing"].append(req)
    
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
            timeout=3500
        )
        return response.json().get("response", "Ошибка: пустой ответ от модели")
    except Exception as e:
        logging.error(f"Ошибка запроса к модели: {e}")
        return f"Ошибка: {str(e)}"

def analyze_document(document_file, additional_context):
    """Анализ задания на проектирование на соответствие строительным нормам"""
    try:
        if not document_file:
            return "Ошибка: Задание на проектирование обязательно для загрузки!", None

        # Получаем путь к временному файлу
        document_path = document_file.name if hasattr(document_file, 'name') else document_file

        # Извлечение текста из задания
        document_text = extract_text_from_file(document_path)

        # Проверка строительных требований
        requirement_check = check_building_requirements(document_text, BUILDING_REQUIREMENTS)

        # Формирование промпта
        prompt = f"""
        Проведи анализ задания на проектирование на соответствие строительным нормам.

        Требования из реестра:
        {', '.join(sorted(requirement_check['missing'])) if requirement_check['missing'] else 'все требования найдены'}

        Текст задания:
        {document_text[:5000]}

        Дополнительный контекст:
        {additional_context}

        Сформируй заключение:
        1. Обнаруженные требования: {', '.join(requirement_check['found']) if requirement_check['found'] else 'не найдены'}
        2. Отсутствующие требования: {', '.join(requirement_check['missing']) if requirement_check['missing'] else 'все требования выполнены'}
        3. Общие выводы:
           - {'Есть отсутствующие требования' if requirement_check['missing'] else 'Все требования соблюдены'}
        """

        result = query_ollama(prompt)

        # Сохраняем результат в файл
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8") as tmpfile:
            tmpfile.write(result)
            tmpfile_path = tmpfile.name

        return result, tmpfile_path

    except Exception as e:
        logging.error(f"Ошибка анализа: {e}")
        return f"Критическая ошибка: {str(e)}", None

# Загрузка требований из папки
BUILDING_REQUIREMENTS = load_requirements_from_dir(REQUIREMENTS_DIR)

# Интерфейс Gradio
with gr.Blocks(title="Анализатор заданий на проектирование") as demo:
    gr.Markdown("# Анализ заданий на проектирование")
    gr.Markdown("Загрузите задание на проектирование и добавьте дополнительный контекст.")
    
    with gr.Row():
        with gr.Column():
            document_input = gr.File(label="Задание на проектирование", file_types=ALLOWED_EXTENSIONS)
            context_input = gr.Textbox(label="Дополнительный контекст", lines=4)
            analyze_button = gr.Button("Запустить анализ", variant="primary")
        with gr.Column():
            result_output = gr.Textbox(label="Результат анализа", lines=25)
            download_button = gr.File(label="Скачать отчет")

    def on_analyze(*args):
        result_text, file_path = analyze_document(*args)
        return result_text, file_path

    analyze_button.click(
        fn=on_analyze,
        inputs=[document_input, context_input],
        outputs=[result_output, download_button]
    )

if __name__ == "__main__":
    if not BUILDING_REQUIREMENTS:
        logging.error(f"Внимание: Реестр строительных требований в папке '{REQUIREMENTS_DIR}' не найден или пуст.")
    demo.launch()