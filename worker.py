import os
import json
import threading
import time
import queue
from PySide6.QtCore import QObject, Signal

# Try to import winsound, but don't fail if on Linux (for development environment)
try:
    import winsound
except ImportError:
    winsound = None

from PIL import Image
import imagehash
import ai_helper
from ai_helper import AIProcessingError

# --- Configuration ---
IMAGE_SIMILARITY_THRESHOLD = 5

class WorkerSignals(QObject):
    """
    Defines the signals available from a running worker thread.
    """
    finished = Signal()
    progress = Signal(str)  # General log messages
    status = Signal(str)    # Short status bar updates
    error = Signal(str)
    request_retry = Signal(str, object) # Signal to request user intervention (message, event)

class Worker(QObject):
    """
    Worker thread for processing modules and generating markdown.
    """
    def __init__(self, repo_path, output_path, module_numbers):
        super().__init__()
        self.repo_path = repo_path
        self.output_path = output_path
        self.module_numbers = module_numbers
        self.signals = WorkerSignals()
        self.is_running = True
        self.retry_event = threading.Event()
        self.retry_decision = "retry" # 'retry' or 'skip'

    def log(self, message):
        """Emits a log message to the GUI and prints to terminal."""
        print(message)
        self.signals.progress.emit(message)

    def scan_modules(self):
        """
        Scans the repo path for output directories and calculates gaps.
        Returns a tuple: (list_of_valid_paths, display_string)
        """
        valid_paths = []
        existing_modules = []

        if not os.path.exists(self.repo_path):
            return [], "Repository path does not exist."

        # Find all output_X directories
        for item in os.listdir(self.repo_path):
            if item.startswith("output_") and os.path.isdir(os.path.join(self.repo_path, item)):
                try:
                    num = int(item.split('_')[-1])
                    existing_modules.append(num)
                except ValueError:
                    continue

        existing_modules.sort()

        if not existing_modules:
            return [], "No 'output_X' modules found in this directory."

        # Calculate gaps
        min_mod = existing_modules[0]
        max_mod = existing_modules[-1]
        all_in_range = set(range(min_mod, max_mod + 1))
        existing_set = set(existing_modules)
        missing_set = all_in_range - existing_set
        missing_modules = sorted(list(missing_set))

        # Format the display string
        display_str = f"Available: {min_mod}-{max_mod}"
        if missing_modules:
            # Group missing modules for cleaner display (e.g., "56, 57, 60-64")
            missing_str_parts = []
            if missing_modules:
                start = missing_modules[0]
                prev = start
                for num in missing_modules[1:]:
                    if num == prev + 1:
                        prev = num
                    else:
                        if start == prev:
                            missing_str_parts.append(str(start))
                        else:
                            missing_str_parts.append(f"{start}-{prev}")
                        start = num
                        prev = num
                # Handle last group
                if start == prev:
                    missing_str_parts.append(str(start))
                else:
                    missing_str_parts.append(f"{start}-{prev}")

            display_str += f", excluding {', '.join(missing_str_parts)}"
        else:
            display_str += " (Complete)"

        return existing_modules, display_str

    def run(self):
        """
        Main execution loop.
        """
        self.log("Starting processing...")

        valid_module_paths = []
        for num in self.module_numbers:
            dir_path = os.path.join(self.repo_path, f'output_{num}')
            if os.path.isdir(dir_path):
                valid_module_paths.append(dir_path)
            else:
                self.log(f"Warning: Directory not found and will be skipped: {dir_path}")

        if not valid_module_paths:
            self.log("No valid module directories found to process.")
            self.signals.finished.emit()
            return

        # --- Caching ---
        image_cache = self.load_or_initialize_cache('image_cache.json')
        table_cache = self.load_or_initialize_cache('table_cache.json')
        self.log(f"Loaded {len(image_cache)} items from image cache.")
        self.log(f"Loaded {len(table_cache)} items from table cache.")

        for module_path in valid_module_paths:
            if not self.is_running: break

            self.log(f"\nProcessing module: {module_path}")
            self.process_single_module(module_path, image_cache, table_cache)

        # --- Save Caches ---
        self.save_cache('image_cache.json', image_cache)
        self.save_cache('table_cache.json', table_cache)
        self.log("\nCaches have been saved.")
        self.log("Process finished.")
        self.signals.finished.emit()

    def process_single_module(self, module_path, image_cache, table_cache):
        hashes_written_in_this_module = set()
        table_hashes_written_in_this_module = set()
        is_dirty = False

        questions_file = os.path.join(module_path, 'questions.json')
        if not os.path.exists(questions_file):
            self.log(f"Warning: 'questions.json' not found in {module_path}. Skipping.")
            return

        try:
            with open(questions_file, 'r', encoding='utf-8') as f:
                questions_data = json.load(f)
            self.log(f"Successfully loaded {len(questions_data)} questions.")

            module_markdown_content = []

            # --- Pre-process tables ---
            for question in questions_data:
                if not self.is_running: return
                for element in question.get('explanation_elements', []):
                    if element.get('type') == 'table_processed_vlm':
                        self.preprocess_table(element, module_path, table_cache)

            # --- Process questions ---
            for i, question in enumerate(questions_data, 1):
                if not self.is_running: return
                self.signals.status.emit(f"Module {os.path.basename(module_path)}: Processing Q{i}/{len(questions_data)}")
                self.log(f"  - Assembling markdown for Question {i}...")

                question_md, modified = self.process_question(
                    question, i, module_path,
                    image_cache, table_cache,
                    hashes_written_in_this_module, table_hashes_written_in_this_module
                )
                if modified:
                    is_dirty = True
                module_markdown_content.append(question_md)

            if is_dirty:
                self.log("  - Changes detected. Writing back to questions.json...")
                backup_file = f"{questions_file}.bak"
                if os.path.exists(backup_file):
                    os.remove(backup_file)
                os.rename(questions_file, backup_file)
                with open(questions_file, 'w', encoding='utf-8') as f:
                    json.dump(questions_data, f, indent=2)


            # --- Save Markdown ---
            module_number = os.path.basename(module_path).split('_')[-1]
            output_filename = f"output_{module_number}.md"
            full_output_path = os.path.join(self.output_path, output_filename)

            try:
                with open(full_output_path, 'w', encoding='utf-8') as f:
                    f.write("\n\n---\n\n".join(module_markdown_content))
                self.log(f"Successfully created markdown file: {full_output_path}")
            except IOError as e:
                self.log(f"Error: Could not write markdown file {full_output_path}. Error: {e}")

        except (json.JSONDecodeError, IOError) as e:
            self.log(f"Error: Could not read or parse {questions_file}. Skipping. Error: {e}")

    def preprocess_table(self, element, module_path, table_cache):
        table_content = element.get('data', {})
        if 'error' in table_content:
            return

        source_image_path = element.get('source_image_path')
        if source_image_path:
            full_image_path = os.path.join(module_path, source_image_path)
            img_hash_str = self.get_image_hash(full_image_path)

            if img_hash_str:
                similar_hash_in_cache = self.find_similar_image_in_cache(img_hash_str, table_cache)
                if not similar_hash_in_cache:
                    table_data = table_content.get('table')
                    if table_data:
                        self.log(f"  - New table found (Image Hash: {img_hash_str[:8]}...). Converting to markdown.")
                        table_cache[img_hash_str] = self.convert_table_to_markdown(table_data)

    def process_question(self, question_data, question_number, module_path, image_cache, table_cache, hashes_written, table_hashes_written):
        markdown_parts = []
        markdown_parts.append(f"### Question {question_number}")
        markdown_parts.append(question_data.get('text', ''))
        was_modified = False

        # --- Question Image ---
        if question_data.get('question_media_path'):
            markdown_parts.append("\n#### Image Description")
            image_path = os.path.join(module_path, question_data['question_media_path'])
            img_hash_str = self.get_image_hash(image_path)

            if img_hash_str:
                similar_hash = self.find_similar_image_in_cache(img_hash_str, image_cache)
                if similar_hash:
                    self.log(f"    - Found visually similar question image in cache. Reusing description.")
                    markdown_parts.append(image_cache[similar_hash])
                else:
                    self.log(f"    - New question image found. Calling AI helper.")
                    description = self.safe_get_image_description(
                        image_path,
                        question_data.get('text', ''),
                        question_data.get('options', []),
                        "Main question image"
                    )
                    if description:
                        image_cache[img_hash_str] = description
                        markdown_parts.append(description)
                    else:
                        markdown_parts.append("> Image could not be processed (Skipped).")
            else:
                markdown_parts.append("> Image could not be processed (File not found).")

        # --- Options ---
        markdown_parts.append("\n**Options:**")
        correct_option_text = ""
        options_list = []
        for option in question_data.get('options', []):
            option_text = option.get('text', '')
            options_list.append(f"- {option_text}")
            if option.get('is_correct_answer'):
                correct_option_text = option_text
        markdown_parts.append("\n".join(options_list))
        markdown_parts.append(f"\n**Correct Answer:** {correct_option_text}")

        # --- Explanation ---
        markdown_parts.append("\n#### Explanation")
        for element in question_data.get('explanation_elements', []):
            element_type = element.get('type')
            if element_type == 'text':
                markdown_parts.append(element.get('content', ''))
            elif element_type == 'image':
                image_path = os.path.join(module_path, element['path'])
                img_hash_str = self.get_image_hash(image_path)

                if img_hash_str:
                    similar_hash_written = self.find_similar_image_in_cache(img_hash_str, {h: "" for h in hashes_written})
                    if not similar_hash_written:
                        hashes_written.add(img_hash_str)
                        similar_hash_in_cache = self.find_similar_image_in_cache(img_hash_str, image_cache)

                        if similar_hash_in_cache:
                            self.log(f"    - Found visually similar explanation image in cache. Reusing description.")
                            markdown_parts.append(f"\n**Image:**\n{image_cache[similar_hash_in_cache]}")
                        else:
                            self.log(f"    - New explanation image found. Calling AI helper.")
                            description = self.safe_get_image_description(
                                image_path,
                                question_data.get('text', ''),
                                question_data.get('options', []),
                                "Explanation image"
                            )
                            if description:
                                image_cache[img_hash_str] = description
                                markdown_parts.append(f"\n**Image:**\n{description}")
                            else:
                                markdown_parts.append("\n**Image:**\n> Image could not be processed (Skipped).")
                else:
                     markdown_parts.append("\n**Image:**\n> Image could not be processed.")

            elif element_type == 'table_processed_vlm':
                table_content = element.get('data', {})
                table_data = table_content.get('table')
                source_image_path = element.get('source_image_path')
                full_image_path = os.path.join(module_path, source_image_path) if source_image_path else None

                # --- Self-healing logic ---
                # If table is missing or there was an error, and we have an image, try to re-process.
                if (not table_data or 'error' in table_content) and full_image_path and os.path.exists(full_image_path):
                    self.log(f"    - Found table with missing data. Attempting to re-process from image: {source_image_path}")

                    healed_table_data = self.safe_get_table_data(full_image_path)

                    if healed_table_data:
                        self.log("      -> Self-healing successful. Updating question data in memory.")
                        element['data'] = {'table': healed_table_data}
                        table_data = healed_table_data
                        was_modified = True
                    else:
                        self.log("      -> Self-healing failed. Table data could not be recovered.")
                        table_data = None # Ensure it's None on failure

                # --- Caching and Markdown Conversion ---
                if not source_image_path:
                    # If there's no source image, we can't cache. Just convert what we have.
                    if table_data:
                         markdown_parts.append(f"\n**Table:**\n{self.convert_table_to_markdown(table_data)}")
                    continue

                img_hash_str = self.get_image_hash(full_image_path)
                if img_hash_str:
                     similar_hash_written = self.find_similar_image_in_cache(img_hash_str, {h: "" for h in table_hashes_written})
                     if not similar_hash_written:
                        table_hashes_written.add(img_hash_str)
                        similar_hash_in_cache = self.find_similar_image_in_cache(img_hash_str, table_cache)
                        
                        if similar_hash_in_cache:
                            self.log("    - Found similar table in cache. Reusing markdown.")
                            markdown_parts.append(f"\n**Table:**\n{table_cache[similar_hash_in_cache]}")
                        elif table_data:
                            self.log("    - New or re-processed table data found. Converting to markdown.")
                            md = self.convert_table_to_markdown(table_data)
                            table_cache[img_hash_str] = md
                            markdown_parts.append(f"\n**Table:**\n{md}")

        return "\n\n".join(markdown_parts), was_modified

    def safe_get_image_description(self, image_path, question_text, options, purpose):
        """
        Calls the AI helper with retry logic.
        Retries 4 times. If all fail, prompts the user via signal.
        """
        max_auto_retries = 4

        while True: # Outer loop for user-triggered retries
            for attempt in range(max_auto_retries):
                if not self.is_running: return None
                try:
                    return ai_helper.get_image_description_from_ai(image_path, question_text, options, purpose)
                except AIProcessingError as e:
                    self.log(f"      -> Auto-retry {attempt+1}/{max_auto_retries} failed: {e}")
                    if attempt < max_auto_retries - 1:
                        time.sleep(2) # Wait a bit before auto-retry
                    else:
                        self.log("      -> All auto-retries failed.")

            # If we are here, all auto-retries failed.
            if not self.is_running: return None

            # Notify user
            if winsound:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)

            self.retry_event.clear()
            self.signals.request_retry.emit(f"Failed to process image:\n{os.path.basename(image_path)}\n\nCheck your internet or API usage.", self.retry_event)

            # Wait for user decision
            self.retry_event.wait()

            if self.retry_decision == "skip":
                self.log("      -> User chose to skip this image.")
                return None
            elif self.retry_decision == "retry":
                self.log("      -> User chose to retry. Restarting sequence...")
                continue # Restart the outer loop
            else:
                return None # Should not happen

    def safe_get_table_data(self, image_path):
        """
        Calls the AI helper to extract table data with retry logic.
        This version is simpler: it retries automatically and returns None on failure,
        without prompting the user, as it's a background "self-healing" task.
        """
        max_auto_retries = 2 # Fewer retries for this task

        for attempt in range(max_auto_retries):
            if not self.is_running: return None
            try:
                # Note: No need to pass question text/options here
                return ai_helper.get_table_data_from_ai(image_path)
            except AIProcessingError as e:
                self.log(f"      -> Table extraction auto-retry {attempt+1}/{max_auto_retries} failed: {e}")
                if attempt < max_auto_retries - 1:
                    time.sleep(2)
                else:
                    self.log("      -> All auto-retries for table extraction failed.")
        return None

    # --- Helper Methods ---
    def load_or_initialize_cache(self, file_path):
        if os.path.exists(file_path):
            try:
                with open(file_path, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                return {}
        return {}

    def save_cache(self, file_path, cache_data):
        try:
            with open(file_path, 'w') as f:
                json.dump(cache_data, f, indent=4)
        except IOError:
            pass

    def get_image_hash(self, image_path):
        try:
            with Image.open(image_path) as img:
                return str(imagehash.phash(img))
        except Exception as e:
            self.log(f"Error: Could not process image {image_path}: {e}")
            return None

    def find_similar_image_in_cache(self, new_hash_str, image_cache):
        if not new_hash_str: return None
        new_hash = imagehash.hex_to_hash(new_hash_str)
        for existing_hash_str in image_cache.keys():
            existing_hash = imagehash.hex_to_hash(existing_hash_str)
            if new_hash - existing_hash <= IMAGE_SIMILARITY_THRESHOLD:
                return existing_hash_str
        return None

    def convert_table_to_markdown(self, table_data):
        if not table_data or not isinstance(table_data, list) or not isinstance(table_data[0], dict):
            return ""
        headers = list(table_data[0].keys())
        markdown = "| " + " | ".join(headers) + " |\n"
        markdown += "| " + " | ".join(["---"] * len(headers)) + " |\n"
        for row_dict in table_data:
            row_values = [str(row_dict.get(h, '')) for h in headers]
            markdown += "| " + " | ".join(row_values) + " |\n"
        return markdown

    def stop(self):
        self.is_running = False
