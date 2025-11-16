import os
import json
import hashlib
from PIL import Image
import imagehash
import ai_helper
import re

# --- Configuration ---
IMAGE_SIMILARITY_THRESHOLD = 5

def get_module_numbers():
    """
    Gets module numbers from the user, handling single numbers and ranges.
    """
    modules_input = input("Enter the module numbers (e.g., 5, 10-16): ")
    module_numbers = []
    parts = [part.strip() for part in modules_input.split(',')]

    for part in parts:
        if '-' in part:
            try:
                start, end = map(int, part.split('-'))
                module_numbers.extend(range(start, end + 1))
            except ValueError:
                print(f"Warning: Skipping invalid range '{part}'")
        else:
            try:
                module_numbers.append(int(part))
            except ValueError:
                print(f"Warning: Skipping invalid number '{part}'")
    
    return sorted(list(set(module_numbers))) # Return sorted unique numbers

def find_valid_directories(module_numbers):
    """
    Checks for the existence of output directories and returns valid paths.
    """
    valid_paths = []
    for num in module_numbers:
        # The script is in 'markdown_generator', so we look in the parent dir '../'
        dir_path = os.path.join('..', f'output_{num}')
        if os.path.isdir(dir_path):
            valid_paths.append(dir_path)
        else:
            print(f"Warning: Directory not found and will be skipped: {dir_path}")
    return valid_paths

def load_or_initialize_cache(file_path):
    """
    Loads a JSON cache file if it exists, otherwise returns an empty dictionary.
    """
    if os.path.exists(file_path):
        try:
            with open(file_path, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError) as e:
            print(f"Warning: Could not read cache file {file_path}. Starting fresh. Error: {e}")
            return {}
    return {}

def save_cache(file_path, cache_data):
    """
    Saves the given cache data to a JSON file.
    """
    try:
        with open(file_path, 'w') as f:
            json.dump(cache_data, f, indent=4)
    except IOError as e:
        print(f"Error: Could not save cache file {file_path}. Error: {e}")

def get_image_hash(image_path):
    """
    Calculates and returns the perceptual hash for a given image.
    Returns None if the image cannot be processed.
    """
    try:
        with Image.open(image_path) as img:
            return str(imagehash.phash(img))
    except FileNotFoundError:
        print(f"Error: Image file not found at {image_path}")
        return None
    except Exception as e:
        print(f"Error: Could not process image {image_path}. Error: {e}")
        return None

def convert_table_to_markdown(table_data):
    """
    Converts a list of dictionaries into a markdown formatted table.
    """
    if not table_data or not isinstance(table_data, list) or not isinstance(table_data[0], dict):
        return ""

    headers = list(table_data[0].keys())
    
    # Header row
    markdown = "| " + " | ".join(headers) + " |\n"
    # Separator row
    markdown += "| " + " | ".join(["---"] * len(headers)) + " |\n"
    
    # Body rows
    for row_dict in table_data:
        row_values = [str(row_dict.get(h, '')) for h in headers]
        markdown += "| " + " | ".join(row_values) + " |\n"
        
    return markdown


def find_similar_image_in_cache(new_hash_str, image_cache):
    """
    Checks if a visually similar image hash already exists in the cache.
    Returns the existing hash string if found, otherwise None.
    """
    if not new_hash_str:
        return None
    new_hash = imagehash.hex_to_hash(new_hash_str)
    for existing_hash_str in image_cache.keys():
        existing_hash = imagehash.hex_to_hash(existing_hash_str)
        if new_hash - existing_hash <= IMAGE_SIMILARITY_THRESHOLD:
            return existing_hash_str
    return None

def process_question(question_data, question_number, module_path, image_cache, table_cache, hashes_written_in_this_module, table_hashes_written_in_this_module):
    """
    Processes a single question and returns its markdown representation.
    Uses hashes_written_in_this_module to avoid duplicating images/tables in the same file.
    """
    markdown_parts = []

    # --- Question Title and Text ---
    markdown_parts.append(f"### Question {question_number}")
    markdown_parts.append(question_data.get('text', ''))

    # --- Question Image Description ---
    if question_data.get('question_media_path'):
        markdown_parts.append("\n#### Image Description")
        image_path = os.path.join(module_path, question_data['question_media_path'])
        img_hash_str = get_image_hash(image_path)
        
        if img_hash_str:
            similar_hash = find_similar_image_in_cache(img_hash_str, image_cache)
            if similar_hash:
                print(f"    - Found visually similar question image in cache (New: {img_hash_str} -> Existing: {similar_hash}). Reusing description.")
                markdown_parts.append(image_cache[similar_hash])
            else:
                print(f"    - New question image found. Hash: {img_hash_str}. Calling AI helper.")
                description = ai_helper.get_image_description_from_ai(
                    image_path=image_path,
                    question_text=question_data.get('text', ''),
                    options=question_data.get('options', []),
                    purpose="Main question image"
                )
                image_cache[img_hash_str] = description
                markdown_parts.append(description)
        else:
            markdown_parts.append("> Image could not be processed.")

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

    # --- Correct Answer ---
    markdown_parts.append(f"\n**Correct Answer:** {correct_option_text}")

    # --- Explanation ---
    markdown_parts.append("\n#### Explanation")
    for element in question_data.get('explanation_elements', []):
        element_type = element.get('type')
        if element_type == 'text':
            markdown_parts.append(element.get('content', ''))
        elif element_type == 'image':
            image_path = os.path.join(module_path, element['path'])
            img_hash_str = get_image_hash(image_path)

            if img_hash_str:
                # Check if a similar image has already been *written* to this specific file
                similar_hash_written = find_similar_image_in_cache(img_hash_str, {h: "" for h in hashes_written_in_this_module})

                if not similar_hash_written:
                    hashes_written_in_this_module.add(img_hash_str) # Add new hash to the checklist for this file
                    
                    # Now, check if we have a description for this or a similar image in our main cache
                    similar_hash_in_cache = find_similar_image_in_cache(img_hash_str, image_cache)
                    
                    if similar_hash_in_cache:
                        print(f"    - Found visually similar explanation image in cache (New: {img_hash_str} -> Existing: {similar_hash_in_cache}). Reusing description.")
                        markdown_parts.append(f"\n**Image:**\n{image_cache[similar_hash_in_cache]}")
                    else:
                        print(f"    - New explanation image found. Hash: {img_hash_str}. Calling AI helper.")
                        description = ai_helper.get_image_description_from_ai(
                            image_path=image_path,
                            question_text=question_data.get('text', ''),
                            options=question_data.get('options', []),
                            purpose="Explanation image"
                        )
                        image_cache[img_hash_str] = description
                        markdown_parts.append(f"\n**Image:**\n{description}")
            else:
                 markdown_parts.append("\n**Image:**\n> Image could not be processed.")

        elif element_type == 'table_processed_vlm':
            table_content = element.get('data', {})
            if 'error' in table_content:
                print(f"    - Warning: Found a table with a processing error. Skipping. Source: {element.get('source_image_path')}")
                continue

            source_image_path = element.get('source_image_path')
            if not source_image_path:
                print("    - Warning: Table found without a source_image_path. Cannot check for duplicates.")
                table_data = table_content.get('table')
                if table_data:
                    markdown_parts.append(f"\n**Table:**\n{convert_table_to_markdown(table_data)}")
                continue

            full_image_path = os.path.join(module_path, source_image_path)
            img_hash_str = get_image_hash(full_image_path)

            if img_hash_str:
                similar_hash_written = find_similar_image_in_cache(img_hash_str, {h: "" for h in table_hashes_written_in_this_module})

                if not similar_hash_written:
                    table_hashes_written_in_this_module.add(img_hash_str)
                    
                    similar_hash_in_cache = find_similar_image_in_cache(img_hash_str, table_cache)

                    if similar_hash_in_cache:
                        print(f"    - Found visually similar table in cache via image. Reusing markdown.")
                        markdown_parts.append(f"\n**Table:**\n{table_cache[similar_hash_in_cache]}")
                    else:
                        print(f"    - New table found via image. Converting to markdown.")
                        table_data = table_content.get('table')
                        if table_data:
                            markdown_table = convert_table_to_markdown(table_data)
                            table_cache[img_hash_str] = markdown_table
                            markdown_parts.append(f"\n**Table:**\n{markdown_table}")

    return "\n\n".join(markdown_parts)


def main():
    """
    Main function to run the markdown generation process.
    """
    print("Starting the markdown generation process...")
    
    # --- User Input and Validation ---
    selected_modules = get_module_numbers()
    if not selected_modules:
        print("No valid modules selected. Exiting.")
        return
    print(f"Selected modules: {selected_modules}")
    
    valid_module_paths = find_valid_directories(selected_modules)
    if not valid_module_paths:
        print("No valid output directories found. Exiting.")
        return
    print(f"Found {len(valid_module_paths)} valid module directories to process.")

    # --- Caching ---
    image_cache = load_or_initialize_cache('image_cache.json')
    table_cache = load_or_initialize_cache('table_cache.json')
    print(f"Loaded {len(image_cache)} items from image cache.")
    print(f"Loaded {len(table_cache)} items from table cache.")

    # --- Main Processing Loop ---
    for module_path in valid_module_paths:
        print(f"\nProcessing module: {module_path}")
        
        # Create a new, empty "checklist" for each module file
        hashes_written_in_this_module = set()
        table_hashes_written_in_this_module = set()

        questions_file = os.path.join(module_path, 'questions.json')

        if not os.path.exists(questions_file):
            print(f"Warning: 'questions.json' not found in {module_path}. Skipping.")
            continue

        try:
            with open(questions_file, 'r', encoding='utf-8') as f:
                questions_data = json.load(f)
            print(f"Successfully loaded {len(questions_data)} questions.")

            module_markdown_content = []
            # --- Pre-process all new tables in the module ---
            for question in questions_data:
                for element in question.get('explanation_elements', []):
                    if element.get('type') == 'table_processed_vlm':
                        table_content = element.get('data', {})
                        if 'error' in table_content:
                            continue

                        source_image_path = element.get('source_image_path')
                        if source_image_path:
                            full_image_path = os.path.join(module_path, source_image_path)
                            img_hash_str = get_image_hash(full_image_path)

                            if img_hash_str:
                                similar_hash_in_cache = find_similar_image_in_cache(img_hash_str, table_cache)
                                if not similar_hash_in_cache:
                                    table_data = table_content.get('table')
                                    if table_data:
                                        print(f"  - New table found (Image Hash: {img_hash_str[:8]}...). Converting to markdown.")
                                        table_cache[img_hash_str] = convert_table_to_markdown(table_data)

            # --- Process each question and generate markdown ---
            for i, question in enumerate(questions_data, 1):
                print(f"  - Assembling markdown for Question {i}...")
                question_md = process_question(
                    question, i, module_path,
                    image_cache, table_cache,
                    hashes_written_in_this_module, table_hashes_written_in_this_module
                )
                module_markdown_content.append(question_md)

            # --- Save the final markdown file for the module ---
            module_number = os.path.basename(module_path).split('_')[-1]
            output_filename = f"output_{module_number}.md"
            try:
                with open(output_filename, 'w', encoding='utf-8') as f:
                    f.write("\n\n---\n\n".join(module_markdown_content))
                print(f"Successfully created markdown file: {output_filename}")
            except IOError as e:
                print(f"Error: Could not write markdown file {output_filename}. Error: {e}")

        except (json.JSONDecodeError, IOError) as e:
            print(f"Error: Could not read or parse {questions_file}. Skipping. Error: {e}")
            continue

    # --- Save Caches ---
    save_cache('image_cache.json', image_cache)
    save_cache('table_cache.json', table_cache)
    print("\nCaches have been saved.")
    print("Process finished.")

if __name__ == "__main__":
    main()
