import os
from datetime import datetime
import re
import gradio as gr
import ollama
from docx import Document as DocxDocument
import docx2txt
import pdfplumber

# Извлечение текста из файла
def extract_text_from_file(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext in [".doc", ".docx"]:
            return docx2txt.process(file_path)
        elif ext == ".pdf":
            with pdfplumber.open(file_path) as pdf:
                text = "\n".join(page.extract_text() for page in pdf.pages if page.extract_text())
            return text
        else:
            return "Неподдерживаемый формат файла"
    except Exception as e:
        return f"Ошибка при чтении файла: {str(e)}"

# Формирование промпта для ИИ
def create_prompt(template, content):
    prompt = f"""
Вы — эксперт по проверке заявлений на плановый инспекционный контроль.
Ваша задача — проанализировать предоставленное заявление и проверить его соответствие чек-листу.
Формируйте отчет в строго заданном формате: № п/п, критерий, результат (+/-), комментарий (если применимо).

Чек-лист:
{template}

Текст заявления:
{content[:3000]}

Проанализируйте заявление и выдайте результат проверки по каждому пункту чек-листа.
Если пункт найден — ставьте '+', если не найден — '-'.
"""

    return prompt

# Вызов ИИ модели Ollama
def analyze_with_ai(prompt, progress=gr.Progress()):
    progress(0.3, desc="Обращение к модели...")
    try:
        response = ollama.generate(model='deepseek-r1:latest', prompt=prompt)
        result = response.get("response", "Не удалось получить ответ от модели")
        return result
    except Exception as e:
        return f"Ошибка при обращении к модели: {e}"

# Сохранение отчета
def save_report(report_text):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"отчет_по_заявлению_{timestamp}.txt"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(report_text)
    return filename

# Основная функция обработки
def process_application(file, progress=gr.Progress()):
    if not file:
        return "Файл не загружен.", None

    progress(0.2, desc="Чтение файла...")
    content = extract_text_from_file(file.name)

    if "Ошибка" in content:
        return content, None

    # Чек-лист в виде строки
    checklist_template = """
1. Полное и сокращённое (в случае, если имеется) наименование юридического лица, организационно-правовая форма
2. Идентификационный номер налогоплательщика
3. Адрес места(мест) осуществления деятельности
4. Номер контактного телефона, адрес электронной почты
5. Дата начала проведения инспекционного контроля
6. Подпись руководителя или уполномоченного представителя
7. Печать организации (если имеется)
8. Ссылка на Правила аккредитации (пункт 37 Правил аккредитации)
9. Ссылка на приказ Госкорпорации «Росатом» от 01.11.2017 № 1/39-НПА
"""

    progress(0.5, desc="Формирование запроса для ИИ...")
    prompt = create_prompt(checklist_template, content)

    progress(0.7, desc="Анализ заявления...")
    report = analyze_with_ai(prompt, progress)

    progress(0.9, desc="Сохранение отчета...")
    report_filename = save_report(report)

    progress(1.0, desc="Готово!")
    return report, report_filename

# Интерфейс Gradio
with gr.Blocks(title="Проверка заявления по чек-листу") as demo:
    gr.Markdown("# Проверка заявления на плановый инспекционный контроль")
    gr.Markdown("Загрузите заявление, и система проверит его по чек-листу с помощью ИИ.")

    with gr.Row():
        file_input = gr.File(label="Загрузите заявление (.doc, .docx, .pdf)", type="filepath")

    btn_analyze = gr.Button("Проверить заявление", variant="primary")
    status_box = gr.Textbox(label="Статус")
    output_report = gr.Textbox(label="Результат проверки", lines=20)
    download_btn = gr.File(label="Скачать отчет")

    btn_analyze.click(
        fn=process_application,
        inputs=[file_input],
        outputs=[output_report, download_btn]
    ).then(
        lambda: "✅ Проверка завершена", None, status_box
    )

if __name__ == "__main__":
    demo.launch()