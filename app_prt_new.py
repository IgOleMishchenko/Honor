import gradio as gr
import os
import tempfile
import requests
from PyPDF2 import PdfReader
from docx import Document
import pdf2image
import pytesseract
from PIL import Image
import logging

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# Конфигурация
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "deepseek-r1:latest"
ALLOWED_EXTENSIONS = ['.pdf', '.doc', '.docx']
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
    else:
        raise ValueError("Формат файла не поддерживается")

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

def analyze_documents(protocol_file, accreditation_file, additional_context):
    """Анализ протокола и области аккредитации"""
    try:
        if not protocol_file or not accreditation_file:
            return "Ошибка: Все файлы обязательны для загрузки!", None

        # Получаем путь к временным файлам
        protocol_path = protocol_file.name if hasattr(protocol_file, 'name') else protocol_file
        accreditation_path = accreditation_file.name if hasattr(accreditation_file, 'name') else accreditation_file

        # Извлечение текста
        protocol_text = extract_text_from_file(protocol_path)
        accreditation_text = extract_text_from_file(accreditation_path)

        # Текст ГОСТ
        gost_text = """
        ГОСТ Р 50.08.03-2017 — Требования к оформлению протоколов испытаний:
        1. Протокол сертификационных испытаний на каждой странице должен иметь уникальную идентификацию, указание общего количества страниц, номера страницы, количества экземпляров;
        2. Протокол должен быть зарегистрирован в системе управления документацией ИЛ;
        3. протокол должен содержать наименование и адрес ИЛ, номер и дату аттестата аккредитации ИЛ,
        ссылку на соответствующий пункт области аккредитации;
        4. Протокол должен содержать информацию о продукции, в отношении которой проводились сертификационные испытания, позволяющую ее идентифицировать;
        5. В протоколе должны быть указаны дата получения испытуемого образца и дата (даты) проведения испытания;
        6. Протокол должен содержать ссылку на акт отбора образца с приложением соответствующего
        акта (при необходимости);
        7. В протоколе сертификационных испытаний должны быть приведены сведения о методиках (методах) испытаний и измерений, в том числе методиках (методах) испытаний и измерений организации
        (рабочих методиках);
        8. В протоколе должны быть приведены полученные результаты сертификационных испытаний, все
        количественные результаты испытаний и измерений должны представляться с указанием характеристик погрешности (неопределенности) или достоверности контроля;
        9. Протокол должен содержать описание работ при проведении сертификационных испытаний, выполненных с нарушением установленных требований; в случае если нарушений выявлено не было, об
        этом должна формироваться соответствующая запись;
        10. В протоколе должны быть указаны сведения об используемых СИ, представлены сведения о поверке СИ (датах, сроках действия);
        11. В протоколе должны быть указаны сведения об используемом ИО, представлены сведения о его
        аттестации (датах, сроках действия);
        12. Протокол сертификационных испытаний должен содержать сведения о лицах, проводивших
        испытания, подписываться соответствующими специалистами ИЛ и утверждаться руководителем ИЛ
        либо специально уполномоченным на это лицом;
        13. подписи лиц, присутствовавших на испытаниях и не являющихся сотрудниками ИЛ, должны выделяться отдельным разделом с соответствующим комментарием;
        14. Протокол сертификационных испытаний должен содержать указание о распространении результатов испытаний только на испытанные образцы, а также указание о недопустимости полной или частичной перепечатки протокола без разрешения ИЛ.
        15. Протокол сертификационных испытаний не должен содержать выводов о соответствии (несоответствии) испытываемой продукции (образца продукции) обязательным требованиям.
        """

        # Формирование промпта
        prompt = f"""
        Проведи анализ протокола испытаний на соответствие ГОСТ Р 50.08.03 и области аккредитации.

        Требования ГОСТ:
        {gost_text}

        Область аккредитации:
        {accreditation_text[:5000]}

        Протокол испытаний:
        {protocol_text[:5000]}

        Дополнительный контекст:
        {additional_context}

        Сформируй заключение:
        1. Соответствие ГОСТ Р 50.08.03.
        2. Соответствие области аккредитации.
        3. Выявленные несоответствия.
        4. Рекомендации по устранению.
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

def generate_report_file(result_text):
    """Создание файла с результатом"""
    with tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8") as tmpfile:
        tmpfile.write(result_text)
        return tmpfile.name

# Интерфейс Gradio
with gr.Blocks(title="Анализатор протоколов сертификационных испытаний") as demo:
    gr.Markdown("# Анализ протоколов сертификационных испытаний")
    gr.Markdown("Загрузите протокол испытаний и область аккредитации, добавьте дополнительный контекст.")

    with gr.Row():
        with gr.Column():
            protocol_input = gr.File(label="Протокол испытаний", file_types=ALLOWED_EXTENSIONS)
            accreditation_input = gr.File(label="Область аккредитации", file_types=ALLOWED_EXTENSIONS)
            context_input = gr.Textbox(label="Дополнительный контекст", lines=4)
            analyze_button = gr.Button("Запустить анализ", variant="primary")
        with gr.Column():
            result_output = gr.Textbox(label="Результат анализа", lines=25)
            download_button = gr.File(label="Скачать отчет")

    def on_analyze(*args):
        result_text, file_path = analyze_documents(*args)
        return result_text, file_path

    analyze_button.click(
        fn=on_analyze,
        inputs=[protocol_input, accreditation_input, context_input],
        outputs=[result_output, download_button]
    )

if __name__ == "__main__":
    demo.launch()