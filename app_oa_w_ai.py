import os
from datetime import datetime
import difflib
from docx import Document as DocxDocument
from docx.shared import RGBColor
import docx2txt
import pdfplumber
import gradio as gr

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

# Функция сравнения текстов и создания документа с выделением изменений
def compare_and_highlight_changes(doc1_text, doc2_text):
    d = difflib.SequenceMatcher(None, doc1_text.splitlines(), doc2_text.splitlines())

    # Создаем новый Word-документ
    new_doc = DocxDocument()

    for tag, i1, i2, j1, j2 in d.get_opcodes():
        if tag == 'equal':
            # Общие строки
            for line in doc2_text.splitlines()[j1:j2]:
                new_doc.add_paragraph(line)
        elif tag == 'insert':
            # Добавленные строки (зелёные)
            for line in doc2_text.splitlines()[j1:j2]:
                p = new_doc.add_paragraph()
                run = p.add_run("+" + line)
                run.font.color.rgb = RGBColor(0, 128, 0)  # Зелёный
        elif tag == 'delete':
            # Удаленные строки (красные)
            for line in doc1_text.splitlines()[i1:i2]:
                p = new_doc.add_paragraph()
                run = p.add_run("-" + line)
                run.font.color.rgb = RGBColor(255, 0, 0)  # Красный
        elif tag == 'replace':
            # Если замена строк — удаляем старые (красные), добавляем новые (зелёные)
            for line in doc1_text.splitlines()[i1:i2]:
                p = new_doc.add_paragraph()
                run = p.add_run("-" + line)
                run.font.color.rgb = RGBColor(255, 0, 0)
            for line in doc2_text.splitlines()[j1:j2]:
                p = new_doc.add_paragraph()
                run = p.add_run("+" + line)
                run.font.color.rgb = RGBColor(0, 128, 0)

    # Сохраняем временный файл
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_filename = f"отчет_сравнения_{timestamp}.docx"
    new_doc.save(output_filename)
    return output_filename

# Основная функция обработки
def process_files(file1, file2, progress=gr.Progress()):
    if not file1 or not file2:
        return "Загрузите оба файла для сравнения", None

    progress(0.2, desc="Чтение первого файла...")
    content1 = extract_text_from_file(file1.name)

    progress(0.4, desc="Чтение второго файла...")
    content2 = extract_text_from_file(file2.name)

    if "Ошибка" in content1 or "Ошибка" in content2:
        return "Ошибка при чтении одного из файлов.", None

    progress(0.6, desc="Сравнение файлов...")
    report_path = compare_and_highlight_changes(content1, content2)

    progress(1.0, desc="Готово!")
    return "Сравнение завершено. Изменения выделены в новом .docx файле.", report_path

# Интерфейс Gradio
with gr.Blocks(title="Сравнение областей аккредитации") as demo:
    gr.Markdown("# Сравнение файлов областей аккредитации")
    gr.Markdown("Загрузите два файла (.doc, .docx или .pdf), и система найдёт все различия между ними.")

    with gr.Row():
        file1 = gr.File(label="Файл 1 (область аккредитации)", type="filepath")
        file2 = gr.File(label="Файл 2 (область аккредитации)", type="filepath")

    btn_compare = gr.Button("Сравнить файлы", variant="primary")
    status_box = gr.Textbox(label="Статус")
    download_btn = gr.File(label="Скачать отчёт (Word с выделением изменений)")

    btn_compare.click(
        fn=process_files,
        inputs=[file1, file2],
        outputs=[status_box, download_btn],
        concurrency_limit=1
    )

if __name__ == "__main__":
    demo.launch()