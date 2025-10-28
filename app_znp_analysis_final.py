import gradio as gr
import os
import tempfile
import requests
import pandas as pd
from PyPDF2 import PdfReader
from docx import Document
import json
import logging
import re
import time
import subprocess

# Настройка логирования
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Конфигурация
OLLAMA_API_URL = "http://127.0.0.1:11434/api/generate"
MODEL_NAME = "qwen3:14b"
ALLOWED_EXTENSIONS = ['.pdf', '.doc', '.docx', '.txt']
REQUIREMENTS_DIR = "строительные_нормы"
MAX_FILE_SIZE_MB = 10  # Максимальный размер файла в MB

# Словарь ключевых слов для фильтрации требований
KEYWORD_MAP = {
    "ГОСТ": ["ГОСТ", "стандарт", "оформление"],
    "СНиП": ["СНиП", "строительство", "проектирование"],
    "СП": ["СП", "постановка задач", "методы"],
    "РД": ["РД", "инструкции", "руководства"]
}

# Кэш для строительных требований
BUILDING_REQUIREMENTS_CACHE = None
CACHE_TIMESTAMP = 0


def extract_text_from_pdf(file_path):
    """Извлечение текста из PDF только с помощью PyPDF2 (без OCR)"""
    try:
        file_size = os.path.getsize(file_path) / (1024 * 1024)  # в MB
        if file_size > MAX_FILE_SIZE_MB:
            return f"Ошибка: Файл слишком большой ({file_size:.2f} MB > {MAX_FILE_SIZE_MB} MB)"

        reader = PdfReader(file_path)
        text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
            else:
                text += "[Невозможно извлечь текст со страницы]\n"
        return text.strip()
    except Exception as e:
        logging.error(f"Ошибка извлечения из PDF: {e}")
        return f"Ошибка обработки PDF: {str(e)}"


def extract_text_from_doc(file_path):
    """Извлечение текста из DOC/DOCX"""
    try:
        doc = Document(file_path)
        full_text = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
        return '\n'.join(full_text)
    except Exception as e:
        logging.error(f"Ошибка извлечения из DOC: {e}")
        return f"Ошибка обработки DOC: {str(e)}"


def extract_text_from_file(file_path):
    """Универсальное извлечение текста из файла"""
    try:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            return extract_text_from_pdf(file_path)
        elif ext in (".doc", ".docx"):
            return extract_text_from_doc(file_path)
        elif ext == ".txt":
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        else:
            raise ValueError(f"Неподдерживаемый формат файла: {ext}")
    except Exception as e:
        logging.error(f"Ошибка обработки файла: {e}")
        return f"Ошибка обработки файла: {str(e)}"


def load_requirements_from_dir(directory):
    """Загрузка требований из папки с кэшированием"""
    global BUILDING_REQUIREMENTS_CACHE, CACHE_TIMESTAMP
    current_time = time.time()
    if BUILDING_REQUIREMENTS_CACHE and (current_time - CACHE_TIMESTAMP) < 300:
        return BUILDING_REQUIREMENTS_CACHE

    if not os.path.exists(directory):
        logging.warning(f"Папка '{directory}' не найдена")
        return []

    requirements = []
    seen = set()

    for filename in os.listdir(directory):
        file_path = os.path.join(directory, filename)
        ext = os.path.splitext(filename)[1].lower()
        try:
            if ext in (".xls", ".xlsx"):
                df = pd.read_excel(file_path, sheet_name=None)
                for sheet in df.values():
                    for _, row in sheet.iterrows():
                        for cell in row:
                            if isinstance(cell, str) and len(cell.strip()) > 10 and cell not in seen:
                                requirements.append(cell.strip())
                                seen.add(cell)
            elif ext == ".json":
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in (data if isinstance(data, list) else data.values()):
                        if isinstance(item, str) and len(item.strip()) > 10 and item.strip() not in seen:
                            requirements.append(item.strip())
                            seen.add(item.strip())
            elif ext == ".txt":
                with open(file_path, "r", encoding="utf-8") as f:
                    for line in f:
                        text = line.strip()
                        if text and len(text) > 10 and text not in seen:
                            requirements.append(text)
                            seen.add(text)
            elif ext in (".doc", ".docx"):
                text = extract_text_from_doc(file_path)
                for line in text.split('\n'):
                    if line.strip() and len(line.strip()) > 10 and line.strip() not in seen:
                        requirements.append(line.strip())
                        seen.add(line.strip())
        except Exception as e:
            logging.error(f"Ошибка обработки {file_path}: {e}")
            continue

    BUILDING_REQUIREMENTS_CACHE = requirements
    CACHE_TIMESTAMP = current_time
    return requirements


def split_document_into_clauses(text):
    """Разбиение на пункты"""
    clauses = []
    current_clause = ""
    lines = text.split('\n')
    patterns = [
        r'^\s*(?:[§]|пункт|п\.|статья|ст\.|раздел|р\.|часть|ч\.|приложение|прил\.|appendix)\s*\d+[\.\:\)]?\s*',
        r'^\s*\d+[\.\)]\s*'
    ]
    for line in lines:
        line = line.strip()
        if not line:
            continue
        is_new_clause = any(re.match(pattern, line, re.IGNORECASE) for pattern in patterns)
        if is_new_clause:
            if current_clause:
                clauses.append(current_clause)
            current_clause = line
        else:
            current_clause += "\n" + line
    if current_clause:
        clauses.append(current_clause)
    return clauses


def query_ollama(prompt, max_retries=3, timeout=120):
    """Запрос к модели Ollama"""
    for attempt in range(max_retries):
        try:
            response = requests.post(
                OLLAMA_API_URL,
                json={
                    "model": MODEL_NAME,
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.3,
                        "num_ctx": 4096,
                        "top_p": 0.9
                    }
                },
                timeout=3500
            )
            response.raise_for_status()
            result = response.json().get("response", "")
            if "ошибка" in result.lower():
                raise ValueError(f"Ошибка в ответе модели: {result}")
            return result
        except (requests.Timeout, requests.ConnectionError) as e:
            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 5
                logging.warning(f"Таймаут (попытка {attempt+1}/{max_retries}), повтор через {wait_time}с...")
                time.sleep(wait_time)
                if attempt == 1:
                    try:
                        if os.name == 'nt':
                            subprocess.run(["net", "stop", "Ollama"], check=True)
                            subprocess.run(["net", "start", "Ollama"], check=True)
                        else:
                            subprocess.run(["sudo", "systemctl", "restart", "ollama"], check=True)
                        time.sleep(10)
                    except Exception as restart_error:
                        logging.error(f"Ошибка перезапуска Ollama: {restart_error}")
            else:
                logging.error(f"Не удалось подключиться к Ollama после {max_retries} попыток")
                return f"Ошибка: Не удалось подключиться к модели Ollama. {str(e)}"
        except Exception as e:
            logging.error(f"Ошибка запроса к модели: {e}")
            return f"Ошибка: {str(e)}"
    return "Ошибка: Неизвестная ошибка при запросе к модели"


def analyze_document(document_file, additional_context, progress=gr.Progress()):
    """Анализ задания на проектирование"""
    try:
        progress(0.1, desc="Проверка файла")
        if not document_file:
            return "Ошибка: Задание на проектирование обязательно для загрузки!", None

        document_path = document_file.name if hasattr(document_file, 'name') else document_file
        progress(0.2, desc="Извлечение текста")
        document_text = extract_text_from_file(document_path)
        if document_text.startswith("Ошибка"):
            return document_text, None

        progress(0.3, desc="Разбиение на пункты")
        clauses = split_document_into_clauses(document_text)
        if not clauses:
            return "Не найдены пункты в задании на проектирование", None

        progress(0.4, desc="Загрузка требований")
        requirement_list = load_requirements_from_dir(REQUIREMENTS_DIR)
        if not requirement_list:
            return (
                "Ошибка: Папка 'строительные_нормы' не содержит подходящих требований.\n"
                "Проверьте, что:\n"
                "- Папка существует и содержит файлы\n"
                "- Поддерживаемые форматы: .txt, .xlsx, .json, .doc, .docx\n"
                "- Файлы содержат текстовые требования"
            ), None

        # Формирование промта
        progress(0.5, desc="Формирование запроса")
        prompt = f"""
        Проведи анализ задания на проектирование на соответствие строительным нормам.
        Документ содержит {len(clauses)} пунктов.
        Основные пункты задания:
        {os.linesep.join([f"{i+1}. {c[:100]}{'...' if len(c) > 100 else ''}" for i, c in enumerate(clauses[:5])])}

        Дополнительный контекст:
        {additional_context[:500]}

        Примеры требований (первые 10):
        {os.linesep.join(requirement_list[:10])}

        Ответ должен содержать:
        1. Общую оценку соответствия
        2. Анализ по пунктам (соответствия/несоответствия)
        3. Рекомендации
        4. Итоговый вердикт
        """
        progress(0.6, desc="Запрос к модели")
        result = query_ollama(prompt)
        progress(0.8, desc="Формирование отчета")

        # Создаём отчёт
        temp_file = tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False, encoding="utf-8")
        report_path = temp_file.name
        temp_file.write("Анализ задания на проектирование\n")
        temp_file.write("="*50 + "\n")
        temp_file.write(f"Модель: {MODEL_NAME}\n")
        temp_file.write(f"Дата: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        temp_file.write(result)
        temp_file.close()

        progress(1.0, desc="Анализ завершен")
        return result, report_path

    except Exception as e:
        logging.exception("Критическая ошибка анализа")
        return f"Критическая ошибка: {str(e)}", None


def check_ollama_health():
    """Проверка доступности Ollama"""
    try:
        response = requests.get("http://127.0.0.1:11434", timeout=5)
        if response.status_code != 200:
            return False, "Ollama не отвечает"
        response = requests.post(
            "http://127.0.0.1:11434/api/generate",
            json={"model": MODEL_NAME, "prompt": "Тест", "stream": False},
            timeout=10
        )
        if response.status_code != 200:
            return False, f"Модель {MODEL_NAME} недоступна"
        return True, "Система готова к работе"
    except Exception as e:
        return False, f"Ошибка подключения: {str(e)}"


# Интерфейс Gradio
with gr.Blocks(title="Анализатор ЗНП", theme=gr.themes.Soft()) as demo:
    gr.Markdown("# 🏗️ Анализ задания на проектирование")
    gr.Markdown("Загрузите задание на проектирование и добавьте контекст для проверки на соответствие нормам.")

    status_text = gr.Markdown("Проверка состояния системы...")

    with gr.Row():
        with gr.Column(scale=2):
            gr.Markdown("### 📥 Входные данные")
            document_input = gr.File(
                label="Задание на проектирование",
                file_types=ALLOWED_EXTENSIONS
            )
            gr.Markdown(f"*Форматы:* {', '.join(ALLOWED_EXTENSIONS)} | *Макс. размер:* {MAX_FILE_SIZE_MB} МБ")
            context_input = gr.Textbox(
                label="Дополнительный контекст",
                lines=4,
                placeholder="Особенности проекта, требования заказчика и пр..."
            )
            analyze_button = gr.Button("Запустить анализ", variant="primary")

        with gr.Column(scale=3):
            gr.Markdown("### 📊 Результаты анализа")
            result_output = gr.Textbox(
                label="Результат анализа",
                lines=25,
                interactive=False
            )
            download_button = gr.File(
                label="Скачать полный отчет",
                visible=False
            )
            gr.Markdown("### 🚀 Производительность")
            progress_bar = gr.Slider(visible=False)

    # Обработчик
    def on_analyze(document_file, additional_context, progress=gr.Progress()):
        return analyze_document(document_file, additional_context, progress)

    analyze_button.click(
        fn=on_analyze,
        inputs=[document_input, context_input],
        outputs=[result_output, download_button]
    )

    def on_load():
        is_ready, msg = check_ollama_health()
        color = "green" if is_ready else "red"
        return gr.Markdown(f"<span style='color:{color}'>{msg}</span>")

    demo.load(on_load, outputs=status_text)


# Запуск
if __name__ == "__main__":
    demo.launch()