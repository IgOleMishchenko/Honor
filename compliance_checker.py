import gradio as gr
import requests
import os
import json
from datetime import datetime
import xml.etree.ElementTree as ET
from zipfile import ZipFile
import pdfplumber
import pandas as pd


# --- Извлечение текста из PDF ---
def extract_text_from_pdf(file_path):
    text = ""
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                extracted = page.extract_text()
                if extracted:
                    text += extracted + "\n"
    except Exception as e:
        return f"[Ошибка PDF: {e}]"
    return text


# --- Извлечение текста из DOCX ---
def extract_text_from_docx(file_path):
    text = ""
    try:
        with ZipFile(file_path) as docx_zip:
            with docx_zip.open("word/document.xml") as xml_file:
                xml_content = xml_file.read()
        root = ET.fromstring(xml_content)
        ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        for paragraph in root.findall('.//w:p', ns):
            parts = []
            for t in paragraph.findall('.//w:t', ns):
                if t.text:
                    parts.append(t.text.strip())
            if parts:
                text += " ".join(parts) + "\n"
    except Exception as e:
        return f"[Ошибка DOCX: {e}]"
    return text


# --- Извлечение текста из TXT ---
def extract_text_from_txt(file_path):
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        return f"[Ошибка TXT: {e}]"


# --- Извлечение текста из XLS/XLSX ---
def extract_text_from_xls(file_path):
    try:
        df = pd.read_excel(file_path)
        return df.astype(str).agg(" | ".join, axis=1).str.join("\n").to_string(index=False)
    except Exception as e:
        return f"[Ошибка XLS: {e}]"


# --- Общая функция извлечения текста по расширению ---
def extract_text(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return extract_text_from_pdf(file_path)
    elif ext == ".docx":
        return extract_text_from_docx(file_path)
    elif ext == ".txt":
        return extract_text_from_txt(file_path)
    elif ext in [".xls", ".xlsx"]:
        return extract_text_from_xls(file_path)
    else:
        raise ValueError(f"Формат файла '{ext}' не поддерживается.")


# --- Вызов модели через Ollama API ---
def query_ollama(prompt, model="qwen2.5"):
    url = "http://localhost:11434/api/generate"
    headers = {"Content-Type": "application/json"}
    data = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.3,
            "top_p": 0.9,
            "max_tokens": 1024
        }
    }

    try:
        response = requests.post(url, json=data, headers=headers)
        if response.status_code == 200:
            return response.json().get("response", "Ошибка: пустой ответ от модели.")
        else:
            return f"Ошибка Ollama: {response.status_code}, {response.text}"
    except Exception as e:
        return f"Ошибка соединения с моделью: {e}"


# --- Промпты для анализа ---
PROMPTS = {
    "область_аккредитации": """
Проверь, соответствует ли оборудование, указанное в документе, области аккредитации.

Документ для анализа:
{document_text}

Ответ предоставь в формате JSON:
{{
    "несоответствия": [
        {{ "тип": "область_аккредитации", "описание": "..." }}
    ],
    "рекомендации": ["..."]
}}
""",
    "персонал": """
Проверь, соответствует ли информация о персонале в документе требованиям ПП РФ №612, пункт 59:
- Эксперты должны иметь высшее образование в области ядерной энергетики
- Стаж работы не менее 5 лет в сфере использования атомной энергии
- Наличие аттестационных удостоверений

Документ для анализа:
{document_text}

Ответ предоставь в формате JSON:
{{
    "несоответствия": [
        {{ "тип": "персонал", "описание": "..." }}
    ],
    "рекомендации": ["..."]
}}
""",
    "поверка_си": """
Проверь, соответствует ли информация о средствах измерений (СИ) в документе требованиям ПП РФ №612, пункт 20:
- СИ должны иметь действующие свидетельства о поверке
- Документы о поверке должны быть актуальными
- Указание даты окончания действия свидетельства обязательно

Документ для анализа:
{document_text}

Ответ предоставь в формате JSON:
{{
    "несоответствия": [
        {{ "тип": "поверка_си", "описание": "..." }}
    ],
    "рекомендации": ["..."]
}}
""",
    "методики_испытаний": """
Проверь, соответствует ли информация о методиках испытаний в документе требованиям ПП РФ №612, пункт 5(г):
- Используемые методики должны быть включены в область аккредитации

Документ для анализа:
{document_text}

Ответ предоставь в формате JSON:
{{
    "несоответствия": [
        {{ "тип": "методики", "описание": "..." }}
    ],
    "рекомендации": ["..."]
}}
"""
}

# --- Функция анализа документа ---
def analyze_document(document_file, analysis_type):
    try:
        # Извлечение текста
        document_text = extract_text(document_file)[:8000]

        # Формирование промпта
        if analysis_type not in PROMPTS:
            return {"ошибка": "Неизвестный тип анализа"}

        prompt = PROMPTS[analysis_type].format(document_text=document_text)

        # Запрос к модели
        response = query_ollama(prompt)

        # Парсинг JSON
        try:
            result = json.loads(response)
        except json.JSONDecodeError:
            result = {"raw_response": response}

        # Сохранение результата
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        result_path_json = f"результат_анализа_{analysis_type}_{timestamp}.json"
        result_path_txt = f"результат_анализа_{analysis_type}_{timestamp}.txt"

        with open(result_path_json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        with open(result_path_txt, "w", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2))

        return result, result_path_json, result_path_txt

    except Exception as e:
        error_result = {"ошибка": str(e)}
        return error_result, None, None


# --- Gradio интерфейс ---
interface = gr.Interface(
    fn=analyze_document,
    inputs=[
        gr.File(label="Загрузите документ (PDF/DOCX/TXT/XLS)"),
        gr.Dropdown(
            label="Выберите тип анализа",
            choices=[
                "область_аккредитации",
                "персонал",
                "поверка_си",
                "методики_испытаний"
            ]
        )
    ],
    outputs=[
        gr.JSON(label="Результат анализа"),
        gr.File(label="Скачать JSON-результат"),
        gr.File(label="Скачать TXT-результат")
    ],
    title="Мониторинг аккредитованных лиц с помощью Qwen2.5",
    description="""
    Проводите анализ документов на соответствие ПП РФ №612:
    - Соответствие области аккредитации
    - Квалификация персонала
    - Наличие поверки средств измерений (СИ)
    - Соответствие методикам испытаний
    """,
    allow_flagging="never"
)

if __name__ == "__main__":
    interface.launch(share=False)