import gradio as gr
import os
import tempfile
import requests
import json
import logging
import re
import platform
from pathlib import Path
from PyPDF2 import PdfReader
from docx import Document
import pdf2image
import pytesseract
from PIL import Image
import pandas as pd

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("analyzer.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

# Конфигурация
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen3:14b"
ALLOWED_EXTENSIONS = ['.pdf', '.doc', '.docx', '.txt']
REQUIREMENTS_DIR = "Строительные_нормы"
OCR_LANG = 'rus+eng'
MAX_FILE_SIZE_MB = 20  # Максимальный размер файла

# Автоопределение путей (Windows vs Unix)
if platform.system() == "Windows":
    PDF2IMAGE_PATH = r"C:\poppler-24.02.0\Library\bin"  # Укажите свой путь
    TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
else:
    PDF2IMAGE_PATH = None  # Должен быть в PATH
    TESSERACT_CMD = "tesseract"

# Установка Tesseract
if platform.system() == "Windows":
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD


def normalize_code(code: str) -> str:
    """Нормализация кода: убираем пробелы, регистр, знаки препинания"""
    return re.sub(r'\s+', '', code.strip().upper())


def extract_text_from_pdf(file_path):
    """Извлечение текста из PDF с возможностью OCR"""
    try:
        reader = PdfReader(file_path)
        text = ""
        for page in reader.pages:
            extracted = page.extract_text()
            if extracted:
                text += extracted + "\n"
        text = text.strip()

        # Если текст пуст — делаем OCR
        if not text:
            logging.info("Текст в PDF не найден, запускаем OCR...")
            images = pdf2image.convert_from_path(
                file_path,
                dpi=150,
                poppler_path=PDF2IMAGE_PATH
            )
            for img in images:
                text += pytesseract.image_to_string(img, lang=OCR_LANG) + "\n"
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
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception as e:
            logging.error(f"Ошибка чтения TXT: {e}")
            return ""
    else:
        raise ValueError("Формат файла не поддерживается")


def load_requirements_from_dir(directory):
    """Загрузка требований из всех поддерживаемых файлов в указанной папке"""
    if not os.path.exists(directory):
        logging.warning(f"Папка '{directory}' не найдена")
        return []

    all_requirements = []
    pattern = r'(?:ГОСТ|СНиП|СП|РД|ОКПД2)?[^\w]*?(\d{2}\.\d{2}\.\d{2}(?:\.\d{3})?)'

    for filename in os.listdir(directory):
        file_path = os.path.join(directory, filename)
        if not os.path.isfile(file_path):
            continue

        ext = os.path.splitext(filename)[1].lower()

        try:
            if ext in (".xls", ".xlsx"):
                df = pd.read_excel(file_path, sheet_name=None)
                for sheet in df.values():
                    for cell in sheet.values.flat:
                        if isinstance(cell, str):
                            matches = re.findall(pattern, cell)
                            all_requirements.extend([f"{cell.split(match)[0].strip()} {match}".strip() for match in matches])

            elif ext == ".json":
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    reqs = data.get("requirements", [])
                    all_requirements.extend(reqs)

            elif ext in (".txt", ".doc", ".docx", ".pdf"):
                text = extract_text_from_file(file_path)
                matches = re.findall(pattern, text)
                prefixes = ["ГОСТ", "СНиП", "СП", "РД", "ОКПД2"]
                for match in matches:
                    # Простое восстановление префикса
                    for prefix in prefixes:
                        if re.search(rf'\b{prefix}\b.*?\b{match}\b', text, re.I):
                            all_requirements.append(f"{prefix} {match}")
                            break
                    else:
                        all_requirements.append(match)

            else:
                logging.warning(f"Формат файла {file_path} не поддерживается для загрузки требований")

        except Exception as e:
            logging.error(f"Ошибка обработки {file_path}: {e}")
            continue

    # Удаление дубликатов с сохранением порядка
    seen = set()
    unique = []
    for req in all_requirements:
        norm = normalize_code(req)
        if norm not in seen:
            seen.add(norm)
            unique.append(req)
    return unique


def check_building_requirements(document_text, requirement_list):
    """Проверка наличия строительных требований в документе"""
    if not requirement_list:
        return {"found": [], "missing": []}

    # Извлечение всех кодов из текста
    pattern = r'(?:ГОСТ|СНиП|СП|РД|ОКПД2)?[^\w]*?(\d{2}\.\d{2}\.\d{2}(?:\.\d{3})?)'
    found_codes = re.findall(pattern, document_text, re.I)
    found_full = []
    for code in found_codes:
        # Попробуем найти полную строку с префиксом
        match = re.search(rf'(?:ГОСТ|СНиП|СП|РД|ОКПД2)?[^\w]*?{re.escape(code)}', document_text, re.I)
        if match:
            found_full.append(match.group(0).strip(" .:;,"))

    # Нормализуем найденные коды
    normalized_found = {normalize_code(code) for code in found_full}

    results = {"found": [], "missing": []}
    for req in requirement_list:
        if normalize_code(req) in normalized_found:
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
                    "temperature": 0.2,
                    "max_tokens": 2000,
                    "top_p": 0.85
                }
            },
            timeout=3500
        )
        response.raise_for_status()
        return response.json().get("response", "Ответ модели пуст.")
    except requests.ConnectionError:
        return "Ошибка: Не удалось подключиться к Ollama. Убедитесь, что сервер запущен."
    except requests.Timeout:
        return "Ошибка: Таймаут запроса к модели."
    except Exception as e:
        logging.error(f"Ошибка запроса к модели: {e}")
        return f"Ошибка: {str(e)}"


def analyze_document(document_file, additional_context):
    """Анализ задания на проектирование"""
    try:
        if not document_file:
            return "Ошибка: Загрузите задание на проектирование.", None

        # Проверка размера файла
        file_size_mb = os.path.getsize(document_file.name) / (1024 * 1024)
        if file_size_mb > MAX_FILE_SIZE_MB:
            return f"Ошибка: Файл слишком большой ({file_size_mb:.1f} MB). Максимум — {MAX_FILE_SIZE_MB} MB.", None

        document_path = document_file.name
        document_text = extract_text_from_file(document_path)

        if not document_text.strip():
            return "Ошибка: Не удалось извлечь текст из документа.", None

        # Проверка требований
        requirement_check = check_building_requirements(document_text, BUILDING_REQUIREMENTS)

        # Ограничение контекста
        truncated_text = document_text[:3000]
        context_preview = (additional_context or "не задан")[:500]

        # Формирование промпта
        prompt = f"""
Ты — эксперт по строительным нормам и проектной документации. Проанализируй задание на проектирование.

### Задача:
Проверь, все ли обязательные нормативные документы указаны в проекте. Отсутствующие — критичны.

### Отсутствующие требования:
{', '.join(requirement_check['missing']) if requirement_check['missing'] else 'Все требования найдены'}

### Текст задания (фрагмент):
{truncated_text}

### Дополнительный контекст:
{context_preview}

### Формат ответа:
1. **Обнаруженные требования:** {', '.join(requirement_check['found']) or 'не найдены'}
2. **Отсутствующие требования:** {', '.join(requirement_check['missing']) or 'все требования соблюдены'}
3. **Вывод:** {'Проект не соответствует нормам: отсутствуют ссылки на требования.' if requirement_check['missing'] else 'Проект соответствует нормам.'}
4. **Рекомендации:** {'Укажите недостающие нормативные документы.' if requirement_check['missing'] else 'Никаких действий не требуется.'}
"""

        result = query_ollama(prompt)

        # Сохранение в временный файл
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8")
        temp_file.write(f"=== Отчет по анализу задания ===\n\n")
        temp_file.write(f"Обнаружено требований: {len(requirement_check['found'])}\n")
        temp_file.write(f"Отсутствует: {len(requirement_check['missing'])}\n\n")
        temp_file.write(f"Найденные: {', '.join(requirement_check['found']) or '—'}\n")
        temp_file.write(f"Пропущенные: {', '.join(requirement_check['missing']) or '—'}\n\n")
        temp_file.write(f"Анализ модели:\n{result}")
        temp_file.close()

        return result, temp_file.name

    except Exception as e:
        logging.error(f"Критическая ошибка анализа: {e}")
        return f"Ошибка обработки: {str(e)}", None


# Загрузка требований
BUILDING_REQUIREMENTS = load_requirements_from_dir(REQUIREMENTS_DIR)

# Проверка Ollama
try:
    requests.get("http://localhost:11434", timeout=5)
    logging.info("Ollama доступен")
except:
    logging.error("Ollama не отвечает. Запустите 'ollama serve'")

# Интерфейс
with gr.Blocks(title="Анализатор заданий на проектирование") as demo:
    gr.Markdown("# 🏗️ Анализ заданий на проектирование")
    gr.Markdown("Загрузите задание и проверьте соответствие строительным нормам.")

    with gr.Row():
        with gr.Column():
            document_input = gr.File(label="Задание на проектирование", file_types=ALLOWED_EXTENSIONS)
            context_input = gr.Textbox(label="Дополнительный контекст", lines=4, placeholder="Например: тип здания, регион строительства...")
            analyze_button = gr.Button("🔍 Запустить анализ", variant="primary")
        with gr.Column():
            result_output = gr.Textbox(label="Результат анализа", lines=20)
            download_button = gr.File(label="📥 Скачать отчет")

    analyze_button.click(
        fn=analyze_document,
        inputs=[document_input, context_input],
        outputs=[result_output, download_button]
    )

    # Статус при запуске
    if not BUILDING_REQUIREMENTS:
        gr.Markdown("⚠️ Внимание: Реестр требований пуст. Проверьте папку `Строительные_нормы`.")


if __name__ == "__main__":
    demo.launch(server_name="127.0.0.1", server_port=7860)