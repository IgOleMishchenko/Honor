import gradio as gr
import os
import tempfile
import requests
import base64
import json
import logging
from datetime import datetime
from PIL import Image
import subprocess
import sys
import io
import time
import concurrent.futures
from typing import List, Dict, Tuple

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
OLLAMA_API_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "qwen2.5vl:7b"  # Мультимодальная модель
ALLOWED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png', '.bmp', '.doc', '.docx']

# Настройки таймаутов и ограничений
REQUEST_TIMEOUT = 3500  # 5 минут для больших файлов
MAX_PAGES_TO_ANALYZE = 5  # Максимальное количество страниц для анализа
MAX_IMAGE_SIZE = (1024, 1024)  # Максимальный размер изображения для уменьшения времени обработки
MAX_PARALLEL_ANALYSIS = 3  # Максимальное количество параллельных анализов
MAX_PROTOCOLS = 5  # Максимальное количество протоколов
MAX_ACCREDITATIONS = 5  # Максимальное количество областей аккредитации

# Путь для сохранения файлов обратной связи
FEEDBACK_DIR = "feedback"
os.makedirs(FEEDBACK_DIR, exist_ok=True)

# Глобальная переменная для кэширования пути к poppler
POPPLER_PATH = None

def find_poppler_automatically():
    """Автоматически находит путь к poppler в системе"""
    global POPPLER_PATH
    
    if POPPLER_PATH is not None:
        return POPPLER_PATH
    
    # Список возможных путей для поиска poppler (включая новые версии)
    possible_paths = [
        # Windows стандартные пути - новые версии
        r'C:\poppler-25.07.0\Library\bin',
        r'C:\poppler-24.08.0\Library\bin',
        r'C:\poppler-24.07.0\Library\bin',
        r'C:\poppler-24.06.0\Library\bin',
        r'C:\poppler-24.05.0\Library\bin',
        r'C:\poppler-24.04.0\Library\bin',
        r'C:\poppler-24.03.0\Library\bin',
        r'C:\poppler-24.02.0\Library\bin',
        r'C:\poppler-23.11.0\Library\bin',
        r'C:\poppler-23.08.0\Library\bin',
        r'C:\Program Files\poppler-25.07.0\Library\bin',
        r'C:\Program Files\poppler-24.08.0\Library\bin',
        r'C:\Program Files\poppler-24.07.0\Library\bin',
        r'C:\Program Files\poppler-24.06.0\Library\bin',
        r'C:\Program Files\poppler-24.05.0\Library\bin',
        r'C:\Program Files\poppler-24.04.0\Library\bin',
        r'C:\Program Files\poppler-24.03.0\Library\bin',
        r'C:\Program Files\poppler-24.02.0\Library\bin',
        r'C:\Program Files\poppler-23.11.0\Library\bin',
        r'C:\Program Files\poppler-23.08.0\Library\bin',
        r'C:\poppler\Library\bin',
        r'C:\Program Files\poppler\Library\bin',
        # Linux/Mac стандартные пути
        '/usr/bin',
        '/usr/local/bin',
        '/opt/local/bin',
        # Anaconda/Miniconda пути
        os.path.join(sys.prefix, 'Library', 'bin'),
        os.path.join(sys.prefix, 'bin'),
        # Добавляем пути из PATH
        *os.environ.get('PATH', '').split(os.pathsep)
    ]
    
    # Уникальные пути
    unique_paths = []
    for path in possible_paths:
        if path and path not in unique_paths:
            unique_paths.append(path)
    
    # Ищем исполняемые файлы poppler
    poppler_executables = ['pdftoppm', 'pdftoppm.exe', 'pdfimages', 'pdfimages.exe', 'pdftotext', 'pdftotext.exe']
    
    for search_path in unique_paths:
        if not search_path:
            continue
            
        # Проверяем существование пути
        if not os.path.exists(search_path):
            continue
            
        for executable in poppler_executables:
            executable_path = os.path.join(search_path, executable)
            if os.path.isfile(executable_path):
                # Проверяем, является ли файл исполняемым
                if os.name == 'nt':  # Windows
                    # В Windows проверяем расширение .exe
                    if executable.endswith('.exe') or executable + '.exe' in os.listdir(search_path):
                        POPPLER_PATH = search_path
                        logger.info(f"Автоматически найден poppler в: {POPPLER_PATH}")
                        return POPPLER_PATH
                else:  # Linux/Mac
                    if os.access(executable_path, os.X_OK):
                        POPPLER_PATH = search_path
                        logger.info(f"Автоматически найден poppler в: {POPPLER_PATH}")
                        return POPPLER_PATH
        
        # Также проверяем файлы в самой директории
        try:
            for item in os.listdir(search_path):
                item_path = os.path.join(search_path, item)
                if os.path.isfile(item_path):
                    # Проверяем, является ли файл одним из исполняемых poppler
                    item_name_lower = item.lower()
                    for exe in poppler_executables:
                        exe_name = exe.lower().replace('.exe', '')
                        if item_name_lower.startswith(exe_name) and (os.name == 'nt' and item_name_lower.endswith('.exe') or os.name != 'nt'):
                            if os.name == 'nt' or os.access(item_path, os.X_OK):
                                POPPLER_PATH = search_path
                                logger.info(f"Автоматически найден poppler в: {POPPLER_PATH} (через {item})")
                                return POPPLER_PATH
        except (OSError, PermissionError) as e:
            logger.debug(f"Не удалось прочитать директорию {search_path}: {e}")
            continue
    
    # Пробуем найти через which/where команду
    try:
        if os.name == 'nt':  # Windows
            result = subprocess.run(['where', 'pdftoppm'], capture_output=True, text=True, timeout=10)
        else:  # Linux/Mac
            result = subprocess.run(['which', 'pdftoppm'], capture_output=True, text=True, timeout=10)
        
        if result.returncode == 0:
            found_path = result.stdout.strip().split('\n')[0]
            poppler_dir = os.path.dirname(found_path)
            POPPLER_PATH = poppler_dir
            logger.info(f"Poppler найден через системную команду: {POPPLER_PATH}")
            return POPPLER_PATH
    except (subprocess.TimeoutExpired, subprocess.SubprocessError, FileNotFoundError) as e:
        logger.debug(f"Поиск через системную команду не удался: {e}")
    
    logger.warning("Poppler не найден в системе. Будет использована альтернативная обработка PDF.")
    POPPLER_PATH = ''  # Пустая строка для использования системного PATH
    return POPPLER_PATH

def optimize_image_size(image):
    """Оптимизирует размер изображения для уменьшения времени обработки"""
    try:
        if image.size[0] > MAX_IMAGE_SIZE[0] or image.size[1] > MAX_IMAGE_SIZE[1]:
            image.thumbnail(MAX_IMAGE_SIZE, Image.Resampling.LANCZOS)
            logger.info(f"Изображение оптимизировано до размера: {image.size}")
        return image
    except Exception as e:
        logger.warning(f"Ошибка оптимизации изображения: {e}")
        return image

def pdf_to_images(file_path):
    """Конвертирует PDF в список изображений с автоматическим определением poppler"""
    try:
        poppler_path = find_poppler_automatically()
        
        # Сначала пробуем PyMuPDF - он надежнее и не требует poppler
        images = pdf_to_images_pymupdf(file_path)
        if images:
            return images
        
        # Если PyMuPDF не сработал, пробуем pdf2image с найденным poppler
        if poppler_path is not None:
            try:
                import pdf2image
                images = pdf2image.convert_from_path(
                    file_path, 
                    dpi=150,
                    poppler_path=poppler_path if poppler_path else None
                )
                logger.info(f"PDF конвертирован в {len(images)} изображений (pdf2image)")
                return images
            except ImportError:
                logger.warning("pdf2image не установлен")
            except Exception as e:
                logger.warning(f"pdf2image не сработал: {e}")
        
        # Пробуем subprocess метод как запасной вариант
        images = pdf_to_images_subprocess(file_path, poppler_path)
        if images:
            return images
            
        logger.error("Все методы конвертации PDF не сработали")
        return []
            
    except Exception as e:
        logger.error(f"Ошибка конвертации PDF: {e}")
        return []

def pdf_to_images_subprocess(file_path, poppler_path=None):
    """Конвертирует PDF в изображения используя subprocess"""
    try:
        temp_dir = tempfile.mkdtemp()
        
        if poppler_path and poppler_path != '':
            pdftoppm = os.path.join(poppler_path, 'pdftoppm.exe' if os.name == 'nt' else 'pdftoppm')
        else:
            pdftoppm = 'pdftoppm.exe' if os.name == 'nt' else 'pdftoppm'
        
        # Проверяем существование исполняемого файла
        if not os.path.exists(pdftoppm):
            logger.warning(f"Исполняемый файл не найден: {pdftoppm}")
            return []
        
        # Пробуем выполнить команду
        output_pattern = os.path.join(temp_dir, "page")
        cmd = [pdftoppm, '-png', '-r', '150', file_path, output_pattern]
        
        logger.info(f"Выполнение команды: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        
        if result.returncode != 0:
            logger.error(f"Ошибка pdftoppm: {result.stderr}")
            raise Exception(f"pdftoppm error: {result.stderr}")
        
        # Находим созданные файлы
        image_files = sorted([f for f in os.listdir(temp_dir) if f.endswith('.png')])
        images = []
        
        for img_file in image_files:
            img_path = os.path.join(temp_dir, img_file)
            image = Image.open(img_path)
            image = optimize_image_size(image)  # Оптимизируем размер
            images.append(image)
            # Удаляем временный файл
            os.unlink(img_path)
        
        # Удаляем временную директорию
        os.rmdir(temp_dir)
        
        logger.info(f"PDF конвертирован в {len(images)} изображений (subprocess)")
        return images
        
    except Exception as e:
        logger.error(f"Ошибка subprocess конвертации: {e}")
        # Пробуем удалить временную директорию если она существует
        try:
            if 'temp_dir' in locals() and os.path.exists(temp_dir):
                for f in os.listdir(temp_dir):
                    try:
                        os.unlink(os.path.join(temp_dir, f))
                    except:
                        pass
                os.rmdir(temp_dir)
        except:
            pass
        return []

def pdf_to_images_pymupdf(file_path):
    """Конвертирует PDF в изображения используя PyMuPDF"""
    try:
        import fitz  # PyMuPDF
        
        doc = fitz.open(file_path)
        images = []
        
        for page_num in range(min(len(doc), MAX_PAGES_TO_ANALYZE)):  # Ограничиваем количество страниц
            page = doc.load_page(page_num)
            # Используем матрицу для увеличения разрешения
            mat = fitz.Matrix(1.5, 1.5)  # Уменьшаем разрешение для скорости
            pix = page.get_pixmap(matrix=mat)
            img_data = pix.tobytes("png")
            image = Image.open(io.BytesIO(img_data))
            image = optimize_image_size(image)  # Оптимизируем размер
            images.append(image)
        
        doc.close()
        logger.info(f"PDF конвертирован в {len(images)} изображений (PyMuPDF)")
        return images
        
    except ImportError:
        logger.error("PyMuPDF не установлен. Установите: pip install PyMuPDF")
        return []
    except Exception as e:
        logger.error(f"Ошибка PyMuPDF конвертации: {e}")
        return []

def image_to_base64(image):
    """Конвертирует изображение в base64"""
    try:
        if isinstance(image, Image.Image):
            # Оптимизируем размер перед конвертацией
            image = optimize_image_size(image)
            
            # Конвертируем напрямую в bytes без временного файла
            img_buffer = io.BytesIO()
            image.save(img_buffer, format='PNG', optimize=True)
            img_buffer.seek(0)
            image_data = img_buffer.getvalue()
        else:
            with open(image, 'rb') as f:
                image_data = f.read()
        
        return base64.b64encode(image_data).decode('utf-8')
    except Exception as e:
        logger.error(f"Ошибка конвертации изображения: {e}")
        return ""

def analyze_with_multimodal_model(images, accreditation_text, additional_context, protocol_name=""):
    """Анализ изображений с помощью мультимодальной модели"""
    try:
        # Подготавливаем промпт для анализа
        analysis_prompt = """
        Ты - эксперт по анализу протоколов сертификационных испытаний. 
        Проанализируй протокол испытаний строго по требованиям ГОСТ Р 50.08.03-2017.

        Основные требования ГОСТ для проверки:
        1. Уникальная идентификация каждой страницы (номер, общее количество)
        2. Регистрация в системе управления документами ИЛ
        3. Наименование и адрес ИЛ, реквизиты аттестата аккредитации
        4. Информация о продукции для идентификации
        5. Даты получения образца и проведения испытаний
        6. Ссылка на акт отбора образца
        7. Сведения о методиках испытаний
        8. Результаты испытаний с указанием погрешности
        9. Описание работ с нарушениями или запись об их отсутствии
        10. Сведения о средствах измерения (поверка, сроки)
        11. Сведения об испытательном оборудовании
        12. Подписи специалистов и утверждение
        13. Подписи присутствовавших лиц (если есть)
        14. Указание о распространении результатов
        15. Отсутствие выводов о соответствии

        
        Область аккредитации для сравнения:
        {accreditation_text}
        Проверь методы измерений, методики испытаний и испытываемую продукцию в протоколе сертификационных испытаний на соответствие области аккредитации испытательной лаборатории
        
        Дополнительный контекст: {additional_context}

        
        Формат ответа:
        ЕСЛИ НЕСООТВЕТСТВИЙ НЕТ:
        "✅ Протокол соответствует требованиям ГОСТ Р 50.08.03-2017. Несоответствий не выявлено.
        Если методы измерений, методики испытаний и испытываемая продукция полностью соответствует области аккредитации, ответь ровно:
        ✅ Протокол соответствует области аккредитации испытательной лаборатории".

        ЕСЛИ ЕСТЬ НЕСООТВЕТСТВИЯ:
        "❌ ВЫЯВЛЕНЫ НЕСООТВЕТСТВИЯ:
        • [Конкретное несоответствие 1]
        • [Конкретное несоответствие 2]"

        Будь ОЧЕНЬ кратким и конкретным. Указывай только факты.
        """.format(
            accreditation_text=accreditation_text[:1000],  # Уменьшаем объем текста
            additional_context=additional_context
        )

        # Ограничиваем количество анализируемых страниц
        images_to_analyze = images[:1]  # Анализируем только первую страницу для скорости
        
        all_responses = []
        
        for i, image in enumerate(images_to_analyze):
            logger.info(f"Анализ страницы {i+1}/{len(images_to_analyze)} протокола: {protocol_name}")
            
            image_base64 = image_to_base64(image)
            if not image_base64:
                continue

            # Формируем мультимодальный промпт
            multimodal_prompt = {
                "model": MODEL_NAME,
                "messages": [
                    {
                        "role": "user",
                        "content": analysis_prompt,
                        "images": [image_base64]
                    }
                ],
                "stream": False,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 1500,  # Уменьшаем количество токенов
                    "top_p": 0.9,
                    "top_k": 40,
                    "repeat_penalty": 1.1
                }
            }

            response = query_ollama_multimodal(multimodal_prompt)
            if response and "Ошибка" not in response:
                all_responses.append(f"--- Страница {i+1} ---\n{response}")
                
                # Если нашли несоответствия на первой странице, останавливаемся
                if "❌" in response:
                    break

        # Объединяем все ответы
        if all_responses:
            final_result = "\n\n".join(all_responses)
            # Упрощаем результат если много страниц
            if "✅" in final_result and "❌" not in final_result:
                return f"✅ Протокол '{protocol_name}' соответствует требованиям ГОСТ Р 50.08.03-2017. Несоответствий не выявлено."
            elif "❌" in final_result:
                # Извлекаем только несоответствия
                non_compliances = []
                for response in all_responses:
                    if "❌" in response:
                        lines = response.split('\n')
                        for line in lines:
                            if '•' in line or 'несоответствие' in line.lower():
                                non_compliances.append(line.strip())
                if non_compliances:
                    return f"❌ ВЫЯВЛЕНЫ НЕСООТВЕТСТВИЯ в протоколе '{protocol_name}':\n" + "\n".join(non_compliances[:5])  # Ограничиваем количество
            
            return f"Результат анализа протокола '{protocol_name}':\n{final_result}"
        else:
            return f"❌ Не удалось проанализировать документ '{protocol_name}'"

    except Exception as e:
        logger.error(f"Ошибка мультимодального анализа для {protocol_name}: {e}")
        return f"Ошибка анализа протокола '{protocol_name}': {str(e)}"

def query_ollama_multimodal(payload):
    """Запрос к мультимодальной модели через Ollama"""
    try:
        start_time = time.time()
        
        response = requests.post(
            OLLAMA_API_URL,
            json=payload,
            timeout=REQUEST_TIMEOUT
        )
        
        processing_time = time.time() - start_time
        logger.info(f"Запрос обработан за {processing_time:.2f} секунд")
        
        if response.status_code == 404:
            # Пробуем старый endpoint для совместимости
            logger.warning("Endpoint /api/chat не найден, пробуем /api/generate")
            return query_ollama_legacy(payload)
            
        response.raise_for_status()
        result = response.json()
        return result.get("message", {}).get("content", "Ошибка: пустой ответ от модели")
    
    except requests.exceptions.Timeout:
        logger.error(f"Таймаут запроса к модели ({REQUEST_TIMEOUT} секунд)")
        return "Ошибка: превышено время ожидания ответа от модели. Попробуйте уменьшить размер файла или проверить работу Ollama."
    except requests.exceptions.RequestException as e:
        logger.error(f"Ошибка запроса к модели: {e}")
        return f"Ошибка сети: {str(e)}"
    except Exception as e:
        logger.error(f"Ошибка обработки ответа модели: {e}")
        return f"Ошибка: {str(e)}"

def query_ollama_legacy(payload):
    """Запрос к старой версии Ollama API"""
    try:
        # Конвертируем формат запроса для старого API
        legacy_url = "http://localhost:11434/api/generate"
        
        legacy_payload = {
            "model": payload["model"],
            "prompt": payload["messages"][0]["content"],
            "stream": False,
            "images": payload["messages"][0].get("images", []),
            "options": payload.get("options", {})
        }
        
        response = requests.post(
            legacy_url,
            json=legacy_payload,
            timeout=REQUEST_TIMEOUT
        )
        response.raise_for_status()
        
        result = response.json()
        return result.get("response", "Ошибка: пустой ответ от модели")
        
    except Exception as e:
        logger.error(f"Ошибка запроса к старому API: {e}")
        return f"Ошибка API: {str(e)}"

def check_ollama_connection():
    """Проверяет соединение с Ollama и доступность модели"""
    try:
        # Проверяем список доступных моделей
        models_response = requests.get("http://localhost:11434/api/tags", timeout=10)
        if models_response.status_code == 200:
            models = models_response.json()
            available_models = [model['name'] for model in models.get('models', [])]
            logger.info(f"Доступные модели: {available_models}")
            
            if MODEL_NAME in available_models:
                logger.info(f"Модель {MODEL_NAME} доступна")
                return True
            else:
                logger.warning(f"Модель {MODEL_NAME} не найдена. Доступные модели: {available_models}")
                return False
        else:
            logger.error("Не удалось получить список моделей от Ollama")
            return False
    except Exception as e:
        logger.error(f"Ошибка проверки соединения с Ollama: {e}")
        return False

def extract_text_from_file(file_path):
    """Извлечение текста из файлов разных форматов"""
    try:
        ext = os.path.splitext(file_path)[1].lower()
        
        if ext == '.pdf':
            # Для PDF пробуем разные методы извлечения текста
            pdf_text = extract_text_from_pdf(file_path)
            if pdf_text and len(pdf_text.strip()) > 50:
                return pdf_text
            return "Не удалось извлечь текст из PDF"
        
        elif ext in ['.doc', '.docx']:
            # Для DOC/DOCX используем python-docx
            try:
                import docx
                doc = docx.Document(file_path)
                full_text = []
                for paragraph in doc.paragraphs:
                    if paragraph.text.strip():
                        full_text.append(paragraph.text)
                
                # Также извлекаем текст из таблиц
                for table in doc.tables:
                    for row in table.rows:
                        for cell in row.cells:
                            for paragraph in cell.paragraphs:
                                if paragraph.text.strip():
                                    full_text.append(paragraph.text)
                
                extracted_text = '\n'.join(full_text)
                logger.info(f"Текст из DOC файла извлечен: {len(extracted_text)} символов")
                return extracted_text if extracted_text.strip() else "Документ пуст или не содержит текста"
            except ImportError:
                logger.error("Библиотека python-docx не установлена")
                return "Ошибка: для работы с DOC/DOCX файлами установите библиотеку python-docx"
            except Exception as e:
                logger.error(f"Ошибка извлечения текста из DOC: {e}")
                return f"Ошибка чтения DOC файла: {str(e)}"
        
        elif ext in ['.jpg', '.jpeg', '.png', '.bmp']:
            # Для изображений используем мультимодальную модель
            image_base64 = image_to_base64(file_path)
            if image_base64:
                prompt = {
                    "model": MODEL_NAME,
                    "messages": [
                        {
                            "role": "user",
                            "content": "Извлеки весь текст с этого изображения документа.",
                            "images": [image_base64]
                        }
                    ],
                    "stream": False
                }
                return query_ollama_multimodal(prompt)
            return "Не удалось обработать изображение"
        
        else:
            return "Формат файла не поддерживается"
            
    except Exception as e:
        logger.error(f"Ошибка извлечения текста: {e}")
        return f"Ошибка извлечения текста: {str(e)}"

def extract_text_from_pdf(file_path):
    """Извлекает текст из PDF используя разные методы"""
    methods = [
        extract_text_pymupdf,
        extract_text_pypdf2,
    ]
    
    for method in methods:
        try:
            text = method(file_path)
            if text and len(text.strip()) > 50:  # Если текст достаточно длинный
                logger.info(f"Текст из PDF извлечен методом {method.__name__}: {len(text)} символов")
                return text
        except Exception as e:
            logger.warning(f"Метод {method.__name__} не сработал: {e}")
            continue
    
    return ""

def extract_text_pymupdf(file_path):
    """Извлекает текст из PDF используя PyMuPDF"""
    try:
        import fitz
        doc = fitz.open(file_path)
        text = ""
        # Ограничиваем количество страниц для извлечения текста
        for page in doc[:3]:
            text += page.get_text()
        doc.close()
        return text
    except:
        return ""

def extract_text_pypdf2(file_path):
    """Извлекает текст из PDF используя PyPDF2"""
    try:
        import PyPDF2
        with open(file_path, 'rb') as file:
            reader = PyPDF2.PdfReader(file)
            text = ""
            # Ограничиваем количество страниц для извлечения текста
            for page in reader.pages[:3]:
                text += page.extract_text()
            return text
    except:
        return ""

def analyze_single_protocol(protocol_file, accreditation_files, additional_context, protocol_index):
    """Анализ одного протокола с выбранной областью аккредитации"""
    try:
        if not protocol_file:
            return f"❌ Протокол {protocol_index+1}: Файл не загружен"
        
        protocol_path = protocol_file.name if hasattr(protocol_file, 'name') else protocol_file
        protocol_name = os.path.basename(protocol_path)
        
        # Выбираем область аккредитации для этого протокола
        accreditation_file = accreditation_files[min(protocol_index, len(accreditation_files)-1)] if accreditation_files else None
        
        if not accreditation_file:
            return f"❌ Протокол '{protocol_name}': Не загружена область аккредитации"
        
        accreditation_path = accreditation_file.name if hasattr(accreditation_file, 'name') else accreditation_file
        accreditation_name = os.path.basename(accreditation_path)
        
        logger.info(f"Анализ протокола {protocol_index+1}: {protocol_name} с аккредитацией: {accreditation_name}")
        
        # Извлекаем текст области аккредитации
        accreditation_text = extract_text_from_file(accreditation_path)
        
        # Анализируем протокол с помощью мультимодальной модели
        protocol_ext = os.path.splitext(protocol_path)[1].lower()
        
        if protocol_ext == '.pdf':
            # Для PDF конвертируем в изображения и анализируем
            images = pdf_to_images(protocol_path)
            if images:
                result = analyze_with_multimodal_model(images, accreditation_text, additional_context, protocol_name)
            else:
                # Если не удалось получить изображения, пробуем текстовый анализ
                pdf_text = extract_text_from_pdf(protocol_path)
                if pdf_text and len(pdf_text) > 100:
                    result = analyze_text_content(pdf_text, accreditation_text, additional_context, protocol_name)
                else:
                    result = f"❌ Протокол '{protocol_name}': Не удалось обработать PDF файл"
        
        elif protocol_ext in ['.doc', '.docx']:
            # Для DOC/DOCX извлекаем текст и анализируем
            doc_text = extract_text_from_file(protocol_path)
            if doc_text and len(doc_text) > 100:
                result = analyze_text_content(doc_text, accreditation_text, additional_context, protocol_name)
            else:
                result = f"❌ Протокол '{protocol_name}': Не удалось обработать DOC файл"
        
        elif protocol_ext in ['.jpg', '.jpeg', '.png', '.bmp']:
            # Для изображений анализируем напрямую
            image = Image.open(protocol_path)
            image = optimize_image_size(image)  # Оптимизируем размер
            result = analyze_with_multimodal_model([image], accreditation_text, additional_context, protocol_name)
        
        else:
            result = f"❌ Протокол '{protocol_name}': Неподдерживаемый формат файла"
        
        return result

    except Exception as e:
        logger.error(f"Ошибка анализа протокола {protocol_index+1}: {e}")
        return f"❌ Ошибка анализа протокола {protocol_index+1}: {str(e)}"

def analyze_text_content(text, accreditation_text, additional_context, protocol_name=""):
    """Анализирует текстовое содержимое документа"""
    try:
        analysis_prompt = f"""
        Проанализируй текст протокола испытаний по требованиям ГОСТ Р 50.08.03-2017.
        
        Протокол: {protocol_name}
        
        Текст протокола (первые 5000 символов):
        {text[:5000]}
        
        Область аккредитации:
        {accreditation_text[:1000]}
        
        Дополнительный контекст: {additional_context}
        
        Формат ответа:
        ЕСЛИ НЕСООТВЕТСТВИЙ НЕТ:
        "✅ Протокол соответствует требованиям ГОСТ Р 50.08.03-2017. Несоответствий не выявлено."

        ЕСЛИ ЕСТЬ НЕСООТВЕТСТВИЯ:
        "❌ ВЫЯВЛЕНЫ НЕСООТВЕТСТВИЯ:
        • [Конкретное несоответствие 1]
        • [Конкретное несоответствие 2]"

        Будь кратким и конкретным. Указывай только факты.
        """
        
        prompt = {
            "model": MODEL_NAME,
            "messages": [
                {
                    "role": "user",
                    "content": analysis_prompt
                }
            ],
            "stream": False,
            "options": {
                "num_predict": 1000  # Уменьшаем для текстового анализа
            }
        }
        result = query_ollama_multimodal(prompt)
        return f"Результат анализа протокола '{protocol_name}':\n{result}"
        
    except Exception as e:
        logger.error(f"Ошибка текстового анализа для {protocol_name}: {e}")
        return f"Ошибка текстового анализа протокола '{protocol_name}': {str(e)}"

def analyze_documents_parallel(protocol_files, accreditation_files, additional_context):
    """Параллельный анализ всех протоколов с областями аккредитации"""
    try:
        if not protocol_files or not accreditation_files:
            return "❌ Ошибка: Загрузите хотя бы один протокол и одну область аккредитации!", None

        logger.info(f"Начало параллельного анализа {len(protocol_files)} протоколов с {len(accreditation_files)} областями аккредитации...")
        
        results = []
        download_files = []
        
        # Используем ThreadPoolExecutor для параллельной обработки
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_PARALLEL_ANALYSIS) as executor:
            # Создаем задачи для каждого протокола
            future_to_protocol = {
                executor.submit(analyze_single_protocol, protocol_files[i], accreditation_files, additional_context, i): i 
                for i in range(len(protocol_files))
            }
            
            # Собираем результаты по мере их готовности
            for future in concurrent.futures.as_completed(future_to_protocol):
                protocol_index = future_to_protocol[future]
                try:
                    result = future.result()
                    results.append(result)
                    logger.info(f"Завершен анализ протокола {protocol_index+1}")
                except Exception as e:
                    error_msg = f"❌ Ошибка анализа протокола {protocol_index+1}: {str(e)}"
                    results.append(error_msg)
                    logger.error(error_msg)
        
        # Сортируем результаты по порядку протоколов
        results_with_index = []
        for result in results:
            if 'Протокол ' in result:
                try:
                    index = int(result.split('Протокол ')[1].split(':')[0])
                    results_with_index.append((index, result))
                except:
                    results_with_index.append((999, result))
            else:
                results_with_index.append((999, result))
        
        results_with_index.sort(key=lambda x: x[0])
        sorted_results = [result for _, result in results_with_index]
        
        # Объединяем все результаты
        final_result = "\n\n" + "="*80 + "\n\n".join(sorted_results) + "\n\n" + "="*80
        
        # Сводка анализа
        total_protocols = len(protocol_files)
        compliant_count = sum(1 for r in sorted_results if "✅" in r and "❌" not in r and "Ошибка" not in r)
        non_compliant_count = sum(1 for r in sorted_results if "❌ ВЫЯВЛЕНЫ НЕСООТВЕТСТВИЯ" in r)
        error_count = sum(1 for r in sorted_results if "❌ Ошибка" in r or "❌ Не удалось" in r)
        
        summary = f"""
📊 СВОДКА АНАЛИЗА:
========================
Всего протоколов: {total_protocols}
✅ Соответствуют: {compliant_count}
❌ Не соответствуют: {non_compliant_count}
⚠️ Ошибок обработки: {error_count}
========================
"""
        
        final_result = summary + final_result
        
        logger.info("Параллельный анализ завершен")
        
        # Сохраняем результат в файл
        with tempfile.NamedTemporaryFile(delete=False, suffix=".txt", mode="w", encoding="utf-8") as tmpfile:
            tmpfile.write(final_result)
            tmpfile_path = tmpfile.name
            download_files.append(tmpfile_path)

        return final_result, download_files[0] if download_files else None

    except Exception as e:
        logger.error(f"Ошибка параллельного анализа: {e}")
        return f"Критическая ошибка параллельного анализа: {str(e)}", None

def save_feedback(feedback_type, comment, result_text, protocol_names, accreditation_names):
    """Сохраняет обратную связь в JSON файл."""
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

# Интерфейс Gradio
with gr.Blocks(title="Мультимодальный анализатор протоколов", theme=gr.themes.Soft()) as demo:
    gr.Markdown("# 🧠 Мультимодальный анализ протоколов испытаний")
    gr.Markdown("""
    ### ⚡ Параллельная обработка до 5 протоколов и 5 областей аккредитации
    - Одновременный анализ нескольких документов
    - Автоматическое сопоставление протоколов с областями аккредитации
    - Оптимизированные размеры изображений для скорости
    """)
    
    # Состояния для передачи данных
    result_state = gr.State()
    protocol_names_state = gr.State()
    accreditation_names_state = gr.State()

    with gr.Row():
        with gr.Column(scale=1):
            gr.Markdown("### 📁 Загрузка документов")
            
            gr.Markdown("#### Протоколы испытаний (до 5 файлов)")
            protocol_inputs = gr.File(
                label="Выберите протоколы испытаний", 
                file_types=ALLOWED_EXTENSIONS,
                file_count="multiple",
                type="filepath"
            )
            
            gr.Markdown("#### Области аккредитации (до 5 файлов)")
            accreditation_inputs = gr.File(
                label="Выберите области аккредитации", 
                file_types=ALLOWED_EXTENSIONS,
                file_count="multiple",
                type="filepath"
            )
            
            context_input = gr.Textbox(
                label="Дополнительный контекст", 
                lines=2,
                placeholder="Укажите дополнительную информацию для анализа всех протоколов..."
            )
            
            analyze_button = gr.Button(
                "🔍 Запустить параллельный анализ", 
                variant="primary",
                size="lg"
            )
            
        with gr.Column(scale=1):
            gr.Markdown("### 📊 Результаты анализа")
            result_output = gr.Textbox(
                label="Результаты анализа всех протоколов", 
                lines=15,
                show_copy_button=True
            )
            download_button = gr.File(label="Скачать полный отчет")
            
            gr.Markdown("---")
            gr.Markdown("### 💬 Оценка результата")
            with gr.Row():
                like_button = gr.Button("👍 Нравится", variant="secondary")
                dislike_button = gr.Button("👎 Не нравится", variant="secondary")
            feedback_comment = gr.Textbox(
                label="Комментарий (необязательно)", 
                lines=2,
                placeholder="Ваши замечания или предложения..."
            )
            feedback_output = gr.Textbox(visible=False)

    # Функции обратного вызова
    def run_parallel_analysis(protocol_files, accreditation_files, context):
        if not protocol_files or not accreditation_files:
            return "❌ Ошибка: Загрузите хотя бы один протокол и одну область аккредитации!", None, [], []
        
        result_text, file_path = analyze_documents_parallel(protocol_files, accreditation_files, context)
        
        # Получаем имена файлов для обратной связи
        protocol_names = [os.path.basename(p.name if hasattr(p, 'name') else p) for p in protocol_files] if protocol_files else []
        accreditation_names = [os.path.basename(a.name if hasattr(a, 'name') else a) for a in accreditation_files] if accreditation_files else []
        
        return result_text, file_path, protocol_names, accreditation_names

    def on_like(comment, result, protocol_names, accreditation_names):
        return save_feedback("like", comment, result, protocol_names, accreditation_names)

    def on_dislike(comment, result, protocol_names, accreditation_names):
        return save_feedback("dislike", comment, result, protocol_names, accreditation_names)

    # Привязка событий
    analyze_button.click(
        fn=run_parallel_analysis,
        inputs=[protocol_inputs, accreditation_inputs, context_input],
        outputs=[result_output, download_button, protocol_names_state, accreditation_names_state]
    )

    like_button.click(
        fn=on_like,
        inputs=[feedback_comment, result_state, protocol_names_state, accreditation_names_state],
        outputs=feedback_output
    ).then(lambda: gr.Info("Спасибо за оценку!"), outputs=None)

    dislike_button.click(
        fn=on_dislike,
        inputs=[feedback_comment, result_state, protocol_names_state, accreditation_names_state],
        outputs=feedback_output
    ).then(lambda: gr.Info("Спасибо за обратную связь!"), outputs=None)

    result_output.change(fn=lambda x: x, inputs=result_output, outputs=result_state)

if __name__ == "__main__":
    logger.info("Запуск параллельного мультимодального анализатора...")
    
    # Проверяем соединение с Ollama
    if not check_ollama_connection():
        logger.error("Проверьте, что Ollama запущен и модель установлена")
        logger.info("Для установки модели выполните: ollama pull qwen2.5-vl:14b")
    
    # Предварительный поиск poppler при запуске
    poppler_path = find_poppler_automatically()
    if poppler_path:
        logger.info(f"Используется poppler из: {poppler_path}")
    else:
        logger.info("Poppler не найден, будут использованы альтернативные методы")
    
    demo.launch(
        server_name="0.0.0.0", 
        server_port=7860,
        share=False
    )