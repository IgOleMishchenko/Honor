import gradio as gr
from transformers import AutoTokenizer, AutoModelForCausalLM, pipeline
import torch
import pdfplumber
from docx import Document
import pytesseract
from pdf2image import convert_from_path
import tempfile
import os
import re
import fitz  # PyMuPDF для обработки PDF
import io

# Инициализация модели
model_name = "Qwen3:14b"
tokenizer = AutoTokenizer.from_pretrained(model_name)
model = AutoModelForCausalLM.from_pretrained(
    model_name,
    device_map="auto",
    torch_dtype=torch.bfloat16
)
pipe = pipeline(
    "text-generation",
    model=model,
    tokenizer=tokenizer,
    max_new_tokens=2048
)

# Функции для извлечения текста
def extract_text(file_info):
    """Извлекает текст из файлов разных форматов"""
    if not file_info:
        return ""
    
    file_path = file_info.name
    file_ext = os.path.splitext(file_path)[1].lower()
    
    try:
        if file_ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        
        elif file_ext == '.docx':
            doc = Document(file_path)
            return '\n'.join([para.text for para in doc.paragraphs])
        
        elif file_ext == '.pdf':
            return extract_text_from_pdf(file_path)
        
        elif file_ext == '.doc':
            return extract_text_from_doc(file_path)
        
        return f"Неподдерживаемый формат файла: {file_ext}"
    
    except Exception as e:
        return f"Ошибка обработки файла: {str(e)}"

def extract_text_from_pdf(pdf_path):
    """Обрабатывает PDF (текстовые и сканированные)"""
    text = ""
    
    # Попытка извлечь текст напрямую
    try:
        # Используем PyMuPDF для более надежного извлечения
        with fitz.open(pdf_path) as doc:
            for page in doc:
                text += page.get_text()
    except:
        text = ""
    
    # Если текст не извлечен - используем OCR
    if not text.strip():
        try:
            images = convert_from_path(pdf_path)
            for img in images:
                text += pytesseract.image_to_string(img, lang='rus+eng')
        except Exception as e:
            text = f"Ошибка OCR: {str(e)}"
    
    return text

def extract_text_from_doc(doc_path):
    """Конвертирует DOC в DOCX для обработки"""
    try:
        # Временное решение: попытка прочитать как бинарный файл
        with open(doc_path, 'rb') as f:
            return extract_text_from_docx(io.BytesIO(f.read()))
    except Exception as e:
        return f"Ошибка чтения DOC файла: {str(e)}"

def extract_text_from_docx(file_content):
    """Чтение DOCX из потока байтов"""
    doc = Document(file_content)
    return '\n'.join([para.text for para in doc.paragraphs])

# Функция анализа
def analyze_documents(protocol_file, gost_file, accreditation_file):
    """Анализирует документы с помощью модели"""
    # Извлечение текста
    protocol_text = extract_text(protocol_file) if protocol_file else ""
    gost_text = extract_text(gost_file) if gost_file else ""
    accreditation_text = extract_text(accreditation_file) if accreditation_file else ""

    # Формирование промпта
    prompt = f"""
    [INST] <<SYS>>
    Вы - эксперт по анализу протоколов испытаний. Проверьте соответствие протокола ГОСТ 50.08.03 и области аккредитации лаборатории.
    <</SYS>>

    ### Текст ГОСТ 50.08.03:
    {gost_text[:10000]}

    ### Область аккредитации лаборатории:
    {accreditation_text[:10000]}

    ### Протокол испытаний:
    {protocol_text[:15000]}

    ### Задачи:
    1. Проверьте обязательные разделы протокола согласно ГОСТ
    2. Сравните методы испытаний с областью аккредитации
    3. Выявите расхождения и несоответствия
    4. Сформулируйте заключение о соответствии

    ### Формат вывода:
    - Заголовок "ЗАКЛЮЧЕНИЕ"
    - Разделы: "Соответствие ГОСТ", "Соответствие аккредитации", "Выявленные проблемы", "Рекомендации"
    - Краткие выводы по каждому пункту
    - Итоговая оценка: "Соответствует" или "Не соответствует" [/INST]
    """
    
    # Генерация ответа
    try:
        response = pipe(
            prompt,
            max_new_tokens=2048,
            temperature=0.2,
            do_sample=True
        )[0]['generated_text']
        
        # Извлекаем только ответ после последнего [/INST]
        if "[/INST]" in response:
            response = response.split("[/INST]")[-1].strip()
        
        return clean_response(response)
    
    except Exception as e:
        return f"Ошибка генерации: {str(e)}"

def clean_response(text):
    """Форматирование ответа модели"""
    # Удаляем технические теги
    clean_text = re.sub(r"<\|.*?\|>", "", text)
    clean_text = re.sub(r"\[(INST|SYS).*?\]", "", clean_text)
    
    # Улучшаем форматирование
    sections = {
        "ЗАКЛЮЧЕНИЕ": "## ЗАКЛЮЧЕНИЕ\n",
        "Соответствие ГОСТ": "\n## Соответствие ГОСТ 50.08.03\n",
        "Соответствие аккредитации": "\n## Соответствие области аккредитации\n",
        "Выявленные проблемы": "\n## Выявленные проблемы\n",
        "Рекомендации": "\n## Рекомендации\n"
    }
    
    for section, header in sections.items():
        if section in clean_text:
            clean_text = clean_text.replace(section, header)
    
    return clean_text.strip()

# Gradio интерфейс
with gr.Blocks(title="Анализ протоколов испытаний", css=".gradio-container {max-width: 900px !important}") as app:
    gr.Markdown("""
    ## 🔍 Анализ протоколов испытаний на соответствие ГОСТ 50.08.03
    *Проверка соответствия протоколов испытаний требованиям ГОСТ и области аккредитации лаборатории*
    """)
    
    with gr.Row():
        with gr.Column():
            gr.Markdown("### 📄 Загрузите документы")
            protocol = gr.File(
                label="Протокол испытаний", 
                file_types=[".pdf", ".doc", ".docx", ".txt"]
            )
            gost = gr.File(
                label="ГОСТ 50.08.03", 
                file_types=[".pdf", ".doc", ".docx"]
            )
            accreditation = gr.File(
                label="Область аккредитации ИЛ", 
                file_types=[".pdf", ".doc", ".docx", ".txt"]
            )
            btn = gr.Button("Анализировать", variant="primary")
        
        with gr.Column():
            gr.Markdown("### 📝 Результаты анализа")
            result = gr.Markdown(
                label="Заключение", 
                show_label=False
            )
    
    btn.click(
        analyze_documents,
        inputs=[protocol, gost, accreditation],
        outputs=result
    )

    gr.Examples(
        examples=[
            ["sample_protocol.pdf", "gost_500803.pdf", "accreditation.docx"]
        ],
        inputs=[protocol, gost, accreditation],
        outputs=result,
        fn=analyze_documents,
        cache_examples=False
    )

if __name__ == "__main__":
    app.launch(
        server_port=7861, 
        share=False,
        show_error=True
    )