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

# Функция сравнения текстов и создания документа только с добавлениями
def compare_and_highlight_additions(doc1_text, doc2_text):
    d = difflib.SequenceMatcher(None, doc1_text.splitlines(), doc2_text.splitlines())

    # Создаем новый Word-документ
    new_doc = DocxDocument()
    
    # Добавляем заголовок
    title = new_doc.add_paragraph("Добавленные элементы в область аккредитации:")
    title.style.font.bold = True

    has_additions = False

    for tag, i1, i2, j1, j2 in d.get_opcodes():
        if tag == 'insert':
            # Только добавленные строки (зелёные)
            has_additions = True
            for line in doc2_text.splitlines()[j1:j2]:
                if line.strip():  # Пропускаем пустые строки
                    p = new_doc.add_paragraph()
                    run = p.add_run("• " + line)
                    run.font.color.rgb = RGBColor(0, 128, 0)  # Зелёный
    
    if not has_additions:
        p = new_doc.add_paragraph("Добавленные элементы отсутствуют")
        p.alignment = 1  # Выравнивание по центру

    # Сохраняем временный файл
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_filename = f"добавленные_элементы_{timestamp}.docx"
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

    progress(0.6, desc="Поиск добавленных элементов...")
    report_path = compare_and_highlight_additions(content1, content2)

    progress(1.0, desc="Готово!")
    return "Анализ завершен. В отчете отображены только добавленные элементы.", report_path

# Интерфейс Gradio
with gr.Blocks(title="Сравнение областей аккредитации") as demo:
    gr.Markdown("# Сравнение файлов областей аккредитации")
    gr.Markdown("Загрузите два файла (.doc, .docx или .pdf) для выявления добавленных элементов.")

    with gr.Row():
        file1 = gr.File(label="Исходная область аккредитации", type="filepath")
        file2 = gr.File(label="Новая область аккредитации", type="filepath")

    btn_compare = gr.Button("Найти добавленные элементы", variant="primary")
    status_box = gr.Textbox(label="Статус")
    download_btn = gr.File(label="Скачать отчет с добавленными элементами")

    btn_compare.click(
        fn=process_files,
        inputs=[file1, file2],
        outputs=[status_box, download_btn],
        concurrency_limit=1
    )

if __name__ == "__main__":
    demo.launch()