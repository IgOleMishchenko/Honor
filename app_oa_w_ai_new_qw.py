import os
from datetime import datetime
from docx import Document as DocxDocument
import pdfplumber
import gradio as gr

# Извлечение таблиц из DOCX
def extract_tables_from_docx(file_path):
    from docx import Document
    doc = Document(file_path)
    all_tables = []
    for table in doc.tables:
        table_data = []
        for row in table.rows:
            row_data = [cell.text.strip().replace('\n', ' ') for cell in row.cells]
            if any(cell for cell in row_data):
                table_data.append(row_data)
        if table_data:  # <-- ИСПРАВЛЕНО: было "if table_"
            all_tables.append(table_data)
    return all_tables

# Извлечение таблиц из PDF
def extract_tables_from_pdf(file_path):
    all_tables = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables()
            for table in tables:
                cleaned_table = []
                for row in table:
                    clean_row = [str(cell).strip().replace('\n', ' ') if cell is not None else '' for cell in row]
                    if any(cell for cell in clean_row):
                        cleaned_table.append(clean_row)
                if cleaned_table:
                    all_tables.append(cleaned_table)
    return all_tables

# Извлечение всех таблиц из файла
def extract_tables_from_file(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == ".docx":
            return extract_tables_from_docx(file_path)
        elif ext == ".pdf":
            return extract_tables_from_pdf(file_path)
        else:
            return None
    except Exception as e:
        print(f"Ошибка при извлечении таблиц из {file_path}: {e}")
        return None

# Преобразуем все таблицы в плоский список строк (сохраняем порядок!)
def flatten_tables_ordered(tables):
    flat = []
    for tbl in tables or []:
        for row in tbl:
            flat.append(tuple(row))
    return flat

# Получить добавленные строки с сохранением порядка из нового файла
def get_added_rows(old_tables, new_tables):
    old_set = set(flatten_tables_ordered(old_tables))
    added = []
    seen = set()
    for tbl in new_tables or []:
        for row in tbl:
            row_tuple = tuple(row)
            if row_tuple not in old_set and row_tuple not in seen:
                added.append(list(row))  # сохраняем как список для модификации
                seen.add(row_tuple)
    return added

# Добавляем столбец № п/п в начало
def add_p_p_numbers(rows):
    if not rows:
        return []
    return [[str(i + 1)] + row for i, row in enumerate(rows)]

# Форматирование в Markdown-таблицу с № п/п
def format_as_markdown_table(rows):
    if not rows:
        return "Новых записей в области аккредитации не обнаружено."

    # Добавляем нумерацию
    numbered_rows = add_p_p_numbers(rows)
    max_cols = max(len(row) for row in numbered_rows)

    # Выравниваем
    padded = [row + [''] * (max_cols - len(row)) for row in numbered_rows]

    # Заголовок
    header = ["№ п/п"] + [f"Столбец {i}" for i in range(1, max_cols)]
    lines = []
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join(["---"] * max_cols) + " |")
    for row in padded:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)

# Создание Word-документа с таблицей и № п/п
def create_word_report(added_rows):
    if not added_rows:
        return None

    doc = DocxDocument()
    doc.add_paragraph("Добавлено в область аккредитации:")

    # Добавляем нумерацию
    numbered_rows = add_p_p_numbers(added_rows)
    num_cols = max(len(row) for row in numbered_rows)

    # Создаём таблицу
    table = doc.add_table(rows=len(numbered_rows), cols=num_cols)
    table.style = 'Table Grid'

    # Заполняем
    for i, row in enumerate(numbered_rows):
        for j, cell_text in enumerate(row):
            if j < num_cols:
                table.cell(i, j).text = str(cell_text)

    # Сохраняем
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = f"добавлено_в_аккредитацию_{timestamp}.docx"
    doc.save(output_path)
    return output_path

# Основная функция обработки
def process_files(file1, file2, progress=gr.Progress()):
    if not file1 or not file2:
        return "Загрузите оба файла для сравнения", None

    progress(0.2, desc="Извлечение таблиц из старого файла...")
    old_tables = extract_tables_from_file(file1.name)
    if old_tables is None:
        return "Ошибка: поддерживаемые форматы — только .pdf и .docx.", None

    progress(0.4, desc="Извлечение таблиц из нового файла...")
    new_tables = extract_tables_from_file(file2.name)
    if new_tables is None:
        return "Ошибка: поддерживаемые форматы — только .pdf и .docx.", None

    progress(0.6, desc="Сравнение содержимого...")
    added_rows = get_added_rows(old_tables, new_tables)

    progress(0.8, desc="Формирование отчёта...")
    markdown_result = format_as_markdown_table(added_rows)
    word_path = create_word_report(added_rows)

    progress(1.0, desc="Готово!")
    return markdown_result, word_path

# Gradio интерфейс
with gr.Blocks(title="Сравнение областей аккредитации") as demo:
    gr.Markdown("# Сравнение областей аккредитации")
    gr.Markdown("Загрузите два файла (**.pdf или .docx**). Отобразятся **только добавленные строки** с нумерацией № п/п.")

    with gr.Row():
        file1 = gr.File(label="Старая область аккредитации (.pdf / .docx)", type="filepath")
        file2 = gr.File(label="Новая область аккредитации (.pdf / .docx)", type="filepath")

    compare_btn = gr.Button("Сравнить", variant="primary")
    result_box = gr.Textbox(label="Результат (добавленные строки)", lines=15, max_lines=30)
    download_file = gr.File(label="Скачать Word-отчёт с таблицей")

    compare_btn.click(
        fn=process_files,
        inputs=[file1, file2],
        outputs=[result_box, download_file]
    )

if __name__ == "__main__":
    demo.launch()