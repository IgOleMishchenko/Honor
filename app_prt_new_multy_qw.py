import gradio as gr
import os
import tempfile
import requests
from PyPDF2 import PdfReader
from docx import Document
import pdf2image
from PIL import Image
import base64
import logging
import json
from datetime import datetime
import shutil
from io import BytesIO

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler("app.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Конфигурация
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5vl:7b"
ALLOWED_EXTENSIONS = ['.pdf', '.doc', '.docx']
DEFAULT_POPPLER_PATH = r'C:\popler\poppler-25.07.0\Library\bin'

def find_poppler_path():
    """Ищет Poppler: сначала в PATH, потом по резервному пути."""
    if shutil.which("pdftoppm"):
        logger.info("Poppler найден в PATH.")
        return None
    if os.path.exists(DEFAULT_POPPLER_PATH) and os.path.isfile(os.path.join(DEFAULT_POPPLER_PATH, "pdftoppm.exe")):
        logger.info(f"Poppler найден по резервному пути: {DEFAULT_POPPLER_PATH}")
        return DEFAULT_POPPLER_PATH
    logger.error("Poppler не найден ни в PATH, ни по резервному пути.")
    return None

def image_to_base64(img: Image.Image) -> str:
    buffer = BytesIO()
    img.save(buffer, format="JPEG", quality=90)
    b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
    buffer.close()
    return b64

def extract_images_from_pdf(file_path):
    poppler_path = find_poppler_path()
    if poppler_path is None and shutil.which("pdftoppm") is None:
        raise RuntimeError(
            "Poppler не найден. Установите Poppler и добавьте pdftoppm в PATH, "
            "либо поместите его в: C:\\popler\\poppler-25.07.0\\Library\\bin"
        )
    try:
        images = pdf2image.convert_from_path(
            file_path,
            dpi=200,
            poppler_path=poppler_path
        )
        logger.info(f"Из PDF извлечено {len(images)} изображений.")
        return images
    except Exception as e:
        logger.error(f"Ошибка конвертации PDF: {e}")
        raise

def extract_text_from_pdf(file_path):
    try:
        reader = PdfReader(file_path)
        text = ""
        for page in reader.pages:
            extracted = page.extract_text()
            if extracted:
                text += extracted + "\n"
        return text.strip()
    except Exception as e:
        logger.error(f"Ошибка извлечения текста из PDF: {e}")
        return ""

def extract_text_from_doc(file_path):
    try:
        doc = Document(file_path)
        return '\n'.join([p.text for p in doc.paragraphs if p.text.strip()])
    except Exception as e:
        logger.error(f"Ошибка извлечения из DOC/DOCX: {e}")
        return ""

def prepare_multimodal_input(protocol_file, accreditation_text, additional_context):
    ext = os.path.splitext(protocol_file.name)[1].lower()
    prompt_text = f"""Ты — эксперт по ГОСТ Р 50.08.03-2017 и аккредитации испытательных лабораторий.
Проанализируй документ(ы) строго по требованиям ГОСТ Р 50.08.03-2017:

1. Уникальная идентификация каждой страницы (номер страницы, общее количество)
2. Регистрация в системе управления документами ИЛ
3. Наименование и адрес ИЛ, номер и дата аттестата аккредитации
4. Информация о продукции для идентификации
5. Дата получения образца и дата проведения испытаний
6. Ссылка на акт отбора образца (при необходимости)
7. Сведения о методиках испытаний
8. Результаты испытаний с указанием погрешности
9. Описание работ с нарушениями или запись об их отсутствии
10. Сведения о средствах измерения (даты поверки, сроки действия)
11. Сведения об испытательном оборудовании (даты аттестации)
12. Подписи специалистов ИЛ и утверждение руководителем
13. Подписи присутствовавших лиц (если есть)
14. Указание о распространении результатов только на испытанные образцы
15. Отсутствие выводов о соответствии/несоответствии

Область аккредитации (фрагмент):
{accreditation_text[:100000]}
Проверь методы измерений, методики испытаний и испытываемую продукцию в протоколе сертификационных испытаний на соответствие области аккредитации испытательной лаборатории

Дополнительный контекст:
{additional_context or 'Отсутствует'}

ИНСТРУКЦИЯ:
— Если документ полностью соответствует требованиям, ответь ровно:
1. Протокол соответствует требованиям ГОСТ 50.08.03.
- Если методы измерений, методики испытаний и испытываемая продукция полностью соответствует области аккредитации, ответь ровно:
2. Протокол соответствует области аккредитации испытательной лаборатории".

— Если есть несоответствия, перечисли ТОЛЬКО их кратко, без пояснений.
НЕ добавляй вводных фраз, заголовков, рекомендаций.
"""

    if ext == ".pdf":
        machine_text = extract_text_from_pdf(protocol_file.name)
        if machine_text:
            logger.info("PDF содержит машинный текст — отправка как текст.")
            return f"Текст протокола:\n{machine_text[:4000]}\n\n" + prompt_text, None

        try:
            images = extract_images_from_pdf(protocol_file.name)
            image_tags = "\n".join([f'<img src="image/jpeg;base64,{image_to_base64(img)}"/>' for img in images])
            return image_tags + "\n" + prompt_text, None
        except Exception as e:
            return None, f"Ошибка обработки PDF-скана: {str(e)}"

    else:
        text = extract_text_from_doc(protocol_file.name)
        if not text:
            return None, "Не удалось извлечь текст из документа."
        return f"Текст документа:\n{text[:100000]}\n\n" + prompt_text, None

def query_ollama_multimodal(prompt):
    try:
        response = requests.post(
            OLLAMA_API_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.0,
                    "num_predict": 10000,
                    "top_p": 0.9,
                    "repeat_penalty": 1.05
                }
            },
            timeout=3500
        )
        response.raise_for_status()
        return response.json().get("response", "").strip()
    except Exception as e:
        logger.error(f"Ошибка запроса к модели: {e}")
        return f"Ошибка: {str(e)}"

def analyze_single_document(protocol_file, accreditation_text, additional_context):
    prompt, error = prepare_multimodal_input(protocol_file, accreditation_text, additional_context)
    if error:
        return error

    logger.info("Отправка запроса к qwen2-vl...")
    result = query_ollama_multimodal(prompt)
    logger.info("Ответ от модели получен.")

    if not result:
        result = "Ошибка: модель вернула пустой ответ."
    return result

def analyze_multiple_documents(protocol_files, accreditation_files, additional_context):
    # Извлечение текста из областей аккредитации
    accreditation_texts = []
    for acc_file in accreditation_files:
        acc_ext = os.path.splitext(acc_file.name)[1].lower()
        if acc_ext == ".pdf":
            text = extract_text_from_pdf(acc_file.name)
        else:
            text = extract_text_from_doc(acc_file.name)
        if text:
            accreditation_texts.append(text)
        else:
            return f"Ошибка: не удалось извлечь текст из области аккредитации: {os.path.basename(acc_file.name)}", None

    full_report = []
    for idx, protocol_file in enumerate(protocol_files, start=1):
        acc_text = accreditation_texts[min(idx - 1, len(accreditation_texts) - 1)]
        protocol_name = os.path.basename(protocol_file.name)
        logger.info(f"Анализ протокола {idx}: {protocol_name}")

        result = analyze_single_document(protocol_file, acc_text, additional_context)
        full_report.append(f"=== Протокол {idx}: {protocol_name} ===\n{result}\n")

    full_text = "\n".join(full_report).strip()

    with tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8") as tmpfile:
        tmpfile.write(full_text)
        tmpfile_path = tmpfile.name

    return full_text, tmpfile_path

def save_feedback(feedback_type, comment, result_text, protocol_names, accreditation_names):
    try:
        feedback_data = {
            "timestamp": datetime.now().isoformat(),
            "feedback_type": feedback_type,
            "comment": comment,
            "protocol_files": protocol_names,
            "accreditation_files": accreditation_names,
            "result_preview": result_text[:500] + ("..." if len(result_text) > 500 else "")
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

# === Gradio UI ===
FEEDBACK_DIR = "feedback"
os.makedirs(FEEDBACK_DIR, exist_ok=True)

with gr.Blocks(title="Анализатор протоколов (qwen2-vl)") as demo:
    gr.Markdown("# Анализ протоколов сертификационных испытаний")
    gr.Markdown("""
    Поддержка:
    - До 5 протоколов и до 5 областей аккредитации
    - Текстовых PDF/DOCX
    - Сканов PDF (требуется Poppler)
    """)

    result_state = gr.State()
    protocol_names_state = gr.State()
    accreditation_names_state = gr.State()

    with gr.Row():
        with gr.Column():
            protocol_input = gr.Files(label="Протоколы испытаний (макс. 5)", file_types=ALLOWED_EXTENSIONS, file_count="multiple")
            accreditation_input = gr.Files(label="Области аккредитации (макс. 5)", file_types=ALLOWED_EXTENSIONS, file_count="multiple")
            context_input = gr.Textbox(label="Дополнительный контекст", lines=3)
            analyze_button = gr.Button("Запустить анализ", variant="primary")
        with gr.Column():
            result_output = gr.Textbox(label="Результат анализа", lines=20)
            download_button = gr.File(label="Скачать общий отчёт")
            gr.Markdown("---")
            gr.Markdown("### Оцените результат:")
            with gr.Row():
                like_button = gr.Button("👍 Нравится", variant="secondary")
                dislike_button = gr.Button("👎 Не нравится", variant="secondary")
            feedback_comment = gr.Textbox(label="Комментарий (необязательно)", lines=2, max_lines=5)
            feedback_output = gr.Textbox(label="Статус оценки", interactive=False, visible=False)

    def run_analysis(protocol_files, accreditation_files, context):
        if not protocol_files:
            return "Ошибка: загрузите хотя бы один протокол.", None, [], []
        if not accreditation_files:
            return "Ошибка: загрузите хотя бы одну область аккредитации.", None, [], []
        
        if len(protocol_files) > 5:
            return "Ошибка: можно загрузить не более 5 протоколов.", None, [], []
        if len(accreditation_files) > 5:
            return "Ошибка: можно загрузить не более 5 областей аккредитации.", None, [], []

        result_text, file_path = analyze_multiple_documents(protocol_files, accreditation_files, context)
        protocol_names = [os.path.basename(f.name) for f in protocol_files]
        accreditation_names = [os.path.basename(f.name) for f in accreditation_files]
        return result_text, file_path, protocol_names, accreditation_names

    def on_like(comment, result, protocol_names, accreditation_names):
        return save_feedback("like", comment, result, protocol_names, accreditation_names)

    def on_dislike(comment, result, protocol_names, accreditation_names):
        return save_feedback("dislike", comment, result, protocol_names, accreditation_names)

    analyze_button.click(
        fn=run_analysis,
        inputs=[protocol_input, accreditation_input, context_input],
        outputs=[result_output, download_button, protocol_names_state, accreditation_names_state]
    )

    like_button.click(
        fn=on_like,
        inputs=[feedback_comment, result_state, protocol_names_state, accreditation_names_state],
        outputs=feedback_output
    ).then(fn=lambda: gr.Info("Спасибо за положительную оценку!"), inputs=None, outputs=None)

    dislike_button.click(
        fn=on_dislike,
        inputs=[feedback_comment, result_state, protocol_names_state, accreditation_names_state],
        outputs=feedback_output
    ).then(fn=lambda: gr.Info("Спасибо за вашу обратную связь!"), inputs=None, outputs=None)

    result_output.change(fn=lambda x: x, inputs=result_output, outputs=result_state)

if __name__ == "__main__":
    poppler_ok = (shutil.which("pdftoppm") is not None) or (
        os.path.exists(DEFAULT_POPPLER_PATH) and os.path.isfile(os.path.join(DEFAULT_POPPLER_PATH, "pdftoppm.exe"))
    )
    if poppler_ok:
        logger.info("✅ Poppler доступен. Поддержка сканов PDF включена.")
    else:
        logger.warning("⚠️ Poppler не найден. Сканы PDF обрабатываться не будут.")

    demo.launch(server_name="0.0.0.0", server_port=7860)