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
import json
from datetime import datetime

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler("app.log", encoding="utf-8"), # Основной лог
        logging.StreamHandler() # Вывод в консоль
    ]
)
logger = logging.getLogger(__name__)

# Конфигурация
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5:14b"
ALLOWED_EXTENSIONS = ['.pdf', '.doc', '.docx']
OCR_LANG = 'rus+eng'

# Установка пути к Poppler (Windows)
PDF2IMAGE_PATH = r'C:\popler\poppler-25.07.0\Library\bin'  # Замените на свой путь
# Установка пути к Tesseract
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'  # Замените на свой путь

# Путь для сохранения файлов обратной связи
FEEDBACK_DIR = "feedback"
os.makedirs(FEEDBACK_DIR, exist_ok=True)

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
        logger.error(f"Ошибка извлечения из PDF: {e}")
        return ""

def extract_text_from_doc(file_path):
    """Извлечение текста из DOC/DOCX"""
    try:
        doc = Document(file_path)
        return '\n'.join([p.text for p in doc.paragraphs])
    except Exception as e:
        logger.error(f"Ошибка извлечения из DOC: {e}")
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
                    "temperature": 0.1,
                    "num_predict": 8000, # Используем num_predict вместо max_tokens
                    "top_p": 0.85,
                    "top_k": 40,
                    "repeat_penalty": 1.1
                }
            },
            timeout=3500
        )
        response.raise_for_status() # Проверка на HTTP ошибки
        return response.json().get("response", "Ошибка: пустой ответ от модели")
    except requests.exceptions.RequestException as e:
        logger.error(f"Ошибка запроса к модели: {e}")
        return f"Ошибка сети: {str(e)}"
    except Exception as e:
        logger.error(f"Ошибка обработки ответа модели: {e}")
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
        Ты - эксперт по анализу протоколов сертификационных испытаний. 
        Анализируй документы строго по требованиям ГОСТ. Форматируй ответ с четкой структурой.
        Отвечай коротко, использу только ту информацию, которую получаешь на вход. Если информации нет, то так и указывай. Не придумывай ничего лишнего.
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
        {accreditation_text[:50000]}

        Протокол испытаний:
        {protocol_text[:50000]}

        Дополнительный контекст:
        {additional_context}

        Сформируй заключение:
        1. Соответствие ГОСТ Р 50.08.03.
        2. Соответствие области аккредитации.
        3. Выявленные несоответствия.
        
        """

        logger.info("Отправка запроса к модели...")
        result = query_ollama(prompt)
        logger.info("Ответ от модели получен.")

        # Сохраняем результат в файл
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8") as tmpfile:
            tmpfile.write(result)
            tmpfile_path = tmpfile.name

        return result, tmpfile_path

    except Exception as e:
        logger.error(f"Ошибка анализа: {e}")
        return f"Критическая ошибка: {str(e)}", None

def save_feedback(feedback_type, comment, result_text, protocol_name, accreditation_name):
    """Сохраняет обратную связь в JSON файл."""
    try:
        feedback_data = {
            "timestamp": datetime.now().isoformat(),
            "feedback_type": feedback_type, # "like" или "dislike"
            "comment": comment,
            "protocol_file": protocol_name,
            "accreditation_file": accreditation_name,
            "result_preview": result_text[:500] + ("..." if len(result_text) > 500 else "") # Превью результата
        }
        filename = f"feedback_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{feedback_type}.json"
        filepath = os.path.join(FEEDBACK_DIR, filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(feedback_data, f, ensure_ascii=False, indent=4)
        logger.info(f"Обратная связь ({feedback_type}) сохранена в {filepath}")
        return f"Спасибо за вашу оценку! ({feedback_type})"
    except Exception as e:
        logger.error(f"Ошибка сохранения обратной связи: {e}")
        return f"Ошибка при сохранении оценки: {str(e)}"

# Интерфейс Gradio
with gr.Blocks(title="Анализатор протоколов сертификационных испытаний") as demo:
    gr.Markdown("# Анализ протоколов сертификационных испытаний")
    gr.Markdown("Загрузите протокол испытаний и область аккредитации, добавьте дополнительный контекст.")

    # Состояния для передачи данных между функциями
    result_state = gr.State()
    protocol_name_state = gr.State()
    accreditation_name_state = gr.State()

    with gr.Row():
        with gr.Column():
            protocol_input = gr.File(label="Протокол испытаний", file_types=ALLOWED_EXTENSIONS)
            accreditation_input = gr.File(label="Область аккредитации", file_types=ALLOWED_EXTENSIONS)
            context_input = gr.Textbox(label="Дополнительный контекст", lines=4)
            analyze_button = gr.Button("Запустить анализ", variant="primary")
        with gr.Column():
            result_output = gr.Textbox(label="Результат анализа", lines=20)
            download_button = gr.File(label="Скачать отчет")
            
            # --- Блок обратной связи ---
            gr.Markdown("---")
            gr.Markdown("### Оцените результат:")
            with gr.Row():
                like_button = gr.Button("👍 Нравится", variant="secondary")
                dislike_button = gr.Button("👎 Не нравится", variant="secondary")
            feedback_comment = gr.Textbox(label="Комментарий (необязательно)", lines=2, max_lines=5)
            feedback_output = gr.Textbox(label="Статус оценки", interactive=False, visible=False) # Скрытое поле для вывода статуса

    # --- Функции обратного вызова ---
    
    # Функция для запуска анализа и обновления состояний
    def run_analysis(protocol_file, accreditation_file, context):
        if not protocol_file or not accreditation_file:
             return "Ошибка: Загрузите оба файла.", None, "", ""
        result_text, file_path = analyze_documents(protocol_file, accreditation_file, context)
        protocol_name = os.path.basename(protocol_file.name) if protocol_file else ""
        accreditation_name = os.path.basename(accreditation_file.name) if accreditation_file else ""
        return result_text, file_path, protocol_name, accreditation_name

    # Функция для сохранения "лайка"
    def on_like(comment, result, protocol_name, accreditation_name):
        return save_feedback("like", comment, result, protocol_name, accreditation_name)

    # Функция для сохранения "дизлайка"
    def on_dislike(comment, result, protocol_name, accreditation_name):
        return save_feedback("dislike", comment, result, protocol_name, accreditation_name)

    # --- Привязка событий ---
    analyze_button.click(
        fn=run_analysis,
        inputs=[protocol_input, accreditation_input, context_input],
        outputs=[result_output, download_button, protocol_name_state, accreditation_name_state]
    )

    like_button.click(
        fn=on_like,
        inputs=[feedback_comment, result_state, protocol_name_state, accreditation_name_state],
        outputs=feedback_output
    ).then(fn=lambda: gr.Info("Спасибо за положительную оценку!"), inputs=None, outputs=None) # Всплывающее уведомление

    dislike_button.click(
        fn=on_dislike,
        inputs=[feedback_comment, result_state, protocol_name_state, accreditation_name_state],
        outputs=feedback_output
    ).then(fn=lambda: gr.Info("Спасибо за вашу обратную связь!"), inputs=None, outputs=None) # Всплывающее уведомление

    # Обновление состояния результата при каждом изменении текста
    result_output.change(fn=lambda x: x, inputs=result_output, outputs=result_state)

if __name__ == "__main__":
    logger.info("Запуск приложения Gradio...")
    demo.launch(server_name="0.0.0.0", server_port=7860) # Можно настроить порт и адрес